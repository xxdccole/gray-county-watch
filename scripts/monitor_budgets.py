"""Discover Gray County filings without overwriting a reviewed document."""
import hashlib
import subprocess
from datetime import date
import json
from pathlib import Path
import re
import sys
import time
from urllib.request import urlopen
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://admin.ks.gov"
PENDING = {"2027": BASE + "/browse/files/categories/21087550ace744fc8b998fd1f898471c"}
CACHE = ROOT / "_cache" / "budget-candidates"


def fetch(url):
    if urlparse(url).netloc != "admin.ks.gov" or not url.startswith("https://"):
        raise ValueError("Unexpected state source")
    for attempt in range(3):
        try:
            with urlopen(url, timeout=35) as response:
                if not response.url.startswith(BASE + "/"):
                    raise ValueError("Unexpected redirect")
                body = response.read(32_000_001)
                if not body or len(body) > 32_000_000:
                    raise ValueError("Empty or oversized response")
                return body
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2 ** (attempt + 1))


def county_link(html, year):
    soup = BeautifulSoup(html, "html.parser")
    if not any(re.fullmatch(r"Gray County\s+" + year, h.get_text(strip=True), re.I) for h in soup.select("h2")):
        raise ValueError("Wrong directory or unexpected markup")
    files = soup.select('a[href$="/download"]')
    matches = []
    for a in files:
        label = " ".join(a.stripped_strings)
        if re.fullmatch(r"(?:0?1[. -]*)?Gray County\s+" + year, label, re.I):
            matches.append((label, urljoin(BASE, a["href"])))
        elif re.search(r"\bGray County\b", label, re.I) and re.search(r"amend|revis|correct|^0?1\b", label, re.I):
            raise ValueError("Ambiguous county amendment or replacement: " + label)
    if len(matches) == 1:
        return matches[0]
    if not files and "There are no available files." in soup.get_text(" ", strip=True):
        return None
    raise ValueError("No unique county filing. Review directory before proceeding.")


def discover(year, get):
    index = BASE + "/offices/accounts-reports/local-government/municipal-services/municipal-budgets"
    def links(page, pattern):
        html = BeautifulSoup(get(page), "html.parser")
        return {BASE + "/browse/files/categories/" + a["href"].split("/")[-1]
                for a in html.select("a[href]") if re.fullmatch(pattern, a.get_text(" ", strip=True), re.I)
                and re.search(r"/categories/[0-9a-f]{32}$", a["href"])}
    years = links(index, r"Municipal Budgets.* - " + year)
    if not years:
        if not links(index, r"Municipal Budgets.* - " + str(int(year)-1)):
            raise ValueError("Cannot recognize the Kansas annual index")
        return None
    if len(years) != 1:
        raise ValueError("Ambiguous state year directory")
    counties = links(years.pop(), "Gray County " + year)
    if len(counties) != 1:
        raise ValueError("Gray County filing directory not yet identifiable")
    return counties.pop()


def validate_new(year, text, cfg):
    import budget
    first = text.split("\f")[0]
    if not (re.search(r"Gray\s+County", first, re.I)
            and re.search(year + r"\s+Adopted\s+Budget", first, re.I)
            and re.search(r"CERTIFICATE", re.sub(r"\s", "", first), re.I)):
        raise ValueError("County, certificate or adoption year needs review")
    pages = budget.parse_fund_pages(text, cfg)
    cert = budget.parse_certificate(first, cfg, pages)
    if not (cert["authority_checksum"] and cert["ad_valorem_checksum"]
            and cert["total_authority"] and cert["total_ad_valorem"] and not cert["notes"]):
        raise ValueError("Certificate authority or levy requires review")
    if set(cert["funds"]) != set(pages) or not pages:
        raise ValueError("Certificate and fund roster differ")
    for name, row in cert["funds"].items():
        fp = pages[name]
        if fp["actual_year"] != int(year)-2 or fp["total_expenditures"][2] != row["authority"]:
            raise ValueError(f"Fund reconciliation failed for {name}")
    return cert["total_ad_valorem"]


def prepare(year, dest, sources):
    import budget
    if int(year) != int(max(sources)) + 1:
        raise ValueError("Revised or out-of-sequence document needs review")
    pdf = (dest / "adopted-budget.pdf").read_bytes()
    meta = json.loads((dest / "source.json").read_text(encoding="utf-8"))
    if hashlib.sha256(pdf).hexdigest() != meta["sha256"]:
        raise ValueError("Candidate hash mismatch")
    text = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", "-", "-"],
                          input=pdf, check=True, capture_output=True, timeout=90).stdout.replace(b"\r\n", b"\n")
    levy = validate_new(year, text.decode("utf-8"), budget.load_funds())
    meta.update(retrieved=date.today().isoformat(), text_sha256=hashlib.sha256(text).hexdigest(),
                certificate_levy=levy)
    for folder, ext, body in [("docs", "pdf", pdf), ("text", "txt", text)]:
        target = ROOT / folder / "budgets" / year / ("adopted-budget." + ext)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as out:
            out.write(body)
    sources[year] = meta
    (ROOT / "data/budget-sources.json").write_bytes((json.dumps(sources, indent=1) + "\n").encode())
    print(year, "ready for reconciliation in the temporary workflow checkout")


def monitor(sources, get=fetch, cache=CACHE, *, auto=False):
    errors = []
    directories = {year: BASE + "/browse/files/categories/" + item["page"].rstrip("/").split("/")[-1]
                   for year, item in sources.items()}
    directories.update({y: url for y, url in PENDING.items() if y not in directories})
    pending = []
    if auto:
        year = str(int(max(sources)) + 1)
        directory = discover(year, get)
        if directory:
            directories[year] = directory
    for year, page in sorted(directories.items()):
        try:
            item = county_link(get(page), year)
            old = sources.get(year)
            if not item:
                if old:
                    raise ValueError("Previously available filing disappeared")
                print(year, "awaiting publication")
                continue
            label, url = item
            pdf = get(url)
            if not pdf.startswith(b"%PDF-") or b"%%EOF" not in pdf[-2048:]:
                raise ValueError("Invalid or truncated PDF")
            digest = hashlib.sha256(pdf).hexdigest()
            if old and digest == old["sha256"] and url == old["url"]:
                print(year, "verified")
                continue
            dest = cache / year / digest[:16]
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "adopted-budget.pdf").write_bytes(pdf)
            (dest / "source.json").write_text(json.dumps(dict(label=label, url=url, page=page,
                sha256=digest, bytes=len(pdf)), indent=2), encoding="utf-8")
            if auto and not old:
                pending.append((year, dest))
            else:
                errors.append(f"{year}: new or revised filing staged for certificate review")
        except (OSError, ValueError, KeyError) as exc:
            errors.append(f"{year}: {exc}")
    if not errors:
        for year, dest in pending:
            prepare(year, dest, sources)
    return errors


if __name__ == "__main__":
    issues = monitor(json.loads((ROOT / "data/budget-sources.json").read_text(encoding="utf-8")), auto="--prepare-new" in sys.argv)
    for issue in issues:
        print("::error::" + issue)
    sys.exit(bool(issues))
