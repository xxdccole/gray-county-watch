"""BOCC date changes. An absent listing is a review signal, never a cancellation."""
from __future__ import annotations

import argparse
from datetime import date

from common import load_meetings, save_meetings

RETIRED = {"rescheduled", "cancelled"}
INACTIVE = RETIRED | {"unconfirmed"}
WINDOW_DAYS = 7


def dates(bundle):
    return {m["date"]: m for m in bundle["meetings"] if m["body"] == "bocc"}


def bump(m):
    m["sequence"] = int(m.get("sequence") or 0) + 1


def reconcile(bundle, previous, upcoming, recent):
    """Run before upserts so we can distinguish additions from known meetings."""
    if not upcoming or not recent:
        raise ValueError("Incomplete county listings")
    known = dates(bundle)
    listed = {r["date"] for r in upcoming + recent}
    prior = {r["date"] for r in previous.get("bocc_upcoming", [])}
    added = listed - known.keys() - prior
    missing = {day for day in prior - listed if day in known
               and known[day]["status"] == "scheduled"
               and not known[day].get("documents", {}).get("minutes")}

    def close(a, b):
        return abs((date.fromisoformat(a) - date.fromisoformat(b)).days) <= WINDOW_DAYS

    # Keep unresolved dates across runs. A replacement may appear later.
    pending = missing | {d for d, m in known.items()
                         if m["status"] == "unconfirmed" and d not in listed}
    for day, m in known.items():
        if day in listed and m["status"] == "unconfirmed":
            clear_review(m)
            bump(m)  # apply_row restores the listed status below
        if day not in pending:
            continue
        if day in missing:
            m["status"] = "unconfirmed"
            bump(m)

        # Only suggest a new date when neither side has a competing match.
        candidates = added | (set(m.get("review_dates", [])) & listed)
        options = sorted(d for d in candidates if close(day, d)
                         and known.get(d, {}).get("status") not in INACTIVE
                         and not known.get(d, {}).get("rescheduled_from"))
        clear_review(m)
        if options:
            m["review_dates"] = options
        if len(options) == 1 and sum(close(d, options[0]) for d in pending) == 1:
            m["possible_date"] = options[0]
        hint = m.get("possible_date", "no unique replacement")
        print(f"REVIEW BOCC {day} absent from county listings ({hint})")


def clear_review(meeting):
    meeting.pop("possible_date", None)
    meeting.pop("review_dates", None)


def record_change(bundle, original, replacement, evidence):
    """Apply a reviewed move or cancellation without reassigning any documents."""
    known = dates(bundle)
    old = known.get(original)
    if not old or old.get("documents", {}).get("minutes") or not evidence.strip():
        raise ValueError("Expected an existing BOCC date without minutes and a review source")
    status = "rescheduled" if replacement else "cancelled"
    if old["status"] in RETIRED:
        if old["status"] == status and old.get("rescheduled_to") == replacement:
            return
        raise ValueError("Original date already has a reviewed decision")
    if replacement:
        new = known.get(replacement)
        if (not new or new is old or new["status"] in INACTIVE
                or new.get("rescheduled_from")):
            raise ValueError("Expected a distinct, active, unpaired BOCC replacement")
        old["rescheduled_to"] = replacement
        new["rescheduled_from"] = original
        bump(new)
    clear_review(old)
    old.update(status=status, change_evidence=evidence.strip())
    bump(old)


def minutes_received(bundle, meeting):
    """A document on the original date takes priority over a schedule inference."""
    if meeting["body"] != "bocc" or meeting.get("status") == "held":
        return
    if meeting["status"] in RETIRED:
        # Keep the previous review on file. Stop asserting a move when
        # contradictory minutes arrive, including through the offline inbox.
        new_day = meeting.pop("rescheduled_to", None)
        meeting.setdefault("previous_changes", []).append({
            "status": meeting["status"], "to": new_day,
            "evidence": meeting.pop("change_evidence"),
        })
        if new_day:
            new = dates(bundle)[new_day]
            new.pop("rescheduled_from", None)
            bump(new)
        print(f"REVIEW BOCC {meeting['date']}: minutes conflict with previous date change")
    clear_review(meeting)
    meeting["status"] = "held"
    bump(meeting)


def validate(bundle):
    known = dates(bundle)
    for day, m in known.items():
        target, origin = m.get("rescheduled_to"), m.get("rescheduled_from")
        if (m["status"] in INACTIVE and m.get("documents", {}).get("minutes")
                or m["status"] in RETIRED and not m.get("change_evidence")
                or (m["status"] == "rescheduled") != bool(target)
                or target and known.get(target, {}).get("rescheduled_from") != day
                or origin and known.get(origin, {}).get("rescheduled_to") != day):
            raise ValueError(f"Inconsistent BOCC change on {day}")
        seen = set()
        while target:
            if target in seen:
                raise ValueError(f"Circular BOCC date change on {day}")
            seen.add(target)
            target = known[target].get("rescheduled_to")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original")
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--to", metavar="YYYY-MM-DD")
    choice.add_argument("--cancel", action="store_true")
    parser.add_argument("--evidence", required=True, help="Public review note or source reference")
    args = parser.parse_args()
    bundle = load_meetings()
    record_change(bundle, args.original, args.to, args.evidence)
    validate(bundle)
    save_meetings(bundle)
