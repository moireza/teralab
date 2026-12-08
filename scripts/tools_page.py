# SPDX-License-Identifier: Apache-2.0
"""Build the English market tools page using the observatory's shared layout."""

from collections import defaultdict
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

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
            f'<details class="inline-note"><summary>How this is calculated</summary><p>{caption}</p></details></form></div>'
            f'<div class="card tool-result"><h2>{e(result_label)}</h2>'
            f'<div id="{slug}-result" role="status" aria-live="polite" aria-atomic="true">'
            f'<p class="hint">Enter your details to see the estimate.</p></div>{figure}</div></div></div></details>')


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
        select("charge-zone", "Price area", [(z, z + " · " + ZONES[z]) for z in named_zones]),
        select("charge-day", "Date", [(d, day(d)) for d in available] or [("", "No complete day available")]),
        number("charge-kwh", "Energy · kWh", 28, 0),
        number("charge-kw", "Charger power · kW", 7, 0),
    ])
    hours = (select("charge-from", "From · Oslo time", [("", "Start of day")]) +
             select("charge-to", "Until · Oslo time", [("", "End of day")]))
    rates = ''.join([
        select("charge-basis", "Tariff", [("spot", "Auction energy only"), ("retail", "Spot plus retail charges"),
                                          ("fixed", "Fixed marginal rate")]),
        number("charge-fx", "Exchange rate · NOK/EUR", 11.5, 0),
        number("charge-vat", "Tax on energy · %", 25, 0, 100),
        number("charge-extra", "Other charges · NOK/kWh", 0.35),
        number("charge-fixed", "Fixed rate · NOK/kWh", 1.1),
    ])
    settings = (disclosure("Available hours", '<div class="params">' + hours + '</div>') +
                disclosure("Tariff and exchange rate", '<div class="params">' + rates + '</div>'))
    company = ''.join([
        number("hedge-load", "Electricity consumed · MWh", 100, 0),
        number("hedge-share", "Share hedged · % of consumption", 60, 0, 100),
        number("hedge-area", "NO2 purchase price · EUR/MWh", 75),
        number("hedge-strike", "Fixed hedge price · EUR/MWh", 65),
        select("hedge-reference", "Hedge settlement index", [
            ("area", "NO2 area price"), ("system", "Nordic system price")]),
        number("hedge-system", "System index at settlement · EUR/MWh", 55),
        number("hedge-fee", "Fee per hedged MWh · EUR", 0.5, 0),
    ])
    trader = ''.join([
        select("trade-side", "Paper position", [("long", "Buy at the ask"), ("short", "Sell at the bid")]),
        '<label for="trade-week">Delivery week starting Monday · Oslo'
        '<input id="trade-week" type="date" value="2026-11-23" required></label>',
        number("trade-bid", "Entry bid · EUR/MWh", 58),
        number("trade-ask", "Entry ask · EUR/MWh", 60),
        number("trade-request", "Requested baseload power · MW", 1, 0),
        number("trade-depth", "Displayed depth on entry side · MW", 1, 0),
        number("trade-fee", "Round-trip cost beyond spread · EUR/MWh", 0.5, 0),
        number("trade-final", "Scenario final settlement · EUR/MWh · optional", 63, optional=True),
        number("trade-model", "Your full-week model estimate · EUR/MWh · optional", optional=True),
    ])
    payoff = (
        '<section id="futures-return" class="rule" aria-labelledby="futures-return-title">'
        '<h2 id="futures-return-title">Return on allocated capital</h2>'
        '<div class="params">' + number("trade-capital", "Allocated capital · EUR", 10000, 0, optional=True) + '</div>'
        '<p id="trade-return-summary" aria-live="polite"></p>'
        '<figure id="trade-return-figure" class="lab-figure" hidden>'
        '<div id="trade-return-plot"></div>'
        '<figcaption>Weekly net paper P&amp;L divided by allocated capital.</figcaption></figure>'
        '<details id="trade-return-values" class="inline-note" hidden><summary>Scenario values</summary>'
        '<div class="tablewrap"><table><thead id="trade-return-head"></thead><tbody id="trade-return-body"></tbody>'
        '</table></div></details></section>')
    local_method = (
        '<details class="details"><summary>Test a forecast against a private futures quote</summary>'
        '<p>Run the comparison locally with a bid and ask that you have permission to use. The forecast must '
        'cover every delivery hour in the same NO2 baseload week. The model archive currently publishes '
        'one-day estimates. A valid weekly test needs a separately locked whole-week estimate.</p>'
        '<ol><li>Download the source and open <code>research/futures</code>. Copy the header of '
        '<code>demo-market.csv</code> and mark your rows <code>user_supplied</code>.</li>'
        '<li>For every Monday delivery, record the forecast ID, publication time, decision time, '
        'bid, ask, quote time and round-trip costs. Use UTC for observations. Enter the official final '
        'settlement and publication time once available.</li>'
        '<li>Run the command below in that folder. Set the cutoff to the time of your audit. The program '
        'checks the timestamps, quote age and contract week. It reports the model and midpoint errors, '
        'wins, losses, ties and pending cases. Retain the original quotes and forecast receipts.</li></ol>'
        '<p><code>python market_check.py my-market.csv --as-of 2026-12-05T21:00:00Z</code></p>'
        + linkrow([("Source and full method", "https://github.com/moireza/teralab/archive/refs/heads/main.zip"),
                   ("EEX Nordic power contracts", "https://www.eex.com/en/markets/power/nordic-power-markets")])
        + '</details>')
    series_source = spot.get("source") or "NO2 auction archive"
    source_url = spot.get("sourceUrl") or "/data/"
    sections = [
        head("Electricity calculators.",
             "Plan a charge, compare a hedge or test a futures trade."),
        '<noscript><p class="notebox">Enable JavaScript to calculate scenarios in your browser. '
        'You can also download the English workbook or run the source locally.</p></noscript>',
        calculator("trader", "Size a paper futures trade",
                   "Test a weekly NO2 position using your bid and ask. The starting values are examples.",
                   trader,
                   "The initial quote and settlement are invented examples. The calculation assumes a fill up to the specified depth, one price level, and a position held to settlement. "
                   "Include your fees, slippage allowance and financing in the round-trip cost. Changing any field recalculates locally.",
                   "Calculate paper outcome", "Paper position", figure=payoff),
        calculator("household", "Find a charging window",
                   "Find the cheapest continuous charge on your chosen day.",
                   household,
                   "The default estimate uses auction prices and an assumed exchange rate. Retail mode adds your tax and per-kWh charges. "
                   "Fixed fees, capacity charges and subsidies are excluded.",
                   "Find cheapest hours", "Estimated charging cost", settings),
        calculator("company", "Budget a business hedge",
                   "Compare your NO2 energy bill with and without a fixed-price hedge.",
                   company,
                   "Use one delivery period for consumption and both price assumptions. Area and system prices can diverge. "
                   "The budget covers energy and the entered hedge fee. Add contract-specific grid charges and taxes separately.",
                   "Calculate energy budget", "Business result"),
        disclosure("Price sources and downloads", linkrow([(series_source, source_url), ("Auction intervals", "/data/spot-intervals.csv.gz"),
                 ("eSett reference data", "/data/esett-reference.json")])),
        local_method,
        major("Downloads"),
        '<div class="actions">'+button("Excel workbook", "/downloads/TeraLab.xlsx", "solid")+
        button("Download open source", "https://github.com/moireza/teralab/archive/refs/heads/main.zip", "outline")+'</div>',
        '<script src="/assets/tools.js" defer></script>',
    ]
    full("/tools/", "Electricity cost and paper trading tools",
         "Schedule charging against Norwegian area prices, compare business hedge costs and calculate a hypothetical NO2 futures outcome.",
         '<div class="wrap content">'+''.join(sections)+'</div>', "Tools",
         {"charging": curves})
