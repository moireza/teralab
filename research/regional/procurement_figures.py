"""Rebuild the frozen procurement figures with python3 -m research.regional.procurement_figures.

Every plotted point uses the previous 60 deliveries including that date. Savings
come from the public 1 MWh/day dispatch ledger and include the routing fee.
"""
import csv
from dataclasses import dataclass
from datetime import date, timedelta
from io import StringIO
import json
from math import fsum, isclose, isfinite
from pathlib import Path
from statistics import fmean
from xml.sax.saxutils import escape

from .combination_rules import LABELS, MODELS
from .lab_metrics import paper_day

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "dist/data"
ASSETS = ROOT / "dist/assets"
WINDOW = 60
REFERENCES = {"fixedNO1": "Fixed NO1", "fixedNO2": "Fixed NO2", "flat": "Even split"}
POLICIES = (*MODELS, *REFERENCES)
NAMES = {**LABELS, **REFERENCES}
COLORS = ("#f5aa91", "#8ad7c7", "#b3c9ff", "#efce83", "#d9b4f0", "#9fd5e3", "#f5b9cc")


@dataclass(frozen=True)
class Outcome:
    net: float
    per_mwh: float
    bill_pct: float | None
    shortfall: float


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    days: int
    flat_bill: float
    results: dict[str, Outcome]


def expected_shortfall(savings):
    """Empirical mean of the worst 5% of daily losses, with fractional boundary mass."""
    losses = sorted((-v for v in savings), reverse=True)
    whole, remainder = divmod(len(losses), 20)
    tail_total = fsum(losses[:whole])
    if remainder:
        tail_total += losses[whole] * remainder / 20
    return tail_total / (len(losses) / 20)


def procurement_study(data=DATA):
    sample = json.loads((data / "model-combinations.json").read_text())["test"]
    dates = [date.fromisoformat(sample["from"]) + timedelta(days=i) for i in range(sample["days"])]
    if dates[-1].isoformat() != sample["through"] or len(dates) < WINDOW:
        raise ValueError("Incomplete later procurement study")
    daily_prices = {d.isoformat(): {} for d in dates}
    with (data / "combination-test-decisions.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            area = row["area"]
            if area not in ("NO1", "NO2"):
                continue
            prices = daily_prices[row["delivery"]]
            if area in prices:
                raise ValueError(f"Duplicate price for {area} on {row['delivery']}")
            prices[area] = {"actual": float(row["actual"]), "points": {m: float(row[m]) for m in MODELS}}
    if any(set(prices) != {"NO1", "NO2"} for prices in daily_prices.values()):
        raise ValueError("Both area prices are required on every date")

    net = {d: {} for d in daily_prices}
    with (data / "individual-procurement.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            d, m = row["delivery"], row["policy"]
            if d not in net or m not in POLICIES:
                continue
            decision = paper_day(daily_prices[d], m)
            realised = float(row["net_saving_EUR"])
            if (m in net[d] or float(row["share_NO1"]) != decision["shareNO1"]
                    or not isclose(float(row["gross_saving_EUR"]), decision["gross"], rel_tol=0, abs_tol=1e-6)
                    or not isclose(realised, decision["net"], rel_tol=0, abs_tol=1e-6)):
                raise ValueError(f"Dispatch ledger does not match the area forecasts and prices for {m} on {d}")
            net[d][m] = realised
    if any(set(values) != set(POLICIES) for values in net.values()):
        raise ValueError("Incomplete procurement outcomes")

    flat = [paper_day(daily_prices[d.isoformat()], "flat")["flat"] for d in dates]
    if not all(isfinite(v) for v in flat):
        raise ValueError("Non-finite reference bill")
    values = {m: [net[d.isoformat()][m] for d in dates] for m in POLICIES}

    def period(first, stop):
        bill = fsum(flat[first:stop])
        result = {}
        for m in POLICIES:
            sample = values[m][first:stop]
            total = fsum(sample)
            result[m] = Outcome(total, fmean(sample), 100 * total / bill if bill > 0 else None, expected_shortfall(sample))
        return Period(dates[first], dates[stop-1], stop-first, bill, result)

    return period(0, len(dates)), [period(i-WINDOW, i) for i in range(WINDOW, len(dates)+1)]


PANELS = (
    ("net-savings", "Net procurement savings", "bill_pct", "Net saving", "% of even-split bill"),
    ("tail-risk", "Downside risk", "shortfall", "95% expected shortfall", "EUR/MWh"),
)


@dataclass(frozen=True)
class Projection:
    width: int
    height: int
    first_x: int
    time_width: int
    depth_x: int
    depth_y: float
    vertical_span: int

    def point(self, t, model, height_fraction):
        return (self.first_x + self.time_width*t + self.depth_x*model,
                self.height - 45 - self.depth_y*model - self.vertical_span*height_fraction)


LAYOUTS = {False: Projection(860, 390, 54, 488, 21, 24.5, 94),
           True: Projection(440, 365, 34, 195, 8, 23.2, 77)}


def render(periods, slug, title, field, metric, unit, narrow=False):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator

    layout = LAYOUTS[narrow]
    width, height = layout.width, layout.height
    fig = plt.figure(figsize=(width / 72, height / 72), facecolor="#191b1d")
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, width), ylim=(height, 0))
    ax.set_axis_off()
    ink, muted, mesh = "#f2f3ef", "#c3ccca", "#4c585c"
    def label(x, y, txt, size, color=ink, weight="normal", align="left"):
        ax.text(x, y, txt, size=size, ha=align, va="center", color=color, weight=weight)
    def stroke(points, color, lw=0.7, **kwargs):
        xs, ys = zip(*points)
        ax.plot(xs, ys, color=color, linewidth=lw, solid_capstyle="round", **kwargs)

    margin = 17 if narrow else 27
    label(margin, 27, title, 20 if narrow else 25, weight="semibold")
    label(margin, 53, f"{metric}   ·   {unit}   ·   Trailing 60 days   ·   {periods[-1].end.year}",
          11.5 if narrow else 14, muted)
    stroke([(margin, 72),(width-margin, 72)], mesh)

    series = [[float("nan") if (v := getattr(p.results[m], field)) is None else v for p in periods] for m in MODELS]
    observed = [v for profile in series for v in profile if isfinite(v)]
    vmin, vmax = min(observed, default=0), max(observed, default=1)
    ticks = MaxNLocator(nbins=4, steps=[1, 2, 2.5, 4, 5, 10]).tick_values(min(0, vmin), max(0, vmax) or 1).tolist()
    low, high = ticks[0], ticks[-1]
    # Parallel projection. Dates run across the chart; model tracks recede in
    # depth. Height alone encodes the metric. Each track has a zero guide.
    def project(t, model, v):
        return layout.point(t, model, (v-low)/(high-low))

    back = len(MODELS)-1
    end_index = len(periods)-1
    dates = [p.end for p in periods]
    dates_to_mark = [0, *(i for i,d in enumerate(dates) if 12 <= i <= end_index-12 and d.day == 1), end_index]
    if narrow and len(dates_to_mark) > 4:
        dates_to_mark = [dates_to_mark[i] for i in (0, 1, len(dates_to_mark)-2, len(dates_to_mark)-1)]
    for v in ticks:
        stroke([project(0,0,v), project(0,back,v), project(1,back,v)], mesh, 0.55 if v else 1.05, alpha=0.7)
        x, y = project(0,0,v)
        label(x-7, y, f"{v:g}".replace("-", "−"), 10 if narrow else 12, muted, align="right")
    for i in dates_to_mark:
        x = i / end_index
        stroke([project(x,0,low), project(x,back,low), project(x,back,high)], mesh, 0.6, alpha=0.75)
        left, bottom = project(x,0,low)
        stamp = f"{dates[i].day} {dates[i]:%b}"
        label(left, bottom+17, stamp, 9.5 if narrow else 12, muted, align="center")

    endpoints = []
    for j in reversed(range(len(MODELS))):
        model = MODELS[j]
        color = COLORS[j]
        xy = [project(i/end_index, j, v) for i, v in enumerate(series[j])]
        zero_start, zero_end = project(0,j,0), project(1,j,0)
        stroke([zero_start, zero_end], mesh, 0.65)
        # A tinted time profile belongs to one categorical model at every date.
        xs, ys = zip(*xy)
        ax.fill_between(xs, ys, zero_start[1], facecolor=color, alpha=0.075, linewidth=0)
        stroke(xy, color, 1.25 if narrow else 1.7)
        end = next((point for point in reversed(xy) if isfinite(point[1])), None)
        if end:
            ax.plot(*end, "o", color=color, markersize=3.4 if narrow else 4)
        endpoints.append((end or zero_end, j, model))

    label_x = 297 if narrow else 690
    label_spacing = 14.5 if narrow else 18
    label_positions = []
    for (x, y), j, model in sorted(endpoints, key=lambda p: p[0][1]):
        label_y = max(y, label_positions[-1]+label_spacing if label_positions else y)
        label_positions.append(label_y)
        stroke([(x+3,y), (x+9,y), (label_x-9,label_y), (label_x-3,label_y)], COLORS[j], 0.7)
        label(label_x, label_y, NAMES[model], 11.6 if narrow else 14.1, COLORS[j])

    first, last = dates[0], dates[-1]
    notes = (f"Rolling {WINDOW}-day windows ending {first.day} {first:%b %Y} to {last.day} {last:%b %Y}. "
             f"Each of the {len(MODELS)} coloured depth tracks is one decision rule. Dates run left to right. "
             + ("Height shows the net percentage of the even-split bill saved. A gap indicates a nonpositive reference bill."
                if field=="bill_pct" else
                "Height is the average extra cost in EUR per MWh on the three worst days relative to the even split."))
    with plt.rc_context({"svg.fonttype": "none", "svg.hashsalt": "TeraLab procurement research"}):
        buf = StringIO()
        fig.savefig(buf, format="svg", metadata={"Title": title, "Creator": "TeraLab", "Date": None})
    plt.close(fig)
    text = buf.getvalue().replace("<svg ", '<svg role="img" aria-labelledby="title desc" ', 1)
    text = text.replace("<title>", '<title id="title">', 1).replace("</title>", "</title>\n <desc id=\"desc\">"+escape(notes)+"</desc>", 1)
    name = f"procurement-{slug}{'-narrow' if narrow else ''}.svg"
    (ASSETS / name).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    _, rolling = procurement_study()
    for panel in PANELS:
        for narrow in (False, True):
            render(rolling, *panel, narrow=narrow)
