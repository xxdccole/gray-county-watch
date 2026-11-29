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


def unwrap_pdf(text: str) -> str:
    lines = [ln.rstrip() for ln in text.replace("\r", "").splitlines()]
    out: list[str] = []
    for line in lines:
        s = re.sub(r"[ \t]+", " ", line).strip()
        if not s:
            if out and out[-1] != "":
                out.append("")
            continue
        if out and out[-1]:
            prev = out[-1]
            if prev.endswith("-") and s[:1].islower():
                out[-1] = prev[:-1] + s
                continue
            if (not re.search(r"[.!?:;]$", prev)) and (
                s[:1].islower()
                or s[:1].isdigit()
                or s.startswith(("and ", "or ", "the ", "were ", "was ", "to ", "#", "$"))
            ):
                out[-1] = prev + " " + s
                continue
        out.append(s)
    return "\n".join(out)


def sentences(text: str) -> list[str]:
    cleaned = re.sub(r"[ \t]+", " ", text)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9#])", cleaned)
    return [p.strip() for p in parts if p.strip()]


def money(text: str) -> list[str]:
    found = re.findall(r"\$[\d,]+(?:\.\d{2})?", text)
    uniq = []
    for a in found:
        if a not in uniq:
            uniq.append(a)
    return uniq


def is_fragment(line: str) -> bool:
    if len(line) < 40:
        return True
    if re.match(r"^(#?\d+\w{0,3};|and |or |the motion carried)\b", line, re.I):
        return True
    return False


def action_lines(text: str) -> list[str]:
    lines = []
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if not line:
            continue
        if re.search(
            r"\b(moved to|motion carried|was approved|were approved|accepted the bid|public hearing|building permits?)\b",
            line,
            re.I,
        ):
            if len(line) > 420:
                line = line[:417] + "..."
            if not is_fragment(line):
                lines.append(line)
    seen = set()
    out = []
    for line in lines:
        key = line.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(line)
    return out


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


def draft(meeting: dict, text: str) -> tuple[str, str]:
    day = meeting["date"]
    body = body_phrase(meeting)
    text = re.sub(r"^===\s*[A-Za-z ]+\s*===\s*", "", text, flags=re.M)
    text_u = unwrap_pdf(text)
    actions = action_lines(text_u)
    amounts = money(text_u)
    opening = ""
    for sent in sentences(text_u):
        if re.search(r"\bmet in (regular|special|adjourned) session\b", sent, re.I):
            opening = sent
            if not opening.endswith("."):
                opening += "."
            break
    highlight = ""
    for item in actions:
        if re.search(r"\b(building permit|accepted the bid|moved to|public hearing|approved)\b", item, re.I):
            highlight = item
            break
    slots = agenda_slots(agenda_text(meeting))
    agenda_items = [f"{when} {item}" for when, item in slots if not ROUTINE_RE.match(item)]
    comments = next((when for when, item in slots if item.lower().startswith("public comments")), None)
    if opening:
        short = opening
        if highlight and highlight.lower() not in opening.lower():
            extra = highlight
            if len(short) + len(extra) < 480:
                short = short + " " + extra
    elif highlight:
        short = f"On {pretty_date(day)}, {body} met in Cimarron. {highlight}"
    elif slots:
        parts = [f"public comments {comments}"] if comments else []
        parts += agenda_items[:6]
        short = f"The agenda for the {pretty_date(day)} meeting of {body} lists: {'; '.join(parts)}."
    else:
        short = f"On {pretty_date(day)}, {body} met in Cimarron."
    if len(short) > 500:
        short = short[:497] + "..."

    long_lines = [
        f"# {meeting.get('title') or 'Meeting'} — {day}",
        "",
        short,
        "",
    ]
    if actions:
        long_lines.append("## Actions recorded")
        long_lines.append("")
        for item in actions[:20]:
            long_lines.append(f"- {item}")
        long_lines.append("")
    if amounts:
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
