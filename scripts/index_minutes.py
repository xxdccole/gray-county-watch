#!/usr/bin/env python3
"""Build topic and resolution/vote indexes from official minutes text."""
from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, load_meetings  # noqa: E402
from minutes_text import sentences, strip_labels, unwrap_pdf  # noqa: E402

# Patterns are applied to unwrapped minutes (or agenda if no minutes).
# Empty-hit topics are omitted from the published pages.
TOPICS: list[dict] = [
    {
        "id": "wind-energy",
        "label": "Wind energy",
        "blurb": "Wind projects and related developers, including Invenergy, Thresher Wind, and NextEra.",
        "patterns": [
            r"\bInvenergy\b",
            r"\bThresher Wind\b",
            r"\bThresher Wind Energy\b",
            r"\bThresher windfarm\b",
            r"\bNextEra\b",
            r"\bwind (?:farm|energy|project|turbine|development|facility)s?\b",
            r"\bmeteorological tower\b",
            r"\bMET tower\b",
        ],
    },
    {
        "id": "solar-energy",
        "label": "Solar energy and storage",
        "blurb": "Solar projects and battery energy storage.",
        "patterns": [
            r"\bsolar\b",
            r"\bphotovoltaic\b",
            r"\bbattery energy storage\b",
            r"\bBESS\b",
        ],
    },
    {
        "id": "energy-projects",
        "label": "Energy projects (other)",
        "blurb": "Other energy-related items that are not only a wind or solar mention.",
        "patterns": [
            r"\boil and gas\b",
            r"\btransmission (?:line|corridor|easement)\b",
            r"\belectric (?:cooperative|utility|line)\b",
            r"\bpipeline\b",
            r"\bSunflower Electric\b",
            r"\bPioneer Electric\b",
        ],
    },
    {
        "id": "conditional-use",
        "label": "Conditional use permits",
        "blurb": "Conditional use permits (CUPs) and related hearings.",
        "patterns": [r"\bconditional use permits?\b", r"\bCUPs?\b"],
    },
    {
        "id": "roads-bridges",
        "label": "Roads and bridges",
        "blurb": "Road and bridge work, paving, culverts, and related bids — not routine fund warrants alone.",
        "patterns": [
            r"\b(crack seal|chip seal|asphalt|overlay|culvert|bridge repair|bridge replacement|"
            r"road repair|road project|road construction|gravel haul|milling and overlay|"
            r"paving bid|county roads?)\b",
            r"\bB&H Paving\b",
        ],
    },
    {
        "id": "budget-levy",
        "label": "Budget and mill levy",
        "blurb": "Budget hearings, adoption, publication, and levy or RNR discussion.",
        "patterns": [
            r"\bbudget hearing\b",
            r"\badopt(?:ed|ing)? the (?:county )?budget\b",
            r"\bproposed budget\b",
            r"\bbudget work session\b",
            r"\bpublication of (?:the )?budget\b",
            r"\bmill (?:lev(?:y|ies)|rate)\b",
            r"\bthe levy\b",
            r"\bunder the RNR\b",
            r"\brevenue neutral\b",
        ],
    },
    {
        "id": "kora",
        "label": "KORA and open records",
        "blurb": "Kansas Open Records Act and open-records requests.",
        "patterns": [
            r"\bKORA\b",
            r"\bKansas Open Records\b",
            r"\bopen records? (?:act|request|requests)\b",
            r"\bKOMA\b",
            r"\bKansas Open Meetings\b",
        ],
    },
    {
        "id": "zoning",
        "label": "Zoning and planning",
        "blurb": "Zoning regulations, planning and zoning business, and related hearings.",
        "patterns": [
            r"\bzoning (?:regulation|regulations|amendment|hearing|board|change|district)\b",
            r"\bplanning and zoning\b",
            r"\bPlanning & Zoning\b",
            r"\brezoning\b",
            r"\bcomprehensive plan\b",
        ],
    },
    {
        "id": "easements",
        "label": "Easements",
        "blurb": "Utility, road, and other easements.",
        "patterns": [r"\beasements?\b"],
    },
    {
        "id": "personnel",
        "label": "Personnel",
        "blurb": "Hiring, appointments, resignations, pay, and job descriptions recorded in the minutes.",
        "patterns": [
            r"\b(hired|hiring|resign(?:ed|ation)|appointment of|appointed as|"
            r"job description|pay increase|wage increase|raise in (?:pay|wages)|"
            r"new employee)\b",
        ],
    },
    {
        "id": "resolutions",
        "label": "Resolutions",
        "blurb": "County resolutions adopted or considered.",
        "patterns": [r"\bResolution(?:\s+(?:No\.?|#|Number))?\s*\d{4}[-–]\d{1,3}\b"],
    },
    {
        "id": "ordinances",
        "label": "Ordinances",
        "blurb": "County ordinances adopted or considered.",
        "patterns": [r"\bOrdinance(?:\s+(?:No\.?|#|Number))?\s*[\d-]+\b"],
    },
    {
        "id": "contracts",
        "label": "Contracts and agreements",
        "blurb": "Contracts, agreements, and accepted bids recorded in the minutes.",
        "patterns": [
            r"\bsign(?:ed)? the (?:agreement|contract)\b",
            r"\b(engineering|contribution|decommissioning|road maintenance) agreement\b",
            r"\baccepted the bid\b",
            r"\bapprove(?:d)? the (?:bid|contract|agreement)\b",
        ],
    },
    {
        "id": "building-permits",
        "label": "Building permits",
        "blurb": "Building permits approved or discussed.",
        "patterns": [r"\bbuilding permits?\b"],
    },
    {
        "id": "tax-abatements",
        "label": "Tax abatements",
        "blurb": "Tax abatements recorded in the minutes.",
        "patterns": [r"\babatements?\b"],
    },
    {
        "id": "emergency-services",
        "label": "Fire, EMS, and emergency services",
        "blurb": "Rural fire, EMS, ambulance, and emergency protocols.",
        "patterns": [
            r"\brural fire (?:board|budget|unit|department|truck|chief)\b",
            r"\bEMS (?:class|department|service|calls?|unit|protocol)\b",
            r"\bambulance (?:service|district|unit|bid|special equipment|fund)\b",
            r"\bsevere weather protocol\b",
            r"\bemergency management\b",
        ],
    },
    {
        "id": "landfill",
        "label": "Landfill and solid waste",
        "blurb": "Landfill operations, fees, and equipment.",
        "patterns": [r"\blandfill\b", r"\bsolid waste\b"],
    },
    {
        "id": "fairgrounds",
        "label": "Fair and fairgrounds",
        "blurb": "Fair board business and fairgrounds facilities.",
        "patterns": [r"\bfair board\b", r"\bfairgrounds\b", r"\bcounty fair\b"],
    },
]

RES_RE = re.compile(
    r"\b(Resolution|Ordinance)\s+(?:No\.?|#|Number)?\s*(\d{4}[-–]\d{1,3}|\d{1,4}[-–]\d{1,3})",
    re.I,
)
# Title-ish words after the number
RES_TITLE_RE = re.compile(
    r"\b(Resolution|Ordinance)\s+(?:No\.?|#|Number)?\s*(\d{4}[-–]\d{1,3}|\d{1,4}[-–]\d{1,3})\s*"
    r"[,:]?\s*(?:a\s+)?(?:Resolution|Ordinance)?\s*(?:to |for |authorizing |establishing |approving |amending |waiving )?"
    r"([A-Z][^.]{8,180})?",
    re.I,
)
VOTE_RE = re.compile(
    r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+moved to\s+(.{10,240}?)\.\s+"
    r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+seconded(?: the motion)?\.?\s*"
    r"(The motion (?:carried|failed|died)[^.]*)?",
    re.I,
)



def strip_warrants(text: str) -> str:
    """Drop the routine warrants/payroll table so fund names are not topics."""
    return re.sub(
        r"Warrants were presented and allowed as follows:.*?(?:Payments by funds were:)?"
        r"(?:\s+[A-Z][A-Za-z0-9&#'./& -]{0,40}?\s+\$?[\d,]+\.\d{2})+",
        "Warrants were presented and allowed.",
        text,
        count=1,
        flags=re.I | re.S,
    )


def meeting_text(meeting: dict) -> tuple[str, str]:
    """Return (unwrapped text, source kind). Prefer minutes."""
    docs = meeting.get("documents") or {}
    for kind in ("minutes", "agenda", "packet"):
        rel = (docs.get(kind) or {}).get("text_path")
        if not rel:
            continue
        path = ROOT / rel
        if path.exists():
            raw = strip_labels(path.read_text(encoding="utf-8", errors="replace"))
            return unwrap_pdf(raw), kind
    return "", ""


def _compile(topic: dict) -> re.Pattern:
    return re.compile("|".join(f"(?:{p})" for p in topic["patterns"]), re.I)


def snippet_around(text: str, match: re.Match, width: int = 140) -> str:
    start = max(0, match.start() - 40)
    end = min(len(text), match.end() + width)
    chunk = re.sub(r"\s+", " ", text[start:end]).strip()
    if start > 0:
        chunk = "…" + chunk
    if end < len(text):
        chunk = chunk.rstrip(" ,;:") + "…"
    return chunk


def extract_resolutions(text: str) -> list[dict]:
    found: list[dict] = []
    seen = set()
    for m in RES_TITLE_RE.finditer(text):
        kind = m.group(1).title()
        number = m.group(2).replace("–", "-")
        title = (m.group(3) or "").strip().rstrip(",;")
        title = re.sub(r"\s+", " ", title)
        # Avoid carrying in the next motion
        if title:
            title = re.split(r"\b(?:Mark|Glenn|Troy|Orville|Ashley)\b", title, maxsplit=1)[0].strip(" ,;-")
        key = (kind.lower(), number)
        if key in seen:
            continue
        seen.add(key)
        found.append({"kind": kind, "number": number, "title": title, "snippet": snippet_around(text, m)})
    return found


def extract_votes(text: str, *, only_with_resolution: bool = False) -> list[dict]:
    votes = []
    for sent_group in re.split(r"\n\n+", text):
        block = re.sub(r"\s+", " ", sent_group)
        for m in VOTE_RE.finditer(block):
            motion = re.sub(r"\s+", " ", m.group(2)).strip()
            result = (m.group(4) or "").strip().rstrip(".")
            if only_with_resolution and not RES_RE.search(m.group(0)):
                continue
            votes.append({
                "moved_by": m.group(1).strip(),
                "motion": motion[:240],
                "seconded_by": m.group(3).strip(),
                "result": result or "The motion carried" if "motion carried" in m.group(0).lower() else result,
            })
    # Dedup
    out, seen = [], set()
    for v in votes:
        key = (v["moved_by"], v["motion"][:80], v["seconded_by"])
        if key in seen:
            continue
        seen.add(key)
        out.append(v)
    return out


def build_indexes(meetings: list[dict], *, today: str) -> dict:
    compiled = [(topic, _compile(topic)) for topic in TOPICS]
    topics: dict[str, dict] = {
        topic["id"]: {
            "id": topic["id"],
            "label": topic["label"],
            "blurb": topic["blurb"],
            "meetings": [],
        }
        for topic, _ in compiled
    }
    resolutions: list[dict] = []
    held = [m for m in meetings if m.get("date") and m["date"] <= today]
    for meeting in held:
        text, kind = meeting_text(meeting)
        if not text:
            continue
        topic_text = strip_warrants(text)
        mid = meeting.get("id") or f"{meeting.get('body')}-{meeting['date']}"
        rec = {
            "id": mid,
            "date": meeting["date"],
            "body": meeting.get("body") or "bocc",
            "title": meeting.get("title") or "Meeting",
        }
        for topic, cre in compiled:
            hits = list(cre.finditer(topic_text))
            if not hits:
                continue
            topics[topic["id"]]["meetings"].append({
                **rec,
                "source": kind,
                "snippets": [snippet_around(topic_text, h) for h in hits[:3]],
            })
        for res in extract_resolutions(text):
            vote = None
            # Prefer a vote sentence that mentions this resolution number
            for v in extract_votes(text):
                if res["number"] in v["motion"] or res["number"] in (res.get("snippet") or ""):
                    if res["number"] in v["motion"] or "resolution" in v["motion"].lower() or "ordinance" in v["motion"].lower():
                        vote = v
                        if res["number"] in v["motion"]:
                            break
            resolutions.append({**rec, **res, "meeting_title": rec["title"], "vote": vote})

    for t in topics.values():
        # Unique by meeting id, chronological
        seen = set()
        uniq = []
        for row in sorted(t["meetings"], key=lambda r: (r["date"], r["body"]), reverse=True):
            if row["id"] in seen:
                continue
            seen.add(row["id"])
            uniq.append(row)
        t["meetings"] = uniq

    # Unique resolutions by kind+number, keep earliest mention then later if retitled — keep all meetings
    resolutions.sort(key=lambda r: (r["date"], r["kind"], r["number"]))
    return {
        "topics": [t for t in (topics[x["id"]] for x in TOPICS) if t["meetings"]],
        "resolutions": resolutions,
    }


if __name__ == "__main__":
    from common import today_local

    bundle = load_meetings()
    data = build_indexes(bundle.get("meetings") or [], today=today_local().isoformat())
    print("topics", {t["id"]: len(t["meetings"]) for t in data["topics"]})
    print("resolutions", len(data["resolutions"]))
