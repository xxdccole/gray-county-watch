"""Budget extractor tests: fixed text in, exact figures out. No network, no PDFs."""
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import budget  # noqa: E402

CFG = json.loads((REPO / "data/budget-funds.json").read_text(encoding="utf-8"))

MINUTES = """
      Warrants were presented and allowed as follows: Accounts Payable #67828-#67888 and
Payroll by direct deposit. Payments by funds were:

                        Payroll                                 $89,061.45
                        County General                           44,940.09
                        Road & Bridge                            21,077.83
                        Equipment Reserve Fund                    6,000.00
                        Reginal Bio Terrorism                        20.00

      Sean asked to purchase crushed concrete from S&S Rock Crushing for $14.00 a ton. He would
purchase 3,000 ton for a total of $42,000.00. Mark moved to purchase the crushed concrete and
Troy seconded. The motion carried. Payment will be $10,000.00 out of the Diversion Fund.

      Mark made a motion to adopt Resolution No. 2022-11, A resolution to exceed the revenue
neutral rate for Gray County. Troy seconded. The motion carried.

      Abatements #2021-023, John Doe for $65.50; #2021-024, Example Feeders LLC for $1,142.70 were approved.
"""


def test_warrant_table_rows_total_and_aliases():
    tables, issues = budget.parse_warrants(MINUTES, CFG)
    assert issues == []
    (t,) = tables
    assert [(r["fund"], r["cents"]) for r in t["rows"]] == [
        ("Payroll", 8906145), ("County General", 4494009), ("Road & Bridge", 2107783),
        ("Equipment Reserve", 600000), ("Regional Bio-Terrorism", 2000),
    ]
    assert t["total_cents"] == 16109937 and t["complete"]
    assert t["warrant_numbers"] == "#67828-#67888"
    assert t["rows"][3]["as_written"] == "Equipment Reserve Fund"


def test_wrapped_lead_sentence_is_found():
    text = ("   Warrants were presented and allowed as follows: Accounts Payable #59500-#59552. Payments by\n"
            "funds were:\n\n      County General        27,374.40\n      Road & Bridge        124,239.06\n\nNext item.\n")
    tables, issues = budget.parse_warrants(text, CFG)
    assert issues == [] and tables[0]["total_cents"] == 15161346


def test_fund_with_no_amount_is_kept_and_flagged():
    text = ("Warrants were presented and allowed as follows: Accounts Payable #1-#2. Payments by funds were:\n\n"
            "        Payroll                 $82,735.86\n        County General\n        Road & Bridge           221,961.26\n\nProse.\n")
    tables, issues = budget.parse_warrants(text, CFG)
    rows = tables[0]["rows"]
    assert [r["cents"] for r in rows] == [8273586, None, 22196126]
    assert not tables[0]["complete"] and len(issues) == 1 and "no amount" in issues[0]


def test_actions_events_and_no_taxpayer_names_in_abatements():
    actions, events = budget.parse_actions_events(MINUTES)
    kinds = [a["kind"] for a in actions]
    assert "Purchase" in kinds and "Tax abatements" in kinds
    buy = next(a for a in actions if 4200000 in a["amounts_cents"])
    assert buy["has_motion"]
    assert any("Diversion Fund" in a["funds_named"] for a in actions)
    abate = next(a for a in actions if a["kind"] == "Tax abatements")
    assert abate["amounts_cents"] == [120820]
    assert "Doe" not in abate["text"] and "Feeders" not in abate["text"]
    assert [e["kind"] for e in events] == ["Revenue neutral rate"]


def test_ocr_int_refuses_letters():
    assert budget.ocr_int("3, 187,275") == 3187275
    assert budget.ocr_int("13 907 446") == 13907446
    assert budget.ocr_int("645 ,000") == 645000
    assert budget.ocr_int("4 t ,670") is None       # a letter is never turned into a digit
    assert budget.ocr_int("I 57,680") is None

CERT_OK = """
                                               Page Budget Authority for Amount of 2025 Ad
Fund                            K.S.A .
General                        79-1 946     6                   3, 187,275                 825,074      ln. 1/35
Road & Bridge                 68-5, 101     7                   4,366,000                3,35 1,090   d..ID./31.1
Nox ious Weed                   2-1318      9                      170,000                 102,6 18   x
PSAP 911E                                   16                      156,71 3
To ta ls                                  XXX XX                  7 879 988              4 278 782         junk
"""


def test_certificate_is_published_only_when_the_column_adds_up():
    good = budget.parse_certificate(CERT_OK, CFG)
    assert good["authority_checksum"] and good["total_authority"] == 7879988
    assert good["funds"]["PSAP 911E"]["authority"] == 156713
    assert good["ad_valorem_checksum"] and good["funds"]["Road & Bridge"]["ad_valorem"] == 3351090
    bad = budget.parse_certificate(CERT_OK.replace("4,366,000", "4,866,000"), CFG)   # one misread digit
    assert not bad["authority_checksum"]


def test_real_data_gates():
    data = json.loads((REPO / "data/budget.json").read_text(encoding="utf-8"))
    for year, b in data["budgets"].items():
        if b["published"]:
            assert sum(f["authority"] for f in b["funds"].values() if "authority" in f) == b["total_authority"], year
    for m in data["meetings"]:
        for t in m["warrants"]:
            assert t["total_cents"] == sum(r["cents"] or 0 for r in t["rows"])
    names = " ".join(a["text"] for m in data["meetings"] for a in m["actions"] if a["kind"] == "Tax abatements")
    assert "for $" not in names


def test_extract_is_deterministic_and_matches_committed_data():
    r = subprocess.run([sys.executable, str(REPO / "scripts/budget.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_budget_runs_before_build_in_update_chain():
    src = (REPO / "scripts/update_site.py").read_text(encoding="utf-8")
    assert src.index('"budget.py"') < src.index('"build.py"')


def test_unchecked_actuals_are_published_only_when_confirmed():
    data = json.loads((REPO / "data/budget.json").read_text(encoding="utf-8"))
    for year, b in data["budgets"].items():
        for fund, f in b["funds"].items():
            if "actual" in f and f["actual_check"] == "page image":
                assert CFG["confirmedActuals"][year][fund]["value"] == f["actual"], (year, fund)
    # the scan's text layer misreads this one; the confirmed figure wins
    assert data["budgets"]["2022"]["funds"]["Direct Election Expense"]["actual"] == 38984


FUND_PAGE = """
Adopted Budget                               PriorYear           Current Year           Proposed Budget
General                                    Actual for 2024     Estimate for 2025         Year for 2026
Resources Available:                               3,000              3,000               3,000
Expenditures:
County Conunissioners                              1,000              1,100               1,200
Sheriff                                            2,000              2,000               2,100
Reimbursements                                      -500
 Subtotal                                          2,500              3,100               3,300
Total Expenditures                                 2,500              3,100               3,300
Unencumbered Cash Balance Dec 31                     500
Adopted Budget                       Prior Year Actual     Current Year        Proposed Budget
General Fund - Detail Expenditures        for2024        Estimate for 2025      Year for 2026
Expenditures:
County Commissioners
 Personal Services                                   900              1,000               1,100
 Contractual                                         100                100                 100
 Capital Outlay
Total                                              1,000              1,100               1,200
Sheriff
 Personal Services                                 1,500              1,500               1,500
 Commodities                                         400                500                 600
Total                                              2,000              2,000               2,100
"""


def test_expenditure_lines_need_the_column_to_add_up():
    d = budget.parse_fund_detail(FUND_PAGE, CFG)["General"]
    assert d["ok"] == [True, True, True]
    rows = {r["label"]: r for r in d["rows"]}
    assert rows["Reimbursements"]["cols"] == [-500, None, None]            # placed by column position
    assert "County Commissioners" in rows                                   # OCR spelling repaired, figure untouched
    assert rows["County Commissioners"]["breakdown_ok"] == [True, True, True]
    assert rows["Sheriff"]["breakdown_ok"] == [False, True, True]           # 1,500 + 400 != 2,000: not published
    bad = budget.parse_fund_detail(FUND_PAGE.replace("2,100\nReimb", "2,700\nReimb"), CFG)["General"]
    assert bad["ok"] == [True, True, False]


def test_published_lines_add_up_and_page_has_both_trees():
    data = json.loads((REPO / "data/budget.json").read_text(encoding="utf-8"))
    n = 0
    for b in data["budgets"].values():
        for fund, v in b["detail"].items():
            for key, total in (("adopted", b["funds"][fund].get("authority")), ("actual", b["funds"][fund].get("actual"))):
                if key in v:
                    assert sum(x["amount"] for x in v[key]) == total
                    n += 1
                for x in v.get(key, []):
                    if "breakdown" in x:
                        assert sum(z["amount"] for z in x["breakdown"]) == x["amount"]
    assert n > 60
    page = (REPO / "budget/index.html").read_text(encoding="utf-8")
    assert "with prior-year comparisons" in page and 'id="by-month"' in page and "October 2026" in page


def test_home_previews_budget_and_annual_tables_start_closed():
    home = (REPO / "index.html").read_text(encoding="utf-8")
    tracker = (REPO / "budget/index.html").read_text(encoding="utf-8")
    years = {int(y): b for y, b in budget.load_budget()["budgets"].items() if b["published"]}
    latest = max(years)
    assert 'id="county-budget"' in home and 'class="tree wide"' not in home
    assert f"budget/#budget-{latest}" in home and f"${years[latest]['total_authority']:,}" in home
    assert not re.search(r"<details\b[^>]*\sopen\b", tracker)
    for year in years:
        assert f'<details class="adopted-year" id="budget-{year}">' in tracker
    assert f"{latest} county budget, all budgeted funds" in tracker
    assert f"{latest-1} adopted" in tracker and f"{latest-2} actual" in tracker and f"Change from {latest-1}" in tracker
    assert "Sheriff" in tracker and "Personal Services" in tracker and "Receipts" in tracker


def test_receipt_lines_need_the_column_to_add_up_and_delta_format():
    text = FUND_PAGE.replace("Resources Available:", "Receipts:\nLocal Sales Tax                                    2,000              2,000               2,000\nInterest on Idle Funds                             1,000              1,000                 900\nTotal Receipts                                     3,000              3,000               3,000\nResources Available:")
    rec = budget.parse_fund_detail(text, CFG)["General"]["receipts"]
    assert rec["ok"] == [True, True, False]
    assert budget._delta(110, 100) == "+$10 (+10.0%)" and budget._delta(90, 100) == "-$10 (-10.0%)" and budget._delta(5, 5) == "no change"
