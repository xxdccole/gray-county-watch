"""Every number a summary states must exist in its source.

[R2 claude-sonnet-5-6 2026-12-27]
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import book  # noqa: E402
import check_summaries as cs  # noqa: E402
from minutes_text import money, unwrap_pdf  # noqa: E402

DAY = "2026-03-16"


def stated(summary: str, source: str) -> list[str]:
    return [m["stated"] for m in cs.misses(summary, source, DAY)]


@pytest.mark.parametrize("summary,source", [
    ("$1,234.50", "a bid of $1234.5"),
    ("$1,234", "a bid of $1 ,234 from Acme"),
    ("$4,321.00", "Road & Bridge 4, 321.00"),
    ("$3.3 million", "a guesstimate of $3,300,000"),
    ("5 percent", "a 5% raise"),
    ("Resolution No. 2025-5", "Resolution #2025-05 was adopted"),
    ("Resolution 2019-02", "Resolutions No. 2019-01 and 2019-02"),
    ("#2026-007", "#2026-\n007"),
    ("March 16, 2026", "signed 3/16/2026"),
    ("4/1/2026", "on the 1st day of April, 2026"),
    ("April 1", "due April 1, 2026"),
    ("voted 2–1", "carried 2 to 1"),
    ("from 9:00–9:15", "9:00 - 9:15 a.m."),
    (f"the {DAY} meeting", "no date printed"),
])
def test_same_figure_written_two_ways(summary, source):
    assert stated(summary, source) == []


@pytest.mark.parametrize("summary,source,missing", [
    ("$3", "a guesstimate of $3.3 million", "$3"),
    ("$3.3", "a guesstimate of $3.3 million", "$3.3"),
    ("$3", "Sec 3, Twp 24S", "$3"),
    ("$3.30", "a guesstimate of $3.30 million", "$3.30"),
    ("$3.30", "a guesstimate of 3.30 million", "$3.30"),
    ("$1.50", "a 1.50% increase", "$1.50"),
    ("#2026007", "#2026-007", "2026007"),
    ("5%", "a 1.5% increase", "5%"),
    ("April 1, 2025", "due April 1, 2026", "April 1, 2025"),
    ("voted 3-0", "carried 2-1", "3-0"),
])
def test_wrong_figure_is_reported(summary, source, missing):
    assert stated(summary, source) == [missing]


def test_range_checks_both_ends():
    assert stated("$100-$250", "between $100 and $200") == ["$250"]


def test_total_the_summary_computed_is_a_miss_until_allowlisted():
    assert stated("approved 17 tax abatements", "#2025-001 ... #2025-002") == ["17"]


def test_allowlist_needs_a_reason(tmp_path):
    path = tmp_path / "allow.json"
    path.write_text('{"entries": [{"meeting": "m", "category": "number", "value": "1", "reason": " "}]}')
    with pytest.raises(SystemExit):
        cs.load_allowlist(path)


def test_unwrap_keeps_the_hyphen_inside_a_number():
    assert unwrap_pdf("adopt Resolution No 2026-\n11, A Resolution") == "adopt Resolution No 2026-11, A Resolution"
    assert unwrap_pdf("the trans-\nportation plan") == "the transportation plan"


def test_money_keeps_the_scale_word():
    assert money("a guesstimate of $3.3 million was given") == ["$3.3 million"]


def test_book_motion_does_not_split_at_a_decimal():
    text, info = book.motion_prose(
        "Glenn moved to sign the contract and Orville seconded the motion. The motion carried 2 to 1 with Mark "
        "voting to not sign because they asked for a 1.5% increase.", lambda name: name)
    assert "voted 2–1 (Mark against) to sign the contract" in text and "5%" not in text
    assert info["kind"] == "split"


def test_published_archive_has_no_unexplained_figure():
    from common import load_meetings
    report = cs.check(load_meetings()["meetings"], cs.load_allowlist())
    assert report["misses"] == [] and report["unused_allowlist"] == [], cs.readable(report)


@pytest.mark.parametrize("in_pdf,status", [("$99.00", 0), ("$98.00", 1)])
def test_pdf_check_fails_when_a_claim_is_absent_from_the_pdf(monkeypatch, capsys, in_pdf, status):
    # [R3 claude-opus-5-6 2026-12-27]
    import common
    meeting = {"id": "bocc-x", "date": DAY, "summary": {"short": "A bid of $99.00."}}
    monkeypatch.setattr(common, "load_meetings", lambda: {"meetings": [meeting]})
    monkeypatch.setattr(cs, "source_text", lambda m: "a bid of $99.00")
    monkeypatch.setattr(cs, "pdf_text", lambda m: f"a bid of {in_pdf}")
    monkeypatch.setattr(cs, "load_allowlist", lambda: {})
    monkeypatch.setattr(cs.shutil, "which", lambda name: "/usr/bin/pdftotext")
    monkeypatch.setattr(sys, "argv", ["check_summaries.py", "--pdf"])
    with pytest.raises(SystemExit) as stop:
        cs.main()
    assert stop.value.code == status
    assert ("PDF bocc-x" in capsys.readouterr().out) == bool(status)
