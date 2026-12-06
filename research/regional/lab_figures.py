"""Render comparable three-dimensional monthly MAE charts from model-lab JSON."""

import argparse
import json
import math
import re
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.ticker import MaxNLocator


ZONES = ("NO1", "NO2", "NO3", "NO4", "NO5")
INK = "#f1f3ed"
MUTED = "#c2c8c2"
PANEL = "#191a19"
GRID = "#3a403b"
COLORS = LinearSegmentedColormap.from_list(
    "monthly_error", ["#81b59a", "#90c9a6", "#a5dbad", "#bee8b0", "#dbf1bf"]
)


def load_study(source):
    data = json.loads(source.read_text(encoding="utf-8"))
    months = [datetime.strptime(m, "%Y-%m") for m in data["months"]]
    if not months or any(a >= b for a, b in zip(months, months[1:])):
        raise ValueError("Months must be in ascending order")
    models = {}
    for key, entry in data["models"].items():
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", key):
            raise ValueError(f"Unsupported model identifier {key}")
        values = np.asarray(entry["mae"], dtype=float)
        if values.shape != (len(months), len(ZONES)) or np.isinf(values).any():
            raise ValueError(f"Invalid error grid for {key}")
        observed = values[np.isfinite(values)]
        if observed.size and observed.min() < 0:
            raise ValueError(f"Negative mean absolute error for {key}")
        models[key] = (entry["label"], values)
    if not models:
        raise ValueError("At least one model is required")
    return months, models


def month_ticks(months):
    stride = max(1, math.ceil((len(months) - 1) / 4))
    ticks = list(range(0, len(months), stride))
    if ticks[-1] != len(months) - 1:
        if len(ticks) > 1 and len(months) - 1 - ticks[-1] < stride / 2:
            ticks.pop()
        ticks.append(len(months) - 1)
    return ticks, [months[i].strftime("%b ’%y") for i in ticks]


def render(output, months, label, values, z_ticks):
    ceiling = z_ticks[-1]
    fig = plt.figure(figsize=(10, 5.6), dpi=125, facecolor=PANEL)
    ax = fig.add_axes([0.035, 0.03, 0.90, 0.85], projection="3d", computed_zorder=False)
    ax.set_facecolor(PANEL)
    ax.set_proj_type("ortho")
    ax.view_init(elev=32, azim=-69)
    ax.set_box_aspect((max(7.5, min(len(months) + 1, 16)), 6.3, 3.7), zoom=1.52)
    ax.set_xlim(-0.55, len(months) - 0.4)
    ax.set_ylim(-0.55, len(ZONES) - 0.4)
    ax.set_zlim(0, ceiling)
    for axis in (ax.xaxis, ax.yaxis, ax.zaxis):
        axis.set_pane_color(PANEL, alpha=1)
        axis.line.set_color("#777f77")
        axis.pane.set_edgecolor(GRID)
        axis._axinfo["grid"].update(color=GRID, linewidth=0.55)
        axis._axinfo["tick"]["outward_factor"] = 0.0
    ax.tick_params(axis="both", colors=MUTED, labelsize=11, pad=1)
    ax.tick_params(axis="z", colors=MUTED, labelsize=11, pad=1)
    month_idx, month_labels = month_ticks(months)
    ax.set_xticks(month_idx, month_labels)
    ax.set_yticks(range(len(ZONES)), ZONES)
    ax.set_zticks(z_ticks, [f"{v:g}" for v in z_ticks])

    # A small footprint lets readers separate all five rows on the depth axis.
    # Paint the back rows first so adjacent columns occlude consistently.
    for zone in reversed(range(len(ZONES))):
        observed = np.flatnonzero(np.isfinite(values[:, zone]))
        if observed.size == 0:
            continue
        heights = values[observed, zone]
        bars = ax.bar3d(observed - 0.28, np.full(observed.size, zone - 0.26),
                        np.zeros(observed.size), 0.56, 0.52, heights,
                        color=COLORS(heights / ceiling), edgecolor=(0.05, 0.12, 0.07, 0.65),
                        linewidth=0.4, shade=True, zsort="average", zorder=7 - zone)
        bars.set_clip_on(False)

    ax.set_xlabel("Delivery month", color=INK, fontsize=11, labelpad=9)
    ax.set_ylabel("Price area", color=INK, fontsize=11, labelpad=9)
    fig.text(0.055, 0.95, label, weight=600, color=INK, fontsize=17)
    fig.text(0.055, 0.894, "Mean absolute error  ·  EUR/MWh",
             color=MUTED, fontsize=11)
    fig.savefig(output, facecolor=PANEL, metadata={"Software": "TeraLab"})
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    months, models = load_study(args.data)
    finite = [m[np.isfinite(m)] for _, m in models.values() if np.isfinite(m).any()]
    largest = max((v.max() for v in finite), default=1)
    z_ticks = MaxNLocator(nbins=4, steps=[1, 2, 2.5, 5, 10]).tick_values(0, max(1, largest))
    args.output.mkdir(parents=True, exist_ok=True)
    with plt.rc_context({"font.family": "DejaVu Sans", "axes.unicode_minus": False}):
        for key, (label, values) in models.items():
            render(args.output / f"model-error-{key}.png", months, label, values, z_ticks)


if __name__ == "__main__":
    main()
