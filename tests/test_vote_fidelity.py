"""How the board voted must survive into the Minutes Book and the check.

[R2 claude-sonnet-5-6 2026-12-27; extended R3 claude-opus-5-6 2026-12-27]
Split votes, motions that failed and abstentions are separate counts, as the minutes word them.
"""
from __future__ import annotations

import json
import re
import sys
from functools import lru_cache
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import book  # noqa: E402
import check_summaries as cs  # noqa: E402
from motions import Motion, Unplaced, join_split, read  # noqa: E402

TWO_TO_ONE = re.compile(r"\b2\s*(?:-|–|to)\s*1\b")


@lru_cache(maxsize=None)
def entry(day: str) -> dict:
    meetings = json.loads((REPO / "data/meetings.json").read_text(encoding="utf-8"))["meetings"]
    return book.summarize_meeting(next(m for m in meetings if m["id"] == f"bocc-{day}"))


def prose(day: str) -> str:
    return " ".join(entry(day)["paragraphs"])


# (meeting, 2-1 results printed, motions that failed, abstentions)
@pytest.mark.parametrize("day,split,failed,abstained", [
    ("2020-05-29", 1, 1, 0),
    ("2020-06-30", 0, 0, 1),
    ("2020-10-30", 1, 0, 0),
    ("2020-11-09", 1, 0, 0),
    ("2020-12-11", 1, 0, 0),
    ("2021-01-15", 1, 0, 0),
    ("2021-02-26", 1, 1, 0),
    ("2025-01-31", 1, 0, 0),
    ("2026-01-30", 2, 0, 0),
    ("2026-04-17", 1, 1, 0),
    ("2026-06-15", 0, 1, 0),
    ("2026-08-14", 1, 0, 0),
])
def test_book_counts_each_kind_of_vote_separately(day, split, failed, abstained):
    e = entry(day)
    assert (len(e["split"]), len(e["failed"]), len(e["abstained"])) == (split, failed, abstained)


@pytest.mark.parametrize("day", ["2020-05-29", "2020-10-30", "2020-11-09", "2020-12-11", "2021-01-15", "2021-02-26"])
def test_book_entry_states_the_split_result(day):
    assert TWO_TO_ONE.search(prose(day))


def test_opposition_is_not_attached_to_the_motion_that_had_no_second():
    text = prose("2020-05-29")
    assert re.search(r"no second|lack of a second", text)
    assert "open up with no restrictions" in text


@pytest.mark.parametrize("claim", ["voted unanimously to sign", "The motion carried unanimously"])
@pytest.mark.parametrize("result", ["carried 2 to 1", "carried with a vote of 2-1", "passed 2-1"])
def test_check_rejects_unanimous_against_a_split_result(claim, result):
    source = f"A motion was made to sign the contract. The motion {result}."
    assert cs.misses(f"The board {claim}.", source, "2020-10-30")


def one(text: str, voters: set[str] | None = None) -> Motion:
    found = [x for x in read(book.split_sentences(text), voters) if isinstance(x, Motion)]
    assert len(found) == 1
    return found[0]


@pytest.mark.parametrize("text,kind,count,against,abstained", [
    ("Troy moved to buy it. Mark seconded the motion. The motion carried.", "carried", "", [], []),
    ("Troy moved to buy it and Mark seconded. The motion carried 2-1 with Glenn Oyler voting against.", "split", "2-1", ["Glenn Oyler"], []),
    ("Mark moved to buy it and Glenn seconded. The motion carried by a vote of 2-1 as Troy voted no. Sean left.", "split", "2-1", ["Troy"], []),
    ("Glenn moved to sign it. Orville seconded the motion. The motion carried 2 to 1 with Mark Busch voting to not sign the contract.", "split", "2-1", ["Mark Busch"], []),
    ("Glenn made a motion for the county to open. Mark seconded the motion. Orville opposed. The motion passed 2-1.", "split", "2-1", ["Orville"], []),
    ("Orville moved to act. It lasts a month. It can be revisited. Glenn seconded the motion. The motion carried with a vote 2-1. Mark Busch voted no.", "split", "2-1", ["Mark Busch"], []),
    ("Orville moved to act. Mark seconded the motion. The motion carried. Glenn abstained from the vote.", "carried", "", [], ["Glenn"]),
    ("Glenn made a motion to approve it. The motion died due to a lack of a second.", "failed", "", [], []),
    ("Orville made a motion to wait. There was no second and the motion failed.", "failed", "", [], []),
    ("Mark moved to approve the expense and Glenn seconded.", "none", "", [], []),
    ("Mark moved to approve it and Glenn seconded. The motion carried 1-2.", "unsure", "1-2", [], []),
])
def test_one_motion_has_the_result_the_minutes_print(text, kind, count, against, abstained):
    m = one(text, {"Troy", "Mark", "Glenn", "Orville"})
    assert (m.kind, m.count, m.against, m.abstained) == (kind, count, against, abstained)


def test_a_result_is_not_carried_back_over_another_motion():
    items = read(book.split_sentences(
        "Orville made a motion to wait. Glenn then made a motion to open. Mark seconded the motion. The motion passed 2-1."))
    assert [(x.mover, x.kind) for x in items if isinstance(x, Motion)] == [("Orville", "none"), ("Glenn", "split")]


def test_a_motion_and_its_result_in_different_paragraphs_are_rejoined():
    paras = [["Orville moved to end it."], ["It applies to schools."], ["Glenn seconded the motion.", "The motion carried."]]
    joined = join_split(paras)
    assert len(joined) == 1 and one(" ".join(joined[0])).kind == "carried"
    paras.insert(1, ["Mark moved to wait."])
    assert len(join_split(paras)[0]) == 1  # not past another motion


def test_text_after_the_result_is_kept_and_is_not_part_of_the_vote():
    items = read(book.split_sentences("Mark moved to buy it. Glenn seconded the motion. The motion carried. $40.00 will come from the fund."))
    assert items[0].kind == "carried" and items[1:] == ["$40.00 will come from the fund."]


def test_a_result_with_no_motion_is_kept_as_printed_and_marked():
    assert [type(x) for x in read(["Sean gave an update.", "The motion carried 2-1."])] == [str, Unplaced]


@pytest.mark.parametrize("text", [
    "Other states have voted no and she is worried.", "Rayna is not opposed to trying it.", "Heather opposed.",
    "The meeting was then moved to the courtroom.", "Discussion then moved to the County Appraiser position.",
    "Kyle seconded the need for the new pagers.",
])
def test_words_that_are_not_votes(text):
    assert read([text], {"Mark", "Glenn"}) == [text]


def test_no_vote_is_claimed_when_no_result_is_printed():
    text, info = book.motion_prose("Mark moved to approve the expense and Glenn seconded.", lambda n: n)
    assert text == "Mark moved to approve the expense, and Glenn seconded." and info["kind"] == "none"
    assert "no result printed" in book.milestone_for("motion", text, info)[1]


def test_unsure_motion_is_shown_in_the_countys_words():
    text, info = book.motion_prose("Mark moved to approve it. Glenn seconded the motion. The motion carried 1-2.", lambda n: n)
    assert "The motion carried 1-2." in text and "the board voted" not in text and info["kind"] == "unsure"


@lru_cache(maxsize=None)
def years() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for m in json.loads((REPO / "data/meetings.json").read_text(encoding="utf-8"))["meetings"]:
        if e := cs.book_entry(m):
            out.setdefault(m["date"][:4], []).append(e)
    return out


@pytest.mark.parametrize("year", ["2018", "2019", "2020", "2021", "2022", "2023", "2024", "2025", "2026"])
def test_yearly_tally_adds_up_and_is_what_the_page_shows(year):
    tally = book.motion_tally(years()[year])
    total, parts = re.search(r"record (\d+) motions: (.*?)\.(?: |$)", tally).groups()
    assert int(total) == sum(int(re.match(r"\d+", p).group()) for p in re.split(r", | and (?=\d)", parts))
    assert tally in (REPO / f"book/{year}/index.html").read_text(encoding="utf-8")


def test_no_yearly_tally_while_a_result_is_unsure():
    e = {"motions": 1, "split": [], "failed": [], "abstained": [], "no_result": [], "unsure": ["The motion carried 1-2."]}
    assert book.motion_tally([e]) == ""


@pytest.mark.parametrize("minutes,entry_text,missing", [
    ("The motion carried 2-1 with Mark voting against.", "the board voted 2–1 to buy it", []),
    ("The motion carried 2-1 with Mark voting against.", "the board voted to buy it", ["2-1"]),
    ("The motion carried 2-1. Then the motion carried 2-1.", "the board voted 2–1 to buy it", ["2-1"]),
    ("There was no second and the motion failed.", "Mark moved to buy it.", ["failed"]),
    ("The motion carried. Glenn abstained from the vote.", "the board voted to buy it", ["abstained"]),
    ("Planning commission voted 3-1 to recommend it.", "", []),
])
def test_every_printed_vote_must_reach_the_book(minutes, entry_text, missing):
    assert [m["value"] for m in cs.missing_votes(minutes, entry_text)] == missing


def test_unanimous_needs_the_minutes_not_the_agenda():
    source = cs.Source("The motion carried.\n\nAgenda: unanimous consent", "The motion carried.")
    assert [m["category"] for m in cs.misses("The vote was unanimous.", source, "2020-10-30")] == ["unanimous"]
    assert cs.misses("The vote was unanimous.", "The motion carried by unanimous vote.", "2020-10-30") == []
