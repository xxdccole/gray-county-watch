"""Dated project reviews, reproducible tax scenarios and meeting leads."""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from html import escape

from civic import STRIP_MARKER
from common import ROOT, asset_url, long_date, public_url
from levy import compute
from tax_minutes import tax_meetings
from tax_rates import SOURCE, load_rates

PATH = "budget/property-tax/index.html"
KS = "https://www.kslegislature.gov/b2025_26"
RENEWABLE = KS + "/laws/079_000_0000_chapter/079_002_0000_article/079_002_0001_section/079_002_0001_k/"
MACHINERY = KS + "/laws/079_000_0000_chapter/079_002_0000_article/079_002_0023_section/079_002_0023_k/"
FIXTURES = KS + "/laws/079_000_0000_chapter/079_002_0000_article/079_002_0061_section/079_002_0061_k/"
CAPITAL = KS + "/laws/072_000_0000_chapter/072_053_0000_article/072_053_0127_section/072_053_0127_k/"
GENERAL = KS + "/laws/072_000_0000_chapter/072_051_0000_article/072_051_0042_section/072_051_0042_k/"
PVD = "https://ksrevenue.gov/pdf/RenEnergyExempt-BESS.pdf#page=3"
FACT_SHEET = ("https://assets.contentstack.io/v3/assets/blt1b4c58e01961ab11/blta4c97fba8c967347/"
              "6a3071549d6b6c1378ae05f2/INV_ProjectFactSheet_ThresherSolar_061026.pdf?branch=production")
NEXTERA = "https://www.project.nexteraenergyresources.com/"
STUDY = NEXTERA + "hubfs/Digital%20Advocacy%20(DA)/PDF/cimarron-storage-economic-impact-study.pdf?hsLang=en#page=22"

# Retain fingerprints so a replacement PDF cannot silently inherit a reading.
MINUTES = {
    "2026-03-31": ("fc4e69d166a51910d7bd2a8bc580813bdbd637ca2625d9fa964f8206dfbed29a", 1,
                   "Commissioners approved a contribution agreement for Cimarron Energy Storage."),
    "2026-08-14": ("a4ee7e83bca824f27cf552b1499cb56b6b791b70a5f04fd012176da020393d0c", 1,
                   "A commissioner questioned the gap between $21 million and $28 million. NextEra discussed ending contributions if the project goes on the tax roll."),
    "2026-09-29": ("82f24e731e4f6ec06d38faf76c05c73981dfbe955b11824825168d1d08731001", 1,
                   "Commissioners asked for signed agreements before a vote on Invenergy’s solar project."),
    "2026-10-15": ("f5bfa9072f56dd1740452a103e6b8f65ef6bf278e5a7440b3b92565b506d31c7", 2,
                   "The vote on an engineering agreement does not establish a property tax amount."),
    "2026-11-16": ("d2451c25657d96852ca08d66a0b503b9c60da97ad1b1ee4148da6c3770072b66", 1,
                   "The discussion concerned sales tax language. Keep that separate from property tax."),
}


def evidence(days, url):
    items = []
    for day in days:
        digest, page, note = MINUTES[day]
        path = f"docs/{day[:4]}/{day}/minutes.pdf"
        record = ROOT / path
        if not record.is_file() or hashlib.sha256(record.read_bytes()).hexdigest() != digest:
            items.append(f"<li>{long_date(day)} · Minutes changed or unavailable. Review needed.</li>")
            continue
        items.append(f'<li><a href="{url(path)}#page={page}">{long_date(day)}, p. {page}</a> · {escape(note)}</li>')
    return '<ul class="tax-notes">' + "".join(items) + "</ul>"


def study_totals():
    """Reconcile two views of the same nominal dollars. SER, Tables 6.1–6.4."""
    timing = [
        ("School payment", "One time", 2_490_000),
        ("Development payments", "2028–2037", 10 * 498_000),
        ("Modeled property tax", "2038–2057", 1_132_441 + 1_098_278 + 18 * 1_064_114),
    ]
    county = sum([6_520_345, 249_968, 76_497, 56_019, 229_255, 861_471]) + 6_151_278
    school = 12_009_834 + 1_303_157
    other = 324_817 + 100_505 + 618_564 + 235_375 + 117_687
    total = sum(row[2] for row in timing)
    if total != 28_854_771 or county + school + other - total != 1:
        raise ValueError("Review the study's published total and $1 recipient discrepancy")
    return timing, total, county, school, other


def dollars(amount):
    return "$" + format(amount, ",.0f")


def reviews(url):
    timing, total, county, school, other = study_totals()
    bars = "".join(f'<span style="flex:{amount}"></span>' for _, _, amount in timing)
    parts = "".join(f'<li><strong>{dollars(amount)}</strong>{label}<small>{period}</small></li>'
                    for label, period, amount in timing)
    return f"""<article class="tax-case" id="thresher">
      <p class="kicker">Solar · Invenergy</p>
      <h2>Thresher Solar</h2>
      <p class="tax-headline"><strong>$350M+</strong> in contributions and property taxes over the project’s life</p>
      <p><b>County share unknown.</b> Invenergy combines two kinds of payments and says the estimate may change. Its fact sheet gives no annual split, recipient schedule or exact term. The separate land lease estimate goes to landowners.</p>
      <p class="tax-links"><a href="{FACT_SHEET}">May 2026 fact sheet, p. 1</a> · <a href="https://threshersolar.invenergy.com/">Project website</a></p>
      <details>
        <summary>Check the exemption timeline and county agreements</summary>
        <p>Invenergy anticipates operation in 2030. If qualifying equipment is completed in 2030 and the exemption is granted and maintained, the ten taxable years would run from <b>2031 through 2040</b>. The first year after that term would be 2041. Verify completion for each phase, the Kansas Board of Tax Appeals (BOTA) order and continued qualifying use.</p>
        <p><a href="{RENEWABLE}">K.S.A. 79-201, Eleventh</a> turns on actual, regular, predominant use for renewable generation and the filing dates. A county permit alone cannot establish the exemption for a new project. Check land, shared substations and transmission lines separately. Review <a href="{PVD}">state guidance on batteries</a> before including storage.</p>
        <p><a href="https://www.grayco.org/media/1481#page=7">Gray County solar rules, §24-107(3)–(4)</a> call for a payment in lieu of tax (PILOT) agreement for county services during exempt periods and equipment and land information at completion. The rule gives no dollar amount.</p>
        {evidence(["2026-09-29", "2026-10-15", "2026-11-16"], url)}
        <p><b>What would settle it?</b> Obtain signed schedules, beneficiaries, annual minimums, offsets, expiration terms and the projected taxable assessment by parcel and year. Compare with the prior land use.</p>
      </details>
    </article>
    <article class="tax-case" id="cimarron">
      <p class="kicker">Battery storage · NextEra Energy Resources</p>
      <h2>Cimarron Energy Center</h2>
      <p class="tax-headline"><strong>$28.8M</strong> advertised over 30 years</p>
      <p><b>Conditional projection.</b> The study totals <b>{dollars(total)}</b> across all recipients. It counts a school payment and ten development payments alongside later property taxes. Only the last category represents projected tax bills.</p>
      <div class="tax-bar" aria-hidden="true">{bars}</div>
      <ul class="tax-parts">{parts}</ul>
      <p class="tax-links"><a href="{NEXTERA}cimarron-energy-center">Project estimate</a> · <a href="{STUDY}">April 2026 study, pp. 17–20, tables 6.1–6.4</a></p>
      <details>
        <summary>See the arithmetic and who receives the money</summary>
        <p>The study uses a 25% assessment ratio and a 20% value floor. Verify those choices separately for each class of property.</p>
        <p>The study shows $498,000 a year for ten years. Its tax estimate adds $1,132,441 in 2038, $1,098,278 in 2039 and $1,064,114 each year from 2040 through 2057. The school payment appears in 2027 in the tables and 2026 in the narrative. Confirm its due date.</p>
        <p><b>Same dollars, grouped by recipient.</b> The study assigns {dollars(county)} to county lines including Road and Bridge, {dollars(school)} to USD 102 and {dollars(other)} to other districts and the state. Those lines include payments and add to $1 above the reported total. Adding the school share again would double count it.</p>
        <p>The county lines combine several funds. For 2025–26 and 2026–27, <a href="{GENERAL}">K.S.A. 72-5142(b)–(c)</a> sets a 20-mill school general levy and directs proceeds to the state, subject to a limited redevelopment exception. Verify the law for each future year. Check state aid, actual distributions and spending restrictions before calling any amount available for new services.</p>
      </details>
      <details>
        <summary>Check the ten-year assumption against Kansas law</summary>
        <p>The study models a ten-year exemption as a policy assumption. It discusses <a href="{KS}/bills/hb2083/">HB 2083</a>, which died without becoming law. <a href="{PVD}">Kansas Property Valuation Division guidance, p. 3</a> distinguishes generation equipment from standalone storage. For equipment whose classification is unclear, <a href="{FIXTURES}">K.S.A. 79-261(b)</a> requires all three fixture factors for real property treatment. Check the attachment, how it serves the real estate and the intent behind installation.</p>
        <p>The study also acknowledges that standalone personal property may qualify for the machinery exemption under <a href="{MACHINERY}">K.S.A. 79-223(b), (d)</a>. Verify purchase, lease or transfer dates and the renewable generation exclusion. If that exemption continues beyond year ten, later taxes on those assets could be lower. If the assets are taxable earlier, revisit both tax and contribution timing.</p>
        <p>The study’s rates sum to 112.012 mills, matching <a href="#worksheet">2025 unit 010</a>. A matching rate alone cannot establish the site’s tax unit. Holding those rates constant carries forward 1.500 state building mills that <a href="https://www.ksrevenue.gov/pdf/2025pvdlegsum.pdf#page=4">ended after 2025</a>. Recalculate the tax years and review any contractual allocation separately.</p>
        {evidence(["2026-03-31", "2026-08-14"], url)}
        <p><b>What would settle it?</b> Match the signed agreement to the project entity and phase. Verify whether a tax bill replaces, reduces or coexists with each payment. The $21 million question in the minutes does not identify its calculation.</p>
      </details>
    </article>"""


def benchmark(rates, source):
    """Historical illustration using the same scenario format as the browser download."""
    unit = rates["061"]
    sheet = {"source": source, "total": Decimal(unit["total"]) / 1000,
             "mills": {key: Decimal(value) / 1000 for key, value in unit["mills"].items()}}
    years = [2025, 2025]
    asset = {"id": "site", "sheet": "061", "years": years, "assessed": 1_000_000,
             "taxable_share": 1, "source": "Hypothetical fully taxable assessment"}
    return compute({"scenario": "Example", "years": years, "sheets": {"061": sheet},
                    "cases": {"project": [asset]}})


def worksheet():
    rates = load_rates()
    source = json.loads(SOURCE.read_text(encoding="utf-8"))["source"]
    example = benchmark(rates, source)
    county = Decimal(example["by_levy"]["Gray County"]["project"])
    total = Decimal(example["total"]["project"])
    options = "".join(f'<option value="{code}">{code} · {escape(row["label"])} · {row["total"]/1000:.3f}</option>'
                      for code, row in rates.items())
    payload = json.dumps({"source": source, "rates": rates}, separators=(",", ":")).replace("<", "\\u003c")
    return f"""<section class="tax-section" id="worksheet">
      <p class="kicker">Historical rates · Tax year 2025</p>
      <h2>Where would the tax go?</h2>
      <p>Use one tax unit and one group of assets with the same treatment. Enter the assessed value <b>before exemptions</b>. Construction spending and market value are different numbers.</p>
      <p class="tax-note">For example, $1 million fully taxable in unit 061 would yield <b>{dollars(total)}</b> in gross levies, including <b>{dollars(county)}</b> for Gray County. This hypothetical example is unrelated to either project.</p>
      <noscript>Enable JavaScript to run your own calculation. The example and project reviews work without it.</noscript>
      <form id="tax-form" class="tax-panel" autocomplete="off" hidden>
        <div class="tax-fields">
          <label class="tax-wide">Tax unit and combined mills
            <select id="unit" required><option value="">Choose a 2025 code</option>{options}</select></label>
          <label>Assessed value ($)<input id="assessed" type="text" inputmode="numeric" placeholder="Whole dollars" required></label>
          <label>Exempt share (%)<input id="exempt" type="text" inputmode="decimal" placeholder="0 to 100" required></label>
          <label>Existing taxable assessed value ($)<input id="baseline" type="text" inputmode="numeric" placeholder="Optional, whole dollars"></label>
          <label>Separate annual contribution ($)<input id="contribution" type="text" inputmode="numeric" placeholder="Optional, whole dollars"></label>
        </div>
        <label class="tax-check"><input id="capital" type="checkbox"> Apply full school capital outlay even on the exempt share</label>
        <p class="tax-note">Use this only for covered industrial revenue bond or economic development exemptions. Check the pre-May 2017 exceptions in <a href="{CAPITAL}">K.S.A. 72-53,127</a>.</p>
        <div class="actions"><button type="button" class="btn" id="example">Try the $1 million example</button>
          <button type="reset" class="btn secondary">Clear</button></div>
        <p role="status" id="tax-status"></p>
        <div id="tax-result" hidden>
          <div class="tax-totals">
            <div>All levies<strong id="gross"></strong></div>
            <div>County portion<strong id="county"></strong></div>
            <div>School levies<strong id="school"></strong></div>
          </div>
          <p><b>Change from existing use</b><br><span id="difference"></span></p>
          <p><b>Reduction from fully taxable project</b><br><span id="relief"></span></p>
          <p><b>Annual contribution</b><br><span id="payment"></span></p>
          <details><summary>View each levy</summary>
            <div class="table-scroll"><table class="tax-table budget-table">
              <thead><tr><th scope="col">Taxing body or fund</th><th class="num" scope="col">Mills</th><th class="num" scope="col">Gross tax</th></tr></thead>
              <tbody id="tax-lines"></tbody>
            </table></div>
          </details>
          <button type="button" class="btn secondary" id="export">Download scenario (JSON)</button>
        </div>
        <p class="tax-note">This one-year calculation stays in your browser. Existing use assumes the same unit and rates on fully taxable assessed value. Multiply assessed dollars by the taxable share for each levy and its mills, then divide by 1,000. Totals round after addition. Individual rows can differ by a cent.</p>
      </form>
      <p class="tax-note"><a href="{escape(source)}">County clerk’s 2025 levy sheet, pp. 1–2</a> · {len(rates)} reconciled codes. Unit 052 is withheld because the USD 225 recreation rates disagree. Verify the parcel’s code with the clerk. These rates include the former state building levies and cannot predict future bills.</p>
    </section>
    <script type="application/json" id="tax-rates">{payload}</script>"""


def review_packet(leads, url):
    # All options resolve to public documents. Typed text is added only at download.
    options = [
        '<option value="">Another project or source</option>',
        f'<option value="{FACT_SHEET}" data-context="{url("budget/property-tax/")}#thresher">Thresher Solar · Fact sheet</option>',
        f'<option value="{STUDY}" data-context="{url("budget/property-tax/")}#cimarron">Cimarron Energy Center · Study</option>',
    ]
    for row in leads:
        title = f'{long_date(row["date"])} · {row["kind"].capitalize()} · {" / ".join(row["tags"])}'
        options.append(f'<option value="{url(row["document_path"])}" data-context="{url(row["meeting_path"])}">{escape(title)}</option>')
    return f"""<section id="review" class="tax-section" hidden>
      <p class="kicker">Start a review</p>
      <h2>Check another claim</h2>
      <p>Choose a source or paste a claim with its source, date and page. Download the review brief and attach it to a new analysis along with any project documents or worksheet JSON.</p>
      <form id="brief" class="tax-panel" autocomplete="off">
        <div class="tax-fields">
          <label class="tax-wide">Source record<select id="review-record">{"".join(options)}</select></label>
          <label class="tax-wide">Project and claim<textarea id="claim" rows="3" maxlength="5000" placeholder="Who said what, over which years, and who would receive the money?"></textarea></label>
        </div>
        <div class="actions"><button type="submit" class="btn">Download review brief (.txt)</button></div>
        <p id="brief-status" role="status"></p>
        <p class="tax-note">This prepares a research request on your device. Nothing is sent or published. Leave out private information.</p>
      </form>
    </section>"""


def build_property_tax(config, meetings, today, write, html_page):
    def url(path):
        return escape(public_url(path, config))

    leads = tax_meetings(meetings, today)
    items = "".join(
        f'<li><a href="{url(row["meeting_path"])}">{long_date(row["date"])}</a>'
        f'<span>{escape(" · ".join(row["tags"]))}</span>'
        f'<a href="{url(row["document_path"])}">{row["kind"].capitalize()} PDF</a></li>'
        for row in leads
    )
    body = f"""<main class="tax">
    <div class="wrap">
      <p class="kicker"><a href="{url('budget/')}">Budget tracker</a> / Development</p>
      <h1>Property tax claims</h1>
      <p class="tax-deck">How much of a developer’s estimate would reach Gray County? Trace the payments, check the legal assumptions and test the numbers.</p>
      <div class="tax-jump"><a href="{url('budget/projects/')}">Project benefits</a><a href="#thresher">Thresher Solar</a><a href="#cimarron">Cimarron</a><a href="#worksheet">Tax worksheet</a><a href="#meetings">Meetings</a><a href="#review" id="review-link" hidden>Check a claim</a><a href="#records">Request records</a></div>
      <p class="tax-note">Reviews dated December 15, 2026 · Independent analysis of published projections. Neither estimate establishes collections or net public benefit. This page does not determine a taxpayer’s legal status.</p>
      {reviews(url)}
      {worksheet()}
      <section class="tax-section" id="meetings">
        <p class="kicker">From the archive</p>
        <h2>Related meetings</h2>
        <p>Each site rebuild scans minutes for tax, incentive and contribution terms, using an agenda only when minutes are unavailable. These matches can miss relevant meetings or include unrelated discussion. Check the original PDF for any action taken.</p>
        {f'<ul class="tax-hits">{items}</ul>' if items else '<p>No matching records found.</p>'}
      </section>
      {review_packet(leads, url)}
      {STRIP_MARKER}
      <section class="tax-section" id="records">
        <p class="kicker">Kansas Open Records Act</p>
        <h2>Request the missing records</h2>
        <p>Choose an editable draft and replace the brackets with a project, parcels or year. You decide whether to send it.</p>
        <ul class="tax-notes">
          <li><a href="{url('kora/')}?template=agreements#generator">County clerk</a> · Executed agreements, amendments and conditions for payments to stop</li>
          <li><a href="{url('kora/')}?template=assessment#generator">Appraiser</a> · Public assessment, classification and exemption records</li>
          <li><a href="{url('kora/')}?template=receipts#generator">Treasurer</a> · Collections, refunds and distributions by taxing body</li>
        </ul>
        <p class="tax-note">To measure the change in public finances, compare actual receipts against continued land use and account for diverted revenues, service costs and reimbursements over the same years. Keep that comparison separate from the tax difference on the same project without an incentive.</p>
      </section>
    </div>
    <script src="{escape(asset_url('js/property-tax.js', config))}"></script>
    </main>"""
    write(ROOT / PATH, html_page(config, "Property tax claims", body, path=PATH,
          page_css="css/property-tax.css",
          description="Trace Thresher Solar and Cimarron Energy Center projections to source records and test a 2025 Gray County property tax scenario."))
    return PATH
