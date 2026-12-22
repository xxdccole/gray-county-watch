"""Browser check for projects/wind-map.html (Kansas energy map). Tiles are blocked; the page must still work.
Usage: CHROMIUM=/usr/bin/google-chrome python tests/wind-map-browser.py
[R3 claude-opus-5-5 2026-12-22]"""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URL = "http://localhost/projects/wind-map.html"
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
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.route("**/*", serve)
    page = ctx.new_page()
    page.set_default_timeout(8000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(URL)
    page.wait_for_selector("#list li")
    total = page.evaluate("KS_MAP.list.length")
    assert page.locator("#list li").count() == total
    assert any("World_Imagery" in t for t in tiles), "aerial tiles requested"
    keys = page.evaluate("Object.keys(KS_MAP.reg)")
    assert {"thresher", "thresher-solar", "grain-belt-express", "pioneer-creek", "mako"} <= set(keys), keys[:20]
    gbe = page.evaluate("Object.values(KS_MAP.reg['grain-belt-express'].subs).map(s=>s.label)")
    assert any("KCC-approved route (current)" in s for s in gbe)
    assert any(s.startswith("Phase 1 HVDC main line") for s in gbe)
    pc = page.evaluate("Object.values(KS_MAP.reg['pioneer-creek'].subs).map(s=>s.cat)")
    assert "plant" in pc and any(c.startswith("wind:") for c in pc), pc
    assert page.evaluate("KS_MAP.list.filter(p=>p.kinds.grid).length") > 100
    assert page.locator("#list li[data-key='thresher-solar'] .rv a").count() == 1
    total_wind = page.evaluate("KS_MAP.reg['thresher'].subs['t:pr'].layer.getLayers().length")
    page.evaluate("(()=>{const t=document.getElementById('year');t.value=t.min;t.dispatchEvent(new Event('input'))})()")
    assert page.evaluate("KS_MAP.reg['thresher'].subs['t:pr'].layer.getLayers().length") == 0 < total_wind
    page.evaluate("(()=>{const t=document.getElementById('year');t.value=t.max;t.dispatchEvent(new Event('input'))})()")
    assert page.evaluate("KS_MAP.reg['thresher'].subs['t:pr'].layer.getLayers().length") == total_wind
    page.fill("#q", "Thresher Solar")
    page.locator("#list li[data-key='thresher-solar'] .pick").click()
    assert page.url.endswith("#thresher-solar")
    assert page.locator("#list li[data-key='thresher-solar'] .recs li").count() >= 1
    subs = page.locator("#list li[data-key='thresher-solar'] .subs input")
    assert subs.count() >= 3
    subs.first.uncheck()
    assert page.evaluate("Object.values(KS_MAP.reg['thresher-solar'].subs).filter(s=>!s.on).length") == 1
    page.fill("#q", "")
    page.locator('input[data-c="grid"]').uncheck()
    assert page.locator("#list li").count() < total
    assert page.evaluate("Object.keys(KS_MAP.ctx).length") >= 10
    assert page.evaluate("KS_MAP.ctx.tx345.n") > 0 and page.evaluate("KS_MAP.ctx.lepc.on") is False
    page.locator('input[data-x="lepc"]').check()
    assert page.evaluate("KS_MAP.ctx.lepc.on")
    assert page.evaluate("['rules_block','rules_regs','rules_none','rules_unk'].reduce((n,k)=>n+KS_MAP.ctx[k].n,0)") == 105
    # timeline: a 2025 solar plant has no overview dot in 2001 (zoom < 12)
    page.evaluate("var t=document.getElementById('year'); t.value=2001; t.dispatchEvent(new Event('input'))")
    assert page.evaluate("(function(){var p=KS_MAP.reg['pixley-solar-energy'];return Object.keys(p.subs).reduce(function(n,k){return n+p.subs[k].layer.getLayers().length},0)})()") == 0
    page.evaluate("var t=document.getElementById('year'); t.value=t.max; t.dispatchEvent(new Event('input'))")
    page.locator("#none").click()
    assert page.evaluate("KS_MAP.list.every(p=>!p.on)")
    page.locator("#all").click()
    for w in (360, 1280):
        page.set_viewport_size({"width": w, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth") <= w
    page.goto(URL + "#grain-belt-express")
    page.wait_for_selector("#list li.on")
    assert not errors, errors
    browser.close()
print("Energy map checks passed")
