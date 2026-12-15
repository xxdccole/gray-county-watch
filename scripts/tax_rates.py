"""Reconcile Gray County's 2025 levy table in thousandths of a mill."""
from __future__ import annotations

import json
import re

from common import DATA

SOURCE = DATA / "gray-levies-2025.json"
SCHOOL_FUNDS = ["general", "supplemental", "capital outlay", "bond and interest"]


def _check(label: str, rates, total: int) -> None:
    if any(type(value) is not int or value < 0 for value in (*rates, total)):
        raise ValueError(f"{label}: rates must be nonnegative integer thousandths of a mill")
    if sum(rates) != total:
        raise ValueError(f"{label}: {sum(rates)} does not match printed total {total}")


def load_rates() -> dict[str, dict]:
    """Expand published units only when each split matches its printed total."""
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    if data["year"] != 2025 or data["schoolColumns"][:4] != SCHOOL_FUNDS:
        raise ValueError("Expected 2025 Gray County rate sheet and school fund order")
    for name in ("state", "county"):
        _check(name, data[name].values(), data[name + "Total"])
    common = {"Gray County": data["countyTotal"], "Kansas building funds": data["stateTotal"]}
    _check("State and county", common.values(), data["combinedTotal"])
    schools = {}
    for usd, row in data["schools"].items():
        *funds, total, recreation = row
        _check(f"USD {usd}", funds, total)
        schools[usd] = {f"USD {usd} {key}": amount for key, amount in zip(SCHOOL_FUNDS, funds, strict=True)}
        if recreation:
            schools[usd][f"Recreation District {usd}"] = recreation

    # Reconcile the other multi-fund subtotals on the clerk's second page.
    for group, splits in data["fundSplits"].items():
        for name, funds in splits.items():
            total = data["schools"][name][-1] if group == "recreation" else data[group][name]
            _check(f"{group} {name}", funds.values(), total)

    rates = {}
    for codes, township, city, usd, districts, printed in data["units"]:
        area = f"{city} City" if city else f"{township} Township"
        label = f"{area} · USD {usd}"
        mills = {**common, f"{township} Township": data["townships"][township], **schools[usd]}
        if city:
            mills[area] = data["cities"][city]
        for district in districts:
            name, amount = data["districts"][district]
            if name in mills:
                raise ValueError(f"Unit {codes}: duplicate levy {name}")
            mills[name] = amount
        _check(f"Unit {codes}", mills.values(), printed)
        for code in codes.split(","):
            if not re.fullmatch("[0-9]{3}", code) or code in rates or code == "052":
                raise ValueError(f"Duplicate, withheld or invalid 2025 tax unit {code}")
            rates[code] = {"label": label, "total": printed, "mills": mills.copy()}
    if len(rates) != 28:
        raise ValueError("Expected all 28 reconciled 2025 tax units")
    return dict(sorted(rates.items()))
