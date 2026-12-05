"""Issue and score immutable prospective MLForecast/CatBoost forecasts for NO2."""

import argparse
import datetime as dt
import hashlib
import json
import os
import tempfile
import time
from pathlib import Path
from importlib.metadata import version
from urllib.parse import urlencode

# Import the fitted specification first to apply its CPU thread limit.
from run_challenger import (
    AREA,
    HERE,
    ID,
    SPLIT,
    START,
    TRAIN_START,
    PARAMETERS,
    fit,
    predict_day,
    tabular_frame,
)
from price_windows import local_hours, market_days
from prepare_price_data import PRICE_CREDIT, get_json, weather
import numpy as np
import pandas as pd

WEATHER = "https://previous-runs-api.open-meteo.com/v1/forecast"
TRAINING_FILE_SHA = "9f3ea941b0ef01ed40f45659a140ca29d04e4b1d753a5f70ac3726a79d215bb5"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def oslo_wall(day, hour):
    return pd.Timestamp(dt.datetime.combine(day, dt.time(hour=hour)), tz=AREA)


def window(target, now):
    cutoff = oslo_wall(target - dt.timedelta(days=1), 12)
    prior_auction = oslo_wall(target - dt.timedelta(days=2), 12)
    weather_upper = local_hours(target)[-1].tz_convert("UTC") - pd.Timedelta(hours=72)
    if now >= cutoff or now <= prior_auction or now < weather_upper:
        raise ValueError(
            f"The issuance window is after the preceding auction and before {cutoff.isoformat()}. The latest weather model run must already exist."
        )
    return cutoff, weather_upper


def atomic_write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (
        json.dumps(payload, indent=2, allow_nan=False, ensure_ascii=False) + "\n"
    ).encode()
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            os.fchmod(f.fileno(), 0o644)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        try:
            os.link(tmp, path)
        except FileExistsError:
            print(f"An immutable record already exists at {path}")
            return
    finally:
        tmp.unlink(missing_ok=True)
    print(f"Wrote {path}")


def prices(first, last):
    url = "https://api.energy-charts.info/v2/price?" + urlencode(
        {"bzn": "NO2", "start": first.isoformat(), "end": last.isoformat()}
    )
    response = get_json(url)
    license_text = response.get("license", "")
    if (
        response.get("bidding_zone") != "NO2"
        or response.get("unit") != "EUR / MWh"
        and response.get("unit", "").replace(" ", "") != "EUR/MWh"
    ):
        raise ValueError("The source market or currency unit changed")
    if "CC BY 4.0" not in license_text or PRICE_CREDIT not in license_text:
        raise ValueError("The source rights or attribution changed")
    native = pd.Series(
        [r["values"]["day_ahead_price"] for r in response["data"]],
        index=pd.to_datetime([r["timestamp"] for r in response["data"]], utc=True),
        dtype=float,
    )
    if not native.index.is_unique:
        raise ValueError("Duplicate auction interval")
    expected = pd.date_range(
        oslo_wall(first, 0),
        oslo_wall(last + dt.timedelta(days=1), 0),
        freq="15min",
        inclusive="left",
    ).tz_convert("UTC")
    native = native.reindex(expected)
    if not np.isfinite(native).all():
        raise ValueError("A cleared auction quarter is missing")
    return native.resample("h").mean().rename("price"), {
        "source": "Energy-Charts, Bundesnetzagentur | SMARD.de",
        "url": url,
        "license": license_text,
        "sourceGeneratedAt": response.get("generated_at"),
        "firstDelivery": first.isoformat(),
        "lastDelivery": last.isoformat(),
        "intervals": len(native),
        "nativeSha256": sha256(native.to_csv().encode()),
    }


def live_inputs(target, snapshot, weather_base):
    first = target - dt.timedelta(days=10)
    last = target - dt.timedelta(days=1)
    begin, end = oslo_wall(first, 0), oslo_wall(target + dt.timedelta(days=1), 0)
    if snapshot:
        latest = pd.read_csv(snapshot, index_col=0, parse_dates=True)
        if latest.index.tz is None:
            raise ValueError("Input timestamps must carry a UTC offset")
        recent = latest.loc[(latest.index >= begin) & (latest.index < end)].copy()
        source = {
            "source": "Supplied hourly price-and-weather snapshot",
            "sourceFileSha256": sha256(snapshot.read_bytes()),
            "firstDelivery": first.isoformat(),
            "lastDelivery": last.isoformat(),
            "credits": "Energy-Charts and Bundesnetzagentur | SMARD.de for prices. Deutscher Wetterdienst and Open-Meteo for archived forecast weather.",
        }
    else:
        p, source = prices(first, last)
        with tempfile.TemporaryDirectory() as temp:
            wx = weather(
                (
                    pd.Timestamp(first) - pd.Timedelta(days=1),
                    pd.Timestamp(target),
                    weather_base,
                    Path(temp),
                )
            )
        recent = pd.concat([p, wx], axis=1)
        recent = recent.loc[(recent.index >= begin) & (recent.index < end)].copy()
    expected = pd.date_range(begin, end, freq="h", inclusive="left").tz_convert("UTC")
    if recent.index.has_duplicates:
        raise ValueError("Duplicate hourly observation")
    recent = recent.reindex(expected)
    is_target = recent.index >= oslo_wall(target, 0)
    if recent.loc[is_target, "price"].notna().any():
        raise ValueError("The issuance input may contain no settled target-day price")
    if (
        not np.isfinite(recent.loc[~is_target, "price"]).all()
        or recent.loc[is_target].iloc[:, 1:].notna().mean().min() < 0.90
    ):
        raise ValueError(
            "Incomplete cleared history or insufficient archived weather coverage"
        )
    if recent.columns[0] != "price" or len(recent.columns) != 7:
        raise ValueError("Unexpected feature schema")
    return recent, source


def prepare(frozen_path, recent, target):
    if sha256(frozen_path.read_bytes()) != TRAINING_FILE_SHA:
        raise ValueError(
            "The frozen training snapshot changed. Start a separately versioned experiment."
        )
    frozen = pd.read_csv(frozen_path, index_col=0, parse_dates=True)
    frozen = frozen.loc[frozen.index < oslo_wall(SPLIT.date(), 0)]
    historical = market_days(frozen)
    live = market_days(recent)
    d0, p0, w0, q0, y0, c0 = historical
    d1, p1, w1, q1, y1, c1 = live
    if d0[-1] >= d1[0] or d1[-1].date() != target or len(d1) != 11:
        raise ValueError(
            "Unexpected gap or overlap between training and the issuance window"
        )
    dates = d0.append(d1)
    p, w, q, y, c = [
        np.concatenate([a, b])
        for a, b in zip([p0, w0, q0, y0, c0], [p1, w1, q1, y1, c1])
    ]
    training_context = np.flatnonzero((dates >= START) & (dates < SPLIT))
    recent_targets = np.arange(len(dates) - 4, len(dates))
    rows = np.r_[training_context, recent_targets]
    train = (dates[rows] >= TRAIN_START) & (dates[rows] < SPLIT)
    if (
        train.sum() != 669
        or not np.isfinite(y[rows[train]]).all()
        or (c[rows[train]] < 0.90).any()
    ):
        raise ValueError("The calibration archive differs from the original experiment")
    if np.isfinite(y[-1]) or not all(np.isfinite(y[i - 7 : i]).all() for i in rows):
        raise ValueError("Future price present or required lag curve missing")
    combined, centers = tabular_frame(dates, rows, p, w, q, y, train)
    return combined, centers, q[rows], float(y[-2])


def issue(args):
    t = args.target
    receipt = args.archive / f"{t}.challenger.forecast.json"
    if receipt.exists():
        print(f"Already issued {receipt}")
        return
    window(t, pd.Timestamp.now(tz="UTC"))
    if (version("catboost"), version("mlforecast")) != ("1.2.10", "1.1.0"):
        raise ValueError(
            "The registered challenger requires CatBoost 1.2.10 and MLForecast 1.1.0"
        )
    recent, source = live_inputs(t, args.recent_inputs, args.weather_base)
    frame, centers, weights, prior = prepare(args.inputs, recent, t)
    start = time.perf_counter()
    pipe = fit(frame)
    fit_duration = time.perf_counter() - start
    start = time.perf_counter()
    mean, by_clock = predict_day(pipe, frame, len(centers) - 1, centers, weights)
    prediction_duration = time.perf_counter() - start
    origin = pd.Timestamp.now(tz="UTC")
    cutoff, weather_upper = window(t, origin)
    record = {
        "type": "shadow_forecast",
        "origin": origin.isoformat(),
        "target": t.isoformat(),
        "retrospective": False,
        "actual": None,
        "zone": "NO2",
        "unit": "EUR/MWh",
        "modelId": ID,
        "models": {ID: round(mean, 4)},
        "previousDay": round(prior, 4),
        "auctionCutoff": cutoff.isoformat(),
        "weatherRunUpperBoundUTC": weather_upper.isoformat(),
        "lastPublishedDeliveryDate": (t - dt.timedelta(days=1)).isoformat(),
        "trainingEnd": "2025-11-30",
        "trainingDays": 669,
        "trainingInputSHA256": TRAINING_FILE_SHA,
        "recentWindowSHA256": sha256(recent.to_csv().encode()),
        "modelSpecificationSHA256": sha256(
            json.dumps(
                {
                    "model": "CatBoost 1.2.10 via MLForecast 1.1.0",
                    "parameters": PARAMETERS,
                    "lags": [1, 2, 3],
                },
                sort_keys=True,
            ).encode()
        ),
        "codeSHA256": {
            name: sha256((HERE / name).read_bytes())
            for name in ["run_challenger.py", "price_windows.py", "issue_challenger.py"]
        },
        "priceSource": source,
        "weatherSource": {
            "source": "DWD ICON-EU via Open-Meteo",
            "leadHours": 72,
            "endpoint": args.weather_base if not args.recent_inputs else None,
        },
        "clockHourEurMwh": [
            round(float(v), 4) if n else None for v, n in zip(by_clock, weights[-1])
        ],
        "clockHourDuration": weights[-1].astype(int).tolist(),
        "fitSeconds": fit_duration,
        "forecastSeconds": prediction_duration,
    }
    atomic_write(receipt, record)


def score(args):
    t = args.target
    dest = args.archive / f"{t}.challenger.score.json"
    if dest.exists():
        print(f"Already scored {dest}")
        return
    due = oslo_wall(t - dt.timedelta(days=1), 14)
    if pd.Timestamp.now(tz="UTC") < due:
        raise ValueError(f"Scoring starts after {due.isoformat()}")
    forecast = args.archive / f"{t}.challenger.forecast.json"
    raw = forecast.read_bytes()
    record = json.loads(raw)
    if (
        record.get("type") != "shadow_forecast"
        or record.get("retrospective") is not False
        or record.get("target") != t.isoformat()
        or record.get("zone") != "NO2"
        or record.get("unit") != "EUR/MWh"
    ):
        raise ValueError("Invalid forecast receipt")
    window(t, pd.Timestamp(record["origin"]))
    path = (
        args.outcome if args.outcome is not None else args.archive / f"{t}.score.json"
    )
    if path.exists():
        outcome = path.read_bytes()
        cleared = json.loads(outcome)
        if (
            cleared.get("target") != t.isoformat()
            or cleared.get("zone") != "NO2"
            or cleared.get("unit") != "EUR/MWh"
            or pd.Timestamp(cleared["scoredAt"]) < due
        ):
            raise ValueError("Incompatible settlement receipt")
        if pd.Timestamp(cleared["scoredAt"]) > pd.Timestamp.now(tz="UTC"):
            raise ValueError("Outcome timestamp is in the future")
        actual = float(cleared["actual"])
        source = {
            "sharedOutcomeFile": path.name,
            "sharedOutcomeSHA256": sha256(outcome),
            "priceSource": cleared.get("priceSource"),
        }
    elif args.outcome is not None:
        raise FileNotFoundError(path)
    else:
        values, source = prices(t, t)
        actual = float(values.mean())
    if not np.isfinite(actual):
        raise ValueError("Invalid settled daily mean")
    now = pd.Timestamp.now(tz="UTC")
    result = {
        "type": "shadow_score",
        "target": t.isoformat(),
        "zone": "NO2",
        "unit": "EUR/MWh",
        "scoredAt": now.isoformat(),
        "forecastSHA256": sha256(raw),
        "actual": round(actual, 4),
        "source": source,
        "absoluteErrors": {ID: round(abs(actual - float(record["models"][ID])), 4)},
    }
    atomic_write(dest, result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["issue", "score"])
    parser.add_argument("target", type=dt.date.fromisoformat)
    parser.add_argument("--inputs", type=Path, default=HERE / "delivery_inputs.csv.gz")
    parser.add_argument("--archive", type=Path, default=HERE / "forward")
    parser.add_argument(
        "--recent-inputs",
        type=Path,
        help="Hourly source snapshot with no target-day price. Default downloads only previous cleared curves and fixed-lead forecast weather.",
    )
    parser.add_argument(
        "--outcome",
        type=Path,
        help="An original NO2 settlement receipt from the incumbent daily inbox",
    )
    parser.add_argument(
        "--weather-base", default=os.environ.get("WEATHER_API_BASE", WEATHER)
    )
    a = parser.parse_args()
    (issue if a.action == "issue" else score)(a)
