import json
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
