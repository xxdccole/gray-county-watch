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
    ("Mark moved to approve the budget and Orville seconded. The budget was approved as published.", "carried", "", [], []),
    ("Orville moved to approve the budgets and Glenn seconded. The budgets were approved as published.", "carried", "", [], []),
    ("Mark moved to approve the budget and Orville seconded. The agreement was approved.", "none", "", [], []),
    ("Mark moved to approve the bid and Glenn seconded. Payment will be from the General Fund. The bid is on file.", "none", "", [], []),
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


def test_no_result_printed_is_said_only_where_the_minutes_print_none():
    """Each of these passages was read: the minutes give a motion, sometimes a second, and no result."""
    found = {y: sum(len(e["no_result"]) for e in entries) for y, entries in years().items()}
    assert found == {"2018": 1, "2019": 2, "2020": 1, "2021": 0, "2022": 0, "2023": 0, "2024": 0, "2025": 1, "2026": 1}
    for day in ("2022-08-31", "2023-08-31"):
        assert "approved as published" in prose(day)
        assert "no result printed" not in " ".join([entry(day)["gist"], *entry(day)["bullets"]])


@pytest.mark.parametrize("day,subject", [
    ("2026-01-30", "996.33 tons of ½ CR rock from Huber Sand for $31,882.56"),
    ("2026-01-30", "purchase rock to not exceed $456,000.00"),
    ("2025-01-15", "a certified rebuild on a grader"),
    ("2025-02-14", "for a total of $42,080.40"),
    ("2026-12-01", "Feniex T3 Surface Mount Grille Lights from Ultra Bright Lightz for $1,600.00"),
    ("2018-10-15", "Neighborhood Revitalization Application for Darrell Dupree"),
])
def test_a_vague_motion_keeps_the_sentence_that_says_what_it_was_about(day, subject):
    assert subject in prose(day)


def test_two_split_votes_in_one_meeting_can_be_told_apart():
    text = prose("2026-01-30")
    first, second = [m.start() for m in re.finditer(r"voted 2–1 \(Troy against\) to approve the expense", text)]
    assert text.index("$31,882.56") < first < text.index("$456,000.00") < second
    # "He" follows the sentence that says who he is.
    assert re.search(r"Sean then said he will be needing more rock[^.]*\. He would like approval", text)


@pytest.mark.parametrize("day,line", [
    ("2019-05-15", "Motion to approve the purchase: 2016 Dodge Ram from the Sheriff’s Office for $18,000.00 (no result printed)"),
    ("2020-04-15", "Motion to approve the bid: bid from Weber Refrigeration for $6,055.00 (no result printed)"),
    ("2021-05-28", "Signed: Road Use Agreement for the Ensign Wind repower project"),
    ("2026-01-30", "Approved: 996.33 tons of ½ CR rock from Huber Sand for $31,882.56 (2–1, Troy against)"),
    ("2026-01-30", "Approved: rock to not exceed $456,000.00 (2–1, Troy against)"),
    ("2024-01-31", "Approved: rock for the chip seal; rock from Huber Sand for $32.00 per ton for $150,000.00"),
    ("2025-02-14", "Accepted: rock bids from S and S Rock Crushing and Huber Sand"),
])
def test_key_actions_say_what_was_approved(day, line):
    assert line in [entry(day)["gist"], *entry(day)["bullets"]]


@pytest.mark.parametrize("day,passage", [
    ("2020-04-15", "One of the compressors is out and needs to be replaced. Ashley presented the bid from Weber Refrigeration"),
    ("2022-08-31", "He also discussed the shouldering project. The total cost came in at $1,720,174.00."),
    ("2024-01-31", "He also discussed rock for the chip seal. Decision was made to purchase the rock from Huber Sand"),
    ("2025-02-14", "He then presented rock bids from S and S Rock Crushing and Huber Sand. He will get approx. 12,500 tons for $400,000.00."),
    ("2025-10-30", "Sean said Noxious Weed has a 4-wheeler that needs some repairs. Country feeds can do the repairs for $2,165.90."),
    ("2026-06-15", "Sean then presented a bid to repairing the excavator for overheating and oil leaks. Berry Tractor can do the repairs"),
])
def test_an_amount_follows_the_sentence_that_names_the_item(day, passage):
    assert passage in prose(day)


@pytest.mark.parametrize("day,passage", [
    ("2024-09-30", "Sean Wendel discussed a few meetings he will be attending. He will also be doing a conditional use for a sand pit"),
    ("2026-08-14", "Sean Wendel said they are currently laying one more mile of asphalt on D Road. He also needs one more load of oil"),
])
def test_he_follows_the_sentence_that_names_him(day, passage):
    assert passage in prose(day)


def test_a_sentence_does_not_end_at_approx():
    assert book.split_sentences("He will get approx. 12,500 tons for $400,000.00. Troy left.") == [
        "He will get approx. 12,500 tons for $400,000.00.", "Troy left."]


def test_a_repeated_noun_leans_on_the_sentence_that_introduced_it():
    assert book.leans_on("Berry Tractor can do the repairs for $24,537.49.", "Sean presented a bid to repairing the excavator.")
    assert not book.leans_on("Sean presented a bid to repairing the excavator.", "He put in the new motor.")
