"""Draw the homepage from individual regional releases and the separate NO2 hourly study."""
from datetime import datetime
from math import ceil, floor, isfinite, log10
from zoneinfo import ZoneInfo
from ui import DATA, ZONES, day, e, href, read, snum
from workspace import glyph


MODELS = (("lear", "LEAR"), ("xgboost", "XGBoost"), ("lightgbm", "LightGBM"), ("nbeatsx", "NBEATSx"))
OSLO = ZoneInfo("Europe/Oslo")


def hourly_profile(release):
    original = read(release["forecastPath"].removeprefix("/data/"))
    if original.get("hourly"):
        return original["hourly"], False
    # The first frozen daily issue has a separately timestamped hourly reconstruction.
    replay = DATA / "forward" / (release["date"] + ".hourly-replay.json")
    if replay.exists():
        doc = read("forward/" + replay.name)
        if doc.get("originalForecastSHA256") == release["sha256"]:
            return doc.get("hourly", []), True
    return [], False


def scale(values):
    lo, hi = min(values), max(values)
    target = max(hi - lo, abs(hi) * .03, 1) / 4
    exponent = 10 ** floor(log10(target))
    spacing = next(n * exponent for n in (1, 2, 2.5, 5, 10) if n * exponent >= target)
    lower, upper = floor(lo / spacing) * spacing, ceil(hi / spacing) * spacing
    if upper == lower:
        upper += spacing
    return lower, upper, spacing


def hourly_chart(rows, target):
    values = [[row.get(key) for key, _ in MODELS] for row in rows]
    if len(rows) < 2 or any(not isinstance(v, (float,int)) or not isfinite(v)
                            for row, members in zip(rows,values) for v in [row.get("ensemble"), *members]):
        return '<p class="instrument-empty">Timesoppdelingen er ikke tilgjengelig for denne utgaven.</p>'
    lows, highs = [min(row) for row in values], [max(row) for row in values]
    means = [row["ensemble"] for row in rows]
    lo, hi, spacing = scale(lows + highs + means)
    left, right, top, base = 34, 504, 12, 142
    x = lambda i: left + i * (right-left) / (len(rows)-1)
    y = lambda v: base - (v-lo) * (base-top) / (hi-lo)
    def points(series):
        return [f'{x(i):.2f},{y(v):.2f}' for i,v in enumerate(series)]
    ticks = []
    for j in range(round((hi-lo)/spacing)+1):
        value = lo + j * spacing
        yy = y(value)
        ticks.append(f'<path class="grid-line" d="M{left},{yy:.2f}H{right}"/>'
                     f'<text x="{left-8}" y="{yy+3:.2f}" text-anchor="end">{value:g}</text>')
    dates = [datetime.fromisoformat(row["startUTC"]).astimezone(OSLO) for row in rows]
    hours = [t.strftime("%H") for t in dates]
    for index in sorted({0, len(rows)//4, len(rows)//2, 3*len(rows)//4, len(rows)-1}):
        tick = dates[index].strftime("%H %Z") if hours.count(hours[index]) > 1 else hours[index]
        align = "start" if index == 0 else "end" if index == len(rows)-1 else "middle"
        ticks.append(f'<path class="grid-time" d="M{x(index):.2f},{top}V{base}"/>'
                     f'<text x="{x(index):.2f}" y="{base+18}" text-anchor="{align}">{tick}</text>')
    envelope = 'M' + ' L'.join(points(highs) + points(lows)[::-1]) + 'Z'
    line = 'M' + ' L'.join(points(means))
    samples = ''.join(f'<circle cx="{x(i):.2f}" cy="{y(value):.2f}" r="1.65"/>'
                      for i,value in enumerate(means))
    return (f'<svg class="instrument-plot" role="img" viewBox="0 0 516 170" aria-labelledby="profile-title profile-desc">'
            f'<title id="profile-title">Prisprognose per time for NO2, {e(day(target))}</title>'
            f'<desc id="profile-desc">Ensemblet varierer fra {snum(min(means),2)} til {snum(max(means),2)} euro per megawattime. '
            'Båndet går fra det laveste til det høyeste av de fire modellenes timesestimater. Timene er i norsk tid.</desc>'
            + ''.join(ticks) + f'<path class="model-envelope" d="{envelope}"/><path class="envelope-edge" d="M{" L".join(points(highs))}"/>'
            f'<path class="ensemble-trace" d="{line}"/><g class="ensemble-samples">{samples}</g></svg>'
            '<div class="figure-key"><span><i class="key-trace"></i>Ensemble</span><span><i class="key-range"></i>Spenn for fire modeller</span>'
            '<span class="figure-zone">Time, norsk tid</span></div>')


def model_comparison(release):
    models = release["models"]
    lo, hi, _ = scale([models[key] for key, _ in MODELS])
    rows = []
    for key, label in MODELS:
        value = models[key]
        pct = 100*(value-lo)/(hi-lo)
        rows.append(f'<tr><th scope="row">{label}</th><td class="model-scale" aria-hidden="true">'
                    f'<i style="--point:{pct:.2f}%"></i></td><td>{snum(value,2)}</td></tr>')
    return ('<table class="model-dots"><caption class="sr-only">Fire daglige prisestimater for NO2 i EUR/MWh</caption>'
            '<tbody>'+''.join(rows)+'</tbody></table><div class="figure-key"><span>Døgnmiddel · EUR/MWh</span>'
            f'<span class="figure-zone">Skala {snum(lo,0)} til {snum(hi,0)}</span></div>')


def instrument(release, country):
    points=country["individuals"]
    minimum=min(min(v.values()) for v in points.values())
    maximum=max(max(v.values()) for v in points.values())
    spread=maximum-minimum
    area_rows=[]
    for zone,area in ZONES.items():
        low,high = min(points[zone].values()),max(points[zone].values())
        left=100*(low-minimum)/spread if spread else 50
        right=100*(high-minimum)/spread if spread else 50
        area_rows.append(f'<tr><th scope="row">{href(zone,"/forecasts/"+zone.lower()+"/")} <span>{e(area)}</span></th>'
                         f'<td class="model-scale area-range" aria-hidden="true"><i style="--start:{left:.2f}%;--end:{right:.2f}%"></i></td>'
                         f'<td>{snum(low,1)} til {snum(high,1)}</td></tr>')
    areas=('<table class="model-dots area-dots"><caption class="sr-only">Laveste og høyeste enkeltestimat per prisområde i EUR/MWh</caption><tbody>'
           +''.join(area_rows)+'</tbody></table><div class="figure-key"><span>Modellspenn per prisområde</span>'
           +href("Se enkeltprognosene","/forecasts/")+'</div>')
    tabs=[("areas","Prisområder",areas,country["target"],"Prisprognoser for Norge",
           snum(minimum,1)+" til "+snum(maximum,1),"Laveste til høyeste enkeltestimat",
           "Venter på de andre modellene" if len(points["NO1"])<7 else ("Avregning verifisert" if country["scorePath"] else "Utfall venter"),"/data/individual-price-forecasts.csv")]
    if release:
        rows, replay = hourly_profile(release)
        source = release["forecastPath"]
        profile_file = "/data/forward/" + release["date"] + ".hourly-replay.json" if replay else source
        fixed = (release["date"], "Prisprognose for NO2", snum(release["models"]["ensemble"],2), "Timesstudie · Døgnmiddel for fire modeller",
                 "Auksjon verifisert" if release["actual"] is not None else "Utfall venter")
        if rows:
            tabs.append(("hours", "NO2 gjenspilling" if replay else "NO2 per time", hourly_chart(rows,release["date"]), *fixed, profile_file))
        tabs.append(("models","Timesmodeller",model_comparison(release), *fixed, source))
    controls, panels = [], []
    for i, (key, label, content, target, heading, value, unit, state, source) in enumerate(tabs):
        active = i == 0
        controls.append(f'<button type="button" role="tab" id="tab-{key}" aria-controls="figure-{key}" aria-selected="{str(active).lower()}" '
                        f'tabindex="{0 if active else -1}" data-date="{e(target)}" data-day="{e(day(target))}" data-title="{e(heading)}" '
                        f'data-value="{e(value)}" data-unit="{e(unit)}" data-state="{e(state)}" data-source="{e(source)}">{e(label)}</button>')
        panels.append(f'<div class="instrument-view" id="figure-{key}" role="tabpanel" tabindex="0" aria-labelledby="tab-{key}"'
                      + ('' if active else ' hidden') + '>' + content + '</div>')
    _, _, _, first_date, first_title, first_value, first_unit, first_state, first_source = tabs[0]
    return ('<article class="forecast-instrument regional-instrument" aria-labelledby="instrument-title">'
            '<header class="instrument-title"><h2 id="instrument-title">' + glyph("activity") +
            '<span id="instrument-heading">' + e(first_title) + '</span></h2>' +
            f'<time id="instrument-day" datetime="{e(first_date)}">{day(first_date)}</time></header>' +
            '<div class="instrument-readout"><div><p class="instrument-number"><span id="instrument-value">' + e(first_value) +
            '</span><small>€/MWh</small></p><p class="instrument-unit" id="instrument-unit">' + e(first_unit) + '</p></div>' +
            '<span class="outcome"><i></i><span id="instrument-state">' + e(first_state) + '</span></span></div>' +
            '<div class="instrument-foot"><div class="figure-tabs" role="tablist" aria-label="Prognosevisning">' + ''.join(controls) +
            '</div><a class="figure-source" href="' + e(first_source) + '" aria-label="Last ned data for denne visningen">Data ' +
            glyph("download") + '</a></div>' + ''.join(panels) + '</article>')
