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


def test_grain_belt_records_keep_appraisals_separate_from_paid_amounts():
    import csv
    projects = Path(__file__).resolve().parents[1] / 'projects'
    page = BeautifulSoup((projects / 'grain-belt-kansas.html').read_text(encoding='utf-8'), 'html.parser')
    with (projects / 'grain-belt-kansas.csv').open(encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    assert len(page.select('tbody tr')) == len(rows) >= 15
    assert 'BR-2024-CV-000022' not in page.get_text()
    assert 'grain-belt-kansas.html' in (projects / 'property-rights.html').read_text(encoding='utf-8')
    assert page.select_one('a[download][href="grain-belt-kansas.csv"]')
    for row, tr in zip(rows, page.select('tbody tr')):
        assert row['Caption key'] in tr.get_text()
        assert tr.a['href'] == row['Source'] and row['Source'].startswith('https://')
        if row['Reported appraisal USD']:
            assert row['Award source'] and '$' + format(int(row['Reported appraisal USD']), ',') in tr.get_text()
        if row['Final paid USD']:
            assert row.get('Payment source')
        if row['Original offer USD']:
            assert row.get('Offer source')
    assert sum(int(r['Reported appraisal USD'] or 0) for r in rows if r['Caption key'].startswith(('Renard', 'Hammond'))) == 950360
    from decimal import Decimal
    assert len(rows) == len({(r['County'], r['Docket or filing date']) for r in rows}) == 31
    deposits = [Decimal(r['Court deposit USD']) for r in rows if r['Court deposit USD']]
    assert len(deposits) == 17 and sum(deposits) == Decimal('3164460.74')
    assert '$3,164,460.74' in page.get_text()
    assert sum(r['Record type'] == 'Dismissal' for r in rows) == 12
    assert [(r['Caption key'], r['Final paid USD']) for r in rows if r['Final paid USD']] == [('Pepper Farms LLC', '86923')]


def test_kora_county_and_court_routes():
    root = Path(__file__).resolve().parents[1]
    page = BeautifulSoup((root / 'kora/counties.html').read_text(), 'html.parser')
    counties = {a['id'] for a in page.select('article')}
    assert len(counties) == 17
    assert {link['href'][1:] for link in page.select('nav a')} == counties
    for article in page.select('article'):
        county, court = article.select('div')
        assert county.select_one('a[href^="mailto:"]')
        assert court.select_one('a[href$="KORARequestForm.pdf"]')
        for office in (county, court):
            assert re.fullmatch(r'tel:\+1\d{10}', office.select_one('a[href^="tel:"]')['href'])
            for link in office.select('a[href^="mailto:"]'):
                assert link['href'][7:] in link.text
    cases = BeautifulSoup((root / 'projects/grain-belt-kansas.html').read_text(), 'html.parser')
    for row in cases.select('tbody tr'):
        county = row.strong.text.split(' · ')[0].lower()
        assert county in counties
        assert row.find('a', string='Request records')['href'] == '../kora/counties.html#' + county
    for file in ['scripts/civic.py', 'kora/index.html']:
        assert 'href="counties.html"' in (root / file).read_text()
