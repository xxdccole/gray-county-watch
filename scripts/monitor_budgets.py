"""Discover Gray County filings without overwriting a reviewed document."""
import hashlib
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


def monitor(sources, get=fetch, cache=CACHE):
    errors = []
    directories = {year: BASE + "/browse/files/categories/" + item["page"].rstrip("/").split("/")[-1]
                   for year, item in sources.items()}
    directories.update({y: url for y, url in PENDING.items() if y not in directories})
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
            errors.append(f"{year}: new or revised filing staged for certificate review")
        except (OSError, ValueError, KeyError) as exc:
            errors.append(f"{year}: {exc}")
    if max(directories) in sources:
        errors.append("Register the following state filing directory for the next budget cycle")
    return errors


if __name__ == "__main__":
    issues = monitor(json.loads((ROOT / "data/budget-sources.json").read_text(encoding="utf-8")))
    for issue in issues:
        print("::error::" + issue)
    sys.exit(bool(issues))
