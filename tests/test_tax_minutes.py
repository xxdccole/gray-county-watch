"""Offline source-index tests. A topic match makes no claim about payments."""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import tax_minutes  # noqa: E402
from common import load_meetings  # noqa: E402


def test_tax_tags_are_specific_and_deduplicated():
    assert tax_minutes._tags("Industrial Revenue\nBonds (IRB) and a TIF district.") == [
        "Industrial revenue bonds", "Tax increment financing"
    ]
    assert tax_minutes._tags("Pilot Agreements and payments in lieu of taxes") == ["PILOT"]
    assert tax_minutes._tags("A wind farm asked about an ad valorem exemption") == ["Property tax"]
    assert tax_minutes._tags("Solar lease discussion.\n\nProperty taxes came in today.\n\n"
                             "Abatements #2025-019 for $300. FAA pilot training and a pilot program.\n\n"
                             "New sales tax language for solar. Employee pension contribution.") == []


def test_only_held_meetings_and_one_source_per_meeting(tmp_path, monkeypatch):
    monkeypatch.setattr(tax_minutes, "ROOT", tmp_path)
    for kind, content in (("agenda", "PILOT agreement"), ("minutes", "Approved TIF plan.")):
        (tmp_path / f"{kind}.txt").write_text(content, encoding="utf-8")
        (tmp_path / f"{kind}.pdf").touch()
    agenda = {"path": "agenda.pdf", "text_path": "agenda.txt"}
    minutes = {"path": "minutes.pdf", "text_path": "minutes.txt"}
    old = {"date": "2026-01-01", "documents": {"minutes": minutes, "agenda": agenda}}
    recent = {"date": "2026-01-02", "body": "pz", "documents": {"agenda": agenda}}
    meetings = [old, recent, dict(old, date="2026-01-05"),
                dict(old, date="2026-01-03", status="cancelled"),
                dict(old, date="2026-01-03", status="scheduled")]
    hits = tax_minutes.tax_meetings(meetings, "2026-01-04")
    assert hits == [
        {"date": "2026-01-02", "meeting_path": "meetings/pz/2026-01-02/",
         "document_path": "agenda.pdf", "kind": "agenda", "tags": ["PILOT"]},
        {"date": "2026-01-01", "meeting_path": "meetings/2026-01-01/",
         "document_path": "minutes.pdf", "kind": "minutes", "tags": ["Tax increment financing"]},
    ]
    (tmp_path / "minutes.txt").write_text("No public comment.", encoding="utf-8")
    assert tax_minutes.tax_meetings([old], "2026-01-04") == []


def test_storage_hearing_links_to_the_archived_record_without_exposing_taxpayer_text():
    hits = tax_minutes.tax_meetings(load_meetings()["meetings"], "2026-08-15")
    row, = [r for r in hits if r["date"] == "2026-08-14"]
    assert row == {"date": "2026-08-14", "meeting_path": "meetings/2026-08-14/",
                   "document_path": "docs/2026/2026-08-14/minutes.pdf", "kind": "minutes",
                   "tags": ["Contribution", "Property tax"]}
