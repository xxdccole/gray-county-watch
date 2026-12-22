"""Browser check for projects/wind-map.html. Tiles are blocked; the page must still work.
Usage: CHROMIUM=/usr/bin/google-chrome python tests/wind-map-browser.py
[R3 claude-opus-5-5 2026-12-22]"""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URL = "http://localhost/projects/wind-map.html"
D = json.loads((ROOT / "data/wind-map/ks-wind.js").read_text(encoding="utf-8")[len("window.KS_WIND="):-2])
S = json.loads((ROOT / "data/wind-map/ks-solar.js").read_text(encoding="utf-8")[len("window.KS_SOLAR="):-2])
SHOWN = len(D["projects"]) + sum(1 for p in S["projects"] if p["status"] != "iq")
tiles = []


def serve(route):
    url = urlsplit(route.request.url)
    file = (ROOT / url.path.lstrip("/")).resolve()
    if url.netloc == "server.arcgisonline.com":
        tiles.append(url.path)
        route.abort()
    elif url.netloc == "localhost" and file.is_relative_to(ROOT) and file.is_file():
        route.fulfill(path=file)
    else:
        route.abort()


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM") or None)
    ctx = browser.new_context()
    ctx.route("**/*", serve)
    page = ctx.new_page()
    page.set_default_timeout(8000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: m.type == "error" and "ERR_FAILED" not in m.text and errors.append(m.text))
    page.goto(URL)
    page.wait_for_selector("#list li")
    assert page.locator("#list li").count() == SHOWN
    assert any("World_Imagery" in t for t in tiles), "aerial tiles requested"
    page.fill("#q", "Thresher")
    page.locator("#list li", has_text="Thresher Wind").first.click()
    assert page.url.endswith("#faa-thresher-wind")
    page.locator('input[data-k="op"]').uncheck()
    shown = page.locator("#list li").count()
    page.fill("#q", "")
    assert page.locator("#list li").count() < SHOWN and shown >= 1
    page.locator('input[data-s="iq"]').check()
    assert page.locator("#list li").count() > SHOWN - 120
    page.fill("#q", "Thresher Solar")
    page.locator("#list li", has_text="Thresher Solar").first.click()
    assert page.url.endswith("#local-thresher-solar")
    page.fill("#q", "")
    for w in (360, 1280):
        page.set_viewport_size({"width": w, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth") <= w
    page.screenshot(path=str(ROOT / "_cache" / "wind-map.png"))
    page.goto(URL + "#faa-triton-wind")
    page.wait_for_selector("#list li.on")
    assert not errors, errors
    browser.close()
print("Wind and solar map checks passed")
