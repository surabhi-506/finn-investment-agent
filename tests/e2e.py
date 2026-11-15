"""Browser walk-through of the main journeys at phone and desktop width.

    uvicorn finn.app:app --port 8000 &      # with no data/snapshot.json, so the demo set is served
    python tests/e2e.py [http://localhost:8000]

Needs `pip install playwright` and a Chrome or Chromium install. Exits non-zero on any failure.
"""
import sys
from playwright.sync_api import sync_playwright, expect

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"


def journey(page, width):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "font" not in m.text.lower() and "ERR_" not in m.text and "404" not in m.text else None)  # the 404 is the unknown-ticker check

    def no_sideways_scroll(where):
        over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert over <= 0, f"{where}: page scrolls sideways by {over}px at {width}px"

    # Briefing: headline, window selector, routine fold, detail toggle
    page.goto(BASE + "/#/briefing")
    expect(page.locator("h1")).to_contain_text("worth your attention")
    expect(page.locator(".card.high")).to_have_count(3)
    no_sideways_scroll("briefing")
    fold = page.locator("details.fold")
    assert fold.get_attribute("open") is None
    fold.locator("summary").click()
    expect(fold.locator(".row").first).to_be_visible()
    fold.locator("summary").click()
    expect(fold.locator(".row").first).to_be_hidden()
    first = page.locator(".card.high").first
    first.locator("[data-toggle]").click()
    expect(first.locator(".detail")).to_be_visible()
    expect(first.locator(".detail")).to_contain_text("Why it is high attention")
    page.locator('[data-hours="168"]').click()
    expect(page.locator(".card.high")).to_have_count(6)
    page.locator('[data-hours="custom"]').click()
    page.locator("#from").fill("2026-11-09"); page.locator("#to").fill("2026-11-10"); page.locator("#to").dispatch_event("change")
    expect(page.locator(".card.high")).to_have_count(2)
    page.locator('[data-hours="24"]').click()
    expect(page.locator(".card.high")).to_have_count(3)

    # Watch: thresholds persist and change what triggers; muting a category changes the briefing
    page.goto(BASE + "/#/watch")
    expect(page.locator("#hist .move").first).to_be_visible()
    before = page.locator("#hist .move").count()
    page.locator("#price").fill("8"); page.locator("#vol").fill("5")
    page.wait_for_timeout(600)
    assert page.locator("#hist .move").count() < before
    page.locator('[data-cat="results"]').uncheck()
    page.reload()
    expect(page.locator("#o-price")).to_have_text("±8%")
    assert not page.locator('[data-cat="results"]').is_checked()
    no_sideways_scroll("watch")
    page.goto(BASE + "/#/briefing")
    expect(page.locator(".card.high")).to_have_count(2)
    page.evaluate("localStorage.clear()")

    # Research: search, open company, ledger, evidence sheet, tracking, ask
    page.goto(BASE + "/#/research")
    page.locator("#q").fill("kaveri")
    page.locator("#res .result").first.click()
    expect(page.locator("h1")).to_have_text("Kaveri Cement Ltd")
    expect(page.locator("#ledger h3").first).to_contain_text("Kept 1.5 of 4")
    expect(page.locator(".promise")).to_have_count(7)
    no_sideways_scroll("company")
    page.locator(".promise [data-cite]").first.click()
    expect(page.locator("#sheet")).to_be_visible()
    expect(page.locator("#sheet-content")).to_contain_text("earnings call, page")
    page.keyboard.press("Escape")
    expect(page.locator("#sheet")).to_be_hidden()
    page.locator("[data-track]").first.click()
    expect(page.locator("[data-track]").first).to_have_text("Tracking")
    page.locator('[data-q]').first.click()
    expect(page.locator("#answer")).to_contain_text("switched off for the illustrative demo")
    page.goto(BASE + "/#/watch")
    expect(page.locator("#tracked")).to_contain_text("Commitments you are tracking")
    page.goto(BASE + "/#/research/NOSUCHCO")
    expect(page.locator("#co")).to_contain_text("could not be opened", timeout=30000)
    page.evaluate("localStorage.clear()")
    assert not errors, errors


with sync_playwright() as p:
    try:
        browser = p.chromium.launch(channel="chrome", args=["--no-sandbox"])
    except Exception:
        browser = p.chromium.launch(args=["--no-sandbox"])
    for width, height in ((390, 844), (1280, 900)):
        ctx = browser.new_context(viewport={"width": width, "height": height})
        journey(ctx.new_page(), width)
        print(f"PASS {width}px")
        ctx.close()
    browser.close()
