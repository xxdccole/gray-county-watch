"""Compute Kansas levy scenarios from supplied evidence. Python 3.9+, standard library."""
import argparse
from collections import defaultdict
from decimal import Decimal as D, ROUND_HALF_UP, localcontext
import json
import sys

ZERO, ONE = D(0), D(1)
KINDS = {"pilot", "contribution", "reimbursement", "capture", "rebate", "other"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, f"duplicate key {key!r}")
        obj[key] = value
    return obj


def fields(obj, required, optional=""):
    require(type(obj) is dict, "expected a JSON object")
    missing = set(required.split()) - obj.keys()
    extra = obj.keys() - set((required + " " + optional).split())
    require(not missing and not extra, f"missing {sorted(missing)}, unknown {sorted(extra)}")


def label(value):
    require(isinstance(value, str) and value.strip() and value == value.strip(),
            f"expected nonblank, trimmed text, found {value!r}")
    return value


def number(x, high=D("1e16")):
    require(type(x) in (int, D, str), f"invalid number {x!r}")
    value = D(x)
    require(value.is_finite() and ZERO <= value <= high and value.as_tuple().exponent >= -12,
            f"number outside [0, {high}] or more than 12 decimal places: {x}")
    return value


def years(pair):
    require(type(pair) is list and len(pair) == 2 and all(type(y) is int for y in pair),
            "years must be [first, last] as integers")
    a, b = pair
    require(1800 <= a <= b <= 2400, f"bad interval {pair}")
    return range(a, b + 1)


def money(x):
    return format(x.quantize(D("0.01"), rounding=ROUND_HALF_UP), "f")


def compute(data, detail=False):
    with localcontext() as context:
        context.prec = 55
        return _compute(data, detail)


def _compute(data, detail):
    fields(data, "scenario years sheets cases", "flows")
    horizon = set(years(data["years"]))
    cases = data["cases"]
    fields(cases, "project", "no_project no_incentive")
    sheets = {}
    require(type(data["sheets"]) is dict and data["sheets"], "missing rate sheets")
    for key, sheet in data["sheets"].items():
        label(key)
        fields(sheet, "source mills total")
        label(sheet["source"])
        require(type(sheet["mills"]) is dict and sheet["mills"], f"no levies for {key}")
        rates = {label(k): number(v) for k, v in sheet["mills"].items()}
        require(sum(rates.values()) == number(sheet["total"]),
                f"{key}: component mills do not reconcile to stated total")
        sheets[key] = rates
    totals = defaultdict(lambda: defaultdict(D))
    by_year = defaultdict(lambda: defaultdict(D))
    by_levy = defaultdict(lambda: defaultdict(D))
    case_totals = defaultdict(D)
    lines = []
    warnings = []
    for case, assets in cases.items():
        require(type(assets) is list and assets, f"{case}: expected asset rows")
        seen = set()
        coverage = defaultdict(set)
        for asset in assets:
            fields(asset, "id years sheet source taxable_share",
                   "assessed appraised ratio levy_shares")
            name, key = label(asset["id"]), label(asset["sheet"])
            label(asset["source"])
            require(key in sheets, f"{name}: unknown sheet {key}")
            rates = sheets[key]
            if "assessed" in asset:
                require(not ({"ratio", "appraised"} & asset.keys()), f"{name}: double assessment")
                av = number(asset["assessed"])
            else:
                require("appraised" in asset and "ratio" in asset, f"{name}: value and ratio required")
                ratio = number(asset["ratio"], ONE)
                require(ratio > 0, "zero ratio, use taxable_share for an exemption")
                av = number(asset["appraised"]) * ratio
            share = number(asset["taxable_share"], ONE)
            overrides = asset.get("levy_shares", {})
            require(type(overrides) is dict and overrides.keys() <= rates.keys(),
                    f"{name}: unrecognized levy override")
            for year in years(asset["years"]):
                require(year in horizon and (year, name) not in seen,
                        f"{case}/{name}/{year}: outside period or overlapping component")
                seen.add((year, name))
                coverage[name].add(year)
                for levy, mills in rates.items():
                    base = av * number(overrides.get(levy, share), ONE)
                    bill = base * mills / 1000
                    totals[(year, levy)][case] += bill
                    by_year[year][case] += bill
                    by_levy[levy][case] += bill
                    case_totals[case] += bill
                    if detail:
                        lines.append(dict(case=case, year=year, asset=name, sheet=key,
                                          levy=levy, assessed=str(av), taxable_av=str(base),
                                          mills=str(mills), tax_exact=str(bill)))
        require({y for y, _ in seen} == horizon, f"{case}: missing one or more years")
        for name, active in coverage.items():
            if active != horizon:
                warnings.append(f"{case}/{name}: confirm omitted years {sorted(horizon-active)}")
    if "no_project" not in cases:
        warnings.append("No baseline. No estimate of change from existing use.")
    if "no_incentive" not in cases:
        warnings.append("No incentive comparison. Do not report an abatement cost.")

    def compare(row):
        values = {k: money(row[k]) for k in cases}
        if "no_project" in cases:
            values["project_minus_no_project"] = money(row["project"] - row["no_project"])
        if "no_incentive" in cases:
            values["no_incentive_minus_project"] = money(row["no_incentive"] - row["project"])
        return values

    result = dict(scenario=label(data["scenario"]), years=data["years"],
                  basis="Modeled nominal property levies in USD. No collection or retention assumed. "
                        "Round only after aggregation. Deltas cover listed assets only.",
                  warnings=warnings, total=compare(case_totals),
                  by_year={y: compare(row) for y, row in sorted(by_year.items())},
                  by_levy={l: compare(row) for l, row in sorted(by_levy.items())},
                  by_year_levy=[dict(year=y, levy=l, **compare(row))
                                for (y, l), row in sorted(totals.items())])
    if detail:
        result["lines"] = lines
    flows, flow_seen, flow_totals = [], set(), defaultdict(D)
    require(type(data.get("flows", [])) is list, "flows must be a list")
    for row in data.get("flows", []):
        fields(row, "case id kind years amount payer recipient source status")
        for k in ("case", "id", "kind", "payer", "recipient", "source", "status"):
            label(row[k])
        require(row["case"] in cases and row["kind"] in KINDS, "invalid flow case or kind")
        require(row["payer"] != row["recipient"], "identical payer and recipient")
        amount = number(row["amount"])
        dims = ("case", "kind", "payer", "recipient", "status")
        for y in years(row["years"]):
            marker = (row["case"], row["id"], y)
            require(y in horizon and marker not in flow_seen, f"check flow {marker}")
            flow_seen.add(marker)
            flow_totals[tuple(row[k] for k in dims)] += amount
            flows.append({**{k: row[k] for k in dims + ("source", "id")},
                          "amount": money(amount), "year": y})
    if flows:
        result["flow_basis"] = "Separate amounts per input year. Neither added to nor netted against tax."
        result["flows"] = flows
        result["flow_totals"] = [dict(zip(dims, k), amount=money(v))
                                 for k, v in sorted(flow_totals.items())]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", help="JSON scenario path, or - for stdin")
    parser.add_argument("--detail", action="store_true", help="include unrounded calculation lines")
    args = parser.parse_args()
    try:
        if args.file == "-":
            raw = sys.stdin.read()
        else:
            with open(args.file, encoding="utf-8-sig") as stream:
                raw = stream.read()
        scenario = json.loads(raw, parse_float=D, object_pairs_hook=unique)
        print(json.dumps(compute(scenario, args.detail), indent=2, ensure_ascii=False))
    except (OSError, ArithmeticError, ValueError, TypeError) as exc:
        parser.error(str(exc))
