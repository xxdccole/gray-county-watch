import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import budget
import monitor_budgets as monitor

DATA = json.loads((ROOT / "data/budget.json").read_text(encoding="utf-8"))


def test_commodities_scan_spelling_matches_across_years():
    for label in ("Conunodities", "CONUNODITIES:", "Commodities"):
        assert budget.clean_label(label, budget.load_funds()["lineLabels"]) == "Commodities"
    for fund, actual, adopted in [("Waste Disposal", 8804, 55000), ("Ambulance", 80543, 60000)]:
        for year, key, expected in [("2024", "actual", actual), ("2026", "adopted", adopted)]:
            rows = DATA["budgets"][year]["detail"][fund][key]
            assert [r["amount"] for r in rows if r["label"] == "Commodities"] == [expected]
    for path in ("index.html", "budget/index.html", "data/budget.json"):
        assert "conunodities" not in (ROOT / path).read_text(encoding="utf-8").lower()


def test_november_pdf_has_sixteen_rows():
    pdf = ROOT / "docs/2026/2026-11-16/minutes.pdf"
    tables, problems = budget.read_positioned(pdf, budget.load_funds())
    assert not problems
    published = next(m for m in DATA["meetings"] if m["date"] == "2026-11-16")["warrants"]
    assert budget.signature(tables) == budget.signature(published)
    assert len(published[0]["rows"]) == 16 and published[0]["total_cents"] == 58275709
    assert dict(budget.signature(tables))["Payroll Holding"] == 551048
    through = dict(DATA, meetings=[m for m in DATA["meetings"] if m["date"] <= "2026-11-16"])
    y = budget._year_totals(through)["2026"]
    assert y["total"] == 1009852878
    assert sum(y["funds"][k] for k in budget.load_funds()["payrollLines"]) == 366996739


def test_original_text_is_not_silently_complete():
    text = (ROOT / "text/2026/2026-11-16/minutes.txt").read_text(encoding="utf-8")
    tables, issues = budget.parse_warrants(text, budget.load_funds())
    assert issues and not tables[0]["complete"]


def test_reviewed_certificates_and_actuals():
    for year, levy in enumerate([7204951, 7714906, 7713027, 7706357, 7705762], 2022):
        assert DATA["budgets"][str(year)]["total_ad_valorem"] == levy
    for year, expected in enumerate([11386048, 11992792, 11778149], 2022):
        funds = DATA["budgets"][str(year)]["funds"].values()
        assert sum(f["actual"] for f in funds if "authority" in f) == expected


def test_event_subjects_and_partial():
    page = (ROOT / "budget/index.html").read_text(encoding="utf-8")
    for token in ["2027 Gray County Library District", "2027 Gray County Fire District",
                  "Santa Fe Trail Community Corrections", "May 15, 2019 · partial",
                  "adopted-budget.pdf#page=18", "$582,757.09"]:
        assert token in page


HEADER = "<h2>Gray County 2027</h2>"
ENTRY = '<a href="/browse/files/abc/download">1 Gray County 2027</a>'


def test_empty_is_distinct_from_missing_or_ambiguous():
    assert monitor.county_link(HEADER + "There are no available files.", "2027") is None
    for html in ["Access denied", HEADER, HEADER + ENTRY * 2, HEADER + ENTRY.replace("1 Gray", "3 Township Gray")]:
        with pytest.raises(ValueError):
            monitor.county_link(html, "2027")


def test_monitor_quarantines_new_documents_and_rejects_bad_bytes(tmp_path):
    def get(url):
        return b"%PDF-1.7 ... %%EOF" if url.endswith("download") else (HEADER + ENTRY).encode()
    assert "staged" in monitor.monitor({}, get, tmp_path)[0]
    assert len(list(tmp_path.rglob("*.pdf"))) == 1
    assert "Invalid" in monitor.monitor({}, lambda url: (HEADER + ENTRY).encode(), tmp_path)[0]


def test_selected_year_controls_categories_at_every_level():
    for label in ('Operating Transfers In', 'Operating Transfen; In', 'Opernring Transfers In'):
        assert budget.clean_label(label, budget.load_funds()['lineLabels']) == 'Operating Transfers In'
    old = [{"label": "Prior only", "amount": 21}, {"label": "Supplies", "amount": 7}]
    new = [{"label": "Supplies", "amount": 0}, {"label": "New", "amount": 5}]
    assert budget._merge(old, [], []) == []
    merged = budget._merge(old, [], new)
    assert [k for k, rows in merged] == ["Supplies", "New"]
    assert merged[0][1] == [old[1], None, new[0]]
    assert merged[1][1] == [None, None, new[1]]
    parent = lambda rows: [{"label": "Clerk", "amount": 5, "breakdown": rows}]
    rendered = budget._lines_html(budget._merge(parent(old), [], parent(new)))
    assert "Prior only" not in rendered and "Supplies" in rendered
    assert budget._merge([{"label": "Operating Transfers Out", "amount": 4}], [],
                         [{"label": "Operating Transfers In", "amount": 7}])[0][1][0] is None


def test_annual_tree_only_publishes_adopted_categories():
    from bs4 import BeautifulSoup
    from collections import Counter
    for year, b in DATA["budgets"].items():
        if not b.get("published"):
            continue
        page = BeautifulSoup(budget.budget_tree(DATA, budget.load_funds(), year), "html.parser")
        labels = Counter()
        for fund, info in b["funds"].items():
            if info.get("authority") is None:
                continue
            details = b["detail"].get(fund, {})
            for key in ("adopted", "adopted_receipts"):
                for row in details.get(key, []):
                    labels[row["label"]] += 1
                    labels.update(x["label"] for x in row.get("breakdown", []))
        shown = Counter(x.get_text(strip=True) for x in page.select("details > details > details > details > summary > .tree-label, details > details > details .leaf > .tree-label"))
        assert shown == labels, year


def test_prior_year_column_is_dated_by_the_filing_not_the_scan():
    # The 2022 scan reads "Actual fo r 2020 / Estimate for 202 1" on some pages, which dated 2020 figures as 2021.
    lines = DATA["budgets"]["2020"]["detail"]["General"]
    assert lines["actual_source_year"] == 2022
    assert sum(r["amount"] for r in lines["actual"]) == 2867692
    assert sum(r["amount"] for r in lines["actual_receipts"]) == 2804312
    bridge = DATA["budgets"]["2022"]["detail"]["Special Bridge"]
    assert [r["amount"] for r in bridge["actual"]] == [79068] and bridge["actual_source_year"] == 2024
    for year, b in DATA["budgets"].items():
        for d in (*b["funds"].values(), *b["detail"].values()):
            assert d.get("actual_source_year", int(year) + 2) == int(year) + 2


@pytest.mark.parametrize("page, fund, lines", [(6, "General", 19), (17, "Ambulance", 9)])
def test_a_page_headed_for_another_filing_is_held(monkeypatch, page, fund, lines):
    cfg, real = budget.load_funds(), budget.budget_text

    def extract(heading):
        def text(folder):
            pages = real(folder).split("\x0c")
            if folder.name == "2026":
                changed = re.sub(rf"({fund}\s+Actual\s+for\s*\.?)2024", rf"\g<1>{heading}", pages[page - 1])
                assert heading == 2024 or changed != pages[page - 1]
                pages[page - 1] = changed
            return "\x0c".join(pages)
        monkeypatch.setattr(budget, "budget_text", text)
        review = []
        return budget.extract_budgets(cfg, review), review

    def receipts(years, year, key):
        return years[year]["detail"].get(fund, {}).get(key, [])

    years, before = extract(2024)
    assert len(receipts(years, "2024", "actual_receipts")) == lines
    # The year before the filing is what a broken heading yields: same figures, no new item.
    assert extract(2025) == (years, before)
    # Any other year is another filing's page: neither of its columns is published, and the page is listed.
    years, review = extract(2022)
    assert not receipts(years, "2024", "actual_receipts") and not receipts(years, "2026", "adopted_receipts")
    new = [item for item in review if item not in before]
    assert [i["where"] for i in new if "is headed 2022, not 2024" in i["detail"]] == [f"2024 actual, {fund}"]


def test_misaligned_prior_authority_line_is_not_an_amendment():
    # The 2026 filing prints Parks & Recreation's 1,956 on the Alcohol Programs page and 0 on the Parks page.
    funds = DATA["budgets"]["2024"]["funds"]
    for fund, authority in (("Alcohol Programs", 2144), ("Parks & Recreation", 1956)):
        assert funds[fund]["authority"] == authority and "authority_restated" not in funds[fund]
    assert DATA["budgets"]["2023"]["funds"]["General"]["authority_restated"] == 3660645
    review = json.loads((ROOT / "data/budget-review.json").read_text(encoding="utf-8"))["items"]
    assert sum("budget restated" in r["where"] for r in review) == 2


def test_page_image_audit_2026_12_27_anchors():
    # Figures read from the page images (not the text layer) on 2026-12-27.
    b = DATA["budgets"]
    def amount(year, fund, key, label):
        return [r["amount"] for r in b[year]["detail"][fund][key] if r["label"] == label]
    assert amount("2022", "County Health", "actual", "Personal Services") == [167180]
    assert amount("2023", "Road & Bridge", "actual", "Connecting Links - budget credit") == [-85877]
    assert amount("2024", "General", "actual_receipts", "County Officers Fees") == [71185]
    assert amount("2026", "Ambulance", "adopted", "Personal Services") == [455000]


def test_every_fund_actual_is_published_or_in_review(monkeypatch, capsys):
    review = json.loads((ROOT / "data/budget-review.json").read_text(encoding="utf-8"))
    assert budget.untracked_actuals(DATA["budgets"], review["items"]) == []
    pages = {"2020 actual, Waste Disposal": 14, "2020 actual, Intellectual Disability": 16,
             "2020 actual, Free Fair": 18, "2020 actual, Tort Liability": 21,
             "2021 actual, Road & Bridge": 11, "2021 actual, Noxious Weed": 13,
             "2021 actual, Council on Aging": 17, "2021 actual, Tort Liability": 19}
    for where, page in pages.items():
        items = [r for r in review["items"] if r["where"] == where]
        assert len(items) == 1 and f"(PDF page {page})" in items[0]["detail"]
        year, fund = where.split(" actual, ")
        assert "actual" not in DATA["budgets"][year]["funds"].get(fund, {})      # held, not published
    # Drop one item: the command must fail and name the fund.
    gap = dict(review, items=[r for r in review["items"] if r["where"] != "2021 actual, Road & Bridge"])
    monkeypatch.setattr(budget, "extract", lambda verify=False: (DATA, gap))
    monkeypatch.setattr(sys, "argv", ["budget.py", "--check"])
    assert budget.main() == 1
    assert "2021 actual, Road & Bridge: neither published nor in review" in capsys.readouterr().out
