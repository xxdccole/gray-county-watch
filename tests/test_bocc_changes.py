"""Offline BOCC schedule reconciliation, including the 2026 move."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bocc_changes as changes
import build
import scrape
import ingest_inbox


OLD, NEW, NEXT = "2026-11-30", "2026-12-01", "2026-12-15"


def row(day, status="scheduled", body="bocc"):
    return dict(id=f"{body}-{day}", date=day, status=status, documents={}, body=body)


def snapshot(*days):
    return {"bocc_upcoming": [row(day) for day in days]}


def test_nearby_dates_require_review():
    old, pz = row(OLD), row(OLD, "tentative", "pz")
    bundle = {"meetings": [old, pz, row(NEXT)]}
    changes.reconcile(bundle, snapshot(OLD, NEXT), [row(NEXT)], [row(NEW)])
    assert old["status"] == "unconfirmed" and old["possible_date"] == NEW
    assert old["sequence"] == 1 and "rescheduled_to" not in old
    assert pz == row(OLD, "tentative", "pz")
    bundle["meetings"].append(row(NEW, "held"))
    saved = deepcopy(bundle)
    changes.reconcile(bundle, snapshot(NEXT), [row(NEXT)], [row(NEW)])
    assert bundle == saved
    assert old not in build.held_archive_meetings([old])
    event = build.event_for(old, build.load_config())
    assert "STATUS:TENTATIVE" in event and "TRANSP:TRANSPARENT" in event


@pytest.mark.parametrize("extra,additions", [
    ([], [NEW, "2026-12-02"]), (["2026-11-29"], [NEW]), ([], ["2026-12-09"]),
])
def test_ambiguous_and_distant_dates(extra, additions):
    old = row(OLD)
    bundle = {"meetings": [old] + [row(d) for d in extra]}
    changes.reconcile(bundle, snapshot(OLD, *extra), [row(NEXT)], [row(d) for d in additions])
    assert old["status"] == "unconfirmed" and "possible_date" not in old


def test_normal_rollover_and_previously_known_neighbor():
    old = row(OLD)
    bundle = {"meetings": [old, row(NEW)]}
    changes.reconcile(bundle, snapshot(OLD, NEW), [row(NEXT)], [row(OLD), row(NEW)])
    assert old == row(OLD)
    changes.reconcile(bundle, snapshot(OLD, NEW), [row(NEXT)], [row(NEW)])
    assert old["status"] == "unconfirmed" and "possible_date" not in old


def test_review_is_repeatable_and_preserves_documents():
    old, new = row(OLD), row(NEW, "held")
    old["documents"] = {"agenda": {"sha256": "before"}}
    new["documents"] = {"minutes": {"sha256": "after"}}
    bundle = {"meetings": [old, new]}
    for _ in range(2):
        changes.record_change(bundle, OLD, NEW, "reviewed source")
        changes.validate(bundle)
    assert old["sequence"] == new["sequence"] == 1
    assert old["documents"] == {"agenda": {"sha256": "before"}}
    assert new["documents"] == {"minutes": {"sha256": "after"}}
    assert new["rescheduled_from"] == OLD
    assert old["rescheduled_to"] == NEW
    with pytest.raises(ValueError):
        changes.record_change(bundle, NEW, None, "minutes must stay visible")
    del new["rescheduled_from"]
    with pytest.raises(ValueError):
        changes.validate(bundle)


def test_reviewed_cancellation():
    old = row(OLD)
    bundle = {"meetings": [old]}
    changes.record_change(bundle, OLD, None, "cancellation notice")
    changes.validate(bundle)
    assert old["status"] == "cancelled"
    assert "STATUS:CANCELLED" in build.event_for(old, build.load_config())
    assert not build.held_archive_meetings([old])


def test_late_inbox_minutes_reopen_original(monkeypatch, tmp_path):
    old, new = row(OLD), row(NEW)
    bundle = {"meetings": [old, new]}
    changes.record_change(bundle, OLD, NEW, "reviewed source")
    path = tmp_path / f"{OLD}-minutes.pdf"
    path.write_bytes(b"%PDF-test")
    def save(meeting, dtype, data, **kwargs):
        doc = {"sha256": "late", "path": "minutes.pdf"}
        meeting["documents"][dtype] = doc
        return doc
    monkeypatch.setattr(ingest_inbox, "store_document", save)
    ingest_inbox.ingest_file(path, bundle)
    changes.validate(bundle)
    assert old["status"] == "held" and old["previous_changes"][0]["to"] == NEW
    assert "rescheduled_from" not in new and "rescheduled_to" not in old


def run_scrape(monkeypatch, tmp_path, bundle, upcoming, recent, cache_only=False):
    """Exercise actual parse, upsert, failure and save paths without network."""
    monkeypatch.setattr(scrape, "DATA", tmp_path)
    monkeypatch.setattr(scrape, "CACHE", tmp_path)
    monkeypatch.setattr(scrape, "today_local", lambda: scrape.date(2026, 12, 5))
    monkeypatch.setattr(scrape, "load_meetings", lambda: deepcopy(bundle))
    monkeypatch.setattr(scrape, "load_schedule", lambda: snapshot(OLD, NEXT))
    monkeypatch.setattr(scrape, "save_meetings", Mock())
    monkeypatch.setattr(scrape, "save_schedule", Mock())
    monkeypatch.setattr(scrape, "open_browser", AsyncMock(return_value=(AsyncMock(), AsyncMock(), None, None)))
    monkeypatch.setattr(scrape, "goto", AsyncMock(side_effect=[upcoming, recent, ""]))
    monkeypatch.setattr(scrape, "fetch_pdf", AsyncMock(side_effect=AssertionError("network")))
    monkeypatch.setattr(scrape, "store_document", Mock())
    options = SimpleNamespace(use_cache=cache_only, cache_only=cache_only)
    return asyncio.run(scrape.main_async(options))


def listing(*entries):
    return "<table><tbody>" + "".join(
        f'<tr><td class="views-field-field-smart-date">{when} | 9:00am</td>'
        f'<td class="views-field-title">County Commissioners Meeting</td>{docs}</tr>'
        for when, docs in entries
    ) + "</tbody></table>"


def test_original_return_and_reviewed_move_survive_refresh(monkeypatch, tmp_path):
    up = listing(("December 15, 2026", ""))
    recent = listing(("November 30, 2026", ""), ("December 1, 2026", ""))
    old = dict(row(OLD, "unconfirmed"), possible_date=NEW, sequence=1)
    bundle = {"meetings": [old, row(NEW)]}
    assert run_scrape(monkeypatch, tmp_path, bundle, up, recent) == 0
    restored = changes.dates(scrape.save_meetings.call_args.args[0])[OLD]
    assert restored["status"] == "held" and "possible_date" not in restored
    assert restored["sequence"] == 2
    changes.record_change(bundle, OLD, NEW, "reviewed")
    assert run_scrape(monkeypatch, tmp_path, bundle, up, recent) == 0
    assert changes.dates(scrape.save_meetings.call_args.args[0])[OLD]["status"] == "rescheduled"


def test_failed_listing_or_pdf_does_not_advance_baseline(monkeypatch, tmp_path):
    bundle = {"meetings": [row(OLD)]}
    with pytest.raises(RuntimeError, match="Empty upcoming"):
        run_scrape(monkeypatch, tmp_path, bundle, "", listing(("December 1, 2026", "")))
    assert not scrape.save_schedule.called
    pdf = '<td><strong class="tablesaw-cell-label">Minutes</strong><a href="/media/{0}">PDF</a></td>'
    recent = listing(("December 1, 2026", pdf.format(1)), ("November 16, 2026", pdf.format(2)))
    (tmp_path / "pdfs").mkdir()
    (tmp_path / "pdfs" / f"{NEW}-minutes-media1.pdf").write_bytes(b"%PDF-staged")
    up = listing(("December 15, 2026", ""))
    assert run_scrape(monkeypatch, tmp_path, bundle, up, recent, True) == 1
    assert not scrape.fetch_pdf.called and not scrape.store_document.called
    assert not scrape.save_schedule.called and not scrape.save_meetings.called
    assert not (tmp_path / "listing-fingerprint.json").exists()


def test_published_move():
    def read(rel):
        return (ROOT / rel).read_text(encoding="utf-8")
    before = read(f"meetings/{OLD}/index.html")
    after = read(f"meetings/{NEW}/index.html")
    assert "Rescheduled to" in before and f"meetings/{NEW}/" in before
    assert "Add to calendar" not in before and "No agenda or minutes" not in before
    assert f"meetings/{OLD}/" in after and f"docs/2026/{NEW}/minutes.pdf" in after
    for period in ("all", "2026-Q4"):
        rows = json.loads(read(f"data/meeting-archive/{period}.json"))["rows"]
        assert f"<td>{OLD}</td>" not in rows and rows.count(f"<td>{NEW}</td>") == 1
    assert f"<td>{OLD}</td>" not in read("years/2026/index.html")
    for day, status in [(OLD, "CANCELLED"), (NEW, "CONFIRMED")]:
        for path in [f"meetings/{day}/event.ics", "calendars/bocc.ics", "calendars/all.ics"]:
            events = read(path).replace("\n ", "").split("BEGIN:VEVENT")
            event, = [e for e in events if f"UID:bocc-{day}@" in e]
            assert f"STATUS:{status}" in event
            assert "SEQUENCE:0\n" not in event


def test_delayed_replacement_and_later_competition():
    old = row(OLD)
    bundle = {"meetings": [old, row(NEXT)]}
    changes.reconcile(bundle, snapshot(OLD, NEXT), [row(NEXT)], [row("2026-11-16")])
    assert old["status"] == "unconfirmed" and "possible_date" not in old
    changes.reconcile(bundle, snapshot(NEXT), [row(NEXT)], [row(NEW)])
    assert old["possible_date"] == NEW
    bundle["meetings"].append(row(NEW, "held"))
    changes.reconcile(bundle, snapshot(NEXT), [row(NEXT)], [row(NEW), row("2026-12-02")])
    assert "possible_date" not in old
    assert old["sequence"] == 1


def test_ordinary_upcoming_row_is_not_proof_of_a_held_meeting(monkeypatch, tmp_path):
    old = row(OLD)
    up = listing(("November 30, 2026", ""), ("December 15, 2026", ""))
    recent = listing(("November 16, 2026", ""))
    assert run_scrape(monkeypatch, tmp_path, {"meetings": [old]}, up, recent) == 0
    saved = changes.dates(scrape.save_meetings.call_args.args[0])
    assert saved[OLD]["status"] == "scheduled"
    assert saved[OLD] not in build.held_archive_meetings([saved[OLD]])
