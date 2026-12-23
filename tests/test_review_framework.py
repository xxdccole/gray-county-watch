"""Consolidated review framework in the worksheet (Dec 22, 2026): 31 criteria, 116 sub-checks."""
import json
import re
from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "projects" / "worksheet.js").read_text(encoding="utf-8")


def test_codes_and_parents():
    codes = re.findall(r'^\s+\["([A-Z]+\d+)", "', JS, re.M)
    assert len(codes) == len(set(codes)) == 147
    cf = [c for c in codes if c.startswith("CF")]
    assert len(cf) == 31 and {"CF30", "CF31"} <= set(cf)
    fw = json.loads(re.search(r"const framework = (\{.*?\});\n", JS).group(1))
    subs = [c for c in codes if not c.startswith("CF")]
    assert set(fw["parent"]) == set(subs) and set(fw["parent"].values()) <= set(cf)
    assert set(fw["cf"]) == set(cf) and all(v["type"] in ("Gate", "Condition", "Closing finding") for v in fw["cf"].values())


def test_no_private_or_unverified_case_names():
    assert "Koger" not in JS and "@" not in re.search(r"const framework = (\{.*?\});\n", JS).group(1)


def test_terms_page_links():
    root = Path(__file__).resolve().parents[1]
    d = json.loads((root / "data" / "contract-terms.json").read_text(encoding="utf-8"))
    have = sorted({r["criterion"] for r in d["terms"] + d["tests"]})
    listed = json.loads(re.search(r"const termsFor = (\[.*?\]);", JS).group(1))
    assert listed == have
    page = (root / "projects" / "terms.html").read_text(encoding="utf-8")
    assert all(f'id="{c}"' in page for c in have) and all(f'id="{k["id"]}"' in page for k in d["terms"] + d["tests"])
    assert "not legal, engineering or insurance advice" in page and "<script" not in page
