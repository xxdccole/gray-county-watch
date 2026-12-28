#!/usr/bin/env python3
"""The Minutes Book: every held commission meeting, summarized as readable prose,
arranged in yearly chapters behind a full table of contents.

Everything here is derived deterministically from the official minutes text in
text/ (no network, no model calls), so the nightly rebuild keeps the book current.
build.py calls build_book(); book_pdf.py renders book/all/ to a PDF.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from html import escape
from typing import Callable

from common import ROOT, long_date, meeting_page_path, public_url
from index_minutes import RES_RE, strip_warrants
from motions import NOT_PEOPLE, Motion, Unplaced, commissioners, join_split, read as read_motions
from minutes_text import sentences, strip_labels, unwrap_pdf

PDF_NAME = "gray-county-minutes-book.pdf"

NOTABLE = re.compile(
    r"\b(Invenergy|Thresher|NextEra|Cimarron (?:Energy Storage|Wind)|solar|wind ?farm|wind (?:project|energy|turbines?|tower)|"
    r"battery (?:energy )?storage|BESS|meteorological tower|MET tower|conditional use|CUP|moratorium|decommissioning|"
    r"mill levy|budget hearing|public hearing|sworn in|elected (?:to serve )?as chair(?:man|person)?|zoning regulations?|data (?:storage|center)|bitcoin|crypto)\b",
    re.I,
)
ENERGY = re.compile(
    r"\b(Invenergy|Thresher|NextEra|Cimarron (?:Energy Storage|Wind)|solar|wind ?farm|wind (?:project|energy|turbines?)|"
    r"battery (?:energy )?storage|BESS|meteorological tower|MET tower|repower)\b",
    re.I,
)
DROP = re.compile(
    r"^(?:payment will be|payments will be|the (?:bid|bids|agreement|agreements|contract|resolution|bill|quote|quotes|proposal|letter|permit|ordinance)s? (?:is|are) on file|"
    r"(?:the )?minutes of the (?:previous|last) meeting|attest|meeting adjourned|the meeting (?:was )?adjourned|"
    r"there being no further business|\(?[A-Z][a-z]+ \d{1,2}, \d{4},? minutes continued|no decision was made|no action was taken upon returning)",
    re.I,
)
DROP_ANY = re.compile(
    r"\b(entered the meeting|left the meeting|returned to (?:the )?(?:regular|open) session|returning to (?:regular|open) session|"
    r"called the meeting (?:back )?to order|moved to adjourn|made a motion to adjourn|motion to adjourn|"
    r"meeting was adjourned|session ended at|out of executive session)\b",
    re.I,
)
EXEC = re.compile(r"\bexecutive session\b", re.I)
FUND_ROW = re.compile(r"^[A-Z][A-Za-z0-9&#'./ ()-]{1,45}\s+\$?[\d,]+\.\d{2}$")
ABATE = re.compile(r"\babatements?\b", re.I)
PERMIT = re.compile(r"\bbuilding permits?\b", re.I)
NAME = r"[A-Z][a-z]+(?:\s[A-Z][a-z]+)?"
PERSON = r"[A-Z][a-zA-Z'’-]+(?:\s[A-Z][a-zA-Z'’-]+)?"
PAST = {
    "accept": "Accepted", "approve": "Approved", "adopt": "Adopted", "sign": "Signed", "purchase": "Purchased",
    "buy": "Bought", "hire": "Hired", "appoint": "Appointed", "pay": "Paid", "renew": "Renewed", "add": "Added",
    "table": "Tabled", "deny": "Denied", "award": "Awarded", "authorize": "Authorized", "allow": "Allowed",
    "set": "Set", "increase": "Increased", "raise": "Raised", "give": "Gave", "keep": "Kept", "send": "Sent",
    "transfer": "Transferred", "rescind": "Rescinded", "amend": "Amended", "extend": "Extended", "enter": "Entered",
    "reappoint": "Reappointed", "waive": "Waived", "declare": "Declared", "designate": "Designated",
    "proclaim": "Proclaimed", "establish": "Established", "approval": "Approved", "go": "Agreed to go",
    "let": "Let", "use": "Used", "change": "Changed", "continue": "Continued", "contract": "Contracted",
    "grant": "Granted", "move": "Moved", "offer": "Offered", "reject": "Rejected", "release": "Released",
    "submit": "Submitted", "terminate": "Terminated", "close": "Closed", "pass": "Passed", "proceed": "Proceeded",
    "leave": "Left", "lower": "Lowered", "start": "Started", "put": "Put", "re-appoint": "Reappointed",
}
WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}


# ---------------------------------------------------------------- text helpers

def minutes_text(meeting: dict) -> str:
    rel = ((meeting.get("documents") or {}).get("minutes") or {}).get("text_path")
    path = ROOT / rel if rel else None
    if not path or not path.exists():
        return ""
    return unwrap_pdf(strip_labels(path.read_text(encoding="utf-8", errors="replace")))


def agenda_text(meeting: dict) -> str:
    rel = ((meeting.get("documents") or {}).get("agenda") or {}).get("text_path")
    path = ROOT / rel if rel else None
    return path.read_text(encoding="utf-8", errors="replace") if path and path.exists() else ""


def split_sentences(text: str) -> list[str]:
    whole: list[str] = []
    for sent in sentences(text):
        if whole and re.search(r"\bapprox\.$", whole[-1], re.I):   # "approx. 12,500 tons" is one sentence
            whole[-1] += " " + sent
        else:
            whole.append(sent)
    out: list[str] = []
    for sent in whole:
        out.extend(x for x in re.split(r"(?<=[ap]\.m\.)\s+(?=[A-Z][a-z])|(?<=\b(?:19|20)\d\d\.)\s+(?=[A-Z][a-z])|(?<=\d\.\d\d\.)\s+(?=[A-Z])|(?<=\.)\s+(?=[A-Z][a-z]+(?: [A-Z][a-z]+)? (?:then |also )?(?:moved|made a motion|seconded|second the motion)\b)|(?<=\d [ap]m\.)\s+(?=[A-Z][a-z])|(?<=\bvoted no\.)\s+(?=[A-Z])", sent) if x.strip())
    return out


ENTERED = re.compile(
    r"(?P<who>[A-Z][a-z]+ [A-Z][A-Za-z'-]+(?:[^.]{0,90}?))\s+(?:entered|came into|joined) the meeting"
    r"(?:\s+at\s+\d{1,2}:\d{2}\s*(?:[ap]\.?\s?m\.?)?)?\.?\s+(?P<pro>He|She|They)\s+(?=(?:also\s+|then\s+)?[a-z]+ed\b|said|asked|gave|spoke|told|met|brought|showed)",
)


def preprocess(text: str) -> str:
    """'X entered the meeting at 10:35 a.m. She asked …' -> 'X asked …'."""
    text = re.sub(r"\(?\b[A-Z][a-z]+ \d{1,2}, \d{4},? minutes continued\)?\.?", " ", text)
    return ENTERED.sub(lambda m: m.group("who").rstrip(" ,") + " ", text)


def clean(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s+([,.;:])", r"\1", s)
    return s


def finish(s: str) -> str:
    s = clean(s).rstrip(" ,;:")
    if s and s[-1] not in ".!?…":
        s += "."
    return s


def shorten(s: str, limit: int) -> str:
    s = clean(s).rstrip(".")
    if len(s) <= limit:
        return s
    cut = s[:limit]
    for sep in ("; ", ", ", " – ", " - "):
        i = cut.rfind(sep)
        if i > limit * 0.55:
            return cut[:i].rstrip(" ,;") + "…"
    return cut.rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def count_word(n: int, noun: str) -> str:
    return f"{WORDS.get(n, n) if n != 1 else 'one'} {noun}{'' if n == 1 else 's'}"


# ---------------------------------------------------------------- people

def attendance(text: str) -> tuple[str, list[str]]:
    """(opening sentence, commissioner names) from the 'met in … session' sentence."""
    for sent in sentences(text)[:6]:
        if re.search(r"\bmet\b.*\bsession\b|\bmet to re-?organi[sz]e\b|\bmet\b.*\bwith\b.*\battending\b", sent, re.I):
            m = re.search(r"\bwith (.+?)(?:,)? attending", sent)
            names: list[str] = []
            if m:
                for part in re.split(r",\s*|\s+and\s+|\s*&\s*", m.group(1)):
                    part = part.strip()
                    if re.fullmatch(r"[A-Z][a-z]+(?:\s[A-Z]\.)?\s[A-Z][A-Za-z'-]+", part) and not re.search(r"\b(Clerk|County|Deputy|Attorney|Sheriff|Treasurer|Commissioner)\b", part):
                        names.append(part)
                # the clerk is the last name, followed by a title
                clerk = re.search(rf"({NAME})\s*,?\s*(?:Deputy )?County Clerk", m.group(1))
                if clerk and clerk.group(1) in names:
                    names.remove(clerk.group(1))
            return clean(sent), names
    return "", []


def name_map(text: str) -> dict[str, str]:
    """First name -> full name when the minutes use one full name for it."""
    full: dict[str, set] = defaultdict(set)
    for m in re.finditer(r"\b([A-Z][a-z]{2,})\s([A-Z][a-z]{2,}(?:-[A-Z][a-z]+)?)\b", text):
        first, last = m.groups()
        if last in {"Road", "County", "Street", "Fund", "Clerk", "Session", "Department", "Township", "Commissioners",
                    "Board", "Energy", "Wind", "Solar", "Farms", "Paving", "Equipment", "Electric", "Highway", "Health"}:
            continue
        full[first].add(f"{first} {last}")
    return {k: next(iter(v)) for k, v in full.items() if len(v) == 1}


class Namer:
    """Expands a first name to the full name the first time it is used in a meeting."""

    def __init__(self, text: str):
        self.map = name_map(text)
        self.used: set[str] = set()

    def __call__(self, name: str) -> str:
        name = name.strip()
        if " " in name:
            self.used.add(name.split()[0])
            return name
        full = self.map.get(name)
        if full and name not in self.used:
            self.used.add(name)
            return full
        return name

    def expand_lead(self, sent: str) -> str:
        m = re.match(r"^([A-Z][a-z]+)(?=\s(?:then\s|also\s)?(?:presented|discussed|said|asked|reported|explained|informed|requested|gave|stated|brought|showed|updated|met|was|will|is|has|had|told|talked|wanted|went|provided|shared|reviewed|introduced|mentioned|questioned|noted|announced|handed))", sent)
        if m:
            first = m.group(1)
            full = self(first)
            if full != first:
                return full + sent[len(first):]
        return sent


# ---------------------------------------------------------------- motions

def past_tense(what: str) -> str:
    what = clean(what)
    m = re.match(r"^to\s+(?:also\s+)?([a-z-]+)\b\s*(.*)$", what)
    if m and m.group(1) in PAST:
        rest = re.sub(r"^(and|&)\s+([a-z]+)\b", lambda x: f"and {PAST.get(x.group(2), x.group(2)).lower()}", m.group(2))
        return f"{PAST[m.group(1)]} {rest}".strip()
    if m:
        return "Voted to " + re.sub(r"^to\s+", "", what)
    return "Voted " + what


def vote_note(m: Motion) -> str:
    """'2–1, Mark Busch against': the count and the names the minutes print."""
    parts = [m.count.replace("-", "–")] if m.count else []
    if m.against:
        parts.append(" and ".join(m.against) + " against")
    return ", ".join(parts)


def motion_what(motion: Motion) -> str:
    what = clean(motion.what).rstrip(".")
    # "moved accept the bid", "moved the approve", "moved to the approve"
    what = re.sub(r"^(?:to\s+)?(?:the\s+)?(?=(?:accept|adopt|approve)\b)", "to ", what)
    return re.sub(r"^(to|that)\s+([A-Z])([a-z]+)", lambda x: f"{x.group(1)} {x.group(2).lower()}{x.group(3)}", what)


def motion_prose(motion: Motion | str, namer: Callable[[str], str]) -> tuple[str, dict] | None:
    """One readable statement of a motion and its result, claiming only the result printed."""
    if isinstance(motion, str):
        motion = next((x for x in read_motions(split_sentences(motion)) if isinstance(x, Motion)), None)
        if motion is None:
            return None
    what = motion_what(motion)
    info = {"kind": motion.kind, "what": what, "note": vote_note(motion), "abstained": list(motion.abstained)}
    plain = motion.kind in ("carried", "none") and not motion.abstained
    if plain and re.search(r"\badjourn\b", what, re.I):
        return "", {**info, "kind": "routine"}
    if motion.kind == "unsure":
        # The printed parts do not fit together, so show the county's own sentences.
        return clean(" ".join([motion.printed, *motion.between, *motion.result_sentences])), info
    mover = namer(motion.mover)
    second = namer(motion.second) if motion.second else ""
    # "The budget was approved as published." says more than "carried", so it is shown too.
    more = [x for x in motion.result_sentences if motion.word in ("approved", "adopted", "accepted")]
    after = [x for x in motion.between + more if not (DROP.match(x) or DROP_ANY.search(x))]
    if motion.kind == "failed":
        text = f"{mover} moved {what}" + (f", seconded by {second}" if second else "")
        if motion.reason and not motion.reason.endswith(" and"):
            text += f", but the motion {motion.word} {motion.reason}."
        elif motion.reason:
            text += ". " + finish(motion.result_sentences[0])
        else:
            text += f", but the motion {motion.word}."
        info["note"] = info["note"] or motion.word
    elif motion.kind == "none":
        text = f"{mover} moved {what}" + (f", and {second} seconded" if second else "") + "."
    else:
        text = f"On a motion by {mover}" + (f", seconded by {second}" if second else "")
        count, _, who = info["note"].partition(", ") if motion.count else ("", "", info["note"])
        voted = "the board voted" + (f" {count}" if count else "") + (f" ({who})" if who else "")
        text += f", the board agreed {what}." if what.startswith("that ") and not info["note"] else f", {voted} {what}."
    text = " ".join([text, *map(finish, after)])
    if motion.abstained:
        said = [x for x in motion.result_sentences if re.search(r"\babstain", x)]
        text += " " + " ".join(map(finish, said))
    before, _, lead = motion.lead.rpartition(". ")
    lead = lead.strip(" ,")
    if re.match(r"(?:After|Following|Upon|Once|Having|Finally|Based)\b", lead):
        text = f"{lead}, " + (text[:1].lower() + text[1:] if text.startswith("On a motion") else text)
    elif len(lead) > 12:
        text = finish(re.sub(r",?\s+(?:and|so)$", "", lead)) + " " + text
    if before:
        text = finish(before) + " " + text
    return clean(text), info


# ---------------------------------------------------------------- one meeting

def exec_reason(s: str) -> str:
    if re.search(r"attorney", s, re.I):
        return "attorney-client privilege"
    if re.search(r"non-?\s?elected personnel|personnel", s, re.I):
        return "non-elected personnel"
    if re.search(r"acquisition of real property|real (?:estate|property)", s, re.I):
        return "acquisition of real property"
    if re.search(r"trade secrets|proprietary|financial affairs", s, re.I):
        return "confidential business matters"
    if re.search(r"negotiat", s, re.I):
        return "employer-employee negotiations"
    return ""


def score(sent: str, first: bool) -> int:
    s = 0
    if NOTABLE.search(sent):
        s += 5
    if RES_RE.search(sent):
        s += 5
    if re.search(r"\b(approved|adopted|accepted|signed|denied|awarded|voted|hired|appointed|resigned|retire)\b", sent, re.I):
        s += 3
    if "$" in sent:
        s += 2
    if re.search(r"\b(public comment|asked|requested|concern|questioned|opposed|petition)\b", sent, re.I):
        s += 1
    if first:
        s += 2
    if len(sent) > 420:
        s -= 2
    return s


VAGUE = re.compile(r"^to (?:approve|accept|sign|adopt|purchase|deny|table|pay|renew)(?:\s*(?:and|&)\s*(?:sign|accept|approve))? (?:it|them|the (?:agreement|bid|bids|expense|application|plan|contract|resolution|request|quote|proposal|project|purchase|bill|amendment|change order|permit|lease|letter|policy|proclamation|renewal|estimate|invoice))s?$", re.I)
CONTEXT = re.compile(r"\b(?:presented|discussed|requested|brought|reviewed|explained|introduced|submitted)\s+(?:a |an |the )?(.{12,})$", re.I)


# Other wordings that name the subject of a vague motion ("approval to purchase rock to not exceed $...").
SUBJECT = re.compile(r"\b(?:to purchase|will be getting|questions about)\s+(?:a |an |the )?(.{12,})$", re.I)
# A sentence that only makes sense after the one before it.
DEPENDENT = re.compile(r"^(?:(?:He|She|They|It|This|These|There)\b|(?:The\s+)?(?:total\s+)?(?:cost|purchase|amount|work|(?:\w+[ -])?(?:fee|portion))\b|\w+ has agreed\b)", re.I)


def context_object(prev: str, pattern: re.Pattern = CONTEXT) -> str:
    m = pattern.search(prev or "")
    # "a bid for $6,055.00 to replace it": "it" is named in another sentence, so the line stops before it.
    return re.sub(r"\s+to [a-z]+ (?:it|them)$", "", clean(m.group(1)).rstrip(".")) if m else ""


def repeats_noun(sent: str, prev: str) -> bool:
    """True when ``sent`` says "the repairs" and ``prev`` has "some repairs" or "repairing"."""
    def stem(w: str) -> str:
        return re.sub(r"(?:ing|ed|s)$", "", w)
    before = {stem(w) for w in re.findall(r"\b[a-z]{4,}", prev)}
    return any(stem(w) in before for w in re.findall(r"\bthe ([a-z]{4,})", sent))


def leans_on(sent: str, prev: str) -> bool:
    """True when ``sent`` does not say on its own what it is about: "It will cost ...",
    "... to replace it", or "the repairs" after "needs some repairs"."""
    return bool(DEPENDENT.match(sent) or re.search(r"\b(?:it|them)\.?$", sent)) or repeats_noun(sent, prev)


def subject_sentences(items: list, i: int) -> list[int]:
    """Where the paragraph says what a vague motion ("to approve the expense") is about.

    The nearest sentence with an amount since the previous motion, or else the nearest one,
    with the sentences before it that it leans on ("He will be getting ...").
    """
    if not isinstance(items[i], Motion) or not VAGUE.match(motion_what(items[i])):
        return []
    start = i
    while start and isinstance(items[start - 1], str):
        start -= 1
    run = [j for j in range(start, i) if not (DROP.match(items[j]) or DROP_ANY.search(items[j]) or EXEC.search(items[j]))]
    if not run:
        return []
    at = next((n for n in range(len(run) - 1, -1, -1) if "$" in items[run[n]]), len(run) - 1)
    first = at
    while first and leans_on(items[run[first]], items[run[first - 1]]):
        first -= 1
    return run[first: at + 1]


NAMED = re.compile(rf"^(?:[^.]*?,\s+)?({PERSON})\s+(?:then |also )?(?:[a-z]+ed|said|met|gave|spoke|told|brought|has|had|is|was)\b")


def named_first(all_kept: list[tuple], top: list[tuple]) -> list[tuple]:
    """Add back the sentence that names "He" or "She" when the limit cut it and the text
    before it is about someone else."""
    have = {k[1] for k in top}
    lead, about, before = None, "", ""
    for k in all_kept:
        m = NAMED.match(k[2])
        if m and m.group(1).split()[0] not in NOT_PEOPLE | {"He", "She", "They", "It"}:
            who = m.group(1).split()[0]
            if who != about:
                before, about = about, who
            lead = k
        elif lead and before and k[1] in have and lead[1] not in have and re.match(r"(?:He|She)\b", k[2]):
            have.add(lead[1])
    return [k for k in all_kept if k[1] in have]


def milestone_for(kind: str, text: str, info: dict | None = None, context: str = "") -> tuple[int, str] | None:
    """(priority, short line) for the table of contents."""
    if kind == "motion":
        what = info["what"]
        res = RES_RE.search(what)
        energy = bool(ENERGY.search(what)) or (len(what) < 70 and bool(ENERGY.search(context)))
        vague = bool(VAGUE.match(what))
        about = f": {shorten(context, 90)}" if vague and context else ""
        if info["kind"] == "failed":
            line = f"Motion {shorten(what, 90)}{about} {info['note'] if info['note'] in ('died', 'failed') else 'failed'}"
            return 9 + energy, line
        if info["kind"] == "none":
            return 4 + 2 * energy, f"Motion {shorten(what, 85)}{about} (no result printed)"
        line = past_tense(what)
        if about:
            line = line.split(" the ")[0].split(" it")[0] + about
        if res and re.search(r"\badopt", what, re.I):
            title = re.sub(r"^.*?\b(?:Resolution|Ordinance)\s+(?:No\.?|#|Number)?\s*[\d-]+\s*,?\s*(?:a\s+(?:Resolution|Ordinance)\s*)?", "", what, flags=re.I)
            line = f"{res.group(1).title()} {res.group(2)} adopted" + (f": {shorten(title.lstrip(' .,;'), 80)}" if len(title) > 8 else "")
            pri = 11
            if re.search(r"unused funds|GAAP|stop signs?|Rural Opportunity Zone|depositor|speed limit|maximum speed", what, re.I):
                pri = 8
        else:
            pri = 4 + (2 if "$" in what else 0)
            amounts = [float(a.replace(",", "")) for a in re.findall(r"\$([\d,]+(?:\.\d{2})?)", what) if a.replace(",", "").replace(".", "").isdigit()]
            if amounts and max(amounts) >= 100000:
                pri += 2
            elif amounts and max(amounts) >= 10000:
                pri += 1
            if re.search(r"\b(agreement|contract|bid|budget|levy)\b", what, re.I):
                pri += 1
        if energy or (vague and ENERGY.search(context)):
            pri += 4
        if re.search(r"\b(setbacks?|zoning|moratorium|Article \d+|conditional use|CUP|mill levy|budget)\b", what + " " + context, re.I):
            pri += 3
        if vague and not context:
            pri -= 2
        note = info["note"] if info["kind"] == "split" else ""
        if note:
            pri += 3
        if info.get("abstained"):
            note = ", ".join(filter(None, [note, " and ".join(info["abstained"]) + " abstained"]))
        # Cut the description, never the vote.
        note = f" ({note})" if note else ""
        return pri, shorten(line, 120 - len(note)) + note
    if kind == "resolution":
        return 10, shorten(text, 120)
    if kind == "notable":
        if re.match(r"^(They|He|She|It|This|That|These|Those|We)\b", text):
            return None
        if PERMIT.search(text):
            return None
        if re.search(r"\b(was (?:also )?present|were (?:also )?present|in attendance|attended|joined the meeting|entered)\b", text, re.I):
            return 1, shorten(text, 115)
        base = 4 if re.search(r"\bmet with\b", text, re.I) else 6
        if re.search(r"\b(said|asked|discussed|questioned|mentioned|stated)\b", text):
            base -= 2
        if re.search(r"\b(approved|adopted|recommend\w*|presented|hearing|signed|denied|executed)\b", text, re.I):
            base += 1
        return base + (2 if ENERGY.search(text) else 0), shorten(text, 115)
    return None


def summarize_meeting(meeting: dict) -> dict:
    """Narrative, milestones, and counts for one meeting with minutes."""
    text = minutes_text(meeting)
    day = meeting["date"]
    if not text.strip():
        return {"has_minutes": False}
    opening, members = attendance(text)
    namer = Namer(text)
    body = preprocess(strip_warrants(text))
    paras = [p for p in re.split(r"\n\s*\n", body) if p.strip()]
    out_paras: list[str] = []
    milestones: list[tuple[int, int, str]] = []
    exec_reasons: list[str] = []
    abatements = permits = motions = 0
    votes: dict[str, list[str]] = {"split": [], "failed": [], "abstained": [], "no_result": [], "unsure": []}
    resolutions: list[str] = []
    order = 0
    para_sents = []
    for para in paras:
        para_sents.append(split_sentences(" ".join(ln for ln in para.splitlines() if not FUND_ROW.match(ln.strip()))))
    voters = commissioners([s for sents in para_sents for s in sents], members)
    for p_index, sents in enumerate(join_split(para_sents)):
        # a motion with its second, conditions, result and votes is one item
        items = read_motions(sents, voters)
        merged = [x if isinstance(x, str) else x.printed for x in items]
        kept: list[tuple[int, int, str]] = []
        subjects = {j for n in range(len(items)) for j in subject_sentences(items, n)}
        decided: set[int] = set()   # motions and results: never cut by the paragraph limit
        last_person = ""
        last_idx = -5
        for i, s in enumerate(merged):
            s = clean(s)
            item = items[i]
            if isinstance(item, Unplaced):
                votes["unsure"].append(s)
                decided.add(order)
                kept.append((8, order, finish(s)))
                order += 1
                continue
            if not s or (p_index == 0 and i == 0 and opening and s == opening):
                continue
            if s == opening:
                continue
            ent = re.match(rf"^({PERSON}(?:\s*(?:,|&|and)\s*{PERSON})*)(?:,[^,]{{2,60}},)?\s+(?:entered|met with|came to)\b", s)
            if ent:
                last_person = ent.group(1)
                last_idx = i
            if EXEC.search(s) and (isinstance(item, str) or item.kind in ("carried", "none") and not item.abstained):
                r = exec_reason(s)
                if re.search(r"\b(moved|motion|requested|went into|go into|held)\b", s, re.I):
                    exec_reasons.append(r)
                continue
            if isinstance(item, Motion):
                prose, info = motion_prose(item, namer)
                if info["kind"] == "routine":
                    continue
                motions += 1
                if info["kind"] == "unsure":
                    votes["unsure"].append(prose)
                elif info["kind"] != "carried":
                    votes["no_result" if info["kind"] == "none" else info["kind"]].append(
                        item.count if info["kind"] == "split" else item.reason if info["kind"] == "failed" else info["what"])
                votes["abstained"] += item.abstained
                # the sentence kept as the motion's subject first, then the two sentences before it
                about = subject_sentences(items, i)
                prev_ctx = context_object(merged[about[-1]], SUBJECT) if about else ""
                for back in range(i - 1, max(-1, i - 3), -1):
                    prev_ctx = prev_ctx or context_object(merged[back])
                # "purchase the rock" after "discussed rock for the chip seal": say both when they fit
                if len(about) > 1 and (named := context_object(merged[about[-2]])) and named not in prev_ctx \
                        and repeats_noun(merged[about[-1]], named) and len(named) + len(prev_ctx) + 2 <= 90:
                    prev_ctx = f"{named}; {prev_ctx}" if prev_ctx else named
                if info["kind"] != "unsure":
                    ms = milestone_for("motion", prose, info, prev_ctx)
                    if ms:
                        milestones.append((ms[0], order, ms[1]))
                for r in RES_RE.finditer(info["what"]):
                    resolutions.append(f"{r.group(1).title()} {r.group(2).replace('–', '-')}")
                decided.add(order)
                kept.append((score(s, i == 0) + 4, order, prose))
                order += 1
                continue
            if DROP.match(s) or re.match(r"^Warrants were presented", s, re.I):
                continue
            if ABATE.search(s) and re.search(r"\bapproved\b", s, re.I) and not re.search(r"\bmoved\b", s):
                abatements += max(1, len(re.findall(r"#\s?\d{4}-?\s?\d+", s)))
                continue
            if DROP_ANY.search(s):
                if ent and not re.search(r"\b(presented|discussed|asked|said)\b", s):
                    s = re.sub(r"\s+(?:entered|came into) the meeting.*$", " joined the meeting.", s)
                    kept.append((1, order, clean(s)))
                    order += 1
                    continue
                if re.search(r"\b(adjourn|called the meeting|executive)\b", s, re.I):
                    continue
            if re.match(r"^(He|She)\s+(?!was\b|were\b|is\b)", s) and last_person and i == last_idx + 1 and not re.search(r"\s(?:,|&|and)\s", last_person):
                who = " and ".join(namer(n.strip()) for n in re.split(r"\s*(?:,|&|and)\s*", last_person) if n.strip())
                s = who + s[s.index(" "):]
            s = namer.expand_lead(s)
            if PERMIT.search(s) and re.search(r"\b(approved|granted)\b", s, re.I):
                nums = re.findall(r"#\s?(\d{4}-\s?\d+)", s)
                permits += max(1, len(nums))
                if len(nums) >= 3:
                    s = f"{cap(count_word(len(nums), 'building permit'))} were approved (#{nums[0].replace(' ', '')} through #{nums[-1].replace(' ', '')})."
            if RES_RE.search(s) and re.search(r"\badopt|\bapprov|\bsign", s, re.I):
                for r in RES_RE.finditer(s):
                    resolutions.append(f"{r.group(1).title()} {r.group(2).replace('–', '-')}")
                ms = milestone_for("resolution", s)
                if ms:
                    milestones.append((ms[0], order, ms[1]))
            elif NOTABLE.search(s) and len(s) > 40:
                ms = milestone_for("notable", s)
                if ms:
                    milestones.append((ms[0], order, ms[1]))
            if i in subjects:
                decided.add(order)   # a vague motion is never shown without what it was about
            elif len(s) > 380:
                s = shorten(s, 360)
            kept.append((score(s, i == 0), order, finish(s)))
            order += 1
        if not kept:
            continue
        limit = 5 if any(NOTABLE.search(k[2]) for k in kept) else 4
        if len(kept) > limit:
            ranked = sorted(kept, key=lambda k: (-k[0], k[1]))
            top = [k for n, k in enumerate(ranked) if n < limit or k[1] in decided]
            kept = named_first(kept, top)
        out_paras.append(" ".join(k[2] for k in kept))

    grouped: list[str] = []
    for para in out_paras:
        if grouped and len(para) < 230 and len(grouped[-1]) < 420 and not para.startswith("On a motion"):
            grouped[-1] += " " + para
        else:
            grouped.append(para)
    out_paras = grouped
    routine = []
    if re.search(r"minutes of the (?:previous|last) meeting were (?:read and )?approved", text, re.I):
        routine.append("approved the minutes of the previous meeting")
    if re.search(r"Warrants were presented", text, re.I):
        routine.append("allowed the warrants")
    if abatements:
        routine.append(f"approved {count_word(abatements, 'tax abatement')}")
    if routine:
        out_paras.append("Routine business: the board " + (", ".join(routine[:-1]) + " and " + routine[-1] if len(routine) > 1 else routine[0]) + ".")
    if exec_reasons:
        reasons = sorted({r for r in exec_reasons if r})
        n = len(exec_reasons)
        line = f"The board held {count_word(n, 'executive session')}" + (f" ({'; '.join(reasons)})" if reasons else "") + "."
        out_paras.append(line)
        milestones.append((3, 10_000, cap(count_word(n, "executive session")) + (f" ({'; '.join(reasons)})" if reasons else "")))
    if permits:
        milestones.append((2, 9_000, f"{cap(count_word(permits, 'building permit'))} approved"))

    # unique milestones, best first for the gist, then chronological bullets
    seen, uniq = set(), []
    for pri, o, line in sorted(milestones, key=lambda m: (-m[0], m[1])):
        key = line.lower()[:60]
        if key in seen:
            continue
        seen.add(key)
        uniq.append((pri, o, line))
    if uniq:
        gist = uniq[0][2]
    elif out_paras and not out_paras[0].startswith("Routine business"):
        gist = shorten(split_sentences(out_paras[0])[0], 110)
    else:
        gist = "Routine business"
    bullets = sorted([u for u in uniq[1:] if u[0] >= 2][:3], key=lambda m: m[1])
    seen_r, res_list = set(), []
    for r in resolutions:
        if r not in seen_r:
            seen_r.add(r)
            res_list.append(r)
    return {
        "has_minutes": True,
        "opening": opening or f"The Gray County Board of Commissioners met on {long_date(day, weekday=True)}.",
        "members": members,
        "paragraphs": out_paras,
        "gist": gist,
        "bullets": [b[2] for b in bullets],
        "top": uniq[:8],
        "exec": len(exec_reasons),
        "permits": permits,
        "abatements": abatements,
        "motions": motions,
        **votes,
        "resolutions": res_list,
        "energy": bool(ENERGY.search(text)),
    }


def agenda_only(meeting: dict) -> dict:
    raw = agenda_text(meeting)
    items = []
    for line in raw.splitlines():
        m = re.match(r"^\s*(\d{1,2}:\d{2})\s*(?:[ap]\.m\.)?\s*[–—-]?\s*(.+)$", line)
        if m and not re.match(r"(?i)(commissioners convene|appointments|read and approve|sign |break for lunch|meeting adjourns)", m.group(2).strip()):
            items.append(clean(m.group(2)))
    para = ("Minutes for this meeting are not on file yet. The agenda listed: " + "; ".join(items[:10]) + ".") if items else "Minutes for this meeting are not on file yet."
    return {
        "has_minutes": False, "opening": "", "members": [], "paragraphs": [para],
        "gist": "Agenda only — minutes not yet posted", "bullets": [], "top": [], "exec": 0, "permits": 0,
        "abatements": 0, "motions": 0, "split": [], "failed": [], "abstained": [], "no_result": [], "unsure": [], "resolutions": [], "energy": bool(ENERGY.search(raw)),
    }


# ---------------------------------------------------------------- chapters

def motion_tally(summaries: list[dict]) -> str:
    """The year's motions by printed result. The parts add up to the total, and each names what it counts.

    Nothing is said when a result in the year could not be read.
    """
    total = sum(s["motions"] for s in summaries)
    if not total or any(s["unsure"] for s in summaries):
        return ""
    split = Counter(v for s in summaries for v in s["split"])
    failed = [v for s in summaries for v in s["failed"]]
    no_second = sum(bool(re.search(r"\bsecond\b", v)) for v in failed)
    no_result = sum(len(s["no_result"]) for s in summaries)
    abstained = sum(len(s["abstained"]) for s in summaries)
    carried = total - sum(split.values()) - len(failed) - no_result
    parts = [f"{carried} carried with no vote against recorded"] if carried else []
    parts += [f"{n} carried " + (f"on a vote of {v.replace('-', '–')}" if v else "with a vote against") for v, n in sorted(split.items())]
    if no_second:
        parts.append(f"{no_second} failed or died for lack of a second")
    if len(failed) > no_second:
        parts.append(f"{len(failed) - no_second} failed")
    if no_result:
        parts.append(f"{no_result} with no result printed")
    text = f"Not counting motions to adjourn or to go into executive session, the minutes record {total} motions: "
    text += (", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else parts[0]) + "."
    if abstained:
        text += f" The minutes also record {count_word(abstained, 'abstention')}, which does not change the counts above."
    return text


def year_overview(year: str, items: list[tuple[dict, dict]], topic_counts: Counter) -> tuple[str, list[str]]:
    n = len(items)
    with_min = [s for _, s in items if s["has_minutes"]]
    first, last = items[0][0]["date"], items[-1][0]["date"]
    members = Counter(name for _, s in items for name in s["members"])
    regulars = [name for name, c in members.most_common() if c >= max(2, len(with_min) * 0.25)][:5]
    res = [r for _, s in items for r in s["resolutions"]]
    res_n = len(dict.fromkeys(res))
    execs = sum(s["exec"] for _, s in items)
    permits = sum(s["permits"] for _, s in items)
    energy_days = [m["date"] for m, s in items if s["energy"]]
    parts = [
        f"This chapter covers {count_word(n, 'meeting')} of the Board of County Commissioners, from {long_date(first)} to {long_date(last)}"
        + (f"; minutes are on file for {len(with_min)} of them" if len(with_min) != n else "") + "."
    ]
    if regulars:
        parts.append("Commissioners recorded as attending: " + (", ".join(regulars[:-1]) + " and " + regulars[-1] if len(regulars) > 1 else regulars[0]) + ".")
    facts = []
    if res_n:
        facts.append(f"{res_n} numbered resolutions or ordinances")
    if permits:
        facts.append(f"{permits} building permits")
    if execs:
        facts.append(f"{execs} executive sessions")
    if facts:
        parts.append("The minutes record " + (", ".join(facts[:-1]) + " and " + facts[-1] if len(facts) > 1 else facts[0]) + ".")
    if tally := motion_tally([s for _, s in items]):
        parts.append(tally)
    if topic_counts:
        top = [f"{label.lower()} ({c} meetings)" for label, c in topic_counts.most_common(4)]
        parts.append("Subjects that came up most often: " + ", ".join(top) + ".")
    if energy_days:
        parts.append(f"Energy development (wind, solar, storage, or the developers behind them) is mentioned in {count_word(len(energy_days), 'meeting')} this year.")
    best = sorted(((pri, m["date"], line) for m, s in items for pri, _, line in s["top"]), key=lambda x: (-x[0], x[1]))
    highlights, seen = [], set()
    for pri, day, line in best:
        if line.lower()[:50] in seen or pri < 6:
            continue
        seen.add(line.lower()[:50])
        highlights.append((day, line))
        if len(highlights) == 6:
            break
    highlights.sort()
    return " ".join(parts), [f'<a href="#m-{d}">{escape(long_date(d))}</a> — {escape(line)}' for d, line in highlights]


BOOK_TOPICS_SKIP = {"resolutions", "ordinances", "tax-abatements", "building-permits"}


def build_book(meetings: list[dict], config: dict, today: str, index: dict,
               write: Callable[[object, str], None], html_page: Callable[..., str]) -> list[str]:
    """Write book/, book/{year}/ and book/all/. Returns the page paths written."""
    held = sorted(
        [m for m in meetings if m["date"] <= today and m.get("body", "bocc") == "bocc"
         and ((m.get("documents") or {}).get("minutes") or (m.get("documents") or {}).get("agenda"))],
        key=lambda m: m["date"],
    )
    by_year: dict[str, list[tuple[dict, dict]]] = defaultdict(list)
    for m in held:
        s = summarize_meeting(m) if (m.get("documents") or {}).get("minutes") else agenda_only(m)
        by_year[m["date"][:4]].append((m, s))
    years = sorted(by_year)
    topic_by_year: dict[str, Counter] = defaultdict(Counter)
    for t in index.get("topics") or []:
        if t["id"] in BOOK_TOPICS_SKIP:
            continue
        for row in t["meetings"]:
            if row.get("body", "bocc") == "bocc":
                topic_by_year[row["date"][:4]][t["label"]] += 1

    pdf_rel = f"book/{PDF_NAME}"
    has_pdf = True  # committed alongside the pages; book_pdf.py renders it after each build
    total = sum(len(v) for v in by_year.values())
    first_day = held[0]["date"] if held else today
    last_day = held[-1]["date"] if held else today
    u = lambda rel: escape(public_url(rel, config))  # noqa: E731

    def mlinks(m: dict) -> str:
        docs = m.get("documents") or {}
        parts = [f'<a href="{u(meeting_page_path(m).replace("index.html", ""))}">Meeting page</a>']
        for key, label in (("minutes", "Minutes PDF"), ("agenda", "Agenda PDF")):
            d = docs.get(key) or {}
            if d.get("path"):
                parts.append(f'<a href="{u(d["path"])}">{label}</a>')
        mn = docs.get("minutes") or {}
        if mn.get("source_url"):
            parts.append(f'<a href="{escape(mn["source_url"])}">County original</a>')
        return " · ".join(parts)

    def section(m: dict, s: dict, *, heading: str = "h2") -> str:
        paras = "".join(f"<p>{escape(p)}</p>" for p in s["paragraphs"])
        opening = f'<p class="book-opening">{escape(s["opening"])}</p>' if s.get("opening") else ""
        keys = [s["gist"], *s["bullets"]] if s["has_minutes"] and s["top"] else []
        key_html = ("<div class=\"book-keys\"><strong>Key actions</strong><ul>" + "".join(f"<li>{escape(k)}</li>" for k in keys) + "</ul></div>") if keys else ""
        res = ""
        if s["resolutions"]:
            res = f'<p class="book-meta">Resolutions and ordinances cited: {escape(", ".join(s["resolutions"]))}. See the <a href="{u("resolutions/")}">resolutions index</a>.</p>'
        return (
            f'<section class="book-meeting" id="m-{m["date"]}">'
            f'<{heading}><span class="book-date">{escape(long_date(m["date"], weekday=True))}</span>'
            f'<span class="book-gist">{escape(s["gist"])}</span></{heading}>'
            f'<p class="book-body muted">Board of County Commissioners · {escape(m.get("title") or "Meeting")}</p>'
            f"{key_html}{opening}{paras}{res}"
            f'<p class="book-links">{mlinks(m)}<span class="no-print"> · <a href="#top">Back to top</a></span></p>'
            "</section>"
        )

    def toc_list(year: str, *, href_prefix: str, bullets: bool = True) -> str:
        rows = []
        for m, s in by_year[year]:
            b = "".join(f"<li>{escape(x)}</li>" for x in s["bullets"]) if bullets else ""
            rows.append(
                f'<li><a href="{href_prefix}#m-{m["date"]}"><span class="toc-date">{escape(long_date(m["date"]))}</span></a>'
                f' <span class="toc-gist">{escape(s["gist"])}</span>'
                + (f'<ul class="toc-bullets">{b}</ul>' if b else "") + "</li>"
            )
        return f'<ol class="toc-meetings">{"".join(rows)}</ol>'

    note = (
        "Each summary was drafted by software from the text of the official minutes, then arranged by year. "
        "It condenses what the minutes say: motions and how they were decided, resolutions, bids and agreements, "
        "presentations, and public comment. Routine business such as warrants and tax abatements is noted in one line. "
        "Summaries can miss nuance or misread a sentence, so the minutes PDF linked under every meeting remains the official record."
    )
    pdf_link = f'<a class="btn secondary" href="{u(pdf_rel)}">Download the book (PDF)</a>' if has_pdf else ""
    written: list[str] = []

    # ---- front page
    chapters = []
    for n, year in enumerate(years, 1):
        items = by_year[year]
        chapters.append(
            f'<section class="toc-chapter" id="y{year}"><h3><a href="{u(f"book/{year}/")}">Chapter {n} · {year}</a>'
            f' <span class="muted toc-count">{count_word(len(items), "meeting")}</span></h3>'
            + toc_list(year, href_prefix=u(f"book/{year}/")) + "</section>"
        )
    chapter_nav = "".join(f'<li><a href="#y{y}">{y}</a></li>' for y in years)
    front = f"""
  <main id="top">
    <div class="wrap book">
      <header class="book-cover">
        <p class="kicker">Gray County, Kansas · Board of County Commissioners</p>
        <h1>The Minutes Book</h1>
        <p class="book-sub">Commission meetings summarized, {escape(long_date(first_day))} – {escape(long_date(last_day))}</p>
        <p class="muted">{total} meetings · {len(years)} chapters, one per year · updated automatically as new minutes are posted</p>
        <div class="actions">
          <a class="btn" href="{u(f'book/{years[-1]}/')}">Read the latest chapter ({years[-1]})</a>
          <a class="btn secondary" href="{u('book/all/')}">The whole book on one page</a>
          {pdf_link}
        </div>
      </header>
      <section class="book-about">
        <h2>About this book</h2>
        <p>This book gathers the official minutes of the Gray County Board of County Commissioners into one continuous, readable record. Meetings are arranged chronologically in yearly chapters. Each chapter opens with an overview of the year, followed by a summary of every meeting. The table of contents below lists each meeting with its main action and a few milestones beneath it.</p>
        <p class="notice"><strong>Machine-drafted.</strong> {escape(note)}</p>
        <p class="muted">Only meetings held on or before {escape(long_date(today))} are included. See also the <a href="{u('topics/')}">topic index</a> and the <a href="{u('resolutions/')}">resolutions index</a>.</p>
      </section>
      <nav class="book-chapter-nav" aria-label="Chapters"><strong>Chapters:</strong><ul>{chapter_nav}</ul></nav>
      <h2>Table of contents</h2>
      {"".join(chapters)}
    </div>
  </main>
"""
    write(ROOT / "book" / "index.html", html_page(
        config, "The Minutes Book", front,
        description=f"Gray County commission minutes summarized as a book: {total} meetings, {years[0]}–{years[-1]}, with a table of contents.",
        path="book/index.html",
    ))
    written.append("book/index.html")

    # ---- chapters
    all_sections = []
    for n, year in enumerate(years, 1):
        items = by_year[year]
        overview, highlights = year_overview(year, items, topic_by_year.get(year, Counter()))
        prev_y = years[n - 2] if n > 1 else None
        next_y = years[n] if n < len(years) else None
        pager = (
            '<nav class="book-pager" aria-label="Chapter navigation">'
            + (f'<a rel="prev" href="{u(f"book/{prev_y}/")}">← {prev_y}</a>' if prev_y else "<span></span>")
            + f'<a href="{u("book/")}">Contents</a>'
            + (f'<a rel="next" href="{u(f"book/{next_y}/")}">{next_y} →</a>' if next_y else "<span></span>")
            + "</nav>"
        )
        hl = ("<h3>Highlights</h3><ul class=\"book-highlights\">" + "".join(f"<li>{h}</li>" for h in highlights) + "</ul>") if highlights else ""
        sections = "".join(section(m, s) for m, s in items)
        chapter = f"""
  <main id="top">
    <div class="wrap book">
      {pager}
      <p class="kicker">The Minutes Book · Chapter {n}</p>
      <h1>{year}</h1>
      <div class="book-overview"><p>{escape(overview)}</p>{hl}</div>
      <details class="book-mini-toc" open><summary>In this chapter</summary>{toc_list(year, href_prefix="", bullets=False)}</details>
      {sections}
      {pager}
      <p class="notice">Machine-drafted from the official minutes. The linked PDFs are the official record.</p>
    </div>
  </main>
"""
        write(ROOT / "book" / year / "index.html", html_page(
            config, f"The Minutes Book — {year}", chapter,
            description=shorten(overview, 200), path=f"book/{year}/index.html", og_type="article",
        ))
        written.append(f"book/{year}/index.html")
        all_sections.append(
            f'<section class="book-chapter" id="y{year}"><p class="kicker">Chapter {n}</p><h1>{year}</h1>'
            f'<div class="book-overview"><p>{escape(overview)}</p>{hl.replace("href=\"#m-", "href=\"#m-")}</div>'
            + "".join(section(m, s, heading="h2") for m, s in items) + "</section>"
        )

    # ---- whole book on one page (print edition; also the PDF source)
    toc_all = "".join(
        f'<section class="toc-chapter"><h3><a href="#y{y}">Chapter {i} · {y}</a></h3>{toc_list(y, href_prefix="")}</section>'
        for i, y in enumerate(years, 1)
    )
    whole = f"""
  <main id="top">
    <div class="wrap book book-all">
      <header class="book-cover">
        <p class="kicker">Gray County, Kansas · Board of County Commissioners</p>
        <h1>The Minutes Book</h1>
        <p class="book-sub">Commission meetings summarized, {escape(long_date(first_day))} – {escape(long_date(last_day))}</p>
        <p class="muted">{total} meetings · {len(years)} chapters · Gray County Watch · {escape(public_url('book/', config))}</p>
        <p class="notice"><strong>Machine-drafted.</strong> {escape(note)}</p>
        <p class="no-print"><a href="{u('book/')}">Back to the contents page</a>{(' · <a href="' + u(pdf_rel) + '">Download the PDF</a>') if has_pdf else ''}</p>
      </header>
      <section class="book-toc-all"><h2>Table of contents</h2>{toc_all}</section>
      {"".join(all_sections)}
    </div>
  </main>
"""
    write(ROOT / "book" / "all" / "index.html", html_page(
        config, "The Minutes Book — complete", whole,
        description=f"All {total} Gray County commission meetings, {years[0]}–{years[-1]}, summarized on one page.",
        path="book/all/index.html",
    ))
    written.append("book/all/index.html")
    return written
