"""Fit and replay a fixed Nixtla MLForecast / CatBoost day-ahead price challenger."""

import argparse
import hashlib
import json
import os
import platform
import time
from importlib.metadata import version
from pathlib import Path

for name in [
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "NUMBA_NUM_THREADS",
]:
    os.environ[name] = "2"
if hasattr(os, "sched_getaffinity"):
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:2])

import numpy as np
import pandas as pd
from catboost import CatBoostRegressor
from mlforecast import MLForecast

from price_windows import AREA, build_windows, daily_average, market_days

HERE = Path(__file__).resolve().parent
START, TRAIN_START, SPLIT, LAST = map(
    pd.Timestamp, ["2024-01-29", "2024-02-01", "2025-12-01", "2026-12-05"]
)
KEYS = ["unique_id", "ds"]
ID = "mlforecast_catboost"
WX = [
    f"{city}_{field}"
    for city in ["Kristiansand", "Tonstad"]
    for field in ["temperature_2m", "wind_speed_10m", "precipitation"]
]
PARAMETERS = {
    "iterations": 550,
    "depth": 6,
    "learning_rate": 0.05,
    "l2_leaf_reg": 5,
    "random_seed": 171,
    "thread_count": 2,
    "loss_function": "RMSE",
    "border_count": 128,
    "verbose": False,
    "allow_writing_files": False,
    "task_type": "CPU",
}


def feature_names():
    cols = [
        f"lag_{d}_clock_{h:02}_minus_previous_mean"
        for d in [1, 2, 3, 7]
        for h in range(24)
    ]
    cols += [
        "previous_daily_price",
        "past_week_mean_minus_previous",
        "past_week_hourly_sd",
        "previous_max_minus_mean",
        "previous_min_minus_mean",
    ]
    cols += [
        "hour_sin",
        "hour_cos",
        "year_sin",
        "year_cos",
        *[f"weekday_{i}" for i in range(7)],
        *WX,
    ]
    return cols + [
        "local_clock_hour",
        "same_hour_previous_minus_previous_mean",
        "same_hour_week_ago_minus_previous_mean",
        *[f"daily_mean_{v}" for v in WX],
    ]


def make_frame(path, through):
    dates, prices, wx, weights, truth, coverage = market_days(path)
    rows = np.flatnonzero((dates >= START) & (dates <= through))
    if not len(rows) or dates[rows[0]] != START or dates[rows[-1]] != through:
        raise ValueError(
            "Input must cover the requested target and the archived training set"
        )
    train = (dates[rows] >= TRAIN_START) & (dates[rows] < SPLIT)
    if (coverage[rows[train]] < 0.9).any() or not np.isfinite(truth[rows[train]]).all():
        raise ValueError("Frozen calibration input is incomplete")
    if len(rows) < 4 or not np.isfinite(truth[rows[0] - 7 : rows[-1]]).all():
        raise ValueError("A prior settled daily curve is missing")
    df, centers = tabular_frame(dates, rows, prices, wx, weights, truth, train)
    return (
        df,
        dates[rows],
        centers,
        weights[rows],
        truth[rows],
        truth[rows - 1],
        truth[rows - 7],
        coverage[rows],
    )


def tabular_frame(dates, rows, prices, wx, weights, truth, train):
    x, _, _, centers, _ = build_windows(
        dates, rows, prices, wx, weights, truth, train, True
    )
    n = len(rows)
    names = feature_names()
    if x.shape != (n, 24, len(names)):
        raise ValueError("Unexpected frozen input feature schema")
    df = pd.DataFrame(x.reshape(n * 24, -1), columns=names)
    df.insert(0, "y", (prices[rows] - centers[:, None]).ravel())
    df.insert(0, "ds", dates[rows].repeat(24))
    df.insert(0, "unique_id", np.tile(np.arange(24), n))
    df["delivery_weight"] = weights[rows].ravel()
    return df, centers


def fit(frame, before=SPLIT):
    model = MLForecast(
        models={ID: CatBoostRegressor(**PARAMETERS)},
        freq="D",
        lags=[1, 2, 3],
        num_threads=2,
    )
    model.fit(
        frame.loc[frame.ds < before], static_features=[], weight_col="delivery_weight"
    )
    return model


def predict_day(model, frame, index, centers, weights):
    # The three history rows per clock series end strictly before delivery.
    # Even when the source contains settled outcomes, y and delivery_weight on
    # the target date never cross the prediction API boundary.
    start = index * 24
    history = frame.iloc[start - 3 * 24 : start]
    features = frame.iloc[start : start + 24].drop(columns=["y", "delivery_weight"])
    if history.ds.max() + pd.Timedelta(days=1) != features.ds.min():
        raise ValueError("Lag information is not consecutive with the forecast target")
    pred = model.predict(h=1, new_df=history, X_df=features).sort_values("unique_id")
    if (
        pred.unique_id.tolist() != list(range(24))
        or not (pred.ds == features.ds.min()).all()
    ):
        raise ValueError(
            "Upstream produced an incomplete or incorrectly dated forecast"
        )
    hours = pred[ID].to_numpy() + centers[index]
    return float(daily_average(hours[None, :], weights[index : index + 1])[0]), hours


def metrics(observed, pred):
    e = pred - observed
    return {
        "mae": float(np.mean(np.abs(e))),
        "rmse": float(np.sqrt(np.mean(e**2))),
        "bias": float(np.mean(e)),
        "medianAbsoluteError": float(np.median(np.abs(e))),
    }


def paired(observed, challenger, comp, dates):
    gain = np.abs(comp - observed) - np.abs(challenger - observed)
    rng = np.random.default_rng(171)
    starts = [i for i in range(len(gain) - 6) if (dates[i + 6] - dates[i]).days == 6]
    blocks = np.array([gain[i : i + 7] for i in starts])
    indices = rng.integers(0, len(blocks), size=(4000, int(np.ceil(len(gain) / 7))))
    samples = blocks[indices].reshape(4000, -1)[:, : len(gain)].mean(axis=1)
    ties = np.abs(gain) < 1e-9
    return {
        "maeReduction": float(gain.mean()),
        "percentReduction": float(100 * gain.mean() / np.abs(comp - observed).mean()),
        "wins": int(np.sum((gain > 0) & ~ties)),
        "losses": int(np.sum((gain < 0) & ~ties)),
        "ties": int(ties.sum()),
        "meanGainCI95": np.quantile(samples, [0.025, 0.975]).tolist(),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", type=Path, default=HERE / "delivery_inputs.csv.gz")
    ap.add_argument("--incumbents", type=Path, default=HERE / "incumbent-ledger.csv")
    ap.add_argument("--output", type=Path, default=HERE)
    ap.add_argument(
        "--replay-date",
        type=pd.Timestamp,
        help="Reproduce one dated inference from a supplied snapshot with the original calibration window",
    )
    args = ap.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    last = args.replay_date if args.replay_date is not None else LAST
    if last < SPLIT:
        raise ValueError("A replay date must follow calibration")
    tic = time.perf_counter()
    frame, days, centers, weights, actual, previous, weekly, coverage = make_frame(
        args.inputs, last
    )
    feature_seconds = time.perf_counter() - tic
    tic = time.perf_counter()
    pipeline = fit(frame)
    fit_seconds = time.perf_counter() - tic
    print(
        f"Fitted upstream MLForecast / CatBoost in {fit_seconds:.3f} seconds",
        flush=True,
    )
    if args.replay_date is not None:
        if coverage[-1] < 0.9:
            raise ValueError("Insufficient target forecast-weather coverage")
        start = time.perf_counter()
        value, hourly = predict_day(pipeline, frame, len(days) - 1, centers, weights)
        print(
            json.dumps(
                {
                    "type": "Single-date model replay",
                    "target": str(last.date()),
                    "dailyEurMwh": value,
                    "clockHourEurMwh": hourly.tolist(),
                    "predictionSeconds": time.perf_counter() - start,
                }
            )
        )
        return
    indices = np.flatnonzero((days >= SPLIT) & (coverage >= 0.9) & np.isfinite(actual))
    archive = pd.read_csv(args.incumbents, parse_dates=["date"]).set_index("date")
    test_days = days[indices]
    if not test_days.equals(archive.index) or not np.allclose(
        actual[indices], archive.actual, rtol=0, atol=0.000051
    ):
        raise ValueError(
            "Challenger holdout or outcomes differ from the original study"
        )
    predictions = []
    durations = []
    for i in indices:
        start = time.perf_counter()
        point, _ = predict_day(pipeline, frame, i, centers, weights)
        predictions.append(point)
        durations.append(time.perf_counter() - start)
    y = actual[indices]
    challenger = np.asarray(predictions)
    comparison = {
        "ensemble": archive.ensemble.to_numpy(),
        "lear": archive.lear.to_numpy(),
        "persistence": previous[indices],
        "weekly": weekly[indices],
    }
    assert np.allclose(previous[indices], archive.persistence, rtol=0, atol=0.000051)
    ledger = pd.DataFrame(
        {
            "date": test_days,
            "decision_time_oslo": (
                test_days - pd.Timedelta(days=1) + pd.Timedelta(hours=10)
            ).tz_localize(AREA),
            "actual": y,
            ID: challenger,
            **comparison,
            "delivery_hours": weights[indices].sum(axis=1).astype(int),
            "model_absolute_error": abs(y - challenger),
            "ensemble_absolute_error": abs(y - comparison["ensemble"]),
            "persistence_absolute_error": abs(y - comparison["persistence"]),
        }
    )
    ledger.to_csv(
        args.output / "challenger-daily.csv", index=False, float_format="%.8f"
    )

    def fingerprint(file):
        return hashlib.sha256(file.read_bytes()).hexdigest()

    result = {
        "title": "A fifth open model for the NO2 day-ahead price",
        "area": "NO2",
        "unit": "EUR/MWh",
        "model": {
            "name": "MLForecast with CatBoost",
            "id": ID,
            "mlforecast": version("mlforecast"),
            "catboost": version("catboost"),
            "lags": [1, 2, 3],
            "parameters": PARAMETERS,
        },
        "period": {
            "trainStart": str(TRAIN_START.date()),
            "trainEnd": str((SPLIT - pd.Timedelta(days=1)).date()),
            "trainDays": int(((days >= TRAIN_START) & (days < SPLIT)).sum()),
            "testStart": str(test_days[0].date()),
            "testEnd": str(test_days[-1].date()),
            "days": len(test_days),
            "scheduledDays": (LAST - SPLIT).days + 1,
            "deliveryHours": int(weights[indices].sum()),
        },
        "metrics": {
            "challenger": metrics(y, challenger),
            **{k: metrics(y, v) for k, v in comparison.items()},
        },
        "comparisons": {
            k: paired(y, challenger, v, test_days) for k, v in comparison.items()
        },
        "runtime": {
            "inputAndFeatureSeconds": feature_seconds,
            "fitSeconds": fit_seconds,
            "medianForecastSeconds": float(np.median(durations)),
            "p95ForecastSeconds": float(np.quantile(durations, 0.95)),
            "allForecastSeconds": float(sum(durations)),
            "cpuThreadLimit": 2,
            "platform": platform.machine(),
            "python": platform.python_version(),
            "scope": "Offline timing on this machine. Each one-day call constructs its recent context, runs MLForecast prediction and aggregates all 24 clock estimates. Download time is excluded.",
        },
        "type": "Historical replay",
        "informationSet": "10.00 Europe/Oslo one day before delivery. Previous cleared daily curves, known calendar and 72-hour fixed-lead archived ICON-EU forecasts for Kristiansand and Tonstad.",
        "interpretation": "Negative MAE reduction means the challenger made larger errors. The challenger specification was fixed for this replay after the original four-model holdout results had been seen. It is exploratory.",
        "intervalMethod": "Paired block bootstrap of comparator minus challenger absolute error. 4,000 draws, blocks of seven consecutive observed days, seed 171. Blocks respect the April weather gap.",
        "sources": {
            "mlforecast": "https://github.com/Nixtla/mlforecast",
            "catboost": "https://github.com/catboost/catboost",
            "method": "https://nixtlaverse.nixtla.io/mlforecast/forecast.html",
            "weather": "https://open-meteo.com/en/docs/previous-runs-api",
            "price": "https://api.energy-charts.info/",
        },
        "files": {"daily": "challenger-daily.csv", "study": "challenger-study.zip"},
        "inputSha256": {
            args.inputs.name: fingerprint(args.inputs),
            args.incumbents.name: fingerprint(args.incumbents),
        },
    }
    (args.output / "challenger.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps({k: result[k] for k in ["metrics", "comparisons", "runtime"]}),
        flush=True,
    )


if __name__ == "__main__":
    main()
