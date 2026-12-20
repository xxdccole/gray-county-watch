"""Build manifest: proves the generated files match the data they came from.

data/build-manifest.json holds a hash of every build input and every generated
file. A marker in _cache/ exists only while a build is running, so a build that
crashed (even before writing anything) is also detected. Standard library only.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data" / "build-manifest.json"
MARKER = ROOT / "_cache" / "build-in-progress"
CODE = ("scripts/bocc_changes.py", "scripts/build.py", "scripts/buildstamp.py", "scripts/common.py", "scripts/icsutil.py",
        "scripts/book.py", "scripts/civic.py", "scripts/index_minutes.py", "scripts/minutes_text.py", "scripts/budget.py", "scripts/budget_overview.py",
        "scripts/levy.py", "scripts/property_tax.py", "scripts/project_benefits.py", "scripts/tax_minutes.py", "scripts/tax_rates.py")


def begin() -> None:
    MARKER.parent.mkdir(parents=True, exist_ok=True)
    MARKER.write_text("a build started and has not finished\n", encoding="utf-8")


def finish() -> None:
    MARKER.unlink(missing_ok=True)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def inputs_hash(upcoming_ids: list[str]) -> str:
    """Hash of everything a build reads, plus which meetings are still upcoming."""
    h = hashlib.sha256()
    from project_records import ASSETS
    paths = [ROOT / p for p in CODE]
    paths += [ROOT / "scripts/project_records.py", ROOT / "data/project-records.json"]
    paths += [ROOT / "projects" / name for name in ASSETS]
    paths += [ROOT / "data" / n for n in ("meetings.json", "schedule.json", "site-config.json", "directory.json",
                                         "budget.json", "project-benefits.json", "budget-review.json", "budget-funds.json", "budget-sources.json",
                                         "gray-levies-2025.json")]
    paths += [ROOT / p for p in ("css/style.css", "js/share.js", "js/featured.js", "js/search.js", "js/kora.js", "js/budget.js",
                                 "css/project-benefits.css", "js/project-benefits.js",
                                 "css/property-tax.css", "js/property-tax.js")]  # versioned asset links
    paths += sorted((ROOT / "summaries").rglob("*.md"), key=lambda p: p.as_posix())
    for kind in ("agenda", "minutes"):
        paths += sorted((ROOT / "text").glob(f"*/*/{kind}.txt"), key=lambda p: p.as_posix())
    for p in paths:
        # inputs are text: ignore line-ending differences between checkouts
        digest = sha(p.read_bytes().replace(b"\r\n", b"\n"))
        h.update(f"{p.relative_to(ROOT).as_posix()}\0{digest}\0".encode())
    # The editorial readings depend on the exact reviewed PDF bytes.
    from property_tax import MINUTES
    for day in sorted(MINUTES):
        pdf = ROOT / "docs" / day[:4] / day / "minutes.pdf"
        h.update((sha(pdf.read_bytes()) if pdf.is_file() else "missing").encode())
    h.update("\n".join(sorted(upcoming_ids)).encode())
    return h.hexdigest()


def write_manifest(inputs: str, outputs: dict[str, str]) -> None:
    data = (json.dumps({"inputs": inputs, "outputs": dict(sorted(outputs.items()))}, indent=1) + "\n").encode()
    if not MANIFEST.exists() or MANIFEST.read_bytes() != data:
        MANIFEST.write_bytes(data)


def problems(upcoming_ids: list[str]) -> list[str]:
    errs = []
    if MARKER.exists():
        errs.append("the last build did not finish (crashed or still running)")
    if not MANIFEST.exists():
        return errs + ["data/build-manifest.json is missing: run scripts/build.py"]
    man = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if man["inputs"] != inputs_hash(upcoming_ids):
        errs.append("site is stale: data, summaries, build code or the set of upcoming meetings "
                    "changed since the last build")
    for rel, digest in man["outputs"].items():
        p = ROOT / rel
        if not p.exists():
            errs.append(f"generated file missing: {rel}")
        elif sha(p.read_bytes()) != digest:
            errs.append(f"generated file does not match the build: {rel}")
    return errs
