"""Issue timestamped NO2 forecasts or append realized auction scores, without overwriting history."""

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from prepare_price_data import recent_inputs
from run_price_models import AREA, IDS, local_hours, market_days, train_models_v2

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent))
from no2_prices import report as no2_report

WEATHER = "https://previous-runs-api.open-meteo.com/v1/forecast"
VERSION = "no2-four-model-2026-12-v2"
WINDOW = 728  # calibration days, re-estimated at every issue (Marcjasz, Serafin and Weron 2018)
ARCHIVE_END = dt.date(2026, 12, 1)  # the frozen hourly file is used before this day and fetched from it


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def write_new(path, payload):
    """Atomically publish a complete file exactly once, including under concurrent runs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        tmp = Path(temporary.name)
        try:
            os.fchmod(temporary.fileno(), 0o644)
            temporary.write(
                (json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
            )
            temporary.flush()
            os.fsync(temporary.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def auction_prices(first, last):
    data, endpoint, _ = no2_report(first, last)
    starts = pd.to_datetime([r["timestamp"] for r in data["data"]], utc=True)
    values = pd.Series([r["values"]["day_ahead_price"] for r in data["data"]], index=starts, dtype=float)
    hours = pd.date_range(
        pd.Timestamp(first, tz=AREA),
        pd.Timestamp(last, tz=AREA) + pd.DateOffset(days=1),
        freq="h",
        inclusive="left",
    ).tz_convert("UTC")
    expected = pd.date_range(hours[0], hours[-1] + pd.Timedelta(hours=1), freq="15min", inclusive="left")
    quarters = values.reindex(expected)
    if not np.isfinite(quarters).all():
        raise ValueError(
            "A required NO2 auction interval is missing. Retry after the upstream publication."
        )
    meta = {
        "provider": data["provider"],
        "url": endpoint,
        "sourceGeneratedAt": data.get("generated_at"),
        "license": data["license"],
        "quarters": len(quarters),
        "lastDeliveryDate": last.isoformat(),
        "sha256": sha256(quarters.to_csv().encode()),
    }
    return quarters.resample("h").mean().rename("price"), meta


def oslo_time(delivery, days_before, hour):
    day = delivery - dt.timedelta(days=days_before)
    return pd.Timestamp(dt.datetime.combine(day, dt.time(hour), tzinfo=ZoneInfo(AREA)))


def checked_deadline(target, now):
    cutoff = oslo_time(target, 1, 12)
    if now >= cutoff:
        raise ValueError(
            f"The auction cutoff {cutoff.isoformat()} has passed. Historical predictions belong in a backtest."
        )
    if now < oslo_time(target, 2, 14):
        raise ValueError("Wait until 14.00 Oslo time after the required previous auction.")
    if now <= local_hours(target)[-1].tz_convert("UTC") - pd.Timedelta(hours=72):
        raise ValueError("The most recent required 72-hour weather issue is in the future.")
    return cutoff


def issue(target, args):
    archive = args.archive.resolve()
    destination = archive / f"{target}.forecast.json"
    if destination.exists():
        print(f"Already issued {destination}")
        return
    checked_deadline(target, pd.Timestamp.now(tz="UTC"))
    start = target - dt.timedelta(days=7)
    args.cache.mkdir(exist_ok=True, parents=True)
    recent, has_weather, meta = recent_inputs(start, target, args.weather_base, args.cache, ARCHIVE_END)
    recent = recent.loc[(recent.index >= local_hours(ARCHIVE_END)[0]) & (recent.index <= local_hours(target)[-1])]
    if recent.loc[recent.index < local_hours(target)[0], "price"].isna().any():
        raise ValueError("A required NO2 auction interval is missing. Retry after the upstream publication.")
    frozen = pd.read_csv(args.inputs, index_col=0, parse_dates=True)
    frozen = frozen.loc[frozen.index < local_hours(ARCHIVE_END)[0]]
    inputs = pd.concat([frozen, recent]).sort_index()
    if not inputs.index.is_unique:
        raise ValueError("Forecast period overlaps the frozen training period.")
    dates, prices, w, weights, truth, coverage = market_days(inputs)
    valid = np.isfinite(truth)
    first = pd.Timestamp(target - dt.timedelta(days=WINDOW))
    selected = np.array(
        [
            i
            for i in range(7, len(dates))
            if dates[i] >= first
            and valid[i - 7 : i].all()
            and ((valid[i] and (coverage[i] >= 0.9 or not has_weather)) or dates[i].date() == target)
        ]
    )
    train = dates[selected].date < target
    future = np.flatnonzero(dates[selected].date == target)
    if len(future) != 1 or valid[selected[future[0]]] or (has_weather and coverage[selected[future[0]]] < 0.9):
        raise ValueError("Target has insufficient data or is already part of the price archive.")
    estimates, hourly = train_models_v2(dates, selected, prices, w, weights, truth, train, has_weather)
    j = future[0]
    origin = pd.Timestamp.now(tz="UTC")
    cutoff = checked_deadline(target, origin)
    preds = {model: round(float(estimates[model][j]), 4) for model in [*IDS, "ensemble"]}
    preds["persistence"] = round(float(truth[selected[j] - 1]), 4)
    preds["baseline"] = round(float(truth[selected[j] - 7]), 4)
    # Expand fixed clock slots to physical Oslo delivery hours. Both repeated hours
    # share one model value. The nonexistent spring hour is absent.
    local = local_hours(target)
    hourly_rows = [{"startUTC": stamp.tz_convert("UTC").isoformat(),
                    **{model: round(float(hourly[model][j, stamp.hour]), 4) for model in [*IDS, "ensemble"]}}
                   for stamp in local]
    historical = HERE.parents[1] / "dist/data/price-ledger.csv"
    residuals = {}
    if historical.exists():
        with historical.open() as file:
            for row in csv.DictReader(file):
                if row["date"] < target.isoformat():
                    residuals[row["date"]] = abs(float(row["actual"]) - float(row["ensemble"]))
    late = set()
    for scored in archive.glob("????-??-??.score.json"):
        result = json.loads(scored.read_text())
        if result["target"] < target.isoformat() and pd.Timestamp(result["scoredAt"]) < origin:
            residuals[result["target"]] = result["absoluteErrors"]["ensemble"]
            late.add(result["target"])
    basis = sorted(residuals)[-90:]
    interval = None
    if len(basis) == 90:
        radius = sorted(residuals[k] for k in basis)[81]
        interval = {"lower": round(preds["ensemble"] - radius, 4), "upper": round(preds["ensemble"] + radius, 4),
                    "calibrationDays": len(basis), "forwardDays": sum(k in late for k in basis),
                    "calibrationStart": basis[0], "calibrationEnd": basis[-1]}
    out = {
        "origin": origin.isoformat(),
        "target": target.isoformat(),
        "unit": "EUR/MWh",
        "zone": "NO2",
        "retrospective": False,
        "modelVersion": VERSION,
        "models": preds,
        "actual": None,
        "hourly": hourly_rows,
        "empiricalInterval90": interval,
        "auctionCutoff": cutoff.isoformat(),
        "trainingStart": dates[selected[train][0]].date().isoformat(),
        "trainingEnd": dates[selected[train][-1]].date().isoformat(),
        "trainingInputSHA256": sha256(args.inputs.read_bytes()),
        "trainingDays": int(train.sum()),
        "recentWindowSHA256": sha256(recent.to_csv().encode()),
        "priceSource": meta,
        # Without forecast weather the four models use price and calendar inputs, the specification tested beside them.
        "weatherSource": "DWD ICON-EU via Open-Meteo · 72-hour lead" if has_weather else None,
        "weatherRunUpperBoundUTC": (
            local_hours(target)[-1].tz_convert("UTC") - pd.Timedelta(hours=72)
        ).isoformat(),
    }
    try:
        write_new(destination, out)
    except FileExistsError:
        print(f"A concurrent run published {destination} first")
        return
    print(f"Issued {destination}")


def score(target, args):
    original = args.archive / f"{target}.forecast.json"
    destination = args.archive / f"{target}.score.json"
    if destination.exists():
        print(f"Already scored {destination}")
        return
    raw = original.read_bytes()
    issue_record = json.loads(raw)
    if issue_record["target"] != target.isoformat() or issue_record.get("retrospective") is not False:
        raise ValueError("The original forecast is not a valid prospective record.")
    if pd.Timestamp.now(tz="UTC") < oslo_time(target, 1, 14):
        raise ValueError("Scoring waits until 14.00 Oslo time on the auction day.")
    checked_deadline(target, pd.Timestamp(issue_record["origin"]))
    price, meta = auction_prices(target, target)
    actual = float(price.mean())
    payload = {
        "target": target.isoformat(),
        "zone": "NO2",
        "unit": "EUR/MWh",
        "scoredAt": pd.Timestamp.now(tz="UTC").isoformat(),
        "forecastSHA256": sha256(raw),
        "actual": round(actual, 4),
        "intervalCovered": (issue_record["empiricalInterval90"]["lower"] <= actual <= issue_record["empiricalInterval90"]["upper"]) if issue_record.get("empiricalInterval90") else None,
        "priceSource": meta,
        "absoluteErrors": {
            m: round(abs(float(v) - actual), 4) for m, v in issue_record["models"].items()
        },
    }
    try:
        write_new(destination, payload)
    except FileExistsError:
        print(f"A concurrent run scored {destination} first")
        return
    print(f"Scored {destination}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["issue", "score"])
    p.add_argument("target", type=dt.date.fromisoformat)
    p.add_argument("--inputs", type=Path, default=HERE / "delivery_inputs.csv.gz")
    p.add_argument("--archive", type=Path, default=Path("forward"))
    p.add_argument("--cache", type=Path, default=Path("cache"))
    p.add_argument("--weather-base", default=os.environ.get("WEATHER_API_BASE", WEATHER))
    args = p.parse_args()
    (issue if args.action == "issue" else score)(args.target, args)
