"""Drive the real page in Chrome: keyboard only, then a phone. Needs a running server. No LLM calls (saved samples),
unless --live is given (one live run of sample 2).
"""
import sys

from playwright.sync_api import sync_playwright

URL = next((a for a in sys.argv[1:] if a.startswith("http")), "http://127.0.0.1:8123")
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    pg = b.new_page(viewport={"width": 1280, "height": 800})
    problems = []
    pg.on("pageerror", lambda e: problems.append(str(e)))
    pg.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    focus = lambda: pg.evaluate("(document.activeElement.id || document.activeElement.textContent || '').slice(0, 60)")

    def tab_to(test, limit=60, key="Tab"):
        for _ in range(limit):
            pg.keyboard.press(key)
            if test(focus()):
                return
        raise AssertionError(f"could not reach it with {key}; focus is on {focus()!r}")

    pg.goto(URL); pg.wait_for_selector("#samples button")
    tab_to(lambda f: f.startswith("Property note")); pg.keyboard.press("Enter")
    pg.wait_for_selector(".finding")
    tab_to(lambda f: f == "head-c2-exists"); pg.keyboard.press("Enter")
    assert pg.is_visible("#body-c2-exists") and "not reviewed by AI" in pg.inner_text("#body-c2-exists")
    assert pg.eval_on_selector_all("#draft mark.on", "ms => ms.map(m => m.textContent).join('')").startswith("Raghunandan")
    pg.keyboard.press("Enter"); assert not pg.is_visible("#body-c2-exists")
    print("keyboard: opened a sample and a finding; the draft highlight followed")
    pg.focus("#draft mark[role=button]"); pg.keyboard.press("Enter")
    assert focus().startswith("head-"); print("keyboard: Enter on a highlight moves to its finding:", focus())
    tab_to(lambda f: f == "name"); pg.keyboard.press("Enter")
    pg.wait_for_selector("#name-error:not([hidden])"); print("approval without a name:", pg.inner_text("#name-error"))
    assert pg.inner_text("#stamp") == "Draft, needs review"
    pg.keyboard.type("Demo <b>Reviewer</b>"); pg.keyboard.press("Enter")
    pg.wait_for_selector("#stamp.approved"); print("approved:", pg.inner_text("#stamp").replace("\n", " | "))
    assert pg.locator("#stamp b").count() == 0

    pg.goto("about:blank"); pg.goto(URL); pg.wait_for_selector("#samples button")
    pg.click("#submit"); pg.wait_for_selector("#form-error:not([hidden])"); print("empty draft:", pg.inner_text("#form-error"))
    pg.set_input_files("#file", {"name": "x.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4 broken"})
    pg.wait_for_selector("#form-error:has-text('open this file')"); print("bad PDF:", pg.inner_text("#form-error"))
    if "--live" in sys.argv:
        pg.click("text=Property note"); pg.wait_for_selector("#run-live"); pg.click("#run-live")
        pg.wait_for_selector("#run-note:has-text('Live result')", timeout=60000)
        print("live:", pg.inner_text("#run-note"), "|", pg.inner_text(".status h2"))

    ph = b.new_context(viewport={"width": 360, "height": 740}, is_mobile=True, has_touch=True).new_page()
    ph.on("pageerror", lambda e: problems.append(str(e)))
    ph.goto(f"{URL}/#2_mixed"); ph.wait_for_selector(".finding")
    ph.tap(".finding .show >> visible=true"); ph.wait_for_timeout(600)
    assert ph.is_visible("#draft") and not ph.is_visible("#report")
    box = ph.locator("#draft mark.on").first.bounding_box(); assert 0 <= box["y"] < 740, box
    ph.locator("#draft mark.on").first.tap(); assert ph.is_visible("#report")
    small = ph.evaluate("[...document.querySelectorAll('button, summary, input')].filter(e => e.offsetParent && e.getBoundingClientRect().height < 30).map(e => e.textContent)")
    assert ph.evaluate("document.documentElement.scrollWidth <= innerWidth") and not small, small
    print("phone (360 px): draft and findings switch both ways; no sideways scroll")
    print("page errors:", [x for x in problems if "400" not in x] or "none")
    b.close()
