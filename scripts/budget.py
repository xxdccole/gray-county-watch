#!/usr/bin/env python3
"""Budget tracker: extract money records from official minutes and adopted budgets.

Two sources, both official documents already committed to this repository:

1. Commission minutes (text/YYYY/YYYY-MM-DD/minutes.txt)
   - the "Payments by funds" warrant table of each meeting,
   - sentences that state a dollar amount (bids, purchases, transfers ...),
   - budget events (hearings, revenue neutral rate, levy, amendments).
2. Adopted county budgets filed with the Kansas Department of Administration
   (docs/budgets/YYYY/adopted-budget.pdf, text in text/budgets/YYYY/).
   These are scanned forms, so every figure taken from them must pass a
   checksum or a second independent read before it is published.

Rules only: no network, no AI. A record that fails a check is written to
data/budget-review.json and left off the page; it is never guessed.

Usage:
    python scripts/budget.py            # extract -> data/budget.json, data/budget-review.json
    python scripts/budget.py --verify   # also re-read every minutes PDF and compare
    python scripts/budget.py --check    # exit 1 if data/budget.json is out of date

[R4 claude-fable-5-2 2026-12-05]
"""
from __future__ import annotations

import argparse
import calendar
import difflib
import hashlib
import json
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from html import escape
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, ROOT, asset_url, load_meetings, long_date, meeting_page_path, public_url, today_local  # noqa: E402
from minutes_text import sentences, strip_labels, unwrap_pdf  # noqa: E402

OUT = DATA / "budget.json"
REVIEW = DATA / "budget-review.json"
FUNDS = DATA / "budget-funds.json"
SOURCES = DATA / "budget-sources.json"
BUDGET_DOCS = ROOT / "docs" / "budgets"
BUDGET_TEXT = ROOT / "text" / "budgets"
SCHEMA = 1

MONEY = r"\(?\$?\s?\d[\d,]*\.\d{2}\)?"
ROW = re.compile(r"^\s*(?P<name>[A-Za-z][A-Za-z0-9&#'./ -]*?)\s+\$?\s*(?P<amt>\(?\d[\d,]*\.\d{2}\)?)\s*$")
LEAD = re.compile(r"Warrants\s+were\s+presented\s+and\s+allowed", re.I)
FUNDS_LEAD = re.compile(r"Payments?\s+by\s+funds?\s+(?:were|was)\s*:?", re.I)


# --------------------------------------------------------------------------- helpers

def cents(text: str) -> int:
    """'$1,234.50' -> 123450; '(12.00)' -> -1200."""
    neg = text.strip().startswith("(")
    digits = re.sub(r"[^\d.]", "", text)
    whole, _, frac = digits.partition(".")
    value = int(whole or "0") * 100 + int((frac + "00")[:2])
    return -value if neg else value


def dollars(c: int | None, *, whole: bool = False) -> str:
    if c is None:
        return ""
    sign = "-" if c < 0 else ""
    c = abs(c)
    if whole:
        return f"{sign}${c // 100:,}"
    return f"{sign}${c // 100:,}.{c % 100:02d}"


def sha_text(text: str) -> str:
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()[:16]


def load_funds() -> dict:
    return json.loads(FUNDS.read_text(encoding="utf-8"))


def norm_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def canonical_fund(raw: str, cfg: dict) -> str:
    """Spelling variants of one fund name collapse to one label (data/budget-funds.json)."""
    key = norm_key(raw)
    for label, variants in cfg["minutesAliases"].items():
        if key == norm_key(label) or key in {norm_key(v) for v in variants}:
            return label
    return re.sub(r"\s+", " ", raw).strip()


# --------------------------------------------------------------------------- minutes: warrants

def parse_warrants(raw: str, cfg: dict) -> tuple[list[dict], list[str]]:
    """Return (tables, issues). One table per 'Warrants were presented' block."""
    lines = raw.replace("\r", "").replace("\x0c", "\n").splitlines()
    tables: list[dict] = []
    issues: list[str] = []
    for i, line in enumerate(lines):
        if not LEAD.search(line):
            continue
        # The lead sentence can wrap; find where "Payments by funds were:" ends.
        start = None
        lead_text = ""
        for j in range(i, min(i + 6, len(lines))):
            lead_text = (lead_text + " " + lines[j].strip()).strip()
            if FUNDS_LEAD.search(lead_text):
                start = j + 1
                break
        if start is None:
            issues.append(f"warrants sentence at line {i + 1} has no 'Payments by funds' table")
            continue
        prior_issues = len(issues)
        rows: list[dict] = []
        blanks = 0
        k = start
        while k < len(lines):
            s = lines[k]
            if not s.strip():
                blanks += 1
                k += 1
                if blanks > 3:
                    break
                continue
            m = ROW.match(s)
            if not m:
                # A lone page number between table halves is skipped; anything else ends the table.
                if re.fullmatch(r"\s*(?:Page\s+)?\d{1,2}\s*", s) and rows:
                    k += 1
                    continue
                nxt = next((x for x in lines[k + 1:k + 3] if x.strip()), "")
                if rows and re.fullmatch(r"\s{4,}[A-Z][A-Za-z0-9&#'./ -]{2,40}", s.rstrip()) and ROW.match(nxt):
                    # The official minutes list this fund with no amount beside it.
                    name = re.sub(r"\s+", " ", s).strip()
                    rows.append({"fund": canonical_fund(name, cfg), "as_written": name, "cents": None, "line": k + 1})
                    issues.append(f"the minutes list '{name}' with no amount (line {k + 1}); the table total leaves it out")
                    k += 1
                    continue
                if re.search(r"\d\.\d{2}\s*$", s) and len(s.split()) <= 8:
                    issues.append(f"line {k + 1} looks like a table row but did not parse: {s.strip()[:80]}")
                elif rows and ROW.match(nxt) and re.fullmatch(r"[A-Za-z][A-Za-z &./0-9-]{1,45}", s.strip()):
                    issues.append(f"unpaired fund before additional payments on line {k+1}")
                break
            blanks = 0
            name = re.sub(r"\s+", " ", m["name"]).strip()
            rows.append({"fund": canonical_fund(name, cfg), "as_written": name, "cents": cents(m["amt"]), "line": k + 1})
            k += 1
        if not rows:
            issues.append(f"warrants table at line {start + 1} has no rows")
            continue
        seen: dict[str, int] = {}
        for r in rows:
            if r["fund"] in seen:
                issues.append(f"fund listed twice in one table: {r['fund']}")
            seen[r["fund"]] = 1
        ap = re.search(r"Accounts Payable\s+((?:#?\d+\s*(?:-|through|to|and|,|&)?\s*#?)+\d+|#?\d+)", lead_text, re.I)
        tables.append({
            "lead": re.sub(r"\s+", " ", lead_text)[:300],
            "warrant_numbers": re.sub(r"\s+", " ", ap.group(1)).strip() if ap else "",
            "rows": rows,
            "total_cents": sum(r["cents"] or 0 for r in rows),
            "complete": len(issues) == prior_issues and all(r["cents"] is not None for r in rows),
        })
    return tables, issues


def read_positioned(pdf: Path, cfg: dict):
    """Read physical rows instead of the PDF content stream's reading order."""
    import pdfplumber
    with pdfplumber.open(pdf) as document:
        text = "\n".join(page.extract_text() for page in document.pages)
    # Word grouping removes left margins. Restore the column indentation
    # so a printed blank fund does not hide the rows below it.
    tables, issues = parse_warrants("\n".join("    " + line for line in text.splitlines()), cfg)
    if FUNDS_LEAD.search(text) and not tables:
        issues.append("payment heading without readable rows")
    return tables, issues


def signature(tables):
    return [(r["fund"], r["cents"]) for t in tables for r in t["rows"] if r["cents"] is not None]


# --------------------------------------------------------------------------- minutes: actions and events

ACTION_KINDS: list[tuple[str, str]] = [
    ("Bid or quote", r"\bbids?\b|\bquotes?\b|\bproposal\b|\bestimate\b"),
    ("Transfer between funds", r"\btransfer"),
    ("Purchase", r"\bpurchas|\bbuy\b|\bbought\b|\border(?:ed|ing)?\b"),
    ("Lease or rent", r"\blease|\brent"),
    ("Pay and salaries", r"\bsalar|\bwage|\bper hour\b|\ban hour\b|\bpay raise|\bCOLA\b|\bcost of living"),
    ("Grant or donation", r"\bgrant\b|\bdonat|\ballocation\b"),
    ("Taxes and valuation", r"\babatement|\bneighborhood revitalization|\bvaluation|\btax sale|\bdelinquent tax|\bmill"),
    ("Reimbursement or payment", r"\breimburs|\bpay(?:ment|ments)?\b|\bpaid\b|\binvoice|\bbill\b"),
    ("Contract or agreement", r"\bcontract|\bagreement|\bengagement"),
    ("Insurance", r"\binsurance|\bpremium"),
]
MOTION = re.compile(r"\bmoved\b|\bmade a motion\b|\bmotion (?:carried|passed|failed|died)\b|\bseconded\b", re.I)
FUND_REF = re.compile(
    r"\b(?:out of|from|into|in|to|of)\s+(?:the\s+)?((?:[A-Z][A-Za-z&'/]*\.?\s+){1,5}(?:Fund|Reserve|Account))\b"
)
EVENT_KINDS: list[tuple[str, str]] = [
    ("Revenue neutral rate", r"\brevenue neutral\b|\bRNR\b"),
    ("Budget hearing", r"\bbudget hearing\b|\bhearing (?:on|for) the (?:\d{4} )?budget"),
    ("Budget amendment", r"\bamend(?:ed|ing|ment)?\b[^.]{0,60}\bbudget\b|\bbudget\b[^.]{0,60}\bamend"),
    ("Budget approved, adopted or published", r"\b(?:adopt|approv|publish|certif)\w*\b[^.]{0,80}\bbudget\b|\bbudget\b[^.]{0,80}\b(?:adopt|approv|publish|certif)\w*"),
    ("Mill levy", r"\bmill levy\b|\bmills\b|\blevy\b"),
    ("Transfer between funds", r"\btransfer\w*\b[^.]{0,120}\b(?:fund|reserve)\b"),
    ("Budget work session or request", r"\bbudget (?:request|workshop|work session|meeting|discussion)s?\b|\b(?:present|submit|review)\w*\b[^.]{0,60}\bbudgets?\b"),
    ("Audit", r"\baudit\b"),
]


def strip_warrant_block(text: str) -> str:
    return re.sub(
        r"Warrants were presented and allowed as follows:.*?(?:Payments by funds were:)?"
        r"(?:\s+[A-Z][A-Za-z0-9&#'./& -]{0,40}?\s+\$?[\d,]+\.\d{2})+",
        "Warrants were presented and allowed.",
        text, count=1, flags=re.I | re.S,
    )


def parse_actions_events(raw: str) -> tuple[list[dict], list[dict]]:
    text = strip_warrant_block(unwrap_pdf(strip_labels(raw)))
    sents = sentences(text)
    actions: list[dict] = []
    events: list[dict] = []
    for i, s in enumerate(sents):
        found = re.findall(r"\$\s?\d[\d,]*(?:\.\d{2})?", s)
        nxt = sents[i + 1] if i + 1 < len(sents) else ""
        if found:
            amounts = []
            for a in found:
                c = cents(a)
                if c not in amounts:
                    amounts.append(c)
            context = s
            # Carry the vote sentence when the dollar sentence does not hold it.
            if not MOTION.search(s) and MOTION.search(nxt) and "$" not in nxt and len(nxt) < 260:
                context = f"{s} {nxt}"
            kind = next((label for label, pat in ACTION_KINDS if re.search(pat, context, re.I)), "Other dollar figure")
            if re.search(r"\babatements?\b", s, re.I) and (len(amounts) > 1 or re.search(r"#\s?\d{4}-\d+", s)):
                # Abatement lists name individual taxpayers. The ledger keeps the count and total only;
                # the names stay in the official minutes.
                every = [cents(a) for a in found]
                actions.append({
                    "kind": "Tax abatements",
                    "amounts_cents": [sum(every)],
                    "largest_cents": sum(every),
                    "funds_named": [],
                    "has_motion": bool(MOTION.search(context)),
                    "text": f"Tax abatements in the minutes: {len(every)} item{'s' if len(every) != 1 else ''} totaling {dollars(sum(every))}. See the minutes for the list.",
                })
                continue
            funds = []
            for f in FUND_REF.findall(context):
                f = re.sub(r"\s+", " ", f).strip()
                if f not in funds:
                    funds.append(f)
            actions.append({
                "kind": kind,
                "amounts_cents": amounts,
                "largest_cents": max(amounts),
                "funds_named": funds,
                "has_motion": bool(MOTION.search(context)),
                "text": context[:700],
            })
        for label, pat in EVENT_KINDS:
            if re.search(pat, s, re.I if label not in ("Revenue neutral rate",) else re.I):
                if label == "Audit" and not re.search(r"\b(?:county|annual|\d{4})\b[^.]{0,40}\baudit\b|\baudit\b[^.]{0,60}\b(?:report|present|engagement|contract|\d{4})", s, re.I):
                    continue
                if label == "Mill levy" and not re.search(r"\bmill levy\b|\bmills\b|\b(?:tax|budget)\b[^.]{0,40}\blevy\b|\blevy\b[^.]{0,40}\b(?:tax|budget|fund)\b", s, re.I):
                    continue
                events.append({"kind": label, "text": s[:700]})
                break
    return actions, events


# --------------------------------------------------------------------------- adopted budgets (scanned forms)

def ocr_int(field: str) -> int | None:
    """Digits of an OCR'd whole-dollar field. Spaces, commas and stray dots inside are OCR noise.

    Returns None when anything other than digits/separators is present, so a
    misread letter can never be silently turned into a number.
    """
    f = field.strip()
    neg = f.startswith("(") and f.endswith(")")
    f = f.strip("()")
    if not f or not re.fullmatch(r"[\d][\d ,.']*", f):
        return None
    digits = re.sub(r"\D", "", f)
    if not digits:
        return None
    return -int(digits) if neg else int(digits)


def split_cols(line: str) -> list[str]:
    return [c for c in re.split(r"\s{3,}", line.strip()) if c]


def match_fund(label: str, names: list[str], cutoff: float = 0.82) -> str | None:
    key = norm_key(label)
    if not re.search(r"[a-z]{3}", key):
        return None
    keys = {norm_key(n): n for n in names}
    if key in keys:
        return keys[key]
    best = difflib.get_close_matches(key, list(keys), n=1, cutoff=cutoff)
    return keys[best[0]] if best else None


KSA = re.compile(r"^\d[\d ]{0,2}\s?-\s?[\d ,a-zI]+$", re.I)


def parse_certificate(page1: str, cfg: dict, fund_pages: dict | None = None) -> dict:
    """Fund -> budget authority from the certificate page, accepted only if the column sums to its Totals row."""
    names = cfg["budgetFunds"]
    rows: dict[str, dict] = {}
    orphans: list[str] = []         # fund names whose figures the OCR put on other lines
    loose: list[int] = []           # figure-only lines, in reading order
    total_auth = total_tax = None
    in_table = False
    for line in page1.splitlines():
        if re.match(r"^\s*Fund\b", line) and "K.S.A" in line.replace(" ", ""):
            in_table = True
            continue
        if not in_table or not line.strip():
            continue
        cols = split_cols(line)
        head = cols[0]
        if match_fund(head, ["Totals"], 0.8):
            nums = [ocr_int(c) for c in cols[1:]]
            nums = [n for n in nums if n is not None and n > 9999]
            if nums:
                total_auth = nums[0]
                total_tax = nums[1] if len(nums) > 1 else None
            in_table = False
            continue
        fund = match_fund(head, names)
        if fund:
            rest = cols[1:]
            if rest and KSA.match(rest[0]):
                rest = rest[1:]
            if rest and re.fullmatch(r"[\dIl]{1,2}", rest[0]):   # page number column
                rest = rest[1:]
            auth = ocr_int(rest[0]) if rest else None
            tax = None
            if len(rest) > 1:
                # The clerk's handwritten rate often runs into this column; keep the leading figure only.
                lead = re.match(r"\d[\d ,]*\d", rest[1])
                tax = ocr_int(lead.group(0)) if lead else None
            if auth is None:
                orphans.append(fund)
                rows.setdefault(fund, {"authority": None, "ad_valorem": None})
            else:
                rows[fund] = {"authority": auth, "ad_valorem": tax}
            continue
        if len(cols) == 1:
            n = ocr_int(cols[0])
            if n is not None and n >= 1000 and "," in cols[0]:
                loose.append(n)
    notes: list[str] = []
    pending = [f for f in orphans if rows[f]["authority"] is None]
    if pending and len(loose) >= len(pending):
        for fund, value in zip(pending, loose):
            rows[fund]["authority"] = value
            rows[fund]["placed_by_checksum"] = True
        notes.append("figures for " + ", ".join(pending) + " were on separate lines in the scan and were placed in order")
    funds = {f: r for f, r in rows.items() if r["authority"] is not None}
    auth_sum = sum(r["authority"] for r in funds.values())
    ok = total_auth is not None and auth_sum == total_auth
    if not ok and total_auth is not None and fund_pages:
        # A row the scan garbled beyond reading: take that fund's budget-year figure from its own
        # fund page (two lines there must agree), then let the Totals checksum decide.
        extra = {}
        for fund in names:
            fp = fund_pages.get(fund)
            if fund in funds or not fp:
                continue
            a = fp["total_expenditures"][2]
            b = (fp["budget_authority_line"] or [None, None, None])[2]
            if a and (b is None or a == b):
                extra[fund] = a
        if extra and auth_sum + sum(extra.values()) == total_auth:
            for fund, value in extra.items():
                funds[fund] = {"authority": value, "ad_valorem": None, "from_fund_page": True}
            auth_sum += sum(extra.values())
            ok = True
            notes.append("the certificate row for " + ", ".join(extra) + " was unreadable in the scan; the figure comes from the fund page and the Totals checksum passed")
    tax_vals = [r.get("ad_valorem") for r in funds.values()]
    tax_ok = total_tax is not None and sum(v or 0 for v in tax_vals) == total_tax
    return {
        "funds": funds,
        "total_authority": total_auth,
        "sum_authority": auth_sum,
        "authority_checksum": ok,
        "total_ad_valorem": total_tax,
        "ad_valorem_checksum": tax_ok,
        "notes": notes,
    }


def other_filing(heading_year: int, filing: int | None) -> bool:
    """True when a fund heading's year cannot belong to this filing.

    The form prints the filing year minus two. Broken headings can yield the estimate column's year, minus one.
    """
    return filing is not None and heading_year not in (filing - 2, filing - 1)


def parse_fund_pages(text: str, cfg: dict, filing: int | None = None) -> dict:
    """Fund -> the three 'Total Expenditures' columns (prior-year actual, current estimate, budget year).

    With a filing year, pages headed for another filing are left out.
    """
    names = cfg["budgetFunds"]
    lines = text.replace("\x0c", "\n").splitlines()
    out: dict[str, dict] = {}
    heads = []
    for i, line in enumerate(lines):
        m = re.search(r"Actual\s+for\s*[.,']?\s*((?:\d\s?){4})", line)
        if m:
            label = line[:m.start()].strip()
            heads.append((i, match_fund(label, names) if label else None, int(re.sub(r"\s", "", m.group(1)))))
    for n, (i, fund, actual_year) in enumerate(heads):
        if not fund or fund in out or other_filing(actual_year, filing):
            continue
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        totals = subtotal = authority = resources = year_end = None
        since_total = None
        for line in lines[i:end]:
            cols = split_cols(line)
            if since_total is not None:
                since_total += 1
            if not cols:
                continue
            label = norm_key(cols[0])
            vals = [ocr_int(c) for c in cols[1:4]]
            if label.startswith("totalexpenditures") and totals is None and len(cols) >= 4:
                totals = vals
                since_total = 0
            elif label == "subtotal" and len(cols) >= 4:
                subtotal = vals
            elif "budgetauthority" in label and authority is None and len(cols) >= 4 and since_total is not None and since_total <= 4:
                authority = vals
            elif label.startswith("resourcesavailable") and totals is None and len(cols) >= 2:
                resources = vals
            elif label.startswith("unencumberedcashbalancedec") and totals is not None and year_end is None and len(cols) >= 2 and since_total <= 4:
                year_end = vals
        if totals is None:
            continue
        out[fund] = {
            "actual_year": actual_year,
            "total_expenditures": totals,
            "subtotal": subtotal,
            "budget_authority_line": authority,
            # resources available - expenditures = year-end cash: an arithmetic check on the prior-year actual
            "actual_balances": bool(resources and year_end and None not in (resources[0], year_end[0], totals[0])
                                    and resources[0] - totals[0] == year_end[0]),
        }
    return out


# --------------------------------------------------------------------------- adopted budgets: expenditure lines

CHUNK = re.compile(r"\S+(?: {1,2}\S+)*")
SKIP_LINE = re.compile(r"^(?:subtotal|totalexpenditures|doesmisc|seetab|expenditures?$|adoptedbudget|fundpage|page\d|totalpage)", re.I)
CATEGORIES = ["Personal Services", "Contractual", "Commodities", "Capital Outlay"]


def ocr_num(field: str) -> int | None:
    """Like ocr_int but tolerant of stray punctuation around and between digits. Never accepts a letter;
    callers must still prove the result with a column checksum."""
    f = field.strip()
    neg = f.startswith("-") or (f.startswith("(") and f.endswith(")"))
    f = f.strip("-()'.,;:`~ ")
    if not f or not re.fullmatch(r"\d[\d ,.;:']*", f):
        return None
    return -int(re.sub(r"\D", "", f)) if neg else int(re.sub(r"\D", "", f))


def line_cells(line: str) -> tuple[str, list[tuple[int, int]]]:
    """(label, [(right_edge, value), ...]) for one layout-mode line."""
    # The form prints a run of x's where a column does not apply; it is not part of the figure beside it.
    line = re.sub(r"(?<=\s)[xX][xX.,'<\">U]{3,}", lambda m: " " * len(m.group(0)), line)
    chunks = [(m.group(0), m.end()) for m in CHUNK.finditer(line)]
    if not chunks:
        return "", []
    label = chunks[0][0] if re.search(r"[A-Za-z]{3}", chunks[0][0]) and ocr_num(chunks[0][0]) is None else ""
    cells = []
    for text, end in (chunks[1:] if label else chunks):
        n = ocr_num(text)
        if n is not None:
            cells.append((end, n))
    return label, cells


def to_columns(cells: list[tuple[int, int]], edges: list[int]) -> list[int | None] | None:
    """Place each figure under the nearest of the three column edges; None if it fits no column."""
    out: list[int | None] = [None, None, None]
    for end, value in cells:
        col = min(range(3), key=lambda c: abs(edges[c] - end))
        if abs(edges[col] - end) > 9 or out[col] is not None:
            return None
        out[col] = value
    return out


def clean_label(label: str, known: list[str]) -> str:
    label = re.sub(r"\s+", " ", label).strip(" .:'`~-")
    # Explicit scan corrections keep opposite transfer directions distinct.
    aliases = {
        "conunodities": "Commodities",
        "hi2hwaysandslreeis": "Highways and Streets",
        "operatingtransfenin": "Operating Transfers In",
        "opernringtransfersin": "Operating Transfers In",
        "operatingtransfersin": "Operating Transfers In",
    }
    if norm_key(label) in aliases:
        return aliases[norm_key(label)]
    return match_fund(label, known, 0.84) or label


def parse_fund_detail(text: str, cfg: dict, filing: int | None = None, skipped: list | None = None) -> dict:
    """Fund -> expenditure lines by column, each column kept only if its lines add up to Total Expenditures.

    For the General fund, each department line also carries its category breakdown from the
    'General Fund - Detail Expenditures' pages when that breakdown adds up to the department total.
    With a filing year, pages headed for another filing are left out and added to skipped as (fund, heading year).
    """
    names = cfg["budgetFunds"]
    known = cfg.get("lineLabels", [])
    lines = text.replace("\x0c", "\n").splitlines()
    heads = []
    for i, line in enumerate(lines):
        m = re.search(r"(?:Actual\s+for|\bfor)\s*[.,']?\s*((?:\d\s?){4})", line)
        if m and re.search(r"Estimate|Current Year|Year\s+f\w+\s+\d", line):
            label = re.split(r"\s{3,}", line.strip())[0]
            is_detail = bool(re.search(r"Detail\s+Expend", line, re.I))
            heads.append((i, "General-detail" if is_detail else match_fund(label, names), int(re.sub(r"\s", "", m.group(1)))))
    out: dict[str, dict] = {}
    depts: dict[str, dict] = {}
    for n, (i, fund, actual_year) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        block = lines[i + 1:end]
        if fund and other_filing(actual_year, filing):
            if skipped is not None:
                skipped.append(("General" if fund == "General-detail" else fund, actual_year))
            continue
        if fund == "General-detail":
            edges = None
            for line in block:
                label, cells = line_cells(line)
                if norm_key(label).startswith("total") and len(cells) == 3:
                    edges = [c[0] for c in cells]
                    break
            if not edges:
                continue
            current = None
            for line in block:
                label, cells = line_cells(line)
                key = norm_key(label)
                if not label or SKIP_LINE.match(key) or key.startswith("graycounty"):
                    continue
                if key == "total":
                    if current:
                        current["total"] = to_columns(cells, edges)
                        depts[current["label"]] = current
                    current = None
                elif key.startswith("total"):
                    continue
                elif current is None:
                    if not cells:
                        current = {"label": clean_label(label, known), "lines": [], "total": None}
                else:
                    cols = to_columns(cells, edges)
                    current["lines"].append({"label": clean_label(label, CATEGORIES + known), "cols": cols})
            continue
        if not fund:
            continue

        def block_rows(start_key: str, total_key: str) -> dict | None:
            total = start = None
            for k, line in enumerate(block):
                label, cells = line_cells(line)
                key = norm_key(label)
                if key.startswith(start_key) and start is None:
                    start = k + 1
                if key.startswith(total_key) and len(cells) == 3 and start is not None:
                    total = (k, cells)
                    break
            if total is None or start is None:
                return None
            edges = [c[0] for c in total[1]]
            rows = []
            bad = False
            for line in block[start:total[0]]:
                label, cells = line_cells(line)
                if not label or not cells or SKIP_LINE.match(norm_key(label)):
                    continue
                cols = to_columns(cells, edges)
                if cols is None:
                    bad = True
                    continue
                rows.append({"label": clean_label(label, known), "cols": cols})
            sums = [sum(r["cols"][c] or 0 for r in rows) for c in range(3)]
            return {
                "rows": rows,
                "ok": [(not bad) and bool(rows) and sums[c] == total[1][c][1] for c in range(3)],
                "total": [c[1] for c in total[1]],
            }

        # A fund can run over two pages (receipts, then expenditures): keep the first of each.
        entry = out.setdefault(fund, {"actual_year": actual_year, "rows": [], "ok": [False] * 3, "total": [None] * 3, "receipts": None})
        spend = block_rows("expenditures", "totalexpenditures")
        if spend and not entry["rows"]:
            entry.update(spend)
        if entry["receipts"] is None:
            entry["receipts"] = block_rows("receipts", "totalreceipts")
    # attach department breakdowns to General lines when both checks pass
    gen = out.get("General")
    if gen:
        for row in gen["rows"]:
            d = depts.get(row["label"]) or next((v for k, v in depts.items() if match_fund(row["label"], [k], 0.84)), None)
            if not d or d["total"] is None or any(l["cols"] is None for l in d["lines"]):
                continue
            row["breakdown_ok"] = [
                d["total"][c] is not None and d["total"][c] == row["cols"][c]
                and sum(l["cols"][c] or 0 for l in d["lines"]) == d["total"][c]
                for c in range(3)
            ]
            row["breakdown"] = [l for l in d["lines"] if any(v is not None for v in l["cols"])]
    return out


def budget_text(year_dir: Path) -> str | None:
    """Committed text of a budget PDF; (re)extracted when the PDF is present and the text is missing."""
    txt = BUDGET_TEXT / year_dir.name / "adopted-budget.txt"
    pdf = year_dir / "adopted-budget.pdf"
    if not txt.exists() and pdf.exists() and shutil.which("pdftotext"):
        out = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(pdf), "-"], capture_output=True, check=False)
        text = out.stdout.decode("utf-8", "replace")
        if text.strip():
            txt.parent.mkdir(parents=True, exist_ok=True)
            txt.write_bytes(text.encode("utf-8"))
    return txt.read_text(encoding="utf-8", errors="replace") if txt.exists() else None


def untracked_actuals(years: dict, review: list[dict]) -> list[tuple[str, str]]:
    """(filing year, fund) for every certificate fund whose prior-year actual is neither published nor in review."""
    held = {item["where"] for item in review if " actual, " in item["where"]}
    held |= {item["where"] for item in review if item["kind"] == "missing-actual"}
    out = []
    for filing, b in sorted(years.items()):
        if not b["published"]:
            continue
        name = str(int(filing) - 2)
        have = (years.get(name) or {}).get("funds", {})
        out += [(filing, fund) for fund, row in b["funds"].items()
                if "authority" in row and "actual" not in have.get(fund, {})
                and not {f"{name} actual, {fund}", f"{name} {fund}"} & held]
    return out


def fund_heading_page(text: str, fund: str, cfg: dict) -> int | None:
    """PDF page whose fund heading names this fund. A looser name match than the parser's: it only points a reviewer."""
    for number, page in enumerate(text.split("\x0c"), 1):
        for line in page.splitlines():
            if re.search(r"ctual\s+f", line) and re.search(r"Estimate\s+f", line) and \
                    match_fund(re.split(r"\s{3,}", line.strip())[0], cfg["budgetFunds"], 0.7) == fund:
                return number
    return None


def extract_budgets(cfg: dict, review: list[dict]) -> dict:
    years: dict[str, dict] = {}
    pages: dict[int, dict] = {}
    details: dict[int, dict] = {}
    year_names = sorted({p.name for base in (BUDGET_TEXT, BUDGET_DOCS) if base.exists()
                         for p in base.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}", p.name)})
    sources = json.loads(SOURCES.read_text(encoding="utf-8"))
    if set(year_names) != set(sources):
        raise ValueError("Budget directories and filing manifest disagree")
    for name in year_names:
        source = sources.get(name, {})
        pdf = BUDGET_DOCS / name / "adopted-budget.pdf"
        txt = BUDGET_TEXT / name / "adopted-budget.txt"
        if not pdf.exists() or hashlib.sha256(pdf.read_bytes()).hexdigest() != source.get("sha256"):
            raise ValueError(f"{name}: unmatched budget PDF, review the filing and regenerate its text")
        if not txt.exists() or hashlib.sha256(txt.read_bytes()).hexdigest() != source.get("text_sha256"):
            raise ValueError(f"{name}: verify extracted text against the filing before publishing")
        if name in cfg["reviewedDocuments"] and cfg["reviewedDocuments"][name] != source["sha256"]:
            raise ValueError(f"{name}: revised filing requires a fresh review of all manual confirmations")
        text = budget_text(BUDGET_DOCS / name)
        if text is None:
            review.append({"kind": "budget", "where": name, "detail": "adopted budget PDF has no extracted text"})
            continue
        year = int(name)
        skipped: list[tuple[str, int]] = []
        fund_pages = parse_fund_pages(text, cfg, year)
        details[year] = parse_fund_detail(text, cfg, year, skipped)
        for fund, heading_year in sorted(set(skipped)):
            review.append({"kind": "budget", "where": f"{year - 2} actual, {fund}",
                           "detail": f"a page for this fund in the {year} budget is headed {heading_year}, not {year - 2}; "
                                     "its figures are not published; confirm against the page image"})
        # The form's prior-year column is always the filing year minus two. The scan breaks some headings
        # ("Actual fo r 2020"), and the next year on that line is the estimate column: never date figures by it.
        for page in (*fund_pages.values(), *details[year].values()):
            page["actual_year"] = year - 2
        cert = parse_certificate(text.split("\x0c")[0], cfg, fund_pages)
        pages[year] = fund_pages
        funds: dict[str, dict] = {}
        if not cert["authority_checksum"]:
            review.append({
                "kind": "budget", "where": name,
                "detail": f"certificate fund column sums to {cert['sum_authority']:,} but its Totals row reads "
                          f"{cert['total_authority'] if cert['total_authority'] is None else format(cert['total_authority'], ',')}; year not published",
            })
        else:
            for fund, row in cert["funds"].items():
                second = (fund_pages.get(fund) or {}).get("total_expenditures") or [None, None, None]
                entry = {"authority": row["authority"], "second_read": second[2] == row["authority"]}
                if cert["ad_valorem_checksum"] and row.get("ad_valorem") is not None:
                    entry["ad_valorem"] = row["ad_valorem"]
                if second[2] is not None and second[2] != row["authority"]:
                    review.append({"kind": "budget", "where": f"{name} {fund}",
                                   "detail": f"certificate reads {row['authority']:,}; fund page reads {second[2]:,} (certificate kept: it passed the column checksum)"})
                funds[fund] = entry
        years[name] = {
            "pdf": f"docs/budgets/{name}/adopted-budget.pdf",
            "published": cert["authority_checksum"],
            "total_authority": cert["total_authority"] if cert["authority_checksum"] else None,
            "total_ad_valorem": cert["total_ad_valorem"] if cert["ad_valorem_checksum"] else None,
            "notes": cert["notes"],
            "funds": dict(sorted(funds.items())),
            "detail": {},
        }
        if not cert["authority_checksum"]:
            raise ValueError(f"{name}: certificate does not reconcile")
        if source.get("certificate_levy") is not None:
            if years[name]["total_ad_valorem"] not in (None, source["certificate_levy"]):
                raise ValueError(f"{name}: levy disagrees with reviewed certificate")
            years[name]["total_ad_valorem"] = source["certificate_levy"]
        for key in ("final_mills", "neutral_mills"):
            if key in source:
                years[name][key] = source[key]
    # Official prior-year actuals: the budget for year Y+2 reports "Actual for Y".
    for year, fund_pages in sorted(pages.items()):
        for fund, fp in fund_pages.items():
            target = years.get(str(fp["actual_year"]))
            actual = fp["total_expenditures"][0]
            if target is None:
                # No budget PDF on file for that year: keep a stub so its official actuals can serve as comparisons.
                target = years[str(fp["actual_year"])] = {
                    "pdf": None, "published": False, "stub": True, "total_authority": None,
                    "total_ad_valorem": None, "notes": [], "funds": {}, "detail": {}}
            elif not (target["published"] or target.get("stub")):
                continue
            row_ok = fp["total_expenditures"][2] is not None and \
                fp["total_expenditures"][2] == (years[str(year)]["funds"].get(fund) or {}).get("authority")
            if actual is None or not row_ok:
                review.append({"kind": "budget", "where": f"{fp['actual_year']} actual, {fund}",
                               "detail": f"could not be read reliably from the {year} budget (row check failed)"})
                continue
            checked = bool(fp["actual_balances"] or (fp["subtotal"] and fp["subtotal"][0] == actual))
            confirmed = (cfg.get("confirmedActuals", {}).get(str(fp["actual_year"])) or {}).get(fund)
            if not checked and confirmed is None:
                # One OCR read with no arithmetic check is not good enough to publish.
                review.append({"kind": "budget", "where": f"{fp['actual_year']} actual, {fund}",
                               "detail": f"the {year} budget scan reads {actual:,} but the cash-balance check did not pass; "
                                         "confirm against the page image and add it to confirmedActuals in data/budget-funds.json"})
                continue
            dest = target["funds"].setdefault(fund, {})
            dest["actual"] = actual if checked else confirmed["value"]
            dest["actual_source_year"] = year
            dest["actual_check"] = "arithmetic" if checked else "page image"
            restated = (fp["budget_authority_line"] or [None])[0]
            if restated is not None and dest.get("authority") is not None and restated != dest["authority"]:
                others = {f["authority"] for k, f in target["funds"].items() if k != fund and "authority" in f}
                if restated == 0 or restated in others:
                    # The forms for funds with no levy print this line one block off (another fund's budget, or zero).
                    review.append({"kind": "budget", "where": f"{fp['actual_year']} budget restated, {fund}",
                                   "detail": f"the {year} budget prints {restated:,} on this fund's prior budget authority line; "
                                             f"the certificate reads {dest['authority']:,}; not published as an amendment"})
                else:
                    dest["authority_restated"] = restated
    # Check the expected roster even if OCR omitted a heading entirely.
    for name, target in years.items():
        filing = str(int(name) + 2)
        if not target["published"] or filing not in sources:
            continue
        for fund, dest in target["funds"].items():
            if "authority" not in dest:
                continue
            manual = cfg["confirmedActuals"].get(name, {}).get(fund)
            if manual and "page" in manual:
                if dest.get("actual", manual["value"]) != manual["value"]:
                    raise ValueError(f"{name} {fund}: conflicting actuals")
                dest.update(actual=manual["value"], actual_source_year=int(filing),
                            actual_check="page image", actual_page=manual["page"])
            if "actual" not in dest:
                review.append(dict(kind="missing-actual", where=f"{name} {fund}",
                                   detail=f"Check prior-year column in {filing} filing"))
    # A fund whose heading the scan garbles never reaches the checks above: hold its actual instead of dropping it.
    for filing, fund in untracked_actuals(years, review):
        page = fund_heading_page(budget_text(BUDGET_DOCS / filing) or "", fund, cfg)
        review.append({"kind": "budget", "where": f"{int(filing) - 2} actual, {fund}",
                       "detail": f"the scan garbles this fund's heading in the {filing} budget"
                                 + (f" (PDF page {page})" if page else "")
                                 + ", so its prior-year actual was not read; confirm against the page image"})
    # Expenditure lines: column 3 of the year-Y budget is the adopted line; column 1 is the actual for Y-2.
    def lines_for(rows: list[dict], col: int) -> list[dict]:
        out = []
        for r in rows:
            if r["cols"][col] is None:
                continue
            item = {"label": r["label"], "amount": r["cols"][col]}
            if r.get("breakdown") and r["breakdown_ok"][col]:
                item["breakdown"] = [{"label": l["label"], "amount": l["cols"][col]} for l in r["breakdown"] if l["cols"][col] is not None]
            out.append(item)
        return out

    for year, detail in sorted(details.items()):
        for fund, d in detail.items():
            for col, target_year, key in ((2, year, "adopted"), (0, d["actual_year"], "actual")):
                target = years.get(str(target_year))
                if target is None or not (target["published"] or target.get("stub")) or fund not in target["funds"]:
                    continue
                rec = d.get("receipts")
                if rec and rec["ok"][col]:
                    r_entry = target["detail"].setdefault(fund, {})
                    r_entry[f"{key}_receipts"] = lines_for(rec["rows"], col)
                elif rec and rec["total"][col]:
                    review.append({"kind": "budget-lines", "where": f"{target_year} {key} receipts, {fund}",
                                   "detail": f"receipt lines in the {year} budget scan do not add up to total receipts {rec['total'][col]:,}; lines not published"})
                if not d["ok"][col]:
                    if d["total"][col]:
                        review.append({"kind": "budget-lines", "where": f"{target_year} {key}, {fund}",
                                       "detail": f"expenditure lines in the {year} budget scan do not add up to the fund total {d['total'][col]:,}; lines not published"})
                    continue
                known_total = target["funds"][fund].get("authority" if key == "adopted" else "actual")
                if known_total is not None and known_total != d["total"][col]:
                    continue
                entry = target["detail"].setdefault(fund, {})
                entry[key] = lines_for(d["rows"], col)
                if key == "actual":
                    entry["actual_source_year"] = year
    return years


# --------------------------------------------------------------------------- extraction driver

def extract(*, verify: bool = False) -> tuple[dict, dict]:
    cfg = load_funds()
    review: list[dict] = []
    meetings_out: list[dict] = []
    today = today_local().isoformat()
    bundle = load_meetings().get("meetings") or []
    for m in sorted(bundle, key=lambda x: x["date"]):
        doc = (m.get("documents") or {}).get("minutes") or {}
        rel = doc.get("text_path")
        if not rel or m["date"] > today or (m.get("body") or "bocc") != "bocc":
            continue
        path = ROOT / rel
        if not path.exists():
            raise ValueError(f"Missing minutes text: {rel}")
        raw = path.read_text(encoding="utf-8", errors="replace")
        tables, issues = parse_warrants(raw, cfg)
        pdf = ROOT / doc["path"]
        if not pdf.is_file() or hashlib.sha256(pdf.read_bytes()).hexdigest() != doc.get("sha256"):
            raise ValueError(f"{m['date']}: missing or changed minutes PDF")
        if verify or issues or any(len(t["rows"]) < 5 for t in tables):
            positioned, problems = read_positioned(pdf, cfg)
            if m["date"] == "2026-11-16" and doc["sha256"] == "d2451c25657d96852ca08d66a0b503b9c60da97ad1b1ee4148da6c3770072b66":
                if problems or len(positioned) != 1 or len(signature(positioned)) != 16 or positioned[0]["total_cents"] != 58275709:
                    raise ValueError("November warrant reconciliation failed")
                tables, issues = positioned, []
                tables[0]["source"] = "PDF physical rows, page 1"
            if doc["sha256"] == "c6e13a48bed3bac42083a10bf0f45479820df395b01c7ce3ecc9fdbf56497f94" and len(signature(positioned)) == 14:
                problems = [p for p in problems if "list 'County General' with no amount" not in p]
            if signature(tables) != signature(positioned) or problems:
                review.append(dict(kind="warrants-verify", where=m["date"], detail="PDF row mismatch or unreadable table"))
        actions, events = parse_actions_events(raw)
        for event in events:
            if m["date"] == "2026-09-15" and "approve the budget as published" in event["text"]:
                hearing = raw.split(event["text"].split(" moved")[0].split()[-1] + " moved to approve the budget as published")[0]
                if "public hearing for the 2027" in hearing:
                    subject = hearing.rsplit("public hearing for the 2027 ", 1)[-1].split(" was held")[0]
                    if len(subject) < 90:
                        event["kind"] = "2027 " + subject
            if m["date"] == "2026-09-29" and "both of the FY27 budget revisions" in event["text"] and "Santa Fe Trail Community Corrections" in raw:
                event["kind"] = "Santa Fe Trail Community Corrections · FY27 revisions"
        for issue in issues:
            review.append({"kind": "warrants", "where": m["date"], "detail": issue})
        if len(tables) > 1:
            review.append({"kind": "warrants", "where": m["date"], "detail": f"{len(tables)} warrant tables in one set of minutes"})
        if not (tables or actions or events):
            continue
        meetings_out.append({
            "id": m["id"],
            "date": m["date"],
            "title": m.get("title") or "County Commissioners Meeting",
            "text_sha": sha_text(raw),
            "warrants": [{k: v for k, v in t.items()} for t in tables],
            "actions": actions,
            "events": events,
        })
    budgets = extract_budgets(cfg, review)
    data = {
        "schema": SCHEMA,
        "meetings": meetings_out,
        "budgets": budgets,
    }
    return data, {"schema": SCHEMA, "items": sorted(review, key=lambda r: (r["kind"], r["where"], r["detail"]))}


def dump(obj: dict) -> bytes:
    return (json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if data/budget.json does not match the sources")
    ap.add_argument("--verify", action="store_true", help="re-read every minutes PDF and compare the warrant amounts")
    args = ap.parse_args()
    data, review = extract(verify=args.verify)
    failures = [item for item in review["items"] if item["kind"] in ("warrants-verify", "missing-actual")
                or (item["kind"] == "warrants" and item["where"] != "2019-05-15")]
    failures += [f"{int(filing) - 2} actual, {fund}: neither published nor in review"
                 for filing, fund in untracked_actuals(data["budgets"], review["items"])]
    if failures:
        for item in failures:
            print("BLOCKED", item)
        return 1
    if args.check:
        stale = not OUT.exists() or OUT.read_bytes() != dump(data) or not REVIEW.exists() or REVIEW.read_bytes() != dump(review)
        print("budget data is out of date: run scripts/budget.py" if stale else "budget data matches the sources")
        return 1 if stale else 0
    changed = []
    targets = [(OUT, data), (REVIEW, review)]
    for path, obj in targets:
        blob = dump(obj)
        if not path.exists() or path.read_bytes() != blob:
            path.write_bytes(blob)
            changed.append(path.name)
    n_tab = sum(len(m["warrants"]) for m in data["meetings"])
    n_act = sum(len(m["actions"]) for m in data["meetings"])
    n_evt = sum(len(m["events"]) for m in data["meetings"])
    print(f"budget: {len(data['meetings'])} meetings, {n_tab} warrant tables, {n_act} dollar actions, {n_evt} budget events, "
          f"{sum(1 for b in data['budgets'].values() if b['published'])}/{sum(1 for b in data['budgets'].values() if not b.get('stub'))} adopted budgets verified; "
          f"{len(review['items'])} items for review; changed: {', '.join(changed) or 'nothing'}")
    if args.verify:
        for item in review["items"]:
            if item["kind"] == "warrants-verify":
                print(f"  VERIFY {item['where']}: {item['detail']}")
    return 0


# --------------------------------------------------------------------------- page builder (called from build.py)

def load_budget() -> dict | None:
    return json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None


def _year_totals(data: dict) -> dict[str, dict]:
    years: dict[str, dict] = {}
    for m in data["meetings"]:
        y = years.setdefault(m["date"][:4], {"meetings": 0, "funds": defaultdict(int), "total": 0})
        if m["warrants"]:
            y["meetings"] += 1
        for t in m["warrants"]:
            for r in t["rows"]:
                y["funds"][r["fund"]] += r["cents"] or 0
                y["total"] += r["cents"] or 0
    return years


def _whole(n: int | None) -> str:
    return dollars(n * 100, whole=True) if n is not None else ""


def _delta(now: int | None, before: int | None) -> str:
    if now is None or before is None:
        return ""
    diff = now - before
    if diff == 0:
        return "no change"
    pct = f" ({diff / abs(before) * 100:+.1f}%)" if before else ""
    return f"{'+' if diff > 0 else '-'}${abs(diff):,}{pct}"


def _merge(*lists: list[dict]) -> list[tuple[str, list[dict | None]]]:
    """Only verified rows in the selected adopted column define categories.

    Preserve order, explicit zeros and repeated labels. Prior columns can
    supply values only for an unambiguous match in the same parent.
    """
    if not lists:
        return []
    def index(rows):
        result = defaultdict(list)
        for row in rows:
            result[norm_key(row["label"])].append(row)
        return result

    columns = [index(rows) for rows in lists]
    merged = []
    for row in lists[-1]:
        key = norm_key(row["label"])
        comparisons = [
            col[key][0] if len(col[key]) == len(columns[-1][key]) == 1 else None
            for col in columns[:-1]
        ]
        merged.append((row["label"], [*comparisons, row]))
    return merged


def _tree_row(label: str, vals: list[int | None], *, cls: str = "", tag: str = "div", extra: str = "") -> str:
    cells = "".join(f'<span class="num">{_whole(v)}</span>' for v in vals)
    return (f'<{tag} class="tree-row five {cls}"><span class="tree-label">{label}</span>{cells}'
            f'<span class="num delta">{_delta(vals[2], vals[1])}</span></{tag}>{extra}')


def _lines_html(merged: list[tuple[str, list[dict | None]]]) -> str:
    out = []
    for label, rows in merged:
        vals = [r["amount"] if r else None for r in rows]
        subs = _merge(*[(r or {}).get("breakdown") or [] for r in rows])
        if subs:
            inner = "".join(_tree_row(escape(k), [x["amount"] if x else None for x in xs], cls="leaf") for k, xs in subs)
            out.append(f'<details>{_tree_row(escape(label), vals, tag="summary")}{inner}</details>')
        else:
            out.append(_tree_row(escape(label), vals, cls="leaf"))
    return "".join(out)


def budget_tree(data: dict, cfg: dict, year: str) -> str:
    """The whole adopted budget for one year as a collapsible tree with prior-year comparisons.

    Columns: official actual two years back, adopted budget one year back, adopted budget, change in the adopted budget.
    """
    budgets = data["budgets"]
    b = budgets.get(year)
    if not b or not b["published"]:
        return ""
    y = int(year)
    prev, older = budgets.get(str(y - 1)) or {}, budgets.get(str(y - 2)) or {}

    def fund_vals(fund: str) -> list[int | None]:
        return [(older.get("funds", {}).get(fund) or {}).get("actual"),
                (prev.get("funds", {}).get(fund) or {}).get("authority"),
                b["funds"][fund].get("authority")]

    def detail(src: dict, fund: str, key: str) -> list[dict]:
        return (src.get("detail", {}).get(fund) or {}).get(key) or []

    funds_html = []
    actual_sum = actual_n = n_funds = 0
    for fund in cfg["budgetFunds"]:
        if fund not in b["funds"] or b["funds"][fund].get("authority") is None:
            continue
        n_funds += 1
        vals = fund_vals(fund)
        if older.get("published") and older.get("funds", {}).get(fund, {}).get("authority") is None:
            vals[0] = None
            n_funds -= 1
        if vals[0] is not None:
            actual_sum += vals[0]
            actual_n += 1
        spend = _merge(detail(older, fund, "actual"), detail(prev, fund, "adopted"), detail(b, fund, "adopted"))
        receipts = _merge(detail(older, fund, "actual_receipts"), detail(prev, fund, "adopted_receipts"), detail(b, fund, "adopted_receipts"))
        inner = ""
        if spend:
            inner += f'<details>{_tree_row("Expenditures", vals, tag="summary")}{_lines_html(spend)}</details>'
        if receipts:
            r_tot = [sum(r["amount"] for r in col) if col else None for col in
                     (detail(older, fund, "actual_receipts"), detail(prev, fund, "adopted_receipts"), detail(b, fund, "adopted_receipts"))]
            inner += (f'<details>{_tree_row("Receipts <span class=\"muted\">(adopted columns leave out the property tax levy)</span>", r_tot, tag="summary")}'
                      f'{_lines_html(receipts)}</details>')
        if inner:
            funds_html.append(f'<details>{_tree_row(escape(fund), vals, tag="summary")}{inner}</details>')
        else:
            funds_html.append(_tree_row(escape(fund), vals, cls="leaf"))
    total_vals = [actual_sum if actual_n else None, prev.get("total_authority"), b["total_authority"]]
    partial = f' <span class="muted">({y - 2} actual: {actual_n} of {n_funds} funds)</span>' if actual_n and actual_n != n_funds else ""
    head = (f'<p class="muted">Only categories verified in the {year} adopted budget appear. '
            'Prior totals include all categories for their year, including those no longer shown. '
            'A blank means no verified comparison.</p>'
            f'<div class="tree-row five tree-head"><span class="tree-label">Fund, then line</span>'
            f'<span class="num">{y - 2} actual</span><span class="num">{y - 1} adopted</span><span class="num">{y} adopted</span>'
            f'<span class="num">Change from {y - 1}</span></div>')
    return ('<div class="table-scroll"><details class="tree wide">'
            f'{_tree_row(f"{y} county budget, all budgeted funds{partial}", total_vals, tag="summary")}'
            f'{head}{"".join(funds_html)}</details></div>')


def build_budget(config: dict, write: Callable, html_page: Callable) -> list[str]:
    """Write budget/index.html and budget/actions/index.html. Returns the page paths written."""
    data = load_budget()
    if data is None:
        return []
    cfg = load_funds()
    sources = json.loads(SOURCES.read_text(encoding="utf-8")) if SOURCES.exists() else {}
    review = json.loads(REVIEW.read_text(encoding="utf-8")) if REVIEW.exists() else {"items": []}
    u = lambda rel: escape(public_url(rel, config))  # noqa: E731
    clearing = set(cfg["payrollLines"])
    totals = _year_totals(data)
    minutes_to_budget = {v["minutes"]: k for k, v in cfg["budgetMap"].items()}
    assumed = {k for k, v in cfg["budgetMap"].items() if v.get("basis") == "assumed"}
    meetings = data["meetings"]
    first, last = meetings[0]["date"], meetings[-1]["date"]

    # ---- 1. adopted budget against official actuals and minutes payments
    budget_sections = []
    for year in sorted(data["budgets"], reverse=True):
        b = data["budgets"][year]
        if not b["published"]:
            continue
        y_tot = totals.get(year, {"funds": {}})
        rows = []
        sum_actual = n_funds = n_actual = 0
        have_actual = False
        for fund in cfg["budgetFunds"]:
            f = b["funds"].get(fund)
            if not f or f.get("authority") is None:
                continue
            m_name = (cfg["budgetMap"].get(fund) or {}).get("minutes")
            paid = y_tot["funds"].get(m_name) if m_name else None
            actual = f.get("actual")
            n_funds += 1
            if actual is not None:
                have_actual = True
                n_actual += 1
                sum_actual += actual
            mark = "" if f.get("actual_check") != "page image" or actual is None else ' <abbr title="Confirmed by reading the page image of the scanned budget.">*</abbr>'
            star = ' <abbr title="Matched by assumption: the minutes and the budget use different names for this fund.">†</abbr>' if fund in assumed and paid is not None else ""
            actual_html = '<span class="muted">' + ("Pending review" if str(int(year)+2) in sources else f"Awaiting {int(year)+2} filing") + '</span>'
            if actual is not None:
                link = u(data["budgets"][str(f["actual_source_year"])]["pdf"])
                if "actual_page" in f:
                    link += f'#page={f["actual_page"]}'
                actual_html = f'<a href="{link}">{_whole(actual)}</a>{mark}'
            payment = dollars(paid) + star if paid is not None else ('No matching payment' if m_name else 'Fund not mapped')
            rows.append(
                f"<tr><th scope=\"row\">{escape(fund)}</th>"
                f"<td class=\"num\"><a href=\"{u(b['pdf'])}#page=1\">{_whole(f['authority'])}</a></td>"
                f"<td class=\"num\">{actual_html}</td>"
                f"<td class=\"num\">{payment}</td></tr>"
            )
        src = sources.get(year) or {}
        src_link = f' · <a href="{escape(src["page"])}">state filing page</a>' if src.get("page") else ""
        note = " ".join(escape(n[:1].upper() + n[1:]) + "." for n in b["notes"])
        budget_sections.append(f"""
      <details class="adopted-year" id="budget-{year}">
        <summary>{year} adopted budget <span class="num">{_whole(b['total_authority'])}</span></summary>
        <p class="muted">Total budget authority {dollars(b['total_authority'] * 100, whole=True)}{' · property tax levied ' + dollars(b['total_ad_valorem'] * 100, whole=True) if b.get('total_ad_valorem') else ''}.
        <a href="{u(b['pdf'])}">Adopted budget PDF</a>{src_link}. {note}</p>
        <div class="table-scroll"><table class="budget-table">
          <thead><tr><th scope="col">Fund</th><th scope="col" class="num">Adopted budget authority</th><th scope="col" class="num">Official actual spending</th><th scope="col" class="num">Payments approved in minutes (payroll not included)</th></tr></thead>
          <tbody>{''.join(rows)}</tbody>
          <tfoot><tr><th scope="row">Total, budgeted funds</th><td class="num">{dollars(b['total_authority'] * 100, whole=True)}</td><td class="num">{(dollars(sum_actual * 100, whole=True) + ('' if n_actual == n_funds else f' <span class="muted">({n_actual} of {n_funds} funds)</span>')) if have_actual else ''}</td><td></td></tr></tfoot>
        </table></div>
        <h4>{year} budget with prior-year comparisons</h4>
        {budget_tree(data, cfg, year)}
      </details>""")

    # ---- 2. payments approved in minutes, by year and fund
    year_rows = []
    year_details = []
    for year in sorted(totals, reverse=True):
        y = totals[year]
        if not y["meetings"]:
            continue
        payroll = sum(v for k, v in y["funds"].items() if k in clearing)
        other = y["total"] - payroll
        warning = " · partial" if any(not t["complete"] for m in meetings if m["date"].startswith(year) for t in m["warrants"]) else ""
        year_rows.append(
            f'<tr><th scope="row"><a href="#paid-{year}">{year}</a>{warning}</th><td class="num">{y["meetings"]}</td>'
            f'<td class="num">{dollars(other)}</td><td class="num">{dollars(payroll)}</td></tr>'
        )
        fund_rows = "".join(
            f'<div class="tree-row leaf two"><span class="tree-label">{escape(k)}{" (" + escape(minutes_to_budget[k]) + " in the budget)" if k in minutes_to_budget and minutes_to_budget[k] != k else ""}</span><span class="num">{dollars(v)}</span></div>'
            for k, v in sorted(y["funds"].items(), key=lambda kv: (-kv[1], kv[0]))
        )
        months = []
        by_month: dict[str, list[dict]] = defaultdict(list)
        for m in meetings:
            if m["date"][:4] == year and m["warrants"]:
                by_month[m["date"][5:7]].append(m)
        for mm in sorted(by_month, reverse=True):
            month_total = 0
            meets = []
            for m in sorted(by_month[mm], key=lambda x: x["date"], reverse=True):
                total = sum(t["total_cents"] for t in m["warrants"])
                month_total += total
                rows = "".join(
                    f'<div class="tree-row leaf two"><span class="tree-label">{escape(r["fund"])}</span>'
                    f'<span class="num">{dollars(r["cents"]) if r["cents"] is not None else "no amount in the minutes"}</span></div>'
                    for t in m["warrants"] for r in t["rows"])
                numbers = m["warrants"][0]["warrant_numbers"]
                meets.append(
                    f'<details><summary class="tree-row two"><span class="tree-label">{escape(long_date(m["date"]))}{" · partial" if any(not t["complete"] for t in m["warrants"]) else ""}'
                    f'{" · warrants " + escape(numbers) if numbers else ""}</span><span class="num">{dollars(total)}</span></summary>'
                    f'{rows}<p class="tree-note"><a href="{u(meeting_page_path(m).replace("index.html", ""))}">Meeting page and minutes</a></p></details>')
            months.append(
                f'<details><summary class="tree-row two"><span class="tree-label">{calendar.month_name[int(mm)]} {year} '
                f'<span class="muted">({len(by_month[mm])} meeting{"s" if len(by_month[mm]) != 1 else ""})</span></span>'
                f'<span class="num">{dollars(month_total)}</span></summary>{"".join(meets)}</details>')
        year_details.append(f"""
      <details class="tree" id="paid-{year}">
        <summary class="tree-row two"><span class="tree-label">{year} <span class="muted">({y['meetings']} meetings)</span></span><span class="num">{dollars(y['total'])}</span></summary>
        {''.join(months)}
        <details><summary class="tree-row two"><span class="tree-label">{year} total by line</span><span class="num">{dollars(y['total'])}</span></summary>{fund_rows}</details>
      </details>""")

    # ---- 3. budget events
    event_items = []
    for m in reversed(meetings):
        for e in m["events"]:
            event_items.append(
                f'<li><a href="{u(meeting_page_path(m).replace("index.html", ""))}">{escape(m["date"])}</a> '
                f'<span class="tag">{escape(e["kind"])}</span><div class="res-meta">{escape(e["text"])}</div></li>'
            )
    n_actions = sum(len(m["actions"]) for m in meetings)
    n_review = len(review["items"])
    from budget_overview import render_overview

    body = f"""
  <main>
    <div class="wrap budget">
      <p class="kicker">Follow the money</p>
      <h1>Budget tracker</h1>
      {render_overview(data, sources, last, n_review)}
      <p>Every dollar figure on this page is taken by rule from two official records: the Gray County Commission minutes ({escape(long_date(first))} to {escape(long_date(last))}) and the adopted county budgets filed with the Kansas Department of Administration. It updates when new minutes are added. This page is unofficial; the linked PDFs remain the record. Actuals come from the filing two years later. Missing entries are not zeroes.</p>
      <ul class="topic-list">
        <li><a href="#adopted">Adopted budget by fund</a></li>
        <li><a href="#paid">Payments approved in minutes</a></li>
        <li><a href="{u('budget/actions/')}">Dollar actions ledger ({n_actions:,})</a></li>
        <li><a href="{u('budget/property-tax/')}">Development property tax claims</a></li>
        <li><a href="{u('budget/projects/')}">Project benefit tracker</a></li>
        <li><a href="#events">Budget events ({len(event_items):,})</a></li>
        <li><a href="#method">How to read this</a></li>
      </ul>

      <h2 id="adopted">Adopted budget by fund</h2>
      <p>Choose a year to see the funds, source documents and comparisons with earlier years.</p>
      <p>What did the county adopt, what did it later report spending, and what do the minutes show being paid? The first column is the adopted budget authority for the year. The second is the official actual the county reported two years later in its own budget form. The third adds up the accounts-payable lines the commission approved at meetings held that calendar year.</p>
      <p class="notice">The third column is not total spending. The minutes list payroll as one line that is not divided among funds, so wages are missing from every fund in that column, and a January meeting can pay December bills. Use the official actual for totals.</p>
      {''.join(budget_sections)}

      <h2 id="paid">Payments approved in minutes</h2>
      <p>At most meetings the commission allows warrants and the minutes list the amount by fund. These are those tables added up by calendar year of the meeting. "Payroll" and "Payroll Holding" are shown apart because the minutes do not divide them among funds.</p>
      <div class="table-scroll"><table class="budget-table">
        <thead><tr><th scope="col">Year</th><th scope="col" class="num">Meetings with a warrant table</th><th scope="col" class="num">Accounts payable, all funds</th><th scope="col" class="num">Payroll and Payroll Holding</th></tr></thead>
        <tbody>{''.join(year_rows)}</tbody>
      </table></div>
      <h3 id="by-month">By month</h3>
      <p>Open a year, then a month, then a meeting to see the amount listed for each fund.</p>
      {''.join(year_details)}

      <h2 id="events">Budget events in the minutes</h2>
      <p>Sentences in the minutes about budget hearings, the revenue neutral rate, levies, amendments, transfers between funds and audits, newest first.</p>
      <ul class="budget-events">{''.join(event_items)}</ul>

      <h2 id="method">How to read this</h2>
      <ul>
        <li><strong>Minutes.</strong> The warrant table and every sentence that states a dollar amount are copied by fixed rules from the text of the official minutes. Nothing is estimated or summarized by AI.</li>
        <li><strong>The whole budget tree.</strong> Under each adopted budget a tree opens every budgeted fund into its expenditure lines and receipts, and each General Fund department into personal services, contractual, commodities and capital outlay. Three columns compare the official actual two years back, last year's adopted budget and this year's adopted budget, with the change. A set of lines is shown only when it adds up exactly to the fund, department or receipts total printed in the scan. Adopted receipts leave out the property tax levy, which the form computes separately. Reserve and other non-budgeted funds are not in the tree. The budget is yearly, so it has no months.</li>
        <li><strong>Adopted budgets.</strong> The state copies are scans. A year is published only when the fund column read from the certificate page adds up exactly to the Totals row printed on the same page. An official actual is published when it passes an arithmetic check on its own page (resources available minus expenditures equals year-end cash). Those marked * could not be checked that way in the scan and were confirmed by reading the page image.</li>
        <li><strong>† Assumed match.</strong> The minutes say "Landfill" where the budget says "Waste Disposal". They are shown on one row on that assumption.</li>
        <li><strong>Corrections, December 6, 2026.</strong> Restored 14 omitted November 16 payment rows, six historical actuals and four certificate levies. The May 15, 2019 County General amount remains unknown and is excluded from totals.</li>
        <li><strong>Held for review.</strong> {n_review} item{'s' if n_review != 1 else ''} did not pass a check and {'are' if n_review != 1 else 'is'} left off this page until confirmed against the PDF (<a href="{u('data/budget-review.json')}">list</a>).</li>
        <li><strong>Data.</strong> <a href="{u('data/budget.json')}">budget.json</a> holds every record with its meeting date and source line.</li>
      </ul>
    </div>
  </main>
"""
    write(ROOT / "budget" / "index.html", html_page(
        config, "Budget tracker", body,
        description="Gray County, Kansas adopted budgets by fund, payments approved in commission minutes, and budget events, extracted from official documents.",
        path="budget/index.html",
    ))

    # ---- 4. dollar actions ledger
    kinds = sorted({a["kind"] for m in meetings for a in m["actions"]})
    years = sorted({m["date"][:4] for m in meetings if m["actions"]}, reverse=True)
    rows = []
    for m in reversed(meetings):
        href = u(meeting_page_path(m).replace("index.html", ""))
        for a in m["actions"]:
            amounts = ", ".join(dollars(c) for c in a["amounts_cents"])
            rows.append(
                f'<tr data-year="{m["date"][:4]}" data-kind="{escape(a["kind"])}" data-amount="{a["largest_cents"]}">'
                f'<td><a href="{href}">{escape(m["date"])}</a></td><td>{escape(a["kind"])}</td>'
                f'<td class="num">{escape(amounts)}</td><td>{escape(a["text"])}</td></tr>'
            )
    ledger = f"""
  <main>
    <div class="wrap budget">
      <p class="kicker"><a href="{u('budget/')}">Budget tracker</a></p>
      <h1>Dollar actions ledger</h1>
      <p>Every sentence in the commission minutes that states a dollar amount, outside the routine warrant table: bids, purchases, transfers, pay, grants and payments. {n_actions:,} entries, newest first. The category is assigned by keyword and the amounts are the figures as written; a figure can be a bid that was not accepted, a unit price or an estimate, so this list is not added up.</p>
      <form class="budget-filter" onsubmit="return false">
        <label>Search <input type="search" id="bf-q" placeholder="vendor, fund, word"></label>
        <label>Year <select id="bf-year"><option value="">All</option>{''.join(f'<option>{y}</option>' for y in years)}</select></label>
        <label>Type <select id="bf-kind"><option value="">All</option>{''.join(f'<option>{escape(k)}</option>' for k in kinds)}</select></label>
        <label>At least $ <input type="number" id="bf-min" min="0" step="1000" inputmode="numeric"></label>
        <span class="muted" id="bf-count" aria-live="polite"></span>
      </form>
      <div class="table-scroll"><table class="budget-table ledger" id="budget-ledger">
        <thead><tr><th scope="col">Meeting</th><th scope="col">Type</th><th scope="col" class="num">Amounts stated</th><th scope="col">From the minutes</th></tr></thead>
        <tbody>{''.join(rows)}</tbody>
      </table></div>
    </div>
  </main>
  <script src="{escape(asset_url('js/budget.js', config))}"></script>
"""
    write(ROOT / "budget" / "actions" / "index.html", html_page(
        config, "Dollar actions ledger", ledger,
        description="Every dollar amount stated in Gray County Commission minutes since 2018, searchable by year, type and amount.",
        path="budget/actions/index.html",
    ))
    return ["budget/index.html", "budget/actions/index.html"]


if __name__ == "__main__":
    raise SystemExit(main())
