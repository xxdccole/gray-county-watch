#!/usr/bin/env python3
"""Draft short (social) and long summaries from extracted meeting text.

Each summary records the SHA-256 of the documents it was written from. When those
documents change, the summary is regenerated. If the file on disk is not exactly
what this script last wrote (someone edited it), it is archived as DATE-vN.md first.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, SUMMARIES, load_meetings, long_date, rel_posix, save_meetings, write_if_changed  # noqa: E402
from minutes_text import money, sentences, strip_labels, unwrap_pdf  # noqa: E402


def pretty_date(day: str) -> str:
    return long_date(day)



CLOCK = r"(\d{1,2}:\d{2})(?:\s*([ap]\.m\.))?"
SLOT_RE = re.compile(rf"^\s*{CLOCK}(?:\s*[–—-]\s*{CLOCK})?\s*(?:[–—-]\s*)?(.*)$")
ROUTINE_RE = re.compile(r"^(commissioners convene|appointments|public comments|read and approve|sign |break for lunch|meeting adjourns)", re.I)


def agenda_slots(text: str) -> list[tuple[str, str]]:
    """(time, item) for each filled slot, keeping a range such as 9:00–9:15 a.m. whole."""
    slots: list[list[str]] = []
    open_slot = False
    for raw in text.splitlines():
        if not raw.strip():
            open_slot = False
            continue
        m = SLOT_RE.match(raw)
        if m:
            t1, ap1, t2, ap2, item = m.groups()
            when = t1 + (f" {ap1}" if ap1 and not (t2 and ap1 == ap2) else "")
            if t2:
                when += f"–{t2}" + (f" {ap2}" if ap2 else "")
            slots.append([when, re.sub(r"\s+", " ", item).strip(" –—-:")])
            open_slot = bool(slots[-1][1]) and not ROUTINE_RE.match(slots[-1][1])
        elif open_slot and raw[:1] in " \t":  # wrapped appointment line
            slots[-1][1] += " " + re.sub(r"\s+", " ", raw).strip()
    return [(w, i) for w, i in slots if i]


def body_phrase(meeting: dict) -> str:
    if meeting.get("body") == "pz":
        return "the Gray County Planning and Zoning Committee"
    return "the Gray County Board of County Commissioners"


def is_fragment(line: str) -> bool:
    s = line.strip()
    if len(s) < 28:
        return True
    if re.match(r"^(#?\d+\w{0,3};|and |or |the motion carried)\b", s, re.I):
        return True
    if re.search(r"\b(in the|on a tract in the|for a|of the|from the)$", s, re.I):
        return True
    return False


def complete(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if text and text[-1] not in ".!?":
        text += "."
    return text


def merge_motion_sentences(sents: list[str]) -> list[str]:
    """Join 'X moved to …' with a following second/carried/payment sentence."""
    out: list[str] = []
    i = 0
    follow = re.compile(r"^(?:[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s+seconded|The motion carried|Payment will|The bid is on file)", re.I)
    while i < len(sents):
        cur = sents[i].rstrip()
        if re.search(r"\bmoved to\b|\bmoved that\b", cur, re.I):
            j = i + 1
            while j < len(sents) and follow.match(sents[j]) and len(cur) < 520:
                add = sents[j].rstrip()
                if not cur.endswith("."):
                    cur += "."
                cur = cur + " " + add
                j += 1
            out.append(complete(cur))
            i = j
            continue
        out.append(sents[i])
        i += 1
    return out


ACTION_RE = re.compile(
    r"\b(moved to|moved that|motion carried|was approved|were approved|"
    r"accepted the bid|public hearing|building permits?|adopt(?:ed)? resolution|"
    r"adopt(?:ed)? ordinance|signed the agreement|sign the agreement|"
    r"conditional use|approved the|denied the)\b",
    re.I,
)
NOTABLE_RE = re.compile(
    r"\b(Invenergy|Thresher Wind|NextEra|solar project|wind farm|wind project|"
    r"battery energy storage|conditional use permit|\bCUP\b|mill levy|"
    r"budget hearing|decommissioning|easement)\b",
    re.I,
)


def action_items(text: str) -> list[str]:
    items: list[str] = []
    for sent in merge_motion_sentences(sentences(text)):
        if ACTION_RE.search(sent) or NOTABLE_RE.search(sent):
            if is_fragment(sent):
                continue
            line = complete(sent)
            if len(line) > 480:
                # Prefer a clean cut at a sentence or clause
                cut = line[:477]
                if " " in cut:
                    cut = cut.rsplit(" ", 1)[0]
                line = cut.rstrip(",;: ") + "…"
            items.append(line)
    seen = set()
    out = []
    for line in items:
        key = line.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(line)
    return out


def opening_sentence(meeting: dict, text: str) -> str:
    body = body_phrase(meeting)
    for sent in sentences(text):
        if re.search(r"\bmet in (regular|special|adjourned) session\b", sent, re.I):
            # Drop a trailing 'X were also present.' clause if it makes this huge,
            # but keep the commissioners / clerk attendance when it is part of the same sentence.
            return complete(sent)
    return f"On {pretty_date(meeting['date'])}, {body} met in Cimarron."


def pick_highlights(actions: list[str], limit: int = 3) -> list[str]:
    ranked = []
    for item in actions:
        score = 0
        if NOTABLE_RE.search(item):
            score += 5
        if re.search(r"\b(resolution|ordinance|public hearing|conditional use|budget|agreement)\b", item, re.I):
            score += 3
        if re.search(r"\b(moved to|were approved|was approved|accepted the bid)\b", item, re.I):
            score += 1
        if re.search(r"\bbuilding permits?\b", item, re.I):
            score += 1
        # Routine warrants / payroll are weak highlights
        if re.search(r"\b(warrants were presented|payroll by direct)\b", item, re.I):
            score -= 3
        ranked.append((score, item))
    ranked.sort(key=lambda x: -x[0])
    picked = [it for sc, it in ranked if sc > 0][:limit]
    if not picked:
        picked = [it for _, it in ranked[:limit]]
    # Restore chronological order
    order = {item: i for i, item in enumerate(actions)}
    picked.sort(key=lambda it: order.get(it, 0))
    return picked


def draft(meeting: dict, text: str) -> tuple[str, str]:
    day = meeting["date"]
    body = body_phrase(meeting)
    text = strip_labels(text)
    text_u = unwrap_pdf(text)
    actions = action_items(text_u)
    amounts = money(text_u)
    opening = opening_sentence(meeting, text_u)
    highlights = pick_highlights(actions, 3)
    slots = agenda_slots(agenda_text(meeting))
    agenda_items = [f"{when} {item}" for when, item in slots if not ROUTINE_RE.match(item)]
    comments = next((when for when, item in slots if item.lower().startswith("public comments")), None)

    has_minutes = "=== Minutes ===" in (text or "") or bool(((meeting.get("documents") or {}).get("minutes") or {}).get("sha256"))
    if has_minutes or actions:
        parts = [opening]
        for h in highlights:
            if h.lower() not in opening.lower() and h.lower() not in " ".join(parts).lower():
                parts.append(h)
        short = " ".join(parts)
    elif slots:
        bits = [f"public comments {comments}"] if comments else []
        bits += agenda_items[:6]
        short = f"The agenda for the {pretty_date(day)} meeting of {body} lists: {'; '.join(bits)}."
    else:
        short = opening
    if len(short) > 650:
        # Keep whole sentences rather than cutting a highlight in half.
        kept = []
        total = 0
        for sent in sentences(short):
            add = (1 if kept else 0) + len(sent)
            if kept and total + add > 650:
                break
            kept.append(sent)
            total += add
        short = " ".join(kept) if kept else short[:647].rsplit(" ", 1)[0].rstrip(",;: ") + "…"

    long_lines = [
        f"# {meeting.get('title') or 'Meeting'} — {day}",
        "",
        opening,
        "",
    ]
    if highlights and has_minutes:
        extra = [h for h in highlights if h.lower() not in opening.lower()]
        if extra:
            long_lines.append(" ".join(extra))
            long_lines.append("")
    if actions:
        long_lines.append("## Actions recorded")
        long_lines.append("")
        for item in actions[:24]:
            long_lines.append(f"- {item}")
        long_lines.append("")
    elif agenda_items and not has_minutes:
        long_lines.append("## On the agenda")
        long_lines.append("")
        if comments:
            long_lines.append(f"- Public comments {comments}")
        for item in agenda_items[:16]:
            long_lines.append(f"- {item}")
        long_lines.append("")
    if amounts and has_minutes:
        long_lines.append("## Amounts mentioned")
        long_lines.append("")
        long_lines.append(", ".join(amounts[:25]))
        long_lines.append("")
    long_lines.append("_Drafted from the official document text. Read the source PDF for the official record._")
    long_lines.append("")
    return short, "\n".join(long_lines)




def agenda_text(meeting: dict) -> str:
    rel = ((meeting.get("documents") or {}).get("agenda") or {}).get("text_path")
    path = ROOT / rel if rel else None
    return path.read_text(encoding="utf-8", errors="replace") if path and path.exists() else ""


def source_hashes(meeting: dict) -> dict:
    return {k: d["sha256"] for k, d in sorted((meeting.get("documents") or {}).items()) if (d or {}).get("sha256")}


def sha(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def archive_if_edited(dest: Path, summary: dict) -> None:
    """Keep a copy of a summary that a person (or another tool) has edited."""
    if not dest.exists() or sha(dest.read_bytes()) == summary.get("file_sha256"):
        return
    n = 1
    while dest.with_name(f"{dest.stem}-v{n}.md").exists():
        n += 1
    dest.with_name(f"{dest.stem}-v{n}.md").write_bytes(dest.read_bytes())
    print(f"kept edited summary as {dest.stem}-v{n}.md")


def text_for(meeting: dict) -> str:
    docs = meeting.get("documents") or {}
    chunks = []
    for key in ("minutes", "agenda", "packet"):
        doc = docs.get(key) or {}
        rel = doc.get("text_path")
        if not rel:
            continue
        path = ROOT / rel
        if path.exists():
            label = key.title()
            chunks.append(f"=== {label} ===\n" + path.read_text(encoding="utf-8", errors="replace"))
    return "\n\n".join(chunks)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--since", default="2018-01-01")
    parser.add_argument("--until", default="2099-12-31")
    parser.add_argument("--only-body")
    args = parser.parse_args()
    bundle = load_meetings()
    written = skipped = 0
    for meeting in bundle.get("meetings") or []:
        day = meeting.get("date") or ""
        if day < args.since or day > args.until:
            continue
        if args.only_body and meeting.get("body") != args.only_body:
            continue
        dest = SUMMARIES / day[:4] / f"{day}.md"
        if meeting.get("body") == "pz":
            dest = SUMMARIES / "pz" / day[:4] / f"{day}.md"
        summary = meeting.get("summary") or {}
        sources = source_hashes(meeting)
        if dest.exists() and summary.get("sources") == sources and not args.overwrite:
            skipped += 1
            continue
        raw = text_for(meeting)
        if not raw.strip():
            continue
        short, long = draft(meeting, raw)
        data = long.encode("utf-8")
        if not (dest.exists() and sha(dest.read_bytes()) == sha(data)):
            archive_if_edited(dest, summary)
            write_if_changed(dest, data)
        meeting["summary"] = {
            "short": short,
            "long_path": rel_posix(dest),
            "path": rel_posix(dest),
            "generated": True,
            "sources": sources,
            "file_sha256": sha(data),
        }
        written += 1
    save_meetings(bundle)
    print(f"wrote={written} skipped_existing={skipped}")


if __name__ == "__main__":
    main()
