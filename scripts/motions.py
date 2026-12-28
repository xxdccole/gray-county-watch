#!/usr/bin/env python3
"""Read the motions and votes in a paragraph of minutes. Text rules only: no model, no network.

[R3 claude-opus-5-6 2026-12-27]

The unit is a motion block, not a sentence. A block opens at a motion by a commissioner
("moved", "made a motion") and closes at the next motion, at the end of the paragraph, or
after its result and the sentences that say who voted no or abstained. Conditions, the
second and any opposition in between belong to it. A result is never carried back over
another motion.

Each block has one result, as the minutes print it:

  carried   the motion carried or passed, or the thing moved was approved, and no vote
            against is recorded
  split     a count with votes on both sides, or a commissioner named as against
  failed    the motion failed or died (``reason`` keeps the printed reason)
  none      the minutes print no result
  unsure    the printed parts do not fit together

Abstentions are recorded beside the result and never change it. A result or vote sentence
with no open motion comes back as an ``Unplaced`` item, kept exactly as printed.
"""
from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field

NAME = r"[A-Z][a-z]+(?:\s[A-Z][a-z]+)?"
OPEN = re.compile(
    rf"(?P<mover>\b{NAME}),?\s+(?:(?:then|them|also|again)\s+)?(?:[Mm]oved|made\s+(?:a|the)\s+motion)\s+"
    rf"(?:and\s+(?P<early>{NAME})\s+seconded\s+)?(?P<what>\S.*)$", re.S)
# Capitalised words that stand where a mover would, but are not people.
NOT_PEOPLE = {"Discussion", "Meeting", "Commissioners", "Conversation"}
SECOND_TAIL = re.compile(rf",?\s+(?:and|&)\s+(?P<second>{NAME})\s+[Ss]econd(?:ed)?(?:\s+the\s+(?:motion|bid))?\.?$")
SECOND = re.compile(rf"^(?P<second>{NAME})\s+(?:(?:then|also)\s+)?[Ss]econd(?:ed)?(?:\s+the\s+(?:motion|bid))?(?=\s*\.?$|\s+carried\b)")
# ``after`` is text that follows the sentence without a break ("The motion carried. $100 will ...").
_END = r"(?P<rest>(?:[^.]|\.(?=\d))*)(?:\.\s*(?P<after>.*))?$"
RESULT = re.compile(rf"(?:\b[Tt]he\s+motions?|^Motion)\s+(?:was\s+|has\s+)?(?P<word>carried|passed|failed|died)\b{_END}", re.S)
# "The budgets were approved as published.": the result of an open motion, printed without the word "motion".
ADOPTED = re.compile(rf"^The\s+(?P<thing>[a-z]+)\s+(?:was|were)\s+(?P<word>approved|adopted|accepted){_END}", re.S)
SECOND_CARRIED = re.compile(rf"^{NAME}\s+[Ss]econded\s+the\s+motion\s+(?P<word>carried|passed)\b{_END}", re.S)
COUNT = re.compile(r"(?<![\d.,$#/-])(\d)\s*(?:-|–|\bto\b)\s*(\d)(?![\d/%-]|[.,]\d)")
AGAINST = re.compile(
    rf"\b(?:with|as)\s+(?P<who>{NAME}(?:\s*(?:,|and|&)\s*{NAME})*)\s+"
    r"(?P<how>vot(?:ing|ed|e)\s+(?:against|no|nay|to\s+not)|opposed|opposing)\b")
ABSTAINING = re.compile(rf"\bwith\s+(?P<who>{NAME})\s+abstain(?:ing|ed)\b")
SAID_NO = re.compile(rf"^(?P<who>{NAME})\s+(?:voted\s+(?:no|nay|against)|opposed)(?:\s+(?:the\s+motion|it))?(?:\s*\.\s*(?P<after>.*))?$", re.S)
SAID_ABSTAIN = re.compile(rf"^(?P<who>{NAME})\s+abstained\b[^.]*(?:\.\s*(?P<after>.*))?$", re.S)


@dataclass
class Motion:
    printed: str
    lead: str
    mover: str
    what: str
    second: str = ""
    word: str = ""            # carried, passed, failed or died, as printed (or approved, adopted, accepted)
    kind: str = "none"
    count: str = ""           # "2-1"
    reason: str = ""          # printed after "failed" or "died"
    against: list[str] = field(default_factory=list)
    abstained: list[str] = field(default_factory=list)
    between: list[str] = field(default_factory=list)   # sentences between motion and result
    result_sentences: list[str] = field(default_factory=list)
    trouble: str = ""


@dataclass
class Unplaced:
    """A printed result or vote that no open motion accounts for."""
    printed: str


def _person(name: str) -> bool:
    return name.split()[0] not in NOT_PEOPLE


def opening(sentence: str) -> re.Match | None:
    """The motion in this sentence, if it makes one."""
    return next((m for m in OPEN.finditer(sentence) if _person(m.group("mover"))), None)


def commissioners(sentences: list[str], members: list[str] | None = None) -> set[str]:
    """First names of the people who can vote: those listed as attending as commissioners, and
    those who move or second a motion (the attendance line does not always list everyone)."""
    names = {n.split()[0] for n in members or []}
    for s in sentences:
        s = re.sub(r"\s+", " ", s).strip()
        if m := opening(s):
            names.add(m.group("mover").split()[0])
        if m := SECOND.match(s):
            names.add(m.group("second").split()[0])
    return names


def join_split(paragraphs: list[list[str]], reach: int = 6) -> list[list[str]]:
    """Rejoin a motion whose second or result was printed in a later paragraph.

    Only when no other motion comes between, so a result still cannot cross a motion.
    """
    out = [list(p) for p in paragraphs]
    i = 0
    while i < len(out):
        items = read(out[i], set())
        last = next((x for x in reversed(items) if isinstance(x, Motion)), None)
        if last is not None and not last.word and not last.second:
            for j in range(i + 1, min(len(out), i + 1 + reach)):
                first = next((x for x in read(out[j], set()) if not isinstance(x, str)), None)
                if isinstance(first, Motion):
                    break
                if first is not None:
                    out[i: j + 1] = [[s for p in out[i: j + 1] for s in p]]
                    break
        i += 1
    return out


def _start(sentence: str, m: re.Match) -> Motion:
    what = m.group("what").strip().rstrip(".").strip()
    second = m.group("early") or ""
    tail = SECOND_TAIL.search(what)
    if tail and not second:
        what, second = what[: tail.start()], tail.group("second")
    return Motion(printed=sentence, lead=sentence[: m.start()].strip(), mover=m.group("mover"), what=what, second=second)


def _own(sentence: str, m: re.Match) -> str:
    """The sentence without the text that ran on after it."""
    after = m.group("after") or ""
    return sentence[: len(sentence) - len(after)].strip() if after else sentence


def _people(raw: str) -> list[str]:
    return [p for p in re.split(r"\s*(?:,|&|\band\b)\s*", raw) if p]


def _close(b: Motion) -> None:
    """Settle the block's one result from what was collected."""
    if b.trouble:
        b.kind = "unsure"
    elif not b.word:
        b.kind = "unsure" if b.against or b.abstained else "none"
        if b.kind == "unsure":
            b.trouble = "a vote is named but no result is printed"
    elif b.word in ("failed", "died"):
        b.kind = "failed"
    else:
        yes, no = (int(x) for x in b.count.split("-")) if b.count else (0, 0)
        if b.count and yes <= no:
            b.kind, b.trouble = "unsure", "the count does not fit the printed result"
        elif b.against and b.count and no != len(b.against):
            b.kind, b.trouble = "unsure", "the names do not fit the count"
        else:
            b.kind = "split" if no or b.against else "carried"


def _adopted(b: Motion | None, sentence: str) -> re.Match | None:
    """The sentence as this motion's result: it is seconded, has none yet, and names the same thing."""
    m = ADOPTED.match(sentence) if b is not None and b.second and not b.word else None
    return m if m and re.search(rf"\b{m.group('thing')}\b", b.what) else None


def _set_result(b: Motion, sentence: str, m: re.Match, before: str = "") -> None:
    b.word = m.group("word")
    rest = m.group("rest").strip().rstrip(".").strip()
    b.result_sentences.append(sentence)
    if b.word in ("failed", "died"):
        b.reason = rest or before
    if c := COUNT.search(rest):
        b.count = f"{c.group(1)}-{c.group(2)}"
    if a := AGAINST.search(rest):
        b.against += [p for p in _people(a.group("who")) if p not in b.against]
    if a := ABSTAINING.search(rest):
        b.abstained.append(a.group("who"))


def read(sentences: list[str], voters: set[str] | None = None) -> list[str | Motion | Unplaced]:
    """A paragraph's sentences, with each motion and everything belonging to it as one item.

    ``voters`` holds the commissioners' first names (default: worked out from this paragraph).
    "X opposed" is a vote only when X is one of them.
    """
    voters = commissioners(sentences) if voters is None else voters
    out: list[str | Motion | Unplaced] = []
    block: Motion | None = None
    waiting: list[str] = []   # sentences after the motion, not yet known to be inside it

    def close() -> None:
        nonlocal block, waiting
        if block is not None:
            _close(block)
        out.extend(waiting)
        block, waiting = None, []

    queue = deque(sentences)
    while queue:
        s = re.sub(r"\s+", " ", queue.popleft()).strip()
        if not s:
            continue
        if m := opening(s):
            close()
            block = _start(s, m)
            out.append(block)
            continue
        said_no, said_abstain = SAID_NO.match(s), SAID_ABSTAIN.match(s)
        voter = said_no or said_abstain
        if voter and voter.group("who").split()[0] not in voters:
            voter = None
        result = SECOND_CARRIED.match(s) or RESULT.search(s) or _adopted(block, s)
        second = SECOND.match(s)
        if result or voter:
            # Text that runs on after the result is read as the next sentence.
            hit = result or voter
            if hit.group("after"):
                queue.appendleft(hit.group("after"))
            s = _own(s, hit)
        if not (result or voter or second):
            if block is None or block.word:
                close()
                out.append(s)
            else:
                waiting.append(s)
            continue
        if block is None:
            out.append(Unplaced(s))
            continue
        if block.word and result and not result.group("rest").strip() and result.group("word") == block.word \
                and len(block.result_sentences) == 1:
            # "Glenn seconded the motion carried. The motion carried." prints one result twice.
            block.result_sentences.append(s)
            continue
        if block.word and (result or second):
            # This motion already has its result; another one belongs to something not read.
            close()
            out.append(Unplaced(s))
            continue
        block.between += waiting
        waiting = []
        if second:
            if block.second and block.second.split()[0] != second.group("second").split()[0]:
                block.trouble = "two different seconds are printed"
            block.second = block.second or second.group("second")
        if result:
            _set_result(block, s, result, s[: result.start()].strip() if result.re is RESULT else "")
        if voter:
            who = voter.group("who")
            names = block.against if said_no else block.abstained
            if not any(who.split()[0] == n.split()[0] for n in names):
                names.append(who)
            block.result_sentences.append(s)
    close()
    return out
