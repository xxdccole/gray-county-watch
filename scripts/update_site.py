#!/usr/bin/env python3
"""Run the local update chain from committed data and the inbox. No network.

  python scripts/update_site.py

Steps: ingest inbox drops, refresh generated P&Z dates, draft any missing
summaries, rebuild the site, calendars and the Minutes Book (plus its PDF when
WeasyPrint is installed), then run check_site.py.
Does not call scrape.py or contact grayco.org.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = (
    "ingest_inbox.py",
    "refresh_pz.py",
    "summarize.py",
    "budget.py",
    "permit_map.py",
    "wind_map.py",
    "solar_map.py",
    "asset_map.py",
    "map_links.py",
    "contract_terms.py",
    "context_map.py",
    "build.py",
    "book_pdf.py",
    "check_site.py",
)


def main() -> int:
    python = sys.executable
    for name in SCRIPTS:
        print(f"==> {name}", flush=True)
        result = subprocess.run([python, str(ROOT / "scripts" / name)])
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
