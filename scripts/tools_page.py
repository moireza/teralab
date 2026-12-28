# SPDX-License-Identifier: Apache-2.0
"""Build the Norwegian market tools page using the observatory's shared layout."""

from collections import defaultdict
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from nb_text import nb
from ui import ZONES, button, day, disclosure, e, full, head, href, linkrow, major, read


def charging_curves(spot, settled):
    oslo = ZoneInfo("Europe/Oslo")
    result = {zone: {} for zone in ZONES}
    stamps = [datetime.fromisoformat(value.replace("Z", "+00:00")) for value in settled.get("utc", [])]
    step = int(settled.get("interval_minutes", 15)) * 60
    for zone, values in settled.get("zones", {}).items():
        if zone not in result or len(values) != len(stamps) or step <= 0:
            continue
        by_day = defaultdict(list)
        for stamp, price in zip(stamps, values):
            if price is not None:
                by_day[stamp.astimezone(oslo).date()].append([int(stamp.timestamp()), price, step])
        for delivery, rows in by_day.items():
            first = int(datetime.combine(delivery, time.min, oslo).timestamp())
            stop = int(datetime.combine(delivery + timedelta(days=1), time.min, oslo).timestamp())
            rows.sort()
            if [r[0] for r in rows] == list(range(first, stop, step)):
                result[zone][str(delivery)] = {"source": "settled", "rows": rows}
    for zone, dates in spot.get("recent", {}).items():
        if zone in result:
            for date, rows in dates.items():
                if rows:
                    result[zone][date] = {"source": "auction", "rows": rows}
    return result


def number(name, label, value="", minimum=None, maximum=None, optional=False):
    attrs = ' step="any"' + ('' if optional else ' required')
    if minimum is not None:
        attrs += f' min="{e(minimum)}"'
    if maximum is not None:
        attrs += f' max="{e(maximum)}"'
    return (f'<label for="{e(name)}">{e(label)}'
            f'<input id="{e(name)}" type="number" inputmode="decimal" '
            f'value="{e(value)}"{attrs}></label>')


def select(name, label, options):
    opts = ''.join(f'<option value="{e(key)}">{e(title)}</option>' for key, title in options)
    return (f'<label for="{e(name)}">{e(label)}'
            f'<select id="{e(name)}">{opts}</select></label>')


def calculator(slug, title, description, fields, caption, action, result_label, settings="", figure=""):
    return (f'<details id="{slug}" class="read-more calculator" name="market-calculator"><summary id="{slug}-heading">{e(title)}</summary>'
            f'<div class="read-body"><p class="calc-intro">{e(description)}</p><div class="cols"><div class="card"><form id="{slug}-form" method="dialog" aria-labelledby="{slug}-heading" autocomplete="off">'
            f'<div class="params">{fields}</div>{settings}<div class="actions"><button type="submit" class="button">{e(action)}</button></div>'
            f'<details class="inline-note"><summary>Slik beregnes det</summary><p>{caption}</p></details></form></div>'
            f'<div class="card tool-result"><h2>{e(result_label)}</h2>'
            f'<div id="{slug}-result" role="status" aria-live="polite" aria-atomic="true">'
            f'<p class="hint">Fyll inn opplysningene dine for å se anslaget.</p></div>{figure}</div></div></div></details>')


def tools_page(spot=None, settled=None):
    if spot is None:
        spot = read("spot.json")
    if settled is None:
        settled = read("esett-reference.json")
    curves = charging_curves(spot, settled)
    default_zone = "NO2" if curves["NO2"] else next((z for z in ZONES if curves[z]), "NO2")
    available = sorted(curves[default_zone], reverse=True)
    named_zones = [default_zone] + [z for z in ZONES if z != default_zone and curves[z]]
    household = ''.join([
        select("charge-zone", "Prisområde", [(z, z + " · " + ZONES[z]) for z in named_zones]),
        select("charge-day", "Dato", [(d, day(d)) for d in available] or [("", "Ingen komplett dag tilgjengelig")]),
        number("charge-kwh", "Energi · kWh", 28, 0),
        number("charge-kw", "Ladeeffekt · kW", 7, 0),
    ])
    hours = (select("charge-from", "Fra · norsk tid", [("", "Start på døgnet")]) +
             select("charge-to", "Til · norsk tid", [("", "Slutt på døgnet")]))
    rates = ''.join([
        select("charge-basis", "Prismodell", [("spot", "Kun energi fra auksjonen"), ("retail", "Spotpris pluss sluttbrukerkostnader"),
                                          ("fixed", "Fast marginalpris")]),
        number("charge-fx", "Valutakurs · NOK/EUR", 11.5, 0),
        number("charge-vat", "Mva. på energi · %", 25, 0, 100),
        number("charge-extra", "Andre kostnader · NOK/kWh", 0.35),
        number("charge-fixed", "Fastpris · NOK/kWh", 1.1),
    ])
    settings = (disclosure("Tilgjengelige timer", '<div class="params">' + hours + '</div>') +
                disclosure("Prismodell og valutakurs", '<div class="params">' + rates + '</div>'))
    company = ''.join([
        number("hedge-load", "Strømforbruk · MWh", 100, 0),
        number("hedge-share", "Andel prissikret · % av forbruket", 60, 0, 100),
        number("hedge-area", "Innkjøpspris i NO2 · EUR/MWh", 75),
        number("hedge-strike", "Fast sikringspris · EUR/MWh", 65),
        select("hedge-reference", "Referansepris for sikringen", [
            ("area", "Områdepris i NO2"), ("system", "Nordisk systempris")]),
        number("hedge-system", "Systempris ved avregning · EUR/MWh", 55),
        number("hedge-fee", "Gebyr per sikret MWh · EUR", 0.5, 0),
    ])
    trader = ''.join([
        select("trade-side", "Papirposisjon", [("long", "Kjøp til salgskurs"), ("short", "Selg til kjøpskurs")]),
        '<label for="trade-week">Leveringsuke fra mandag · norsk tid'
        '<input id="trade-week" type="date" value="2026-11-23" required></label>',
        number("trade-bid", "Kjøpskurs ved inngang · EUR/MWh", 58),
        number("trade-ask", "Salgskurs ved inngang · EUR/MWh", 60),
        number("trade-request", "Ønsket flat last · MW", 1, 0),
        number("trade-depth", "Vist dybde på inngangssiden · MW", 1, 0),
        number("trade-fee", "Kostnad for inn og ut utover spreaden · EUR/MWh", 0.5, 0),
        number("trade-final", "Endelig avregning i scenarioet · EUR/MWh · valgfritt", 63, optional=True),
        number("trade-model", "Modellanslag for hele uken · EUR/MWh · valgfritt", optional=True),
    ])
    payoff = (
        '<section id="futures-return" class="rule" aria-labelledby="futures-return-title">'
        '<h2 id="futures-return-title">Avkastning på avsatt kapital</h2>'
        '<div class="params">' + number("trade-capital", "Avsatt kapital · EUR", 10000, 0, optional=True) + '</div>'
        '<p id="trade-return-summary" aria-live="polite"></p>'
        '<figure id="trade-return-figure" class="lab-figure" hidden>'
        '<div id="trade-return-plot"></div>'
        '<figcaption>Netto papirresultat per uke delt på avsatt kapital.</figcaption></figure>'
        '<details id="trade-return-values" class="inline-note" hidden><summary>Verdier i scenarioet</summary>'
        '<div class="tablewrap"><table><thead id="trade-return-head"></thead><tbody id="trade-return-body"></tbody>'
        '</table></div></details></section>')
    local_method = (
        '<details class="details"><summary>Test en prognose mot en privat terminkurs</summary>'
        '<p>Kjør sammenligningen lokalt med en kjøps- og salgskurs du har lov til å bruke. Prognosen må '
        'dekke alle leveringstimer i samme flate uke i NO2. Modellarkivet publiserer i dag '
        'anslag for ett døgn. En gyldig ukentlig test krever et eget, låst anslag for hele uken.</p>'
        '<ol><li>Last ned kildekoden og åpne <code>research/futures</code>. Kopier overskriftsraden i '
        '<code>demo-market.csv</code> og merk radene dine med <code>user_supplied</code>.</li>'
        '<li>For hver levering på mandag noterer du prognose-ID, publiseringstidspunkt, beslutningstidspunkt, '
        'kjøpskurs, salgskurs, tidspunkt for kursen og kostnader for inn og ut. Bruk UTC for observasjonene. Legg inn '
        'den offisielle endelige avregningen og publiseringstidspunktet når de foreligger.</li>'
        '<li>Kjør kommandoen under i den mappen. Sett skjæringstidspunktet til tidspunktet for kontrollen. Programmet '
        'sjekker tidsstemplene, hvor gammel kursen er og kontraktsuken. Det viser feil for modellen og for midtkursen, '
        'gevinster, tap, uavgjort og saker som venter. Ta vare på de opprinnelige kursene og prognosekvitteringene.</li></ol>'
        '<p><code>python market_check.py my-market.csv --as-of 2026-12-05T21:00:00Z</code></p>'
        + linkrow([("Kildekode og full metode", "https://github.com/moireza/teralab/archive/refs/heads/main.zip"),
                   ("EEX Nordic Power-kontrakter", "https://www.eex.com/en/markets/power/nordic-power-market")])
        + '</details>')
    series_source = nb(spot.get("source")) or "Auksjonsarkiv for NO2"
    source_url = spot.get("sourceUrl") or "/data/"
    sections = [
        head("Strømkalkulatorer.",
             "Planlegg lading, sammenlign en prissikring eller test en terminhandel."),
        '<noscript><p class="notebox">Slå på JavaScript for å beregne scenarioer i nettleseren. '
        'Du kan også laste ned arbeidsboken eller kjøre kildekoden lokalt.</p></noscript>',
        calculator("trader", "Dimensjoner en papirhandel med terminer",
                   "Test en ukeskontrakt i NO2 med din kjøps- og salgskurs. Startverdiene er eksempler.",
                   trader,
                   "Den første kursen og avregningen er oppdiktede eksempler. Beregningen forutsetter at ordren fylles opp til oppgitt dybde, på ett prisnivå, og at posisjonen holdes til avregning. "
                   "Ta med gebyrer, slippage og finansiering i kostnaden for inn og ut. Alle endringer i feltene regnes ut på nytt lokalt.",
                   "Beregn papirresultat", "Papirposisjon", figure=payoff),
        calculator("household", "Finn et ladevindu",
                   "Finn den billigste sammenhengende ladingen på valgt dag.",
                   household,
                   "Standardanslaget bruker auksjonspriser og en antatt valutakurs. Sluttbrukermodus legger til mva. og kostnader per kWh. "
                   "Faste avgifter, kapasitetsledd og støtteordninger er ikke med.",
                   "Finn billigste timer", "Anslått ladekostnad", settings),
        calculator("company", "Budsjetter en prissikring for bedrift",
                   "Sammenlign energiregningen din i NO2 med og uten en fastprissikring.",
                   company,
                   "Bruk samme leveringsperiode for forbruket og begge prisantakelsene. Områdepris og systempris kan avvike. "
                   "Budsjettet dekker energi og gebyret du har lagt inn for sikringen. Legg til nettleie og avgifter som gjelder din avtale, separat.",
                   "Beregn energibudsjett", "Resultat for bedriften"),
        disclosure("Priskilder og nedlastinger", linkrow([(series_source, source_url), ("Auksjonsintervaller", "/data/spot-intervals.csv.gz"),
                 ("Referansedata fra eSett", "/data/esett-reference.json")])),
        local_method,
        major("Nedlastinger"),
        '<div class="actions">'+button("Excel-arbeidsbok", "/downloads/TeraLab.xlsx", "solid")+
        button("Last ned åpen kildekode", "https://github.com/moireza/teralab/archive/refs/heads/main.zip", "outline")+'</div>',
        '<script src="/assets/tools.js" defer></script>',
    ]
    full("/tools/", "Verktøy for strømkostnad og papirhandel",
         "Planlegg lading etter norske områdepriser, sammenlign kostnader ved prissikring for bedrift og beregn et hypotetisk resultat av en terminhandel i NO2.",
         '<div class="wrap content">'+''.join(sections)+'</div>', "Verktøy",
         {"charging": curves})
