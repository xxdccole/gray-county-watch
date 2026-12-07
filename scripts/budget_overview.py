"""Accessible comparisons for the adopted county budgets."""
from html import escape


def render_overview(data, sources, last, n_review):
    years = sorted((y, b) for y, b in data["budgets"].items() if b.get("published"))
    if not years:
        return ""
    year, latest = years[-1]
    previous = dict(years).get(str(int(year)-1), {})
    cards = []
    for key, name in (("total_authority", "Adopted budget authority"), ("total_ad_valorem", "Property tax levy")):
        peak = max([b.get(key) or 0 for _, b in years] + [1])
        rows = []
        for y, b in years:
            value = b.get(key)
            amount = f"${value:,}" if value is not None else "Pending review"
            width = (value or 0) / peak * 100
            rows.append(f'<tr><th scope="row"><a href="#budget-{y}">{y}</a></th>'
                        f'<td style="width:40%"><div aria-hidden="true" style="height:.6rem;background:currentColor;width:{width:.2f}%"></div></td>'
                        f'<td class="num">{amount}</td></tr>')
        delta = ""
        if latest.get(key) is not None and previous.get(key) is not None:
            diff = latest[key] - previous[key]
            change = f"${abs(diff):,} " + ("increase" if diff > 0 else "decrease") if diff else "No change"
            delta = f'<p>{change} from {int(year)-1} to {year}</p>'
        cards.append(f'<section><h3>{name}</h3><table class="budget-table" aria-label="{name} by budget year"><tbody>{"".join(rows)}</tbody></table>{delta}</section>')
    rates = ""
    if latest.get("final_mills") and latest.get("neutral_mills"):
        rates = f'<p>Final levy {escape(latest["final_mills"])} mills · Revenue neutral rate {escape(latest["neutral_mills"])} mills · <a href="../{escape(latest["pdf"])}#page=1">Signed certificate</a></p>'
    pending = ""
    if year == "2026":
        pending = ('<p><strong>2027 budget</strong> · <a href="../meetings/2026-09-15/">Approved September 15, 2026</a>. '
                   'Figures will appear once the <a href="https://admin.ks.gov/browse/files/categories/21087550ace744fc8b998fd1f898471c">state filing</a> is verified.</p>')
    return (f'<h2>County finances through budget year {year}</h2>'
            f'<p>Minutes through {escape(last)} · <a href="#method">{n_review} items under review</a> · <a href="../data/budget.json" download>Download data</a></p>'
            f'<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,19rem),1fr));gap:1.5rem">{"".join(cards)}</div>'
            f'{rates}{pending}')
