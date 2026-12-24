"""One small client for an OpenAI-compatible API.

- Strict json_schema output, validated with Pydantic.
- One request per call. It is repeated once only if the first got no answer (rate limit with a short
  retry-after, 5xx, dropped connection). An answer we cannot use is not retried.
- Every request is counted in data/cache/llm_calls.jsonl (model, status, tokens, seconds; never text).
- Results are cached by a hash of draft + model + prompt version + prompt. The cache never holds draft
  text: verbatim draft strings are stored as offsets, and a result that repeats the draft in any
  other way is not cached.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any, TypeVar

import requests
from pydantic import BaseModel, ValidationError

from . import config

T = TypeVar("T", bound=BaseModel)
TIMEOUT = 30


class LLMUnavailable(Exception):
    """kind: no_key | rate_limit | budget | too_long | timeout | error | bad_output"""

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind, self.detail = kind, detail


USER_TEXT = {
    "no_key": "no LLM key is set", "rate_limit": "the LLM rate limit was reached",
    "budget": "our daily LLM call limit was reached", "too_long": "the text was too long for one call",
    "timeout": "the LLM did not answer in time", "error": "the LLM returned an error",
    "bad_output": "the LLM's answer could not be used",
}


def est_tokens(text: str) -> int:
    return int(len(text) / 3.6) + 1


def strict_schema(model: type[BaseModel]) -> dict:
    """Pydantic schema -> strict json_schema: refs inlined, all properties required, no extras."""
    root = model.model_json_schema()
    defs = root.pop("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, list):
            return [walk(n) for n in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return walk(defs[node["$ref"].split("/")[-1]])
        out = {k: ({p: walk(s) for p, s in v.items()} if k == "properties" else walk(v))
               for k, v in node.items() if k not in ("title", "default", "description")}
        if out.get("type") == "object":
            out["required"] = list(out.get("properties", {}))
            out["additionalProperties"] = False
        return out
    return walk(root)


# --- cache without draft text -------------------------------------------------------------
_RUN = 24    # a verbatim run this long counts as draft text


class _HasDraftText(Exception):
    pass


def encode(value: Any, draft: str) -> Any:
    if isinstance(value, dict):
        return {k: encode(v, draft) for k, v in value.items()}
    if isinstance(value, list):
        return [encode(v, draft) for v in value]
    if isinstance(value, str) and len(value) >= 8:
        at = draft.find(value)
        if at >= 0:
            return {"$span": [at, at + len(value)]}
        if any(value[i:i + _RUN] in draft for i in range(0, max(1, len(value) - _RUN + 1))) and len(value) >= _RUN:
            raise _HasDraftText
    return value


def decode(value: Any, draft: str) -> Any:
    if isinstance(value, dict):
        if set(value) == {"$span"}:
            a, b = value["$span"]
            return draft[a:b]
        return {k: decode(v, draft) for k, v in value.items()}
    if isinstance(value, list):
        return [decode(v, draft) for v in value]
    return value


@dataclass
class LLM:
    """Pass `transport` in tests: a function(payload) -> response dict. No network is used then."""
    transport: Any = None
    use_cache: bool = True
    calls: list[dict] = field(default_factory=list)      # calls made by this object (one report)

    @property
    def available(self) -> bool:
        return bool(self.transport or config.api_key())

    # -- ledger --
    def _ledger(self):
        return config.CACHE_DIR / "llm_calls.jsonl"

    def used_today(self, model: str) -> int:
        p = self._ledger()
        if not p.exists():
            return 0
        cut = time.time() - 86400
        return sum(1 for l in p.read_text(encoding="utf-8").splitlines()
                   if (r := json.loads(l))["model"] == model and r["ts"] > cut)

    def _log(self, **row) -> None:
        row = {"ts": round(time.time(), 1), **row}
        self.calls.append(row)
        if self.transport is None:
            config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
            with open(self._ledger(), "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")

    # -- request --
    def _post(self, agent: str, payload: dict) -> dict:
        model = payload["model"]
        if self.transport is None and self.used_today(model) >= config.LLM_DAILY_CAP:
            raise LLMUnavailable("budget", model)
        t0 = time.time()
        if self.transport is not None:
            data = self.transport(payload)
            self._log(agent=agent, model=model, status=200, seconds=0.0)
            return data
        try:
            r = requests.post(config.LLM_BASE_URL + "/chat/completions", json=payload, timeout=TIMEOUT,
                              headers={"Authorization": "Bearer " + config.api_key()})
        except requests.Timeout:
            self._log(agent=agent, model=model, status="timeout", seconds=round(time.time() - t0, 2))
            raise LLMUnavailable("timeout", model)
        except requests.RequestException as e:
            self._log(agent=agent, model=model, status="connection", seconds=round(time.time() - t0, 2))
            raise LLMUnavailable("error", type(e).__name__)
        usage = r.json().get("usage", {}) if r.ok else {}
        self._log(agent=agent, model=model, status=r.status_code, seconds=round(time.time() - t0, 2),
                  tokens_in=usage.get("prompt_tokens"), tokens_out=usage.get("completion_tokens"))
        if r.status_code == 429:
            err = LLMUnavailable("rate_limit", model)
            try:
                err.retry_after = float(r.headers.get("retry-after", "999"))
            except ValueError:
                err.retry_after = 999.0
            raise err
        if not r.ok:
            try:
                msg = r.json()["error"]["message"][:300]
            except Exception:
                msg = ""
            err = LLMUnavailable("error", f"HTTP {r.status_code} {msg}")
            err.server = r.status_code >= 500
            raise err
        return r.json()

    def ask(self, agent: str, model: str, prompt_version: str, system: str, user: str,
            out: type[T], draft: str, max_out: int = 1500) -> T:
        if not self.available:
            raise LLMUnavailable("no_key")
        schema = strict_schema(out)
        need = est_tokens(system + user + json.dumps(schema)) + max_out
        if need > config.CALL_TOKEN_LIMIT:
            raise LLMUnavailable("too_long", f"{need} tokens")
        key = hashlib.sha256("\x1f".join([draft, model, prompt_version, system, user]).encode()).hexdigest()
        path = config.CACHE_DIR / "llm" / f"{key}.json"
        cache = self.use_cache and self.transport is None
        if cache and path.exists():
            try:
                hit = out.model_validate(decode(json.loads(path.read_text(encoding="utf-8")), draft))
                self.calls.append({"agent": agent, "model": model, "status": "cached", "seconds": 0.0})
                return hit
            except (ValueError, KeyError):
                pass
        payload = {
            "model": model, "temperature": 0, "max_completion_tokens": max_out,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": agent.lower(), "strict": True, "schema": schema}},
        }
        payload["reasoning_effort"] = "low" if "gpt-oss" in model else "none"
        try:
            data = self._post(agent, payload)
        except LLMUnavailable as e:
            wait = getattr(e, "retry_after", None)
            if wait is not None and wait <= config.MAX_RETRY_AFTER:
                time.sleep(wait)
            elif getattr(e, "server", False) or (e.kind == "error" and "HTTP" not in e.detail):
                time.sleep(1)
            else:
                raise
            data = self._post(agent, payload)
        try:
            result = out.model_validate_json(data["choices"][0]["message"]["content"])
        except (ValidationError, KeyError, IndexError, TypeError) as e:
            raise LLMUnavailable("bad_output", type(e).__name__)
        if cache:
            try:
                blob = json.dumps(encode(result.model_dump(), draft), ensure_ascii=False)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(blob, encoding="utf-8")
            except _HasDraftText:
                pass
        return result
