# SPDX-License-Identifier: Apache-2.0
"""Build the English market tools page using the observatory's shared layout."""

from collections import defaultdict
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from ui import ZONES, button, day, e, full, head, href, linkrow, major, read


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


def calculator(slug, title, description, fields, caption, action, result_label):
    return (f'<section id="{slug}" class="space" aria-labelledby="{slug}-heading">'
            f'<header class="major"><h2 id="{slug}-heading">{e(title)}</h2><p>{e(description)}</p></header>'
            f'<div class="cols"><div class="card"><form id="{slug}-form" method="dialog" aria-labelledby="{slug}-heading" autocomplete="off">'
            f'<div class="params">{fields}</div><p class="footnote rule">{caption}</p>'
            f'<div class="actions"><button type="submit" class="button">{e(action)}</button></div></form></div>'
            f'<div class="card tool-result"><p class="tag">{e(result_label)}</p>'
            f'<div id="{slug}-result" role="status" aria-live="polite" aria-atomic="true">'
            '<p class="hint">The interactive result appears here when JavaScript is available.</p></div></div></div></section>')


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
        select("charge-zone", "Norwegian bidding zone", [(z, z + " · " + ZONES[z]) for z in named_zones]),
        select("charge-day", "Delivery date", [(d, day(d)) for d in available] or [("", "No complete delivery dates")]),
        select("charge-basis", "Tariff basis", [
            ("spot", "Auction energy only"), ("retail", "Spot with retail adjustments"),
            ("fixed", "Flat all-in marginal rate")]),
        number("charge-kwh", "Energy drawn from grid · kWh", 28, 0),
        number("charge-kw", "Charging power · kW", 7, 0),
        select("charge-from", "Available from · Oslo time", [("", "Start of delivery day")]),
        select("charge-to", "Must finish by · Oslo time", [("", "End of delivery day")]),
        number("charge-fx", "Assumed exchange rate · NOK per EUR", 11.5, 0),
        number("charge-vat", "Tax added to spot energy · %", 25, 0, 100),
        number("charge-extra", "Additional all-in marginal cost · NOK/kWh", 0.35),
        number("charge-fixed", "Flat all-in marginal rate · NOK/kWh", 1.1),
    ])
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
    nav = '<nav class="toolnav" aria-label="Choose a calculator">' + ''.join([
        href("Household charging", "#household", "pill"), href("Business hedge", "#company", "pill"),
        href("Paper trading", "#trader", "pill")]) + '</nav>'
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
        + linkrow([("Source and full method", "/downloads/power-observatory-source.zip"),
                   ("EEX Nordic power contracts", "https://www.eex.com/en/markets/power/nordic-power-markets")])
        + '</details>')
    series_source = spot.get("source") or "NO2 auction archive"
    source_url = spot.get("sourceUrl") or "/data/"
    sections = [
        head("Market tools · Norway", "Electricity cost and trading tools.",
             "Find a charging window, budget a business hedge, or size a paper trade. You can change every scenario price and position."),
        nav,
        '<noscript><p class="notebox">Enable JavaScript to calculate scenarios in your browser. '
        'You can also download the English workbook or run the source locally.</p></noscript>',
        calculator("household", "Find a charging window",
                   "Choose a Norwegian price area, delivery day and the hours when the charger is available. Compare the cheapest continuous session with starting as soon as you plug in.",
                   household,
                   "Exchange rate and tariff inputs are illustrative. Retail mode adds your tax percentage to the converted spot rate, then adds your all-in marginal charge. "
                   "Fixed fees, capacity steps and support rules require your own tariff assumptions.",
                   "Find cheapest window", "Household result"),
        linkrow([(series_source, source_url), ("Direct auction intervals", "/data/spot-intervals.csv"),
                 ("eSett historical reference", "/data/esett-reference.json")]),
        calculator("company", "Budget a business hedge",
                   "Model the energy cost of buying electricity in NO2 while a fixed-price financial hedge settles against the area or system index.",
                   company,
                   "Use one delivery period for consumption and both price assumptions. Area and system prices can diverge. "
                   "The budget covers energy and the entered hedge fee. Add contract-specific grid charges and taxes separately.",
                   "Calculate energy budget", "Business result"),
        calculator("trader", "Size a paper futures trade",
                   "Enter a hypothetical two-sided quote for an outright NO2 baseload week. A long pays the ask and a short receives the bid.",
                   trader,
                   "The initial quote and settlement are invented examples. The calculation assumes a fill up to the specified depth, one price level, and a position held to settlement. "
                   "Include your fees, slippage allowance and financing in the round-trip cost. Changing any field recalculates locally.",
                   "Calculate paper outcome", "Paper position"),
        local_method,
        major("Take the calculations with you"),
        '<div class="actions">'+button("Download English Excel workbook", "/downloads/Power-Observatory.xlsx", "solid")+
        button("Download open source", "/downloads/power-observatory-source.zip", "outline")+'</div>',
        '<script src="/assets/tools.js" defer></script>',
    ]
    full("/tools/", "Electricity cost and paper trading tools",
         "Schedule charging against Norwegian area prices, compare business hedge costs and calculate a hypothetical NO2 futures outcome.",
         '<div class="wrap content">'+''.join(sections)+'</div>', "Tools",
         {"charging": curves})
