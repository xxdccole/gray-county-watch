#!/usr/bin/env python3
"""Regenerate upcoming P&Z dates from the rule in data/site-config.json. No network.

  python scripts/refresh_pz.py
  python scripts/refresh_pz.py --confirm 2026-12-09 --source https://www.grayco.org/...

Generated dates are tentative. --confirm marks one as confirmed by a county
posting and bumps its calendar SEQUENCE so subscribers see the change.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    find_meeting, load_config, load_meetings, load_schedule, pz_schedule,
    refresh_pz, save_meetings, save_schedule, today_local,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm", metavar="YYYY-MM-DD")
    parser.add_argument("--source", help="county page that confirms the date (required with --confirm)")
    args = parser.parse_args()
    config, bundle, schedule = load_config(), load_meetings(), load_schedule()
    upcoming = refresh_pz(bundle, config, today_local())
    if args.confirm:
        if not (args.source or "").startswith("https://www.grayco.org/"):
            parser.error("--confirm needs --source with a https://www.grayco.org/ page")
        meeting = find_meeting(bundle, "pz", args.confirm)
        if meeting is None:
            parser.error(f"no P&Z meeting on {args.confirm}")
        if not meeting.get("confirmed"):
            meeting["sequence"] = int(meeting.get("sequence") or 0) + 1
        meeting.update(confirmed=True, source_url=args.source, status="scheduled")
        meeting.pop("schedule_note", None)
    schedule["pz"] = pz_schedule(config, upcoming)
    save_meetings(bundle)
    save_schedule(schedule)
    print(f"upcoming P&Z dates: {len(upcoming)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
