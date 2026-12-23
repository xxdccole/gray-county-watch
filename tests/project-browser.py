"""Run with Playwright and a Chromium installation. No external requests or email."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URL = "http://localhost/projects/"
DATA = json.loads((ROOT / "data/project-records.json").read_text(encoding="utf-8"))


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
    assert page.locator(".issue:visible").count() == len(DATA["issues"])
    responsive()
    county = {p["id"] for p in DATA["projects"] if "Finney" in p["county"]}
    expected = {r["id"] for r in DATA["issues"] if r["id"].split("-")[0] in county}
    assert set("WLSBG") <= county
    page.locator("a[data-filter=finney]").click()
    page.wait_for_selector("a[data-filter=finney][aria-current=true]")
    assert page.url.endswith("#finney")
    assert set(page.locator(".issue:visible").evaluate_all("nodes => nodes.map(n=>n.id)")) == expected
    responsive()
    outcomes = {i["id"]: i.get("review") for i in DATA["issues"] if i["id"] in expected}
    assert page.locator("#review-filters").is_visible() == any(outcomes.values())
    for value in ("resolved", "partial", "open", "later"):
        ids = {key for key in expected if outcomes[key] == value}
        control = page.locator('#review-filters button[data-review="' + value + '"]')
        assert control.locator("b").text_content() == str(len(ids))
        if ids:
            control.click()
            page.wait_for_url(URL + "#finney/" + value)
            assert control.get_attribute("aria-pressed") == "true"
            assert set(page.locator(".issue:visible").evaluate_all("nodes => nodes.map(n=>n.id)")) == ids
            if value == "resolved":
                assert not page.locator(".issue:visible .finding h4").filter(has_text="Still to verify").count()
            page.reload()
            page.wait_for_selector('#review-filters [data-review="' + value + '"][aria-pressed=true]')
            assert page.locator(".issue:visible").count() == len(ids)
            page.locator('#review-filters [data-review=""]').click()
    page.get_by_text("Copy county link", exact=True).click()
    page.get_by_text("Link copied", exact=True).wait_for()
    assert page.evaluate("navigator.clipboard.readText()") == URL + "#finney"
    page.locator("a[data-view=compare]").click()
    page.wait_for_selector("#compare:visible")
    page.goto(URL + "#builder")
    page.wait_for_selector("#choices .choice")
    page.locator("#catalog").evaluate("d => d.open = true")
    named = {x for entry in DATA["log"] for x in entry.get("records", [])}
    assert page.locator("#choices .wait", has_text="Already requested").count() == len(named)
    before = page.locator("#choices .choice").count()
    page.check("#menu-open")
    assert page.locator("#choices .choice").count() == before - len(named)
    page.uncheck("#menu-open")
    page.goto(URL + "#compare/ZZ9")
    page.wait_for_selector("#compare:visible")
    assert "ZZ9" in page.locator("#unlisted").inner_text()
    assert page.locator("#matrix .card").count() == 0
    page.goto(URL + "#compare/C13/finney")
    page.wait_for_selector("#matrix .card")
    page.select_option("#compare-topic", "U02")
    page.wait_for_url(URL + "#compare/U02/finney")
    page.wait_for_selector("#compare-group:visible")
    assert page.locator("#compare-group").input_value() == "finney"
    expected_urls = {"#" + k for k in expected if k.endswith("-U02")}
    assert expected_urls
    page.wait_for_selector("#matrix a[href='" + next(iter(expected_urls)) + "']")
    assert {a.get_attribute("href") for a in page.locator("#matrix a").all()} == expected_urls
    responsive()
    page.locator("a[data-view=log]").click()
    page.wait_for_selector("#event-finney-dec19:visible")
    assert page.locator("#log-project").input_value() == "finney"
    assert page.locator("#event-finney-dec19 .badge").inner_text() == "Draft"
    page.locator("a[data-view=builder]").click()
    page.wait_for_selector("#catalog[open]:visible")
    assert page.locator("#menu-project").input_value() == "finney"
    offered = {r["id"] for r in DATA["records"] if expected.intersection(r["items"])}
    assert set(page.locator("#choices input").evaluate_all("nodes => nodes.map(n=>n.dataset.record)")) == offered
    later = {r["id"] for r in DATA["records"] if r["id"] in offered and r.get("defer")}
    for timing, ids in (("current", offered - later), ("later", later)):
        page.select_option("#menu-timing", timing)
        page.wait_for_url(URL + "#builder/finney/" + timing)
        assert set(page.locator("#choices input").evaluate_all("nodes => nodes.map(n=>n.dataset.record)")) == ids
        assert page.locator("#choices .wait").count() == len(ids & later)
    page.select_option("#menu-timing", "")
    responsive()
    page.goto(URL + "#project/S")
    page.wait_for_selector("a[data-filter=S][aria-current=true]")
    assert not page.locator("#focus a[href*='budget']").count()
    page.set_viewport_size({"width": 390, "height": 860})
    page.select_option("#project-picker", "W")
    page.wait_for_selector("#focus a[href$='#triton']")
    page.set_viewport_size({"width": 1260, "height": 860})
    page.goto(URL + "#H-C03")
    page.wait_for_selector("#H-C03[open]")
    assert page.locator(".issue:visible").count() == sum(i["id"].startswith("H-") for i in DATA["issues"])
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
    page.goto(URL + "#ford")
    page.wait_for_selector("a[data-filter=ford][aria-current=true]")
    assert page.locator(".issue:visible").count() == 73
    responsive()
    page.locator("#focus a[href^='#selection/']").click()
    page.wait_for_selector("#builder:visible")
    assert page.locator("#total").text_content() == "12"
    page.click("#make")
    page.wait_for_selector(".letter textarea")
    assert page.locator(".letter textarea").count() == 3
    assert "PEC 267409-005" not in " ".join(t.input_value() for t in page.locator(".letter textarea").all())
    responsive()
    page.goto(URL + "#log/ford-dec19")
    page.wait_for_selector("#event-ford-dec19:visible")
    assert page.locator("#event-ford-dec19 .badge").inner_text() == "Draft"
    responsive()
    # Both entry points must keep a live, unsaved worksheet in the original tab.
    page.goto(URL + "#worksheet")
    worksheet = page.locator("#worksheet")
    worksheet.get_by_label("Question", exact=True).select_option("CF01")
    worksheet.get_by_role("button", name="Add finding", exact=True).click()
    notes = worksheet.get_by_label("What the evidence shows", exact=True)
    notes.fill("PRIVATE UNSAVED NOTE")
    for view, destination in (("worksheet", "terms.html#CF01"), ("analysis", "terms.html")):
        page.locator(f'a[data-view="{view}"]').click()
        link = page.locator(f'#{view} a[href="{destination}"]')
        link.wait_for(state="visible")
        assert link.get_attribute("target") == "_blank"
        assert "noopener" in (link.get_attribute("rel") or "").split()
        with ctx.expect_page(timeout=5000) as opened:
            link.press("Enter")
        terms = opened.value
        terms.wait_for_url(URL + destination, timeout=5000)
        terms.locator("#CF01 #K01").wait_for(state="visible", timeout=5000)
        assert terms.evaluate("window.opener === null")
        for width in (390, 1260):
            terms.set_viewport_size({"width": width, "height": 860})
            assert terms.evaluate("document.documentElement.scrollWidth") <= width
        terms.close()
        page.locator("a[data-view=worksheet]").click()
        worksheet.wait_for(state="visible")
        assert notes.input_value() == "PRIVATE UNSAVED NOTE"

    assert not errors, errors
    browser.close()
    print("Review, consolidation, link privacy, reset and mobile checks passed")
