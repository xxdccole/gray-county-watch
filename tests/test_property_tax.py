"""Source controls, calculator round trips and public links. Offline."""
from decimal import Decimal
from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build  # noqa: E402
import levy  # noqa: E402
import property_tax as tax  # noqa: E402
from tax_rates import load_rates  # noqa: E402


def test_two_ways_to_read_cimarron():
    parts, total, county, school, other = tax.study_totals()
    assert [row[-1] for row in parts] == [2_490_000, 4_980_000, 21_384_771]
    assert total == 28_854_771
    assert (county, school, other) == (14_144_833, 13_312_991, 1_396_948)
    assert county + school + other == total + 1
    # Reported millage on printed pp. 17–18. A matching code does not prove situs.
    rates = [27702, 1062, 325, 238, 974, 3660, 26134, 1380, 427, 2628, 1000, 500, 41481, 4501]
    assert sum(rates) == load_rates()["010"]["total"] == 112012


def test_pdf_replacement_withholds_reading(monkeypatch, tmp_path):
    day = "2026-03-31"
    changed = tmp_path / f"docs/2026/{day}/minutes.pdf"
    changed.parent.mkdir(parents=True)
    changed.write_bytes(b"replacement")
    monkeypatch.setattr(tax, "ROOT", tmp_path)
    text = tax.evidence([day], str)
    assert "Review needed" in text
    assert "approved" not in text and "href" not in text


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        item = dict(attrs)
        if "id" in item:
            assert item["id"] not in self.ids
            self.ids.add(item["id"])
        if tag == "a":
            self.hrefs.append(item["href"])


def test_review_links_and_archived_sources():
    config = build.load_config()
    output = {}
    tax.build_property_tax(config, build.published_meetings(), build.TODAY,
                           output.__setitem__, build.html_page)
    page = output[ROOT / tax.PATH]
    assert "Review needed" not in page
    for term in ["County share unknown", "2031 through 2040", "Conditional projection",
                 "$21,384,771", "$142,329", "$60,095", "HB 2083", "Unit 052 is withheld"]:
        assert term in page
    assert 'value="052"' not in page
    links = Links()
    links.feed(page)
    assert {"review", "worksheet", "meetings", "thresher", "cimarron", "records"} <= links.ids
    for href in links.hrefs:
        if href.startswith("#"):
            assert href[1:] in links.ids
        if href.startswith(config["baseUrl"] + "docs/"):
            assert (ROOT / href.removeprefix(config["baseUrl"]).split("#")[0]).is_file()
    for key in ("assessment", "agreements", "receipts"):
        assert any(href.endswith(f"kora/?template={key}#generator") for href in links.hrefs)


def test_annual_model_rejects_duplicate_assets_and_bad_rates():
    row = dict(id="battery", sheet="A", years=[2025, 2025], assessed=120000,
               source="illustration", taxable_share="0.5")
    inputs = dict(years=[2025, 2025], scenario="Illustration",
                  sheets={"A": dict(mills={"County": "60.095"}, total="60.095", source="test")},
                  cases={"project": [row]})
    assert levy.compute(inputs)["total"] == {"project": "3605.70"}
    inputs["cases"]["project"].append(row)
    with pytest.raises(ValueError, match="overlapping"):
        levy.compute(inputs)
    inputs["sheets"]["A"]["total"] = "60.090"
    with pytest.raises(ValueError, match="reconcile"):
        levy.compute(inputs)


@pytest.mark.skipif(not shutil.which("node"), reason="Node is needed for browser model parity")
def test_browser_download_matches_decimal_engine():
    # Run the production browser arithmetic directly, with no mocked DOM.
    js = """
    const {calculate} = require("./js/property-tax.js");
    const data = JSON.parse(require("fs").readFileSync(0, "utf8"));
    const results = [];
    for (const unit of Object.keys(data.rates)) {
      for (const exempt of ["0", "42.13", "100"]) {
        for (const capital of [true, false]) {
          for (const baseline of ["", "2,000,000"]) {
            results.push(calculate({unit, exempt, capital, assessed: "1,234,567",
                                    baseline, contribution: "12345"}, data));
          }
        }
      }
    }
    const good = {unit: "061", assessed: "1000", exempt: "0"};
    for (const bad of [{unit:"052"}, {assessed:"1e6"}, {assessed:"-1"}, {assessed:"3,01"},
                       {exempt:"100.01"}, {exempt:""}, {exempt:"0.123"}, {contribution:"Q"}]) {
      require("assert").throws(() => calculate({...good, ...bad}, data));
    }
    console.log(JSON.stringify(results));
    """
    payload = {"source": "County sheet", "rates": load_rates()}
    raw = subprocess.check_output(["node", "-e", js], cwd=ROOT, text=True, input=json.dumps(payload))
    rows = json.loads(raw, parse_float=Decimal)
    assert len(rows) == 336

    def usd(amount):
        return ("-$" if Decimal(amount) < 0 else "$") + format(abs(Decimal(amount)), ",.2f")

    for row in rows:
        result = levy.compute(row["scenario"])
        sums = result["total"]
        county = result["by_levy"]["Gray County"]
        assert row["gross"] == usd(sums["project"])
        assert row["county"] == usd(county["project"])
        assert result["flows"][0]["amount"] == "12345.00"
        assert usd(sums["no_incentive_minus_project"]) in row["relief"]
        if "no_project" in sums:
            assert usd(sums["project_minus_no_project"]) in row["difference"]
            assert usd(county["project_minus_no_project"]) in row["difference"]
        else:
            assert "Enter existing" in row["difference"]
            assert result["warnings"]
        for label, _, amount in row["lines"]:
            assert amount == usd(result["by_levy"][label]["project"])
