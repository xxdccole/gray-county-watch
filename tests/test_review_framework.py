"""Consolidated review framework in the worksheet (Dec 22, 2026): 32 criteria, 116 sub-checks."""
import json
import re
from pathlib import Path

from bs4 import BeautifulSoup

JS = (Path(__file__).resolve().parents[1] / "projects" / "worksheet.js").read_text(encoding="utf-8")


def test_codes_and_parents():
    codes = re.findall(r'^\s+\["([A-Z]+\d+)", "', JS, re.M)
    assert len(codes) == len(set(codes)) == 148
    cf = [c for c in codes if c.startswith("CF")]
    assert len(cf) == 32 and {"CF30", "CF31", "CF32"} <= set(cf)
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
    assert set(d["criteria"]) == {f"CF{i:02}" for i in range(1, 33)}
    assert {row["id"] for row in d["terms"]} == {f"K{i:02}" for i in range(1, 37)}
    assert {row["id"] for row in d["tests"]} == {f"T{i:02}" for i in range(1, 31)}
    for row in d["terms"]:
        for field in ("standard", "notice", "remedy", "time", "penalty"):
            assert row[field].strip(), (row["id"], field)

    doc = BeautifulSoup(page, "html.parser")
    ids = [node["id"] for node in doc.select("[id]")]
    assert len(ids) == len(set(ids))
    assert sorted(section["id"] for section in doc.select("section[id]")) == have
    for row in d["terms"] + d["tests"]:
        section = doc.find("section", id=row["criterion"])
        assert section.find("article", id=row["id"]), row["id"]
    for link in doc.select('a[href^="#"]'):
        assert link["href"][1:] in ids, link
    assert "Drafts to consider, not adopted rules." in doc.get_text()
    assert "not legal, engineering or insurance advice" in doc.get_text()
    assert not doc.find("script")


def test_property_rights_coverage():
    root = Path(__file__).resolve().parents[1]
    page = BeautifulSoup((root / "projects/property-rights.html").read_text(encoding="utf-8"), "html.parser")
    projects = json.loads((root / "data/project-records.json").read_text(encoding="utf-8"))["projects"]
    benefits = json.loads((root / "data/project-benefits.json").read_text(encoding="utf-8"))["projects"]
    expected = {p["id"] for p in projects}
    expected.update({p["id"] for p in benefits} - {p.get("benefit") for p in projects} - {"pixley-ii"})
    actual = [n["data-project"] for n in page.select("[data-project]")]
    assert set(actual) == expected and len(actual) == len(expected)
    for link in page.select('a[href^="#"]'):
        assert page.find(id=link["href"][1:])
    for entry in page.select("article[id]"):
        assert entry.select_one('a[href^="https://"]')
    assert "property-rights.html" in JS and "property-rights.html" in (root / "projects/index.html").read_text(encoding="utf-8")


def test_later_dispositions_are_visible_with_original_cases():
    root = Path(__file__).resolve().parents[1]
    page = BeautifulSoup((root / "projects/property-rights.html").read_text(encoding="utf-8"), "html.parser")
    for section, phrases in {
        "nee": ["Roberts", "1987", "new trial"],
        "gbe": ["18 dismissals", "$2,338,539.20", "26CW-CV00030"],
    }.items():
        entry = page.find("article", id=section)
        assert all(phrase in entry.get_text() for phrase in phrases)
        assert len(entry.select('a[href^="https://"]')) >= 3
