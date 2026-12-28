#!/usr/bin/env python3
"""Summary fidelity check: every number a published summary states must exist in its source.

[R2 claude-sonnet-5-6 2026-12-27]

Rules only, no AI, no network. Surfaces checked for each meeting:

  file   summaries/**/DATE.md (the long summary on the meeting page)
  short  meetings.json summary.short (meeting page, feed, previews)
  book   the meeting's Minutes Book entry (book.summarize_meeting)

The source is the extracted text of that meeting's minutes, agenda and packet under text/.
With --pdf the claims are also looked for in a second, fresh pdftotext reading of the
official PDFs, to catch a text/ file that differs from its PDF.

Categories and normalisation (both sides are normalised the same way):

  money       $1,234.50 = $1234.5 = $ 1,234.50; "$3.3 million" = $3,300,000 (a dropped
              "million" is therefore a miss). A source amount without "$" counts only when
              written with cents or a thousands comma (fund tables).
  percent     "5%" = "5 percent"
  resolution  "Resolution No. 2025-5" = "Resolution #2025-05"; kind, year and number
  date        "March 16, 2026" = "3/16/2026" = "2026-03-16" = "16th day of March, 2026".
              A summary date with a year needs the same year in the source (or to be the
              meeting's own date). A date without a year matches month and day.
  vote        "3-0", "2–1", "2 - 1"
  unanimous   the word may appear only where the minutes print it; a plain "The motion
              carried" is not enough, and the agenda and packet do not count
  number      every other number in digits (permit and section numbers, times, counts)
  spacing     OCR spacing inside a number ("1 ,234", "1, 234.00", "2026- 005") is closed up

The reverse check, for votes: every vote count, failed motion and abstention printed with a
motion in the minutes must be stated in the meeting's Minutes Book entry at least as many
times (category "vote_missing"), and a result that book.py could not tie to a motion is
reported (category "vote_unsure") until the reading is fixed.

Not covered: numbers spelled out in words ("three years"), whether a figure is attached to
the right thing (a swap between two amounts that are both in the minutes passes), wording,
the yearly Minutes Book overviews (aggregate counts computed by book.py), and whether
text/ is right when the PDF's own text layer is wrong (compare the page image for that).

Justified exceptions live in scripts/summary_check_allowlist.json, one per line item:
  {"meeting": "bocc-2026-01-15", "category": "number", "value": "12", "reason": "..."}
Exit status 1 when any miss is not allowlisted, or when --pdf finds a claim that is in text/
but not in the PDF.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
ROOT = Path(__file__).resolve().parents[1]
ALLOWLIST = Path(__file__).resolve().parent / "summary_check_allowlist.json"

MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december")
MONTH = "(?:" + "|".join(MONTHS) + r"|(?:jan|feb|mar|apr|aug|sept?|oct|nov|dec)\.)"
NUM = r"\d+(?:,\d{3})*(?:\.\d+)?"
SCALE = {"thousand": 1000, "million": 10**6, "billion": 10**9}

MONEY_RE = re.compile(rf"\$\s*({NUM}|\.\d+)(?:\s*(thousand|million|billion)\b)?", re.I)
SCALED_RE = re.compile(rf"{NUM}\s*(?:thousand|million|billion)\b", re.I)
PERCENT_RE = re.compile(rf"({NUM})\s*(?:%|percent\b)", re.I)
RES_RE = re.compile(r"\b(resolution|ordinance)s?\s*(?:no\.?|#|number)?\s*(\d{4}|\d{1,4})\s*-\s*(\d{1,3})\b", re.I)
RES_ANY_RE = re.compile(r"(?<![\d-])(\d{1,4})-(\d{1,3})(?![\d-])")
DATE_RES = (
    ("mdy", re.compile(rf"\b({MONTH})\s*(\d{{1,2}})(?:st|nd|rd|th)?\b(?!\s*[:\d])(?:\s*,?\s*((?:19|20)\d\d)\b)?", re.I)),
    ("dom", re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)\s+day\s+of\s+({MONTH})(?:\s*,?\s*((?:19|20)\d\d)\b)?", re.I)),
    ("num", re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})/((?:19|20)?\d\d)(?![\d/])")),
    ("iso", re.compile(r"(?<![\d-])((?:19|20)\d\d)-(\d\d)-(\d\d)(?![\d-])")),
)
VOTE_RE = re.compile(r"(?<![\d.,:$#/-])([0-7])\s*(?:-|\bto\b)\s*([0-7])(?![\d:/-]|[.,]\d)")
NUMBER_RE = re.compile(NUM)
UNANIMOUS_RE = re.compile(r"\bunanim(?:ous(?:ly)?|ity)\b", re.I)
# Results as the minutes print them, for the reverse check. Kept apart from motions.py on purpose.
RESULT_RE = re.compile(r"\bmotions?\s+(?:was\s+)?(?:carried|passed|failed|died)\b(?:[^.]|\.(?=\d))*", re.I)
FAILED_RE = re.compile(r"\bmotions?\s+(?:was\s+)?(?:failed|died)\b", re.I)
ABSTAIN_RE = re.compile(r"\babstain(?:ed|ing)\b", re.I)


def normalise(text: str) -> str:
    """Spacing and punctuation only. Never changes a digit."""
    text = text.replace("\xa0", " ").replace("–", "-").replace("—", " - ")
    text = re.sub(r"(?<=\d)[ \t]+,(?=\d{3}(?!\d))", ",", text)
    text = re.sub(r"(?<=\d),[ \t]+(?=\d{3}\.\d\d(?!\d))", ",", text)
    text = re.sub(r"(\$\s*\d{1,3}),[ \t]+(?=\d{3}(?!\d))", r"\1,", text)
    text = re.sub(r"(\$\s*[\d,]+)[ \t]*\.[ \t]+(?=\d\d(?!\d))", r"\1.", text)
    text = re.sub(r"(?<=\d{4})-[ \t\n]+(?=\d{1,3}(?!\d))", "-", text)
    return text


def dec(raw: str) -> Decimal:
    return Decimal(raw.replace(",", ""))


def canon(value: Decimal) -> str:
    return format(value.normalize(), "f")


def money_value(match: re.Match) -> str:
    return canon(dec(match.group(1)) * SCALE.get((match.group(2) or "").lower(), 1))


def month_number(name: str) -> int:
    return next(i for i, m in enumerate(MONTHS, 1) if m.startswith(name.lower().rstrip(".")[:3]))


def date_parts(kind: str, g: tuple) -> tuple[int | None, int, int]:
    if kind == "mdy":
        return (int(g[2]) if g[2] else None), month_number(g[0]), int(g[1])
    if kind == "dom":
        return (int(g[2]) if g[2] else None), month_number(g[1]), int(g[0])
    if kind == "num":
        year = int(g[2])
        return (year + 2000 if year < 100 else year), int(g[0]), int(g[1])
    return int(g[0]), int(g[1]), int(g[2])


def claims(text: str) -> list[dict]:
    """Every checkable number in a summary, each digit claimed by exactly one category."""
    text = normalise(text)
    found: list[dict] = []
    taken = bytearray(len(text))

    def add(match: re.Match, category: str, value) -> None:
        a, b = match.span()
        if any(taken[a:b]):
            return
        taken[a:b] = b"\x01" * (b - a)
        context = re.sub(r"\s+", " ", text[max(0, a - 70): b + 40]).strip()
        found.append({"category": category, "value": value, "stated": match.group(0).strip(), "context": context})

    for m in RES_RE.finditer(text):
        add(m, "resolution", f"{m.group(1).lower()} {int(m.group(2))}-{int(m.group(3))}")
    for m in MONEY_RE.finditer(text):
        add(m, "money", money_value(m))
    for m in PERCENT_RE.finditer(text):
        add(m, "percent", canon(dec(m.group(1))))
    for kind, rx in DATE_RES:
        for m in rx.finditer(text):
            y, mo, d = date_parts(kind, m.groups())
            add(m, "date", f"{y or '????'}-{mo:02d}-{d:02d}")
    for m in VOTE_RE.finditer(text):
        add(m, "vote", f"{m.group(1)}-{m.group(2)}")
    for m in NUMBER_RE.finditer(text):
        add(m, "number", canon(dec(m.group(0))))
    for m in UNANIMOUS_RE.finditer(text):
        add(m, "unanimous", "unanimous")
    return found


def printed_votes(minutes: str) -> Counter:
    """Vote counts, failed motions and abstentions the minutes print with a motion."""
    minutes = normalise(minutes)
    out: Counter = Counter()
    for m in RESULT_RE.finditer(minutes):
        out.update(f"{v.group(1)}-{v.group(2)}" for v in VOTE_RE.finditer(m.group(0)))
    out["failed"] = len(FAILED_RE.findall(minutes))
    out["abstained"] = len(ABSTAIN_RE.findall(minutes))
    return +out


def missing_votes(minutes: str, book_text: str) -> list[dict]:
    """Votes printed in the minutes that the Minutes Book entry does not state."""
    book_text = normalise(book_text)
    stated = Counter(f"{m.group(1)}-{m.group(2)}" for m in VOTE_RE.finditer(book_text))
    stated["failed"] = len(FAILED_RE.findall(book_text))
    stated["abstained"] = len(ABSTAIN_RE.findall(book_text))
    return [{"category": "vote_missing", "value": value, "stated": value,
             "context": f"printed {n} time(s) in the minutes, stated {stated[value]} time(s)"}
            for value, n in printed_votes(minutes).items() if stated[value] < n]


class Source:
    def __init__(self, text: str, minutes: str | None = None):
        # A vote is what the minutes say it is, so the agenda and packet do not count for it.
        self.unanimous = {"unanimous"} if UNANIMOUS_RE.search(text if minutes is None else minutes) else set()
        text = normalise(text)
        self.money = {money_value(m) for m in MONEY_RE.finditer(text)}
        # Bare table amounts only: "$3.30 million", "3.30 million" and "1.50%" are not 3.30 or 1.50 dollars.
        bare = SCALED_RE.sub(" ", PERCENT_RE.sub(" ", MONEY_RE.sub(" ", text)))
        self.table = {canon(dec(n)) for n in NUMBER_RE.findall(bare) if "," in n or re.search(r"\.\d\d$", n)}
        self.percent = {canon(dec(m.group(1))) for m in PERCENT_RE.finditer(text)}
        self.resolution = {f"{m.group(1).lower()} {int(m.group(2))}-{int(m.group(3))}" for m in RES_RE.finditer(text)}
        # "Resolutions No. 2019-01 and 2019-02" names the second one without the word.
        self.pairs = {f"{int(m.group(1))}-{int(m.group(2))}" for m in RES_ANY_RE.finditer(text) if len(m.group(1)) == 4}
        self.dates: set[tuple] = set()
        for kind, rx in DATE_RES:
            self.dates.update(date_parts(kind, m.groups()) for m in rx.finditer(text))
        self.vote = {f"{m.group(1)}-{m.group(2)}" for m in VOTE_RE.finditer(text)}
        self.number = {canon(dec(n)) for n in NUMBER_RE.findall(text)}

    def has(self, claim: dict, meeting_date: str) -> bool:
        cat, value = claim["category"], claim["value"]
        if cat == "money":
            # A scaled amount may be written out in full in a table, and the reverse.
            return value in self.money or value in self.table
        if cat == "resolution":
            return value in self.resolution or value.split(" ", 1)[1] in self.pairs
        if cat == "date":
            y, mo, d = value.split("-")
            if y == "????":
                return any(sm == int(mo) and sd == int(d) for _, sm, sd in self.dates) or meeting_date[5:] == f"{mo}-{d}"
            return value == meeting_date or (int(y), int(mo), int(d)) in self.dates
        return value in getattr(self, cat)


def misses(summary: str, source: str, meeting_date: str) -> list[dict]:
    src = source if isinstance(source, Source) else Source(source)
    return [c for c in claims(summary) if not src.has(c, meeting_date)]


# ---------------------------------------------------------------- archive

def read(rel: str) -> str:
    path = ROOT / rel
    return path.read_text(encoding="utf-8", errors="replace") if rel and path.is_file() else ""


def source_text(meeting: dict) -> str:
    docs = meeting.get("documents") or {}
    return "\n\n".join(read((docs.get(k) or {}).get("text_path") or "") for k in ("minutes", "agenda", "packet"))


def minutes_source(meeting: dict) -> str:
    return read((((meeting.get("documents") or {}).get("minutes")) or {}).get("text_path") or "")


def pdf_text(meeting: dict) -> str | None:
    out = []
    for doc in (meeting.get("documents") or {}).values():
        path = ROOT / ((doc or {}).get("path") or "")
        if path.suffix.lower() != ".pdf" or not path.is_file():
            continue
        run = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, check=True)
        out.append(run.stdout.decode("utf-8", errors="replace"))
    return "\n\n".join(out) if out else None


def book_entry(meeting: dict) -> dict | None:
    from book import summarize_meeting
    if meeting.get("body", "bocc") != "bocc" or not (meeting.get("documents") or {}).get("minutes"):
        return None
    entry = summarize_meeting(meeting)
    return entry if entry.get("has_minutes") else None


def surfaces(meeting: dict, book: dict | None = None) -> dict[str, str]:
    out = {}
    summary = meeting.get("summary") or {}
    if summary.get("long_path"):
        # The heading is the meeting's own title and date, checked as metadata here.
        out["file"] = read(summary["long_path"])
    if summary.get("short"):
        out["short"] = summary["short"]
    book = book or book_entry(meeting)
    if book:
        out["book"] = "\n".join([book["opening"], book["gist"], *book["bullets"], *book["paragraphs"], *book["resolutions"]])
    return out


def load_allowlist(path: Path = ALLOWLIST) -> dict[tuple, str]:
    if not path.is_file():
        return {}
    entries = json.loads(path.read_text(encoding="utf-8"))["entries"]
    for e in entries:
        if not str(e.get("reason", "")).strip():
            raise SystemExit(f"allowlist entry without a reason: {e}")
    return {(e["meeting"], e["category"], e["value"]): e["reason"] for e in entries}


def check(meetings: list[dict], allow: dict, *, pdf: bool = False) -> dict:
    report = {"meetings": 0, "claims": {}, "misses": [], "allowed": [], "pdf_only": [], "unused_allowlist": []}
    used = set()

    def settle(item: dict) -> None:
        key = (item["meeting"], item["category"], item["value"])
        if key in allow:
            used.add(key)
            report["allowed"].append({**item, "reason": allow[key]})
        else:
            report["misses"].append(item)

    for meeting in meetings:
        book = book_entry(meeting)
        texts = surfaces(meeting, book)
        if not texts:
            continue
        report["meetings"] += 1
        minutes = minutes_source(meeting)
        source = Source(source_text(meeting), minutes)
        if book:
            unsure = [{"category": "vote_unsure", "value": x, "stated": x, "context": "not tied to one motion"} for x in book["unsure"]]
            for x in missing_votes(minutes, "\n".join(book["paragraphs"])) + unsure:
                settle({"meeting": meeting["id"], "surface": "book", **x})
        second = None
        if pdf:
            raw = pdf_text(meeting)
            second = Source(raw) if raw is not None else None
        for surface, text in texts.items():
            for claim in claims(text):
                report["claims"][claim["category"]] = report["claims"].get(claim["category"], 0) + 1
                item = {"meeting": meeting["id"], "surface": surface, **claim}
                if not source.has(claim, meeting["date"]):
                    settle(item)
                elif second is not None and not second.has(claim, meeting["date"]):
                    report["pdf_only"].append(item)
    report["unused_allowlist"] = [list(k) for k in allow if k not in used]
    return report


def exit_status(report: dict) -> int:
    """A claim that is missing from the official PDF fails like one that is missing from text/."""
    return 1 if report["misses"] or report["pdf_only"] else 0


def readable(report: dict) -> str:
    lines = [f"meetings checked: {report['meetings']}",
             "claims: " + ", ".join(f"{k} {v}" for k, v in sorted(report["claims"].items())),
             f"unexplained misses: {len(report['misses'])}   allowlisted: {len(report['allowed'])}"
             f"   not found in a fresh PDF reading: {len(report['pdf_only'])}"]
    for title, key in (("MISS", "misses"), ("PDF", "pdf_only")):
        for m in report[key]:
            lines.append(f"{title} {m['meeting']} [{m['surface']}] {m['category']} {m['stated']!r}: {m['context']}")
    for key in report["unused_allowlist"]:
        lines.append(f"UNUSED allowlist entry: {key}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--pdf", action="store_true", help="also look for each claim in a fresh pdftotext reading")
    parser.add_argument("--json", type=Path, help="write the full report here")
    parser.add_argument("--since", default="0000-00-00")
    args = parser.parse_args()
    if args.pdf and not shutil.which("pdftotext"):
        raise SystemExit("--pdf needs pdftotext (poppler)")
    from common import load_meetings
    meetings = [m for m in load_meetings().get("meetings") or [] if m.get("date", "") >= args.since]
    report = check(meetings, load_allowlist(), pdf=args.pdf)
    if args.json:
        args.json.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(readable(report))
    sys.exit(exit_status(report))


if __name__ == "__main__":
    main()
