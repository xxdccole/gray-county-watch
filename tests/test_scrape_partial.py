"""Offline intake runs where the county site refuses some PDFs. No network.

Only the browser page is faked; parsing, retries, storing and saving are real
and work in a temporary data folder. [R3 claude-opus-5-6 2026-12-27]
"""
import asyncio
import base64
import hashlib
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import subprocess
import sys
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import common
import scrape

SUMMARY = re.compile(r"recent=\d+ upcoming=\d+ downloads=(\d+) reused=\d+ failed=(\d+) recheck_failed=(\d+)")
# The line tools/gcw_intake.ps1 (cowork-logic) looks for after an exit 1.
WRAPPER = re.compile(r"recent=\d+ upcoming=\d+ downloads=\d+ reused=\d+ failed=(\d+)")
BLOCK = (403, b"<!DOCTYPE html><html><title>Sorry</title></html>")
HTML_200 = (200, b"<!DOCTYPE html><html><title>Page</title></html>")
HELD, NEW_A, NEW_B = "2026-11-16", "2026-12-01", "2026-12-15"
MEDIA = {HELD: "1851", NEW_A: "1856", NEW_B: "1861"}
WHEN = {HELD: "November 16, 2026", NEW_A: "December 1, 2026", NEW_B: "December 15, 2026"}


def pdf(name):
    return b"%PDF-1.4 " + name.encode() + b"\n%%EOF\n"


def listing(days, docs=True):
    link = '<td><strong class="tablesaw-cell-label">Minutes</strong><a href="/media/{}">PDF</a></td>'
    return "<table><tbody>" + "".join(
        f'<tr><td class="views-field-field-smart-date">{when} | 9:00am</td>'
        f'<td class="views-field-title">County Commissioners Meeting</td>{link.format(mid) if docs else ""}</tr>'
        for when, mid in days) + "</tbody></table>"


class Page:
    """The three things scrape.py asks of a browser page."""

    def __init__(self, days, answers):
        self.days, self.answers, self.asked, self.reloads = days, answers, [], 0
        self.challenge = False
        self.url = None

    async def goto(self, url, **_):
        self.url = url
        self.reloads += 1
        return SimpleNamespace(ok=True, status=200)

    async def wait_for_load_state(self, *_, **__):
        pass

    async def title(self):
        return "Just a moment..." if self.challenge else "Gray County"

    async def content(self):
        if self.url.endswith("/meetings"):
            return listing([("December 31, 2026", "")], docs=False)
        if self.url.endswith("/recent"):
            return listing([(WHEN[d], MEDIA[d]) for d in self.days])
        return "<html></html>"

    async def evaluate(self, _, args):
        url = args[0]
        mid = url.rsplit("/", 1)[1]
        self.asked.append(mid)
        answer = self.answers[mid]
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        status, body, *length = answer
        return {"status": status, "type": "text/html" if body[:1] == b"<" else "application/pdf",
                "length": length[0] if length else None,
                "b64": base64.b64encode(body).decode()}


@pytest.fixture
def county(tmp_path, monkeypatch):
    for name in ("DATA", "DOCS", "TEXT", "CACHE"):
        path = tmp_path / {"CACHE": "_cache"}.get(name, name.lower())
        path.mkdir()
        monkeypatch.setattr(common, name, path)
        if hasattr(scrape, name):
            monkeypatch.setattr(scrape, name, path)
    for module in (common, scrape):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "data/site-config.json").write_bytes((ROOT / "data/site-config.json").read_bytes())
    monkeypatch.setattr(scrape, "today_local", lambda: scrape.date(2026, 12, 27))
    waits = []

    async def sleep(seconds):
        waits.append(seconds)
    monkeypatch.setattr(scrape.asyncio, "sleep", sleep)

    def run(days, answers, page=None):
        page = page or Page(days, answers)
        monkeypatch.setattr(scrape, "open_browser", AsyncMock(return_value=(AsyncMock(), AsyncMock(), None, page)))
        code = asyncio.run(scrape.main_async(SimpleNamespace(use_cache=True, cache_only=False)))
        return code, page

    # Day one: a clean run that takes in the November 16 minutes.
    code, _ = run([HELD], {"1851": (200, pdf("held"))})
    assert code == 0
    waits.clear()
    return SimpleNamespace(run=run, root=tmp_path, waits=waits)


def documents(root, day):
    meeting = next((m for m in common.load_meetings()["meetings"] if m["id"] == f"bocc-{day}"), {})
    return (meeting.get("documents") or {}).get("minutes")


def tree(root):
    """Every saved file except the download cache."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and "_cache" not in p.parts}


def fingerprints(root):
    alone = json.loads((root / "data/listing-fingerprint.json").read_text())
    assert common.load_schedule()["fingerprint"] == alone
    return alone["recent"]


def counts(out):
    line = out.strip().splitlines()[-1]
    assert WRAPPER.search(line)
    return tuple(map(int, SUMMARY.fullmatch(line).groups()))


def test_403_then_success_is_retried_in_the_same_run(county, capsys):
    code, page = county.run([NEW_A, HELD], {"1856": [BLOCK, BLOCK, (200, pdf("a"))], "1851": (200, pdf("held"))})
    assert code == 0 and counts(capsys.readouterr().out) == (2, 0, 0)
    assert page.asked == ["1856"] * 3 + ["1851"]
    assert (county.root / f"docs/2026/{NEW_A}/minutes.pdf").read_bytes() == pdf("a")
    backoff = [w for w in county.waits if w != 0.35]
    assert len(backoff) == 2 and 1 <= backoff[0] <= 3 and 2.5 <= backoff[1] <= 7.5


def test_refused_recheck_keeps_the_held_file_and_the_run_goes_on(county, capsys):
    before, record = fingerprints(county.root), documents(county.root, HELD)
    code, page = county.run([NEW_A, HELD], {"1856": (200, pdf("a")), "1851": BLOCK})
    out, err = capsys.readouterr()
    assert code == 0 and counts(out) == (1, 0, 1)
    assert f"RECHECK_FAILED {HELD} minutes media 1851" in err and "status=403" in err and "\nFAIL" not in err
    assert page.asked.count("1851") == len(scrape.RETRY_WAITS) + 1
    assert (county.root / f"docs/2026/{HELD}/minutes.pdf").read_bytes() == pdf("held")
    assert documents(county.root, HELD) == record
    assert documents(county.root, NEW_A)["sha256"] == hashlib.sha256(pdf("a")).hexdigest()
    assert fingerprints(county.root) != before
    # It is asked for again on the next run.
    _, page = county.run([NEW_A, HELD], {"1856": (200, pdf("a")), "1851": (200, pdf("held"))})
    assert page.asked == ["1856", "1851"] and counts(capsys.readouterr().out) == (2, 0, 0)


def test_refused_new_document_is_retried_next_run_and_others_are_kept(county, capsys):
    before = fingerprints(county.root)
    days = [NEW_B, NEW_A, HELD]
    good = {"1861": (200, pdf("b")), "1856": (200, pdf("a")), "1851": (200, pdf("held"))}
    code, _ = county.run(days, {**good, "1856": BLOCK})
    out, err = capsys.readouterr()
    assert code == 1 and counts(out) == (2, 1, 0)
    assert f"FAIL {NEW_A} minutes media 1856" in err
    assert documents(county.root, NEW_B) and not documents(county.root, NEW_A)
    assert not (county.root / f"docs/2026/{NEW_A}").exists()
    # Meetings and schedule advance as a pair, the fingerprint waits.
    assert [r["date"] for r in common.load_schedule()["bocc_upcoming"]] == ["2026-12-31"]
    assert fingerprints(county.root) == before
    code, page = county.run(days, good)
    assert code == 0 and counts(capsys.readouterr().out) == (3, 0, 0)
    assert page.asked[0] == "1856"  # still missing, so it goes first
    assert documents(county.root, NEW_A) and fingerprints(county.root) != before


def test_html_with_status_200_is_never_stored(county, capsys):
    code, _ = county.run([NEW_B, NEW_A, HELD], {"1861": (200, pdf("b")), "1856": HTML_200, "1851": HTML_200})
    out, err = capsys.readouterr()
    assert code == 1 and counts(out) == (1, 1, 1) and "status=200" in err
    assert not documents(county.root, NEW_A)
    assert (county.root / f"docs/2026/{HELD}/minutes.pdf").read_bytes() == pdf("held")
    for path in [*county.root.rglob("*.pdf")]:
        assert path.read_bytes().startswith(b"%PDF")


def test_changed_file_is_still_archived_and_recorded(county, capsys):
    code, _ = county.run([HELD], {"1851": (200, pdf("corrected"))})
    assert code == 0 and counts(capsys.readouterr().out) == (1, 0, 0)
    folder = county.root / f"docs/2026/{HELD}"
    assert (folder / "minutes.pdf").read_bytes() == pdf("corrected")
    assert (folder / "minutes-v1.pdf").read_bytes() == pdf("held")
    doc = documents(county.root, HELD)
    assert doc["sha256"] == hashlib.sha256(pdf("corrected")).hexdigest()
    version, = doc["versions"]
    assert version["sha256"] == hashlib.sha256(pdf("held")).hexdigest()
    assert version["path"] == f"docs/2026/{HELD}/minutes-v1.pdf"


def test_new_media_id_counts_as_a_missing_document(county, monkeypatch, capsys):
    """A replaced county file that cannot be fetched is not a mere re-check."""
    monkeypatch.setitem(MEDIA, HELD, "1899")
    code, _ = county.run([NEW_A, HELD], {"1856": (200, pdf("a")), "1899": BLOCK})
    assert code == 1 and counts(capsys.readouterr().out) == (1, 1, 0)
    assert documents(county.root, HELD)["media_id"] == "1851"


@pytest.mark.parametrize("damage", ["missing", "altered"])
def test_damaged_held_file_is_not_reported_as_held(county, capsys, damage):
    path = county.root / f"docs/2026/{HELD}/minutes.pdf"
    path.unlink() if damage == "missing" else path.write_bytes(b"%PDF other")
    code, _ = county.run([NEW_A, HELD], {"1856": (200, pdf("a")), "1851": BLOCK})
    assert code == 1 and counts(capsys.readouterr().out) == (1, 1, 0)


@pytest.mark.parametrize("days", [[HELD], [NEW_A, HELD]])
def test_everything_refused_fails_and_saves_nothing(county, capsys, days):
    before = tree(county.root)
    code, _ = county.run(days, {"1856": BLOCK, "1851": BLOCK})
    out, err = capsys.readouterr()
    assert code == 1 and not WRAPPER.search(out + err)
    assert "keeping previous schedule and fingerprint" in err
    assert tree(county.root) == before


class ChallengeAfterFirstRefusal(Page):
    async def evaluate(self, js, args):
        result = await super().evaluate(js, args)
        self.challenge = result["status"] == 403
        return result


def test_challenge_part_way_stops_asking_and_keeps_what_arrived(county, capsys):
    page = ChallengeAfterFirstRefusal([NEW_B, NEW_A, HELD],
                                      {"1861": (200, pdf("b")), "1856": BLOCK, "1851": (200, pdf("held"))})
    code, _ = county.run(None, None, page)
    assert code == 1 and counts(capsys.readouterr().out) == (1, 1, 1)
    assert page.asked == ["1861", "1856"]
    assert documents(county.root, NEW_B) and not documents(county.root, NEW_A)


def test_challenge_before_any_download_is_still_exit_2(county, capsys):
    before = tree(county.root)
    code, _ = county.run(None, None, ChallengeAfterFirstRefusal([NEW_A, HELD], {"1856": BLOCK}))
    out = capsys.readouterr().out
    assert code == 2 and scrape.CLOUDFLARE_TOKEN in out and not WRAPPER.search(out)
    assert tree(county.root) == before


def test_retries_are_capped_for_the_whole_run(county, monkeypatch, capsys):
    monkeypatch.setattr(scrape, "MAX_RETRIES", 2)
    code, page = county.run([NEW_B, NEW_A, HELD], {"1861": BLOCK, "1856": BLOCK, "1851": (200, pdf("held"))})
    assert code == 1 and counts(capsys.readouterr().out) == (1, 2, 0)
    assert page.asked == ["1861"] * 3 + ["1856", "1851"]


@pytest.mark.parametrize("answer", [
    (403, pdf("a")), (206, pdf("a")), (200, b"%PDF-1.4 cut off"), (200, pdf("a"), str(len(pdf("a")) + 1)),
], ids=["status 403", "status 206", "no end marker", "shorter than stated"])
def test_incomplete_or_refused_pdf_is_treated_as_a_refused_download(county, capsys, answer):
    good = (200, pdf("held"), str(len(pdf("held"))))
    code, page = county.run([NEW_A, HELD], {"1856": answer, "1851": good})
    assert code == 1 and counts(capsys.readouterr().out) == (1, 1, 0)
    assert page.asked.count("1856") == len(scrape.RETRY_WAITS) + 1
    assert not documents(county.root, NEW_A) and not list((county.root / "_cache").rglob("*1856*"))
    code, _ = county.run([NEW_A, HELD], {"1856": (200, pdf("a")), "1851": answer})
    assert code == 0 and counts(capsys.readouterr().out) == (1, 0, 1)
    assert (county.root / f"docs/2026/{HELD}/minutes.pdf").read_bytes() == pdf("held")


def test_pause_grows_with_consecutive_failures_and_resets(county, monkeypatch):
    monkeypatch.setattr(scrape, "MAX_RETRIES", 0)
    monkeypatch.setattr(scrape.random, "uniform", lambda low, high: 1)
    county.run([NEW_B, NEW_A, HELD], {"1861": BLOCK, "1856": BLOCK, "1851": (200, pdf("held"))})
    assert [w for w in county.waits if w != 0.35] == [2, 4]
    county.waits.clear()
    county.run([NEW_B, NEW_A, HELD], {"1861": BLOCK, "1856": (200, pdf("a")), "1851": BLOCK})
    assert [w for w in county.waits if w != 0.35] == [2, 2]


def test_cut_off_cached_pdf_is_downloaded_again(county, monkeypatch, capsys):
    """Old meetings normally come from the cache; a cut-off copy there is not used."""
    monkeypatch.setattr(scrape, "today_local", lambda: scrape.date(2029, 1, 1))
    cached = county.root / f"_cache/pdfs/{NEW_A}-minutes-media1856.pdf"
    cached.write_bytes(b"%PDF-1.4 cut off")
    code, page = county.run([NEW_A], {"1856": (200, pdf("a"))})
    assert code == 0 and page.asked == ["1856"] and counts(capsys.readouterr().out) == (1, 0, 0)
    assert cached.read_bytes() == pdf("a")


class NodePage:
    """Runs the in-page script for real, in Node instead of a browser."""

    async def evaluate(self, js, args):
        code = f"({js})({json.dumps(args)}).then(r => console.log(JSON.stringify(r)))"
        done = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=10)
        if done.returncode:
            raise RuntimeError(done.stderr)
        return json.loads(done.stdout)


@pytest.fixture
def slow_site():
    release = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/silent":
                release.wait(30)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(pdf("a"))))
            self.end_headers()
            self.wfile.write(pdf("a")[:9])
            self.wfile.flush()
            if self.path == "/stalled":
                release.wait(30)
                return
            self.wfile.write(pdf("a")[9:])

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    release.set()
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("path", ["silent", "stalled"])
def test_request_that_never_ends_times_out(slow_site, monkeypatch, path):
    monkeypatch.setattr(scrape, "FETCH_TIMEOUT", 500, raising=False)
    with pytest.raises(RuntimeError, match="TimeoutError"):
        asyncio.run(scrape.fetch_pdf(NodePage(), f"{slow_site}/{path}"))


def test_complete_answer_arrives_within_the_timeout(slow_site):
    assert asyncio.run(scrape.fetch_pdf(NodePage(), f"{slow_site}/whole")) == pdf("a")
