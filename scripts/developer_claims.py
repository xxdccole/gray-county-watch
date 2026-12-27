"""Private rolling review inbox for verified public developer Page posts.

Run outside the public site build. See DEVELOPER-CLAIMS.md for opt-in setup.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from developer_facebook import fetch_posts

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "GCW_FACEBOOK_PUBLIC_USER_TOKEN"
FILENAME = "GCW-Developer-Claims.json"
FORMAT = "gcw-developer-claims-v1"
WINDOW = 14
MAX_TEXT = 3000

# Text matches are routing hints only. A corporate Page can discuss multiple sites.
PROJECTS = {
    "triton": r"triton wind",
    "iron-star": r"iron ?star wind|iron horse wind land holdings",
    "pixley": r"pixley(?!\s+(?:ii|2)\b|\s+solar\s+(?:ii|2)\b)",
    "pixley-ii": r"pixley (?:solar )?(?:ii|2)",
    "helium": r"project helium|barber county data cent(?:er|re)|google.{0,70}(?:sharon|barber county)|(?:sharon|barber county).{0,70}google",
    "stellar-forge": r"stellar ?forge|sfp? 241 242",
    "saddle-ridge": r"saddle ?ridge energy",
    "thresher-solar": r"thresher solar",
    "thresher-wind": r"thresher wind",
    "cimarron": r"cimarron (?:energy (?:center|storage)|storage|battery)",
    "grain-belt": r"grain belt express|southwest kansas ac collector",
}
TOPICS = {
    "taxes and public payments": r"\b(?:tax\w*|ad valorem|revenue|mill(?:s|age)?|abatement\w*|exempt\w*|pilot\w*|irbs?|in lieu|contributions?|community benefits?)\b",
    "employment": r"\b(?:jobs?|workers?|employment|hiring|positions?|wages?|payroll)\b",
    "water and land": r"\b(?:water|gallons?|aquifer|irrigation|acre\w*|farmland|lease\w*)\b",
    "roads and cleanup": r"\b(?:roads?|traffic|haul\w*|repair\w*|decommission\w*|restoration|bonds?)\b",
    "energy and rates": r"\b(?:megawatt\w*|mw\w*|gw\w*|electricity|bills?|rate\w*|power\w*|homes?)\b",
    "permits and timing": r"\b(?:permit\w*|cup|approv\w*|zoning|construction|operational)\b",
}


def normalize(value):
    return re.sub(r"[\W_]+", " ", value.casefold()).strip()


def validate(config):
    if not isinstance(config, dict) or set(config) != {"pages"}:
        raise ValueError("Expected a pages list")
    pages = config["pages"]
    if not isinstance(pages, list) or not 1 <= len(pages) <= 40:
        raise ValueError("Expected 1 to 40 approved Pages")
    seen = set()
    for page in pages:
        if not isinstance(page, dict) or set(page) != {"id", "publisher", "role", "project"}:
            raise ValueError("Unexpected Page settings")
        if not all(isinstance(page[key], str) for key in ("id", "publisher", "role")):
            raise ValueError("Expected strings")
        if not re.fullmatch(r"[1-9][0-9]{0,24}", page["id"]) or page["id"] in seen:
            raise ValueError("Invalid or duplicate numeric Page ID")
        seen.add(page["id"])
        if not 1 <= len(page["publisher"].strip()) <= 140 or page["role"] not in ("developer", "owner", "partner"):
            raise ValueError("Missing publisher or role")
        if page["project"] is not None and page["project"] not in PROJECTS:
            raise ValueError("Unknown project key")
    return pages


def candidate(post, page):
    text = post["text"]
    cleaned = normalize(text)
    matches = [key for key, pattern in PROJECTS.items() if re.search(r"\b(?:" + pattern + r")\b", cleaned)]
    if not matches and page["project"] is None:
        return None
    topics = [tag for tag, pattern in TOPICS.items() if re.search(pattern, cleaned)]
    return {
        "id": post["id"], "source": post["url"], "published_at": post["published_at"],
        "publisher": page["publisher"], "role": page["role"], "page_project": page["project"],
        "mentioned_projects": matches, "review_topics": topics or ["manual review"],
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "excerpt": text[:MAX_TEXT], "truncated": len(text) > MAX_TEXT,
        "needs_media_review": not text,
    }


def collect(pages, token, now):
    since = int((now - timedelta(days=WINDOW)).timestamp())
    leads, coverage = [], []
    for page in pages:
        check = {"page_id": page["id"], "publisher": page["publisher"]}
        try:
            posts = fetch_posts(token, page["id"], since)
            items = [candidate(post, page) for post in posts]
        except ValueError:
            # Do not leak Graph errors or present a partial page as a quiet one.
            check["status"] = "unavailable"
        else:
            leads.extend(item for item in items if item)
            check.update(status="checked", originals=len(posts),
                         skipped_unmatched=items.count(None),
                         skipped_uncaptioned=sum(item is None and not post["text"]
                                                for post, item in zip(posts, items, strict=True)))
        coverage.append(check)
    return {"format": FORMAT, "checked_at": now.isoformat(), "window_days": WINDOW,
            "coverage": coverage, "candidates": sorted(leads, key=lambda x: (x["published_at"], x["id"]), reverse=True)}


def private_path(path):
    path = path.expanduser().resolve()
    if path.is_relative_to(ROOT):
        raise ValueError("Keep the review inbox outside the public checkout")
    return path


def write_snapshot(folder, report):
    folder = private_path(folder)
    target = folder / FILENAME
    if target.is_symlink():
        raise ValueError("Refusing a linked report")
    if target.exists():
        old = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(old, dict) or old.get("format") != FORMAT:
            raise ValueError("Refusing to replace an unrelated file")
    with tempfile.NamedTemporaryFile(dir=folder, mode="w", encoding="utf-8", delete=False) as temp:
        stage = Path(temp.name)
        try:
            json.dump(report, temp, ensure_ascii=False, indent=2)
            temp.write("\n")
            temp.close()
            stage.replace(target)
        finally:
            stage.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True, help="Local publisher allowlist outside Git")
    parser.add_argument("--inbox", type=Path, required=True, help="Private output directory outside Git")
    parser.add_argument("--check", action="store_true", help="Check settings only, without connecting to Meta")
    args = parser.parse_args(argv)
    try:
        config = private_path(args.config)
        folder = private_path(args.inbox)
        if not config.is_file() or not folder.is_dir() or config == folder / FILENAME:
            raise ValueError("Invalid local paths")
        pages = validate(json.loads(config.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError, TypeError):
        print("Invalid private settings. Check paths and Page entries in DEVELOPER-CLAIMS.md.", file=sys.stderr)
        return 2
    token = os.environ.get(TOKEN, "").strip()
    if not token or token == os.environ.get("GCW_FACEBOOK_PAGE_TOKEN", "").strip():
        print("A separate approved Meta User token is required. No collection attempted.", file=sys.stderr)
        return 2
    if args.check:
        print(f"{len(pages)} configured Pages. Local checks only. Meta access has not been verified.")
        return 0
    report = collect(pages, token, datetime.now(timezone.utc))
    failed = sum(x["status"] != "checked" for x in report["coverage"])
    if failed == len(pages):
        print("No Page verified. Prior snapshot left intact. Check Meta approval and fields.", file=sys.stderr)
        return 1
    try:
        write_snapshot(folder, report)
    except (OSError, ValueError):
        print("Could not safely write the review inbox.", file=sys.stderr)
        return 2
    print(f"{len(pages) - failed} Pages checked, {failed} unavailable, {len(report['candidates'])} review candidates.")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
