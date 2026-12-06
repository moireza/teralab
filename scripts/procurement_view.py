"""Visible paper procurement profiles and a dated view of their performance."""
from itertools import groupby

from ui import DATA, day, e, embedded, linkrow, snum
from research.regional.procurement_figures import (
    LAYOUTS, MODELS, NAMES, PANELS, POLICIES, REFERENCES, WINDOW, procurement_study,
)


def date_slice(narrow):
    """The same orthographic camera as the two exported research figures."""
    layout = LAYOUTS[narrow]
    back = len(MODELS)-1
    corners = ((0,0), (back,0), (back,1), (0,1))
    points = " ".join(f"{x:g},{y:g}" for x,y in (layout.point(0, j, h) for j,h in corners))
    size = "narrow" if narrow else "wide"
    return (f'<svg class="proc-slice proc-{size}" viewBox="0 0 {layout.width} {layout.height}" aria-hidden="true">'
            f'<g data-time-width="{layout.time_width}" visibility="hidden"><polygon points="{points}"/></g></svg>')


def figure(slug, title, metric, unit):
    path = f"/assets/procurement-{slug}"
    alt = (f"{title} of all seven regional model policies. Each track shows the trailing 60-day {metric.lower()} "
           f"({unit}) against an even split between NO1 and NO2. Dates run left to right.")
    return (f'<figure class="lab-figure"><a class="proc-graphic" href="{path}.svg">'
            f'<picture><source media="(max-width: 560px)" srcset="{path}-narrow.svg" width="440" height="365">'
            f'<img src="{path}.svg" width="860" height="390" loading="lazy" decoding="async" alt="{e(alt)}"></picture>'
            + date_slice(False) + date_slice(True) + '</a></figure>')


def period_label(period):
    return (f'{day(period.start)} to {day(period.end)} · {period.days} MWh · '
            f'Even-split bill EUR {snum(period.flat_bill, 2)}')


def formatted(result):
    pct = snum(result.bill_pct, 2) + "%" if result.bill_pct is not None else "Unavailable"
    return [snum(result.net, 2), pct, snum(result.per_mwh, 2), snum(result.shortfall, 2)]


def period_table(full):
    def row(model):
        cells = "".join("<td>"+e(value)+"</td>" for value in formatted(full.results[model]))
        return f'<tr><th scope="row">{e(NAMES[model])}</th>{cells}</tr>'

    models = "".join(row(m) for m in MODELS)
    references = "".join(row(m) for m in REFERENCES)
    headings = ["Policy","Net savings · EUR","Bill saving","Net · EUR/MWh","95% ES · EUR/MWh"]
    return ('<div class="tablewrap proc-table"><table id="procurement-outcomes">'
            '<caption class="sr-only">Procurement costs and downside risk for each model and reference policy</caption>'
            '<thead><tr>' + "".join('<th scope="col">'+e(v)+'</th>' for v in headings) +
            '</tr></thead><tbody aria-label="Model policies">'+models+'</tbody>'
            '<tbody aria-label="Reference policies">'+references+'</tbody></table></div>')


def procurement_view():
    full, rolling = procurement_study(DATA)
    choices = [f'<option value="0">Full test · {full.days} days</option>']
    indexed = enumerate(rolling, 1)
    for month, group in groupby(indexed, lambda item:item[1].end.strftime("%B %Y")):
        options = "".join(f'<option value="{i}">{day(p.end)}</option>' for i,p in group)
        choices.append(f'<optgroup label="{WINDOW}-day windows ending in {month}">{options}</optgroup>')
    samples = [{"label": period_label(p), "rows":[formatted(p.results[m]) for m in POLICIES]}
               for p in [full,*rolling]]
    return ('<section id="procurement-risk" aria-label="Historical procurement performance and risk">'
            '<link rel="stylesheet" href="/assets/procurement-view.css">'
            '<div class="proc-charts">' + "".join(figure(slug, title, metric, unit) for slug,title,_,metric,unit in PANELS)
            + '</div><div class="proc-controls" id="procurement-controls" hidden>'
            '<label class="select-label">Result period <select id="procurement-period">'
            + "".join(choices) + '</select></label></div>'
            '<p class="hint" id="procurement-period-label" aria-live="polite">'+e(period_label(full))+'</p>'
            + period_table(full) +
            '<p class="hint">Bill saving divides net savings by the even-split bill. Expected shortfall (ES) averages '
            'the extra cost in the worst 5% of days. Positive ES means higher costs on those days.</p>'
            + linkrow([("Daily dispatch decisions","/data/individual-procurement.csv"),("Matched area prices","/data/combination-test-decisions.csv")])
            + '<script id="procurement-series" type="application/json">'+embedded(samples)+'</script>'
            '<script defer src="/assets/procurement-view.js"></script></section>')
