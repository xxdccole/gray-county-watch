"""The county workflow publishes a partial run and still ends as failed.

The step's own shell runs here against a stub scraper. No network.
[R3 claude-opus-5-6 2026-12-27]
"""
from pathlib import Path
import re
import subprocess
import textwrap

import pytest

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/county-meetings.yml"
SCRAPE = "Scrape public county listings and documents"
MISSING = "Fail the job when listed documents are missing"
SUMMARY = "recent=39 upcoming=2 downloads=30 reused=4 failed={} recheck_failed={}"


def steps():
    """Step name -> step text, in file order."""
    text = WORKFLOW.read_text(encoding="utf-8")
    found = re.split(r"(?m)^      - (?=name: |uses: )", text)[1:]
    return {re.match(r"(?:name|uses): (.*)", step).group(1): step for step in found}


def shell(name):
    step = steps()[name]
    block = re.search(r"(?ms)^        run: \|\n((?:          .*\n|\n)+)", step)
    return textwrap.dedent(block.group(1)) if block else re.search(r"(?m)^        run: (.*)$", step).group(1)


def run_step(tmp_path, name, stub="exit 0"):
    """Run one step as the runner does (bash -e) with a stub `python`."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "python").write_text(f'#!/bin/bash\n[ "$*" = scripts/scrape.py ] || exit 99\n{stub}\n')
    (bin_dir / "python").chmod(0o755)
    (tmp_path / "work").mkdir()
    output = tmp_path / "github_output"
    output.touch()
    done = subprocess.run(
        ["bash", "-e", "-c", shell(name)], cwd=tmp_path / "work", capture_output=True, text=True,
        env={"PATH": f"{bin_dir}:/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path), "GITHUB_OUTPUT": str(output)})
    # Nothing may be left in the checkout: the publish step adds every file.
    assert not list((tmp_path / "work").iterdir())
    return done.returncode, output.read_text(), done.stdout


@pytest.mark.parametrize("stub, code, partial", [
    (f"echo '{SUMMARY.format(0, 0)}'; exit 0", 0, False),
    (f"echo '{SUMMARY.format(0, 3)}'; exit 0", 0, False),
    (f"echo '{SUMMARY.format(2, 3)}'; exit 1", 0, True),
    ("echo 'failed=2 recheck_failed=0; nothing downloaded' >&2; exit 1", 1, False),
    (f"echo '{SUMMARY.format(0, 3)}'; exit 1", 1, False),
    (f"echo '{SUMMARY.format(2, 0)}'; echo 'something else'; exit 1", 1, False),
    ("echo CLOUDFLARE_BLOCKED; exit 2", 2, False),
    (f"echo '{SUMMARY.format(2, 0)}'; exit 137", 137, False),
], ids=["complete", "re-check refused", "partial", "failure without summary", "error after a complete summary",
        "output after the summary", "blocked", "killed"])
def test_only_a_partial_run_goes_on(tmp_path, stub, code, partial):
    got, output, stdout = run_step(tmp_path, SCRAPE, stub)
    assert got == code
    assert output == ("partial=1\n" if partial else "")
    assert ("::warning::" in stdout) == partial


def test_partial_run_passes_every_check_and_then_fails_the_job(tmp_path):
    names = list(steps())
    assert names[names.index(SCRAPE):] == [
        SCRAPE,
        "Rebuild and check the site",
        "Require full financial reconciliation before publication",
        "Publish checked changes",
        "Verify the live meeting archive and schedule",
        MISSING,
        "Report result to Healthchecks",
    ]
    # Only these two carry a condition, and no step may fail quietly.
    conditions = {name: re.findall(r"(?m)^        if: (.*)$", step) for name, step in steps().items()}
    assert {name: found for name, found in conditions.items() if found} == {
        MISSING: ["steps.scrape.outputs.partial == '1'"], "Report result to Healthchecks": ["always()"]}
    assert "continue-on-error" not in WORKFLOW.read_text(encoding="utf-8")
    assert "        id: scrape\n" in steps()[SCRAPE]
    code, _, stdout = run_step(tmp_path, MISSING)
    assert code == 1 and "::error::" in stdout
