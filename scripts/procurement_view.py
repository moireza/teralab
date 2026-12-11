"""Visible paper procurement profiles and a dated view of their performance."""
from itertools import groupby

from ui import DATA, day, e, embedded, linkrow, snum
from research.regional.procurement_figures import (
    COLORS, MODELS, NAMES, PANELS, POLICIES, REFERENCES, WINDOW, procurement_study,
)
from nb_text import nb


MONTHS = ("januar", "februar", "mars", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "desember")


def figure(index, slug, title, metric, unit):
    path = f"/assets/procurement-{slug}"
    alt = (f"{title} for alle sju regionale modellstrategier. Hvert spor viser {metric.lower()} "
           f"({unit}) for de siste {WINDOW} dagene mot en jevn fordeling mellom NO1 og NO2. Datoene går fra venstre mot høyre.")
    return (f'<figure class="lab-figure lab-chart" data-panel="{index}"><div class="plot-head"><div><h3>{e(title)}</h3>'
            f'<p class="hint">{e(metric)} · {e(unit)} · Siste {WINDOW} dager</p></div></div>'
            f'<noscript><picture><source media="(max-width: 560px)" srcset="{path}-narrow.svg" width="440" height="365">'
            f'<img src="{path}.svg" width="860" height="390" loading="lazy" decoding="async" alt="{e(alt)}"></picture></noscript></figure>')


def tracks(rolling):
    """Numbers behind the two 3D panels: one value per model and window end."""
    def value(v):
        return None if v is None else round(v, 4)
    return {"dates": [p.end.isoformat() for p in rolling], "models": [NAMES[m] for m in MODELS], "colors": list(COLORS),
            "panels": [{"title": nb(title), "unit": nb(unit), "values": [[value(getattr(p.results[m], field)) for p in rolling] for m in MODELS]}
                       for _, title, field, _, unit in PANELS]}


def period_label(period):
    return (f'{day(period.start)} til {day(period.end)} · {period.days} MWh · '
            f'Regning ved jevn fordeling EUR {snum(period.flat_bill, 2)}')


def formatted(result):
    pct = snum(result.bill_pct, 2) + " %" if result.bill_pct is not None else "Ikke tilgjengelig"
    return [snum(result.net, 2), pct, snum(result.per_mwh, 2), snum(result.shortfall, 2)]


def period_table(full):
    def row(model):
        cells = "".join("<td>"+e(value)+"</td>" for value in formatted(full.results[model]))
        return f'<tr><th scope="row">{e(NAMES[model])}</th>{cells}</tr>'

    models = "".join(row(m) for m in MODELS)
    references = "".join(row(m) for m in REFERENCES)
    headings = ["Strategi","Netto besparelse · EUR","Besparelse på regningen","Netto · EUR/MWh","95 % ES · EUR/MWh"]
    return ('<div class="tablewrap proc-table"><table id="procurement-outcomes">'
            '<caption class="sr-only">Innkjøpskostnader og nedsiderisiko for hver modell og referansestrategi</caption>'
            '<thead><tr>' + "".join('<th scope="col">'+e(v)+'</th>' for v in headings) +
            '</tr></thead><tbody aria-label="Modellstrategier">'+models+'</tbody>'
            '<tbody aria-label="Referansestrategier">'+references+'</tbody></table></div>')


def procurement_view():
    full, rolling = procurement_study(DATA)
    choices = [f'<option value="0">Hele testen · {full.days} dager</option>']
    indexed = enumerate(rolling, 1)
    for month, group in groupby(indexed, lambda item:f"{MONTHS[item[1].end.month-1]} {item[1].end.year}"):
        options = "".join(f'<option value="{i}">{day(p.end)}</option>' for i,p in group)
        choices.append(f'<optgroup label="Vinduer på {WINDOW} dager som slutter i {month}">{options}</optgroup>')
    samples = [{"label": period_label(p), "rows":[formatted(p.results[m]) for m in POLICIES]}
               for p in [full,*rolling]]
    return ('<section id="procurement-risk" aria-label="Historisk innkjøpsresultat og risiko">'
            '<link rel="stylesheet" href="/assets/procurement-view.css">'
            '<div class="proc-charts">' + "".join(figure(i, slug, nb(title), nb(metric), nb(unit)) for i,(slug,title,_,metric,unit) in enumerate(PANELS))
            + '</div><p class="hint lab-hint" hidden>Pek på en dato for å sammenligne alle modellene. Velg den for å vise det vinduet i tabellen under.</p>'
            '<div class="proc-controls" id="procurement-controls" hidden>'
            '<label class="select-label">Resultatperiode <select id="procurement-period">'
            + "".join(choices) + '</select></label></div>'
            '<p class="hint" id="procurement-period-label" aria-live="polite">'+e(period_label(full))+'</p>'
            + period_table(full) +
            '<p class="hint">Besparelse på regningen er netto besparelse delt på regningen ved jevn fordeling. Forventet tap (ES) er '
            'gjennomsnittet av merkostnaden på de 5 prosent verste dagene. Positiv ES betyr høyere kostnader de dagene.</p>'
            + linkrow([("Daglige disponeringsvalg","/data/individual-procurement.csv"),("Samsvarende områdepriser","/data/combination-test-decisions.csv")])
            + '<script id="procurement-series" type="application/json">'+embedded(samples)+'</script>'
            '<script id="procurement-tracks" type="application/json">'+embedded(tracks(rolling))+'</script>'
            '<script defer src="/assets/procurement-view.js"></script></section>')
