"""Render the public architecture, historical forecast-skill and README example figures from frozen data."""
import csv
from datetime import date, timedelta
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
from xml.sax.saxutils import escape

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager
import matplotlib.pyplot as plt
from matplotlib.colors import to_rgb
from matplotlib.patches import Rectangle
import numpy as np

from combination_rules import ARCHITECTURES, LABELS, MODELS, ZONES


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import brand  # noqa: E402

DATA = ROOT / "dist/data"
ASSETS = ROOT / "dist/assets"
WIDTH = 860
# The site's dark workspace and chart colours (brand.py, ui.py), so the figures match teralab.no.
PAPER, PANEL, GRID = brand.NIGHT, brand.PANEL, brand.LINE
INK, MUTED = brand.INK, brand.DIM
CORAL, MINT, STEEL, GOLD = "#ff8174", "#83d2bb", "#8da6ff", "#e4ba74"
# The README example is the dated record the README text cites, so it never needs refreshing.
EXAMPLE_DAY = "2026-12-08"
REFERENCE = "availableBaseline"
NAMES = {**LABELS, REFERENCE: "Issue-time benchmark", "previousDayMarket": "Previous-day area price"}
BLOCK_DAYS, DRAWS, SEED = 7, 2500, 171


def label(ax, x, y, text, size=13, color=INK, weight="normal", align="left"):
    ax.text(x, y, text, fontsize=size, color=color, weight=weight, ha=align, va="center")


def line(ax, xs, ys, color=GRID, width=1, **kwargs):
    ax.plot(xs, ys, color=color, linewidth=width, solid_capstyle="round", **kwargs)


def canvas(title, subtitle, height, width=WIDTH):
    fig = plt.figure(figsize=(width / 72, height / 72), facecolor=PAPER)
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, width), ylim=(height, 0))
    ax.set_axis_off()
    margin = 28 if width == WIDTH else 18
    label(ax, margin, 32, title, 24, weight="semibold")
    label(ax, margin, 61, subtitle, 13.5 if width == WIDTH else 15, MUTED)
    if width == WIDTH:
        logo(fig, ax, width-margin, 32)
    line(ax, [margin, width-margin], [82, 82])
    return fig, ax


def logo(fig, ax, right, y, size=24):
    """The TeraLab mark and wordmark, right-aligned at (right, y)."""
    word = ax.text(right, y, brand.NAME, fontsize=15, color=INK, weight="semibold", ha="right", va="center")
    left = ax.transData.inverted().transform(word.get_window_extent(fig.canvas.get_renderer()))[0][0]
    scale = size / (brand.HEIGHT + brand.STROKE)
    x0, y0 = left - 9 - (brand.WIDTH + brand.STROKE) * scale, y - size / 2
    for points in brand.polylines():
        xs, ys = zip(*((x0 + (px + brand.STROKE/2) * scale, y0 + (py + brand.STROKE/2) * scale) for px, py in points))
        ax.plot(xs, ys, color=brand.SALMON, linewidth=brand.STROKE * scale, solid_capstyle="round", solid_joinstyle="round")


def save(fig, filename, title, description, folder=ASSETS):
    out = StringIO()
    fig.savefig(out, format="svg", metadata={"Title": title, "Creator": "TeraLab", "Date": None})
    plt.close(fig)
    svg = out.getvalue().replace("<svg ", '<svg role="img" aria-labelledby="title description" ', 1)
    svg = svg.replace("<title>", '<title id="title">', 1)
    svg = svg.replace("</title>", '</title>\n <desc id="description">' + escape(description) + "</desc>", 1)
    (folder / filename).write_text("\n".join(row.rstrip() for row in svg.splitlines()) + "\n", encoding="utf-8")


def architecture_icon(ax, x, y, family):
    """Use a consistent topology for each model family."""
    color = {"linear": MINT, "tree": GOLD, "neural": CORAL, "transformer": STEEL}[family]
    if family == "linear":
        line(ax, [x-7, x+7], [y+6, y-6], color, 1.5)
        nodes = [(x-7, y+6), (x+7, y-6)]
    elif family == "tree":
        line(ax, [x-6, x, x+6], [y+5, y-5, y+5], color, 1.2)
        nodes = [(x-6, y+5), (x, y-5), (x+6, y+5)]
    elif family == "neural":
        nodes = [(x-6, y-5), (x-6, y+5), (x+6, y-5), (x+6, y+5)]
        for a, b in ((0, 2), (0, 3), (1, 2), (1, 3)):
            line(ax, [nodes[a][0], nodes[b][0]], [nodes[a][1], nodes[b][1]], color, 0.9)
    else:
        for dx in (-6, 0, 6):
            ax.add_patch(Rectangle((x+dx-1.6, y-5), 3.2, 9, edgecolor=color, facecolor="none", linewidth=1))
        line(ax, [x-6, x-6, x+6, x+6], [y+5, y+8, y+8, y+5], color, 0.8)
        return
    ax.plot(*zip(*nodes), linestyle="none", marker="o", markersize=3.4,
            markerfacecolor=PAPER, markeredgecolor=color, markeredgewidth=1)


def forecast_method(protocol):
    window = protocol["window"]
    minimum = protocol["score"]["liveMinimumDays"]
    title = "Regional forecast models"
    fig, ax = canvas(title, "NO1–NO5   ·   Daily mean power price   ·   D = Oslo delivery day", 402)

    # The left rail records the information available for each stage.
    line(ax, [32, 32], [104, 292], width=1.1)
    for y, heading, color in ((105, "Input cutoffs", MUTED), (212, "Forecast locked", CORAL),
                              (289, "Settlement", MINT)):
        ax.plot(32, y, marker="o", markersize=5.6, markerfacecolor=PAPER, markeredgecolor=color, markeredgewidth=1.5)
        label(ax, 46, y, heading, 15, color, "semibold")
    label(ax, 46, 135, "eSett", 13.5)
    label(ax, 223, 135, f'{window["regionalContextDays"]}d · D−{window["settlementLagDays"]}', 13, MUTED, align="right")
    label(ax, 46, 157, "NO2 anchor", 13.5)
    label(ax, 223, 157, f'{window["anchorContextDays"]}d · D−{window["anchorLagDays"]}', 13, MUTED, align="right")
    label(ax, 46, 179, "Delivery calendar", 13.5)
    label(ax, 46, 237, "Before noon on D−1", 14)
    label(ax, 46, 257, "Timestamp + input hashes", 12.5, MUTED)
    label(ax, 46, 315, "First complete eSett prices", 13.5)
    label(ax, 46, 335, "Equal area weights", 12.5, MUTED)
    line(ax, [245, 245], [99, 346])

    specs = [(model, *ARCHITECTURES[model]) for model in ARCHITECTURES]
    if {model for model, *_ in specs} != set(MODELS):
        raise ValueError("The architecture figure must include every regional model")
    for x, heading in ((274, "Model"), (494, "Architecture"), (659, "Specification")):
        label(ax, x, 106, heading, 13.5, MUTED, "semibold")
    for i, (model, family, architecture, spec) in enumerate(specs):
        y = 139 + i * 32
        line(ax, [268, 832], [y-16, y-16], width=0.55)
        architecture_icon(ax, 279, y, family)
        label(ax, 297, y, LABELS[model], 13.6, weight="semibold")
        label(ax, 494, y, architecture, 13.3)
        label(ax, 659, y, spec, 12.5, MUTED)

    line(ax, [28, 832], [357, 357])
    label(ax, 28, 379, "Live leader", 14, MINT, "semibold")
    label(ax, 127, 379, f"Lowest MAE across {minimum}+ matched days", 14)
    summary = ". ".join(f"{LABELS[k]}, {architecture}, {spec}" for k, _, architecture, spec in specs)
    save(fig, "regional-forecast-method.svg", title,
         f'{summary}. Inputs include {window["regionalContextDays"]} area prices through D minus '
         f'{window["settlementLagDays"]}, {window["anchorContextDays"]} cleared NO2 prices through D minus '
         f'{window["anchorLagDays"]}, and the known calendar. Each issue is locked before noon Oslo time on '
         f'the day before delivery. Equal-weight scoring uses the first complete settlements and a leader '
         f'requires {minimum} matched days.')
    compact_roster(title, specs, window, minimum, summary)


def compact_roster(title, specs, window, minimum, summary):
    fig, ax = canvas(title, "NO1–NO5 · D is the Oslo delivery day", 552, 390)
    for i, (model, family, architecture, spec) in enumerate(specs):
        y = 101 + i * 45
        architecture_icon(ax, 25, y, family)
        label(ax, 43, y, LABELS[model], 17, weight="semibold")
        label(ax, 43, y+19, f"{architecture} · {spec}", 14, MUTED)
    line(ax, [18, 372], [410, 410])
    inputs = (f'eSett {window["regionalContextDays"]}d to D−{window["settlementLagDays"]} · '
              f'NO2 {window["anchorContextDays"]}d to D−{window["anchorLagDays"]}')
    for y, step, detail in ((432, "Inputs", inputs), (454, "", "Known delivery calendar"),
                            (480, "Lock", "Before noon on D−1, Oslo time"),
                            (505, "Settle", "First complete five-area eSett prices"),
                            (530, "Leader", f"Lowest MAE after {minimum} matched days")):
        label(ax, 18, y, step, 15, MINT if step == "Leader" else MUTED, "semibold")
        label(ax, 83, y, detail, 15)
    save(fig, "regional-forecast-method-narrow.svg", title,
         f"{summary}. {inputs}. Known delivery calendar. The pre-auction release is locked and "
         f"scored against the first complete five-area settlement. A leader requires {minimum} matched days.")


def skill_percent(model_mae, reference_mae):
    if reference_mae == 0:
        return None
    return 100 * (1 - model_mae / reference_mae)


def holdout_scores(test):
    start, end = (date.fromisoformat(test[k]) for k in ("from", "through"))
    days = [start + timedelta(days=i) for i in range((end-start).days + 1)]
    with (DATA / "combination-test-decisions.csv").open(newline="") as source:
        rows = list(csv.DictReader(source))
    by_key = {(r["delivery"], r["area"]): r for r in rows}
    keys = [(d.isoformat(), z) for d in days for z in ZONES]
    if len(rows) != len(by_key) or set(keys) != set(by_key) or len(rows) != test["areaDays"] or len(days) != test["days"]:
        raise ValueError("Skill requires the same complete dates in every area")
    errors = {}
    for name in NAMES:
        values = [abs(float(by_key[k][name]) - float(by_key[k]["actual"])) for k in keys]
        sample = np.array(values).reshape(len(days), len(ZONES))
        if not np.isfinite(sample).all() or abs(sample.mean() - test["models"][name]["mae"]) > 0.00001:
            raise ValueError(f"Published mean absolute error differs for {name}")
        errors[name] = sample

    # Each draw selects entire dates across all areas, with identical draws for both sides of the ratio.
    n = len(days)
    blocks_needed = (n + BLOCK_DAYS - 1) // BLOCK_DAYS
    starts = np.random.default_rng(SEED).integers(n - BLOCK_DAYS + 1, size=(DRAWS, blocks_needed))
    draws = (starts[:, :, None] + np.arange(BLOCK_DAYS)).reshape(DRAWS, -1)[:, :n]
    benchmark = errors[REFERENCE]
    denominator = benchmark.mean(axis=1)[draws].mean(axis=1)
    scores = {}
    for name, sample in errors.items():
        interval = None
        if (denominator > 0).all():
            ratio = sample.mean(axis=1)[draws].mean(axis=1) / denominator
            interval = np.quantile(100 * (1 - ratio), [0.025, 0.975])
        scores[name] = dict(
            mae=sample.mean(), skill=skill_percent(sample.mean(), benchmark.mean()), interval=interval,
            zones=[skill_percent(candidate, baseline) for candidate, baseline
                   in zip(sample.mean(axis=0), benchmark.mean(axis=0), strict=True)])
    return scores


def signed(value, digits=1, suffix=""):
    if value is None:
        return "n/a"
    value = round(value, digits)
    if value == 0:
        return f"{0:.{digits}f}{suffix}"
    return f"{value:+.{digits}f}{suffix}".replace("-", "−")


def skill_cell(value):
    if value is None:
        return PANEL
    base = np.array(to_rgb(PANEL))
    pigment = np.array(to_rgb(MINT if value >= 0 else CORAL))
    fraction = min(abs(value) / 75, 1) ** 0.65 * 0.38
    return base * (1-fraction) + pigment * fraction


def skill_table(test, scores):
    """The plotted rows for the interactive page figure, in display order."""
    order = [*sorted(MODELS, key=lambda m: scores[m]["mae"]), REFERENCE, "previousDayMarket"]
    rounded = lambda v: None if v is None else round(float(v), 2)
    rows = [{"key": name, "name": NAMES[name], "reference": name not in MODELS, "skill": rounded(scores[name]["skill"]),
             "interval": None if name == REFERENCE or scores[name]["interval"] is None else [rounded(v) for v in scores[name]["interval"]],
             "mae": round(float(scores[name]["mae"]), 5), "zones": [rounded(v) for v in scores[name]["zones"]]} for name in order]
    table = {key: test[key] for key in ("from", "through", "days", "areaDays")} | {"zones": list(ZONES), "draws": DRAWS, "blockDays": BLOCK_DAYS, "rows": rows}
    (ROOT / "research/regional/historical-skill.json").write_text(json.dumps(table, ensure_ascii=False, separators=(",", ":")) + chr(10), encoding="utf-8")


def historical_accuracy(test):
    scores = holdout_scores(test)
    skill_table(test, scores)
    title = "Historical forecast skill"
    start, end = (date.fromisoformat(test[k]) for k in ("from", "through"))
    period = f"{start.day} {start:%b} to {end.day} {end:%b %Y}"
    fig, ax = canvas(title, f'{period}   ·   {test["days"]} matched delivery days   ·   {test["areaDays"]} area-days', 566)

    bounds = [0]
    for score in scores.values():
        if score["skill"] is not None:
            bounds.append(score["skill"])
        if score["interval"] is not None:
            bounds.extend(score["interval"])
    lower = min(-10, 10*np.floor(min(bounds)/10))
    upper = max(10, 10*np.ceil(max(bounds)/10))

    def x(value):
        return 212 + (value-lower) / (upper-lower) * 227

    label(ax, 28, 110, "Model", 14, MUTED, "semibold")
    label(ax, 212, 109, "Pooled skill", 14, weight="semibold")
    label(ax, 212, 128, "95% paired interval", 12, MUTED)
    label(ax, 504, 129, "Skill", 12, MUTED, align="right")
    label(ax, 572, 109, "MAE", 14, weight="semibold", align="right")
    label(ax, 572, 129, "EUR/MWh", 12, MUTED, align="right")
    left, cell = 598, 47
    label(ax, left + cell*2.5, 109, "Local skill (%)", 14, weight="semibold", align="center")
    for i, zone in enumerate(ZONES):
        label(ax, left+(i+0.5)*cell, 129, zone, 12, MUTED, align="center")

    for tick in np.arange(25*np.ceil(lower/25), upper+1, 25):
        line(ax, [x(tick), x(tick)], [145, 451], color=MUTED if tick == 0 else GRID,
             width=1.05 if tick == 0 else 0.55)
        label(ax, x(tick), 466, signed(tick, 0, "%"), 10.9, MUTED, align="center")

    models = sorted(MODELS, key=lambda m: scores[m]["mae"])
    order = [*models, REFERENCE, "previousDayMarket"]
    positions = [*range(161, 161+len(models)*31, 31), 410, 439]
    line(ax, [28, 832], [367, 367], width=0.7)
    label(ax, 28, 384, "References", 12.5, MUTED, "semibold")
    for name, y in zip(order, positions, strict=True):
        score = scores[name]
        skill = score["skill"]
        color = INK if name in models else STEEL
        label(ax, 28, y, NAMES[name], 13.7, color)
        if name != REFERENCE and score["interval"] is not None:
            lo, hi = score["interval"]
            line(ax, [x(lo), x(hi)], [y, y], color, 1.4)
            for bound in (lo, hi):
                line(ax, [x(bound), x(bound)], [y-3.2, y+3.2], color, 1.3)
        if skill is not None:
            ax.plot(x(skill), y, marker="o" if name in models else "D", markersize=6.2,
                    markerfacecolor=PAPER if name == REFERENCE else color, markeredgecolor=color,
                    markeredgewidth=1.4)
        label(ax, 504, y, signed(skill, suffix="%"), 14, weight="semibold", align="right")
        label(ax, 572, y, f'{score["mae"]:.2f}', 13.6, align="right")
        for i, value in enumerate(score["zones"]):
            ax.add_patch(Rectangle((left+i*cell, y-11), cell-2, 22,
                                   facecolor=skill_cell(value), edgecolor="none"))
            label(ax, left+(i+0.5)*cell-1, y, signed(value), 11.7, align="center")

    line(ax, [28, 832], [486, 486], width=0.7)
    label(ax, 28, 506, "Positive skill = lower error than the issue-time benchmark.", 14, weight="semibold")
    label(ax, 28, 527, "2,500 paired resamples of seven-day blocks. Previous-day prices are recovered after delivery.", 12.3, MUTED)
    if any(s["skill"] is None or None in s["zones"] or s["interval"] is None for s in scores.values()):
        label(ax, 28, 548, "Skill or its interval is unavailable when benchmark error is zero.", 12, MUTED)

    rows = []
    for model in order:
        s = scores[model]
        interval = (f'95% interval {signed(s["interval"][0], 2, "%")} to {signed(s["interval"][1], 2, "%")}'
                    if s["interval"] is not None else "interval unavailable")
        rows.append(f'{NAMES[model]}, pooled skill {signed(s["skill"], 2, "%")}, {interval}, MAE {s["mae"]:.2f}')
    description = (f'{period}. {test["days"]} matched days across five areas. Skill is 100 times one minus the ratio '
                   f'of model MAE to issue-time benchmark MAE, evaluated on identical observations. Each column uses '
                   f'its own benchmark, and pooled skill is based on the ratio of pooled errors. MAE is in EUR/MWh. '
                   'Whiskers are pointwise 95% moving-block bootstrap intervals. '
                   + ". ".join(rows) + ". Previous-day area prices are reconstructed after delivery.")
    save(fig, "regional-historical-accuracy.svg", title, description)
    compact_accuracy(title, period, test["days"], scores, order, lower, upper, description)


def compact_accuracy(title, period, days, scores, order, lower, upper, description):
    fig, ax = canvas(title, f"{period} · {days} matched days", 616, 390)

    def x(value):
        return 22 + (value-lower) / (upper-lower) * 345

    label(ax, 18, 101, "Model", 15, MUTED, "semibold")
    label(ax, 302, 101, "Skill", 15, MUTED, "semibold", "right")
    label(ax, 372, 101, "MAE", 15, MUTED, "semibold", "right")
    label(ax, 18, 119, "Paired 95% intervals", 13.5, MUTED)
    label(ax, 372, 119, "EUR/MWh", 13.5, MUTED, align="right")
    positions = [*range(140, 140+len(MODELS)*42, 42), 461, 503]
    line(ax, [18, 372], [420, 420])
    label(ax, 18, 437, "References", 14, STEEL, "semibold")
    for model, y in zip(order, positions, strict=True):
        row = scores[model]
        color = INK if model in MODELS else STEEL
        label(ax, 18, y, NAMES[model], 15.5, color, "semibold")
        label(ax, 302, y, signed(row["skill"], suffix="%"), 15.5, color, "semibold", "right")
        label(ax, 372, y, f'{row["mae"]:.2f}', 15.5, color, align="right")
        track = y+17
        line(ax, [22, 367], [track, track], width=.6)
        line(ax, [x(0), x(0)], [track-4, track+4], MUTED, .9)
        if model != REFERENCE and row["interval"] is not None:
            lo, hi = row["interval"]
            line(ax, [x(lo), x(hi)], [track, track], color, 1.65)
            for bound in (lo, hi):
                line(ax, [x(bound), x(bound)], [track-3.5, track+3.5], color, 1.4)
        if row["skill"] is not None:
            ax.plot(x(row["skill"]), track, marker="o" if model in MODELS else "D", markersize=6,
                    markerfacecolor=PAPER if model == REFERENCE else color, markeredgecolor=color)
    for tick in np.arange(25*np.ceil(lower/25), upper+1, 25):
        label(ax, x(tick), 542, signed(tick, 0, "%"), 13.5, MUTED, align="center")
    line(ax, [18, 372], [558, 558])
    label(ax, 18, 578, "Positive skill = lower error vs. issue time.", 15)
    label(ax, 18, 599, "Previous-day prices recovered after delivery.", 15, MUTED)
    save(fig, "regional-historical-accuracy-narrow.svg", title, description)


def forecast_example(day=EXAMPLE_DAY):
    """The README table: every model's issued forecast for one delivery day, as the site's forecast table."""
    with (DATA / "individual-price-forecasts.csv").open(newline="") as source:
        values = {(r["model"], r["area"]): float(r["forecast_EUR_MWh"]) for r in csv.DictReader(source) if r["delivery"] == day}
    if set(values) != {(m, z) for m in MODELS for z in ZONES}:
        raise ValueError(f"The README example needs all seven models in all five areas on {day}")
    delivery = date.fromisoformat(day)
    title = "Norwegian day-ahead forecasts"
    fig, ax = canvas(title, f"Delivery on {delivery.day} {delivery:%B %Y}   ·   Daily mean   ·   EUR/MWh", 450)
    left, cell = 300, 106.4
    for i, zone in enumerate(ZONES):
        x = left + (i + 1) * cell
        label(ax, x, 110, zone, 14, weight="semibold", align="right")
        label(ax, x, 129, {"NO1": "Eastern", "NO2": "Southwestern", "NO3": "Central", "NO4": "Northern", "NO5": "Western"}[zone],
              12, MUTED, align="right")
    label(ax, 28, 110, "Model", 14, MUTED, "semibold")
    low = {z: min(MODELS, key=lambda m: values[m, z]) for z in ZONES}
    high = {z: max(MODELS, key=lambda m: values[m, z]) for z in ZONES}
    for row, model in enumerate(MODELS):
        y = 166 + row * 34
        line(ax, [28, 832], [y - 17, y - 17], width=0.6)
        label(ax, 28, y, LABELS[model], 14)
        for i, zone in enumerate(ZONES):
            color = MINT if low[zone] == model else CORAL if high[zone] == model else INK
            label(ax, left + (i + 1) * cell, y, f"{values[model, zone]:.2f}", 14, color,
                  "semibold" if color != INK else "normal", "right")
    line(ax, [28, 832], [387, 387], width=0.6)
    for x, color, text in ((28, MINT, "Lowest"), (110, CORAL, "Highest")):
        ax.plot(x + 5, 414, marker="o", markersize=6, color=color)
        label(ax, x + 16, 414, text, 13, MUTED)
    label(ax, 832, 414, f"teralab.no/forecasts/norway/{day}/", 13, MUTED, align="right")
    rows = ". ".join(f"{LABELS[m]}: " + ", ".join(f"{z} {values[m, z]:.2f}" for z in ZONES) for m in MODELS)
    save(fig, "forecast-example.svg", title,
         f"Individual model forecasts of the daily mean wholesale price for delivery on {delivery.day} {delivery:%B %Y} "
         f"in EUR/MWh, as issued before the auction. {rows}.", ROOT / "docs")


def site_fonts():
    """Register Geist, the site's typeface, so the SVG text is drawn as outlines in the same face."""
    folder = Path(tempfile.mkdtemp())
    for weight in (400, 600):
        path = folder / f"geist-{weight}.ttf"
        path.write_bytes(brand.geist(weight))
        font_manager.fontManager.addfont(str(path))


if __name__ == "__main__":
    site_fonts()
    with plt.rc_context({"font.family": ["Geist", "DejaVu Sans"], "svg.fonttype": "path", "svg.hashsalt": "TeraLab regional figures"}):
        forecast_method(json.loads((DATA / "model-lab-protocol.json").read_text()))
        historical_accuracy(json.loads((DATA / "model-combinations.json").read_text())["test"])
        forecast_example()
