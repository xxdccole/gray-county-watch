"""Run with Playwright and a Chromium installation. No external requests or email."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URL = "http://localhost/projects/"


def serve(route):
    url = urlsplit(route.request.url)
    path = url.path + ("index.html" if url.path.endswith("/") else "")
    file = (ROOT / path.lstrip("/")).resolve()
    if url.netloc == "localhost" and file.is_relative_to(ROOT) and file.is_file():
        route.fulfill(path=file)
    else:
        route.abort()


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM") or None)
    ctx = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
    ctx.route("**/*", serve)
    page = ctx.new_page()
    page.set_default_timeout(5000)
    page.on("dialog", lambda dialog: dialog.accept())
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def responsive():
        for width in (320, 390, 800, 1260):
            page.set_viewport_size({"width": width, "height": 860})
            assert page.evaluate("document.documentElement.scrollWidth") <= width

    page.goto(URL)
    assert page.locator(".issue:visible").count() == 33
    responsive()
    page.goto(URL + "#H-C03")
    page.wait_for_selector("#H-C03[open]")
    assert page.locator(".issue:visible").count() == 13
    page.locator("#H-C03 [data-record=H02]").check()
    page.locator("#H-C03 [data-record=H01]").check()
    page.locator("a[data-filter=P]").click()
    page.wait_for_selector("#P-T03[open]:visible")
    page.locator("#P-T03 [data-record=P01]").check()
    page.locator("a[data-view=builder]").click()
    page.wait_for_selector("#make:visible")
    page.locator("#selection textarea").first.fill("PRIVATE DRAFT")
    page.locator("#sender").evaluate("(el) => el.closest('details').open = true")
    page.fill("#sender", "PRIVATE CONTACT")
    page.click("#make")
    page.wait_for_selector(".letter")
    assert page.locator(".letter").count() == 2
    assert any("Pixley" in e.input_value() and "Helium" in e.input_value()
               for e in page.locator(".letter textarea").all())
    page.get_by_text("Copy public selection link").click()
    page.get_by_text("Link copied", exact=True).wait_for()
    shared = page.evaluate("navigator.clipboard.readText()")
    assert shared == URL + "#selection/H02,H01,P01"
    other = ctx.new_page()
    other.goto(shared)
    assert other.locator("#total").text_content() == "3"
    assert "PRIVATE" not in other.locator("#selection textarea").first.input_value()
    assert other.locator("#sender").input_value() == ""
    page.locator(".letter textarea").first.fill("PRIVATE MANUAL EDIT")
    page.get_by_text("Clear selections", exact=True).click()
    if not page.locator("#choices").is_visible():
        page.locator("#catalog summary").first.click()
    page.locator("#choices [data-record=H02]").check()
    page.click("#make")
    assert "PRIVATE MANUAL EDIT" not in page.locator(".letter textarea").input_value()
    page.click("#wipe")
    assert not page.locator("#sender").input_value()
    assert page.locator("#total").text_content() == "0"
    for mode in ("analysis", "builder", "worksheet", "log", "compare"):
        page.locator("a[data-view=" + mode + "]").click()
        page.wait_for_selector("#" + mode + ":visible")
        responsive()
    assert not errors, errors
    browser.close()
    print("Review, consolidation, link privacy, reset and mobile checks passed")
