"""Draw the homepage instrument from the published issue and its four model outputs."""
from datetime import datetime
from math import ceil, floor, isfinite, log10
from zoneinfo import ZoneInfo
from ui import DATA, day, e, href, read, snum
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
        return '<p class="instrument-empty">The hourly breakdown is unavailable for this issue.</p>'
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
            f'<title id="profile-title">Hourly NO2 price forecast for {e(day(target))}</title>'
            f'<desc id="profile-desc">The ensemble ranges from {snum(min(means),2)} to {snum(max(means),2)} euros per megawatt-hour. '
            'The band spans the lowest and highest of the four hourly model estimates. Hours are in Oslo time.</desc>'
            + ''.join(ticks) + f'<path class="model-envelope" d="{envelope}"/><path class="envelope-edge" d="M{" L".join(points(highs))}"/>'
            f'<path class="ensemble-trace" d="{line}"/><g class="ensemble-samples">{samples}</g></svg>'
            '<div class="figure-key"><span><i class="key-trace"></i>Ensemble</span><span><i class="key-range"></i>Four-model range</span>'
            '<span class="figure-zone">Hour in Oslo</span></div>')


def model_comparison(release):
    models = release["models"]
    lo, hi, _ = scale([models[key] for key, _ in MODELS])
    rows = []
    for key, label in MODELS:
        value = models[key]
        pct = 100*(value-lo)/(hi-lo)
        rows.append(f'<tr><th scope="row">{label}</th><td class="model-scale" aria-hidden="true">'
                    f'<i style="--point:{pct:.2f}%"></i></td><td>{snum(value,2)}</td></tr>')
    return ('<table class="model-dots"><caption class="sr-only">Four daily NO2 price estimates in EUR/MWh</caption>'
            '<tbody>'+''.join(rows)+'</tbody></table><div class="figure-key"><span>Daily mean · EUR/MWh</span>'
            f'<span class="figure-zone">Scale {snum(lo,0)} to {snum(hi,0)}</span></div>')


def instrument(release):
    if not release:
        return ('<article class="forecast-instrument"><h2>NO2 price forecast</h2><p class="instrument-empty">'
                'Waiting for the first published issue.</p>'+href("Open the tracker","/forecasts/")+'</article>')
    rows, replay = hourly_profile(release)
    status = "Auction verified" if release["actual"] is not None else "Outcome pending"
    profile = hourly_chart(rows,release["date"])
    models = model_comparison(release)
    hourly_label = "Hourly replay" if replay else "Hourly profile"
    original_path = release["forecastPath"]
    profile_path = f'/data/forward/{release["date"]}.hourly-replay.json' if replay else original_path
    def tab(name, label, active):
        return (f'<button type="button" role="tab" id="tab-{name}" aria-controls="figure-{name}" '
                f'aria-selected="{str(active).lower()}" tabindex="{0 if active else -1}">{label}</button>')
    active = bool(rows)
    return ('<article class="forecast-instrument" aria-labelledby="instrument-title">'
            '<header class="instrument-title"><h2 id="instrument-title">'+glyph("activity")+'NO2 price forecast</h2>'
            f'<time datetime="{e(release["date"])}">{day(release["date"])}</time></header>'
            '<div class="instrument-readout"><div><p class="instrument-number">'+snum(release["models"]["ensemble"],2)
            +'<small>€/MWh</small></p><p class="instrument-unit">Day-ahead ensemble mean</p></div>'
            f'<span class="outcome"><i></i>{status}</span></div>'
            +'<div class="instrument-foot"><div class="figure-tabs" role="tablist" aria-label="Forecast view">'
            +tab('hours',hourly_label,active)+tab('models','Model comparison',not active)+'</div>'
            +f'<a class="figure-source" href="{e(profile_path if active else original_path)}" data-hours="{e(profile_path)}" '
            f'data-models="{e(original_path)}" aria-label="Open data for the selected forecast view">JSON '+glyph("download")+'</a></div>'
            +f'<div class="instrument-view" id="figure-hours" role="tabpanel" tabindex="0" aria-labelledby="tab-hours"'
            +('' if active else ' hidden')+'>'+profile+'</div>'
            +'<div class="instrument-view" id="figure-models" role="tabpanel" tabindex="0" aria-labelledby="tab-models"'
            +(' hidden' if active else '')+'>'+models+'</div>'
            +'</article>')
