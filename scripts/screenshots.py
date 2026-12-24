"""Screenshots of the page and its samples, on a desktop and a phone. Needs Chrome and a running server.

    python scripts/screenshots.py [http://127.0.0.1:8123]
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8123"
OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    for name, view in (("desktop", {"viewport": {"width": 1440, "height": 900}}),
                       ("phone", {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 2, "is_mobile": True, "has_touch": True})):
        page = b.new_context(**view).new_page()
        page.on("console", lambda m: print("console:", m.type, m.text) if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: print("page error:", e))
        page.goto(URL)
        page.wait_for_selector("#samples button")
        page.evaluate("document.fonts.ready")
        page.screenshot(path=OUT / f"{name}_0_start.png")
        for s in ("1_overruled", "2_mixed", "3_privacy_policy"):
            page.goto("about:blank")
            page.goto(f"{URL}/#{s}")
            page.wait_for_selector(".finding")
            page.wait_for_timeout(200)
            over = page.evaluate("document.documentElement.scrollWidth - innerWidth")
            if over > 0:
                print(name, s, "is wider than the screen by", over)
            page.screenshot(path=OUT / f"{name}_{s}.png")
            if name == "phone":
                page.click("#tab-draft")
                page.screenshot(path=OUT / f"{name}_{s}_draft.png")
    b.close()
