"""Find development tax topics in the held archive. Return links, never excerpts or verdicts."""
from __future__ import annotations

import re

from common import ROOT, meeting_page_path
from minutes_text import strip_labels

# A specific financing tool is useful even if the discussion ended in a denial.
# "Pilot" alone often means a person flying an aircraft or a trial program.
INSTRUMENTS = {
    "Industrial revenue bonds": re.compile(r"\b(?:industrial revenue bonds?|IRBs?)\b", re.I),
    "Tax increment financing": re.compile(r"\b(?:tax[ -]increment financ(?:e|ing)|TIF)\b", re.I),
    "Housing incentive district": re.compile(r"\b(?:(?:rural|reinvestment) housing incentive districts?|RHIDs?)\b", re.I),
    "PILOT": re.compile(r"\b(?:payments? in lieu of (?:property |ad valorem )?tax(?:es)?|"
                        r"PILOT (?:agreements?|payments?))\b", re.I),
}
PROJECT = re.compile(
    r"\b(?:solar|wind ?(?:farms?|energy|projects?|repower|turbines?)|energy storage|BESS|"
    r"NextEra|Invenergy|Thresher Wind|transmission lines?|data centers?|development projects?|"
    r"developers?|economic development|manufacturing (?:plants?|facilit(?:y|ies)))\b", re.I
)
PROPERTY_TAX = re.compile(r"\b(?:property[ -]tax(?:es)?|ad valorem|tax rolls?|assessed value|taxable valuation)\b", re.I)
CONTRIBUTION = re.compile(
    r"\b(?:county contribution|contribution(?:, [^.]{1,80})? agreements?)\b", re.I
)


def _tags(text: str) -> list[str]:
    # Do not pair a routine tax report with a project mentioned elsewhere in the meeting.
    tags = set()
    for block in re.split(r"\n\s*\n", strip_labels(text)):
        paragraph = " ".join(block.split())
        tags.update(label for label, pattern in INSTRUMENTS.items() if pattern.search(paragraph))
        if PROJECT.search(paragraph):
            if CONTRIBUTION.search(paragraph):
                tags.add("Contribution")
            if PROPERTY_TAX.search(paragraph):
                tags.add("Property tax")
    return sorted(tags)


def tax_meetings(meetings: list[dict], today: str) -> list[dict]:
    """One entry per held meeting. Use the agenda only when minutes are unavailable."""
    rows = []
    for meeting in meetings:
        day = meeting.get("date")
        status = meeting.get("status")
        if not day or day > today or status not in (None, "held"):
            continue
        for kind in ("minutes", "agenda"):
            doc = (meeting.get("documents") or {}).get(kind) or {}
            pdf, source = doc.get("path"), doc.get("text_path")
            if not pdf or not source or not (ROOT / pdf).is_file() or not (ROOT / source).is_file():
                continue
            text = (ROOT / source).read_text(encoding="utf-8", errors="replace")
            if not text.strip():
                continue
            tags = _tags(text)
            if tags:
                rows.append({
                    "date": day,
                    "meeting_path": meeting_page_path(meeting).removesuffix("index.html"),
                    "document_path": pdf,
                    "kind": kind,
                    "tags": tags,
                })
            break
    return sorted(rows, key=lambda row: (row["date"], row["meeting_path"]), reverse=True)
