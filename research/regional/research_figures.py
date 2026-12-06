"""Render the public forecast-method diagram and the historical error comparison.

Run python3 research/regional/research_figures.py from the repository root.
The figures use archived observations and do not fit models or issue forecasts.
"""
import csv
from datetime import date, timedelta
from io import StringIO
import json
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import numpy as np

from combination_rules import LABELS, MODELS, ZONES
from combination_study import paired


ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "dist/data"
ASSETS = ROOT / "dist/assets"
WIDTH = 860
PAPER, PANEL, GRID = "#191b1d", "#23292b", "#414a4d"
INK, MUTED = "#f4f4ee", "#bcc6c5"
CORAL, MINT = "#f6a28d", "#9cdbca"


def label(ax, x, y, text, size=13, color=INK, weight="normal", align="left"):
    ax.text(x, y, text, fontsize=size, color=color, weight=weight, ha=align, va="center")


def line(ax, xs, ys, color=GRID, width=1, **kwargs):
    ax.plot(xs, ys, color=color, linewidth=width, solid_capstyle="round", **kwargs)


def arrow(ax, start, end):
    ax.annotate("", xy=end, xytext=start, arrowprops={
        "arrowstyle": "-|>", "mutation_scale": 11, "linewidth": 1.2, "color": MUTED,
        "shrinkA": 0, "shrinkB": 0,
    })


def canvas(title, subtitle, height):
    fig = plt.figure(figsize=(WIDTH / 72, height / 72), facecolor=PAPER)
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, WIDTH), ylim=(height, 0))
    ax.set_axis_off()
    label(ax, 28, 34, title, 25, weight="semibold")
    label(ax, 29, 65, subtitle, 13.5, MUTED)
    line(ax, [28, WIDTH-28], [88, 88])
    line(ax, [28, WIDTH-28], [height-38, height-38])
    label(ax, 28, height-18, "TeraLab", 12, CORAL, "bold")
    label(ax, WIDTH-28, height-18, "teralab.no", 12, MUTED, align="right")
    return fig, ax


def save(fig, filename, title, description):
    out = StringIO()
    fig.savefig(out, format="svg", metadata={"Title": title, "Creator": "TeraLab", "Date": None})
    plt.close(fig)
    svg = out.getvalue().replace("<svg ", '<svg role="img" aria-labelledby="title description" ', 1)
    svg = svg.replace("<title>", '<title id="title">', 1)
    svg = svg.replace("</title>", "</title>\n <desc id=\"description\">" + escape(description) + "</desc>", 1)
    (ASSETS / filename).write_text(svg, encoding="utf-8")


def forecast_method(protocol):
    window = protocol["window"]
    minimum = protocol["score"]["liveMinimumDays"]
    title = "From price inputs to verified outcomes"
    fig, ax = canvas(title, "NO1 to NO5   ·   Daily wholesale power prices   ·   D is the delivery day   ·   Oslo time", 402)
    label(ax, 28, 116, "Permitted inputs", 15, MUTED, "semibold")
    label(ax, 293, 116, "Before the auction", 15, CORAL, "semibold")
    label(ax, 595, 116, "After delivery", 15, MINT, "semibold")

    inputs = [
        ("eSett area prices", f'{window["regionalContextDays"]} days through D−{window["settlementLagDays"]}'),
        ("Cleared NO2 prices", f'{window["anchorContextDays"]} days through D−{window["anchorLagDays"]}'),
        ("Delivery calendar", "Weekday, season and holidays"),
    ]
    for (name, detail), y in zip(inputs, (151, 207, 263), strict=True):
        label(ax, 28, y, name, 16, weight="semibold")
        label(ax, 28, y+21, detail, 12.5, MUTED)
        line(ax, [228, 248], [y+6, y+6], color="#7e8d8e")
    line(ax, [248, 248], [157, 269], color="#7e8d8e")
    arrow(ax, (248, 213), (280, 213))

    ax.add_patch(FancyBboxPatch((285, 141), 249, 142, boxstyle="round,pad=0,rounding_size=5",
                                facecolor=PANEL, edgecolor="#707977", linewidth=1.1))
    label(ax, 302, 168, "Regional forecasts", 18, weight="semibold")
    label(ax, 302, 192, "Daily mean per model and area", 12.8, MUTED)
    line(ax, [302, 517], [212, 212])
    label(ax, 302, 235, "Issue before noon on D−1", 14, CORAL, "semibold")
    label(ax, 302, 258, "Save input hashes and issue time.", 12.4)

    line(ax, [534, 563, 563], [213, 213, 165], color=MUTED, width=1.2)
    arrow(ax, (563, 165), (586, 165))
    label(ax, 595, 154, "Match the settlement", 16, weight="semibold")
    label(ax, 595, 176, "First complete eSett prices", 12.5, MUTED)
    label(ax, 595, 194, "across all five areas.", 12.5, MUTED)
    arrow(ax, (604, 209), (604, 231))
    label(ax, 595, 251, "Score absolute errors", 16, weight="semibold")
    label(ax, 595, 274, "Equal weight per area and day.", 12.5, MUTED)

    line(ax, [28, 832], [304, 304])
    label(ax, 28, 333, f"After {minimum} matched days", 16, MINT, "semibold")
    label(ax, 254, 333, "Show the model with the lowest mean absolute error since launch.", 13.7)
    save(fig, "regional-forecast-method.svg", title,
         f'The national models use {inputs[0][1]} of eSett area prices, {inputs[1][1]} of cleared NO2 prices, '
         f'and known calendar inputs. Releases are locked before noon Oslo time on the day before delivery. '
         f'The first complete five-area settlement supplies the outcome. A leader needs {minimum} matched days.')


def holdout_scores(test):
    start, end = (date.fromisoformat(test[k]) for k in ("from", "through"))
    days = [start + timedelta(days=i) for i in range((end-start).days + 1)]
    with (DATA / "combination-test-decisions.csv").open(newline="") as source:
        rows = list(csv.DictReader(source))
    by_key = {(r["delivery"], r["area"]): r for r in rows}
    keys = [(d.isoformat(), z) for d in days for z in ZONES]
    if len(rows) != len(by_key) or set(keys) != set(by_key) or len(rows) != test["areaDays"] or len(days) != test["days"]:
        raise ValueError("The historical comparison requires the same complete dates in every area")
    errors = {}
    for name in (*MODELS, "availableBaseline", "previousDayMarket"):
        values = [abs(float(by_key[k][name]) - float(by_key[k]["actual"])) for k in keys]
        sample = np.array(values).reshape(len(days), len(ZONES))
        if not np.isfinite(sample).all() or abs(sample.mean() - test["models"][name]["mae"]) > 0.00001:
            raise ValueError(f"Published mean absolute error differs for {name}")
        errors[name] = sample
    return {name: {**paired(errors["availableBaseline"] - sample), "mae": sample.mean()}
            for name, sample in errors.items()}


def historical_accuracy(test):
    scores = holdout_scores(test)
    title = "Historical forecast accuracy"
    start, end = (date.fromisoformat(test[k]) for k in ("from", "through"))
    period = f"{start.day} {start:%b} to {end.day} {end:%b %Y}"
    fig, ax = canvas(title, f'{period}   ·   NO1 to NO5   ·   {test["days"]} matched days   ·   {test["areaDays"]} area-days   ·   EUR/MWh', 566)
    lower = 5 * np.floor(min(s["interval95"][0] for s in scores.values()) / 5)
    upper = 5 * np.ceil(max(s["interval95"][1] for s in scores.values()) / 5)

    def x(value):
        return 235 + (value-lower) / (upper-lower) * 397

    label(ax, 28, 112, "Individual model", 14, MUTED, "semibold")
    label(ax, 235, 112, "Gain vs. issue-time benchmark", 14, MUTED, "semibold")
    label(ax, 721, 112, "Gain", 14, MUTED, "semibold", "right")
    label(ax, 830, 112, "MAE", 14, MUTED, "semibold", "right")
    for tick in np.arange(lower, upper+1, 5):
        line(ax, [x(tick), x(tick)], [131, 418], color=MUTED if tick == 0 else GRID,
             width=1.3 if tick == 0 else 0.65)
        label(ax, x(tick), 436, f"{int(tick):+d}".replace("-", "−") if tick else "0", 11.5, MUTED, align="center")

    models = sorted(MODELS, key=lambda m: scores[m]["mae"])
    order = [*models, "availableBaseline", "previousDayMarket"]
    positions = [*range(148, 148+len(models)*27, 27), 371, 401]
    names = {**LABELS, "availableBaseline": "Issue-time benchmark", "previousDayMarket": "Previous-day area price"}
    line(ax, [28, 832], [327, 327])
    label(ax, 28, 345, "References", 13, MINT, "semibold")
    for name, y in zip(order, positions, strict=True):
        score = scores[name]
        gain, (lo, hi) = score["gain"], score["interval95"]
        color = CORAL if name in models else MINT
        label(ax, 28, y, names[name], 14.2)
        if name != "availableBaseline":
            line(ax, [x(lo), x(hi)], [y, y], color=color, width=1.65)
            for bound in (lo, hi):
                line(ax, [x(bound), x(bound)], [y-3.4, y+3.4], color=color, width=1.4)
        marker = "o" if name in models else "D"
        ax.plot(x(gain), y, marker=marker, markersize=6.8, markerfacecolor=PAPER if name=="availableBaseline" else color,
                markeredgecolor=color, markeredgewidth=1.5)
        display_gain = f"{gain:+.2f}".replace("-", "−") if gain else "0.00"
        label(ax, 721, y, display_gain, 14, align="right")
        label(ax, 830, y, f'{score["mae"]:.2f}', 14, weight="semibold", align="right")

    label(ax, 28, 464, "Positive gain means lower mean absolute error than the issue-time benchmark.", 13.2)
    label(ax, 28, 487, "Whiskers show pointwise 95% intervals from 2,500 paired resamples of seven-day blocks.", 12.2, MUTED)
    label(ax, 28, 508, "The benchmark adjusts lagged area prices with cleared NO2 prices. The previous-day price is recovered after delivery.", 12.2, MUTED)
    save(fig, "regional-historical-accuracy.svg", title,
         f'Historical replay from {period} on {test["days"]} matched delivery days in five areas. Mean absolute errors in EUR/MWh. '
         + ". ".join(f'{names[m]} {scores[m]["mae"]:.2f}' for m in order)
         + ". Positive gain means smaller error than the issue-time benchmark. Whiskers are pointwise paired 95% intervals.")


if __name__ == "__main__":
    with plt.rc_context({"font.family": "DejaVu Sans", "svg.fonttype": "none", "svg.hashsalt": "TeraLab regional figures"}):
        forecast_method(json.loads((DATA / "model-lab-protocol.json").read_text()))
        historical_accuracy(json.loads((DATA / "model-combinations.json").read_text())["test"])
