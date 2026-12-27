#!/usr/bin/env python3
"""Shared helpers for unwrapping and scanning official minutes text."""
from __future__ import annotations

import re

SECTION_QTR = r"(?:NW|NE|SW|SE)\s*1/4"
CONT_START = re.compile(
    rf"^(?:and |or |the |were |was |to |for |of |in |on |at |from |with |by |as |"
    rf"#|\$|\d|{SECTION_QTR}|Sec\.? |Twp\.? |Rng\.? |Range |Resolution|Ordinance|"
    rf"Article |County |Road |Bridge )",
    re.I,
)
END_OPEN = re.compile(
    r"(?:,|;|:|—|-|the|and|or|of|in|for|to|a|an|No\.|Nos\.|Sec\.|Twp\.|Rng\.)$",
    re.I,
)
ABBREV = re.compile(
    r"""
    (?:
        \b(?:No|Nos|Sec|Twp|Rng|vs|Mr|Mrs|Ms|Dr|Jr|Sr|Inc|LLC|Ltd|St|Rd|Co|
             Dept|Gen|Supt|Ave|Blvd|Capt|Gov|Hon|Rev|Sgt)
        |
        \b[A-Z]
        |
        \d
        |
        [ap]\.?m
    )\.$
    """,
    re.I | re.X,
)
LABEL = re.compile(r"^===\s*[A-Za-z ]+\s*===\s*", re.M)


def strip_labels(text: str) -> str:
    return LABEL.sub("", text)


def unwrap_pdf(text: str) -> str:
    """Join hard-wrapped PDF lines into readable paragraphs."""
    lines = [ln.rstrip() for ln in text.replace("\r", "").splitlines()]
    out: list[str] = []
    pending_blank = False
    for line in lines:
        s = re.sub(r"[ \t]+", " ", line).strip()
        if not s:
            pending_blank = True
            continue
        # Skip signature/attestation blocks
        if re.match(r"^(_{6,}|Chairman|Attest:|County Clerk)$", s, re.I):
            pending_blank = True
            continue
        if out and out[-1]:
            prev = out[-1]
            join_across_blank = pending_blank and (
                END_OPEN.search(prev) or (not re.search(r"[.!?]$", prev) and CONT_START.match(s))
            )
            join_same = (not pending_blank) and (
                (prev.endswith("-") and (s[:1].islower() or s[:1].isdigit()))
                or END_OPEN.search(prev)
                or (
                    (not re.search(r"[.!?:]$", prev))
                    and (s[:1].islower() or s[:1].isdigit() or CONT_START.match(s))
                )
            )
            # Fund-table amounts should not swallow the next paragraph.
            if (join_same or join_across_blank) and re.search(r"\$?[\d,]+(?:\.\d{2})$", prev) and re.match(r"^[A-Z][a-z]+", s):
                join_same = join_across_blank = False
            if join_same or join_across_blank:
                if prev.endswith("-") and s[:1].isdigit():
                    # A hyphen before a number is part of it (Resolution No 2026-\n11): keep it.
                    out[-1] = prev + (" " if prev.endswith(" -") else "") + s
                elif prev.endswith("-") and s[:1].islower():
                    out[-1] = prev[:-1] + s
                else:
                    out[-1] = prev + " " + s
                pending_blank = False
                continue
        if pending_blank and out and out[-1] != "":
            out.append("")
        pending_blank = False
        out.append(s)
    return "\n".join(out)


def sentences(text: str) -> list[str]:
    cleaned = re.sub(r"[ \t]+", " ", text)
    cleaned = re.sub(r"\n{2,}", "\n\n", cleaned)
    parts: list[str] = []
    buf: list[str] = []
    for i, ch in enumerate(cleaned):
        buf.append(ch)
        if ch in ".!?" and i + 1 < len(cleaned):
            nxt = cleaned[i + 1]
            if nxt in " \n" or nxt == '"':
                cand = "".join(buf).strip()
                if not ABBREV.search(cand):
                    # Require the next sentence to start like a sentence
                    rest = cleaned[i + 1 :].lstrip(" \n\"'")
                    if not rest or rest[:1].isupper() or rest[:1].isdigit() or rest.startswith("#"):
                        parts.append(cand)
                        buf = []
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return [re.sub(r"\s+", " ", p).strip() for p in parts if p.strip()]


def money(text: str) -> list[str]:
    found = re.findall(r"\$[\d,]+(?:\.\d{2}|\.\d(?!\d))?(?:\s+(?:thousand|million|billion)\b)?", text)
    uniq: list[str] = []
    for a in found:
        if a not in uniq:
            uniq.append(a)
    return uniq
