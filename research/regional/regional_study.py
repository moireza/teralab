"""Replay the regional models day by day: every test day gets its own fit on what was public at its issue."""

import argparse
import datetime as dt
import hashlib
import json
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import regional_model
from regional_model import (
    ANCHOR_LAG,
    MODEL_IDS,
    MODEL_LABELS,
    SETTLEMENT_LAG,
    TEST_END,
    TEST_START,
    VALIDATION,
    VERSION,
    WINDOW,
    ZONES,
    predict,
    read_data,
)
from joblib import Parallel, delayed
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "dist/data"
OSLO = ZoneInfo("Europe/Oslo")


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def metrics(pred, y):
    err = pred - y
    return {
        "mae": round(float(np.mean(abs(err))), 4),
        "rmse": round(float(np.sqrt(np.mean(err**2))), 4),
        "bias": round(float(np.mean(err)), 4),
    }


def gain_band(days, differences):
    r = np.random.default_rng(171)
    possible = [i for i in range(len(days) - 6) if (days[i + 6] - days[i]).days == 6]
    blocks = np.asarray([differences[i : i + 7] for i in possible])
    n = len(days)
    sampled = (
        blocks[r.integers(0, len(blocks), size=(2500, int(np.ceil(n / 7))))]
        .reshape(2500, -1)[:, :n]
        .mean(axis=1)
    )
    return np.round(np.quantile(sampled, [0.025, 0.975]), 4).tolist()


def one_day(prices, anchor, target):
    regional_model.THREADS = 1  # the days run side by side
    forecast, data = predict(prices, anchor, target)
    return {name: forecast[name] for name in [*MODEL_IDS, "ensemble"]}, int(data["train"].sum())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--daily", type=Path, default=DATA / "regional-daily-latest.csv")
    ap.add_argument("--spot", type=Path, default=DATA / "spot-daily.csv")
    ap.add_argument("--output", type=Path, default=DATA)
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    es, an = read_data(args.daily, args.spot)
    dates = pd.date_range(TEST_START, TEST_END)
    y, previous, weekly, eligible = (es.shift(k).reindex(dates).to_numpy() for k in (0, 1, 7, SETTLEMENT_LAG))
    if not all(np.isfinite(v).all() for v in (y, previous, weekly, eligible)):
        raise ValueError("A test day or its reference price is missing")
    t = time.perf_counter()
    days = Parallel(n_jobs=args.jobs, verbose=5)(delayed(one_day)(es, an, d) for d in dates)
    elapsed = time.perf_counter() - t
    pred = {k: np.array([d[0][k] for d in days]) for k in [*MODEL_IDS, "ensemble"]}
    pred.update(availableBaseline=eligible, lastEligible=eligible, previousDayMarket=previous, previousWeekMarket=weekly)
    score = {}
    for z, name in enumerate(ZONES):
        zscores = {k: metrics(a[:, z], y[:, z]) for k, a in pred.items()}
        paired = {}
        for k in [
            "availableBaseline",
            "lastEligible",
            "previousDayMarket",
            "previousWeekMarket",
        ]:
            dif = abs(pred[k][:, z] - y[:, z]) - abs(pred["ensemble"][:, z] - y[:, z])
            ties = abs(dif) < 1e-7
            paired[k] = {
                "maeGain": round(float(dif.mean()), 4),
                "meanGainCI95": gain_band(dates, dif),
                "wins": int(((dif > 0) & ~ties).sum()),
                "losses": int(((dif < 0) & ~ties).sum()),
                "ties": int(ties.sum()),
            }
        score[name] = {"days": len(dates), "metrics": zscores, "paired": paired}
    led = []
    for i, day in enumerate(dates):
        for z, area in enumerate(ZONES):
            led.append(
                {
                    "date": str(day.date()),
                    "zone": area,
                    "origin_clock_oslo": (
                        day - pd.Timedelta(days=2) + pd.Timedelta(hours=13)
                    )
                    .tz_localize(OSLO)
                    .isoformat(),
                    "esett_latest_delivery": str(
                        (day - pd.Timedelta(days=SETTLEMENT_LAG)).date()
                    ),
                    "no2_latest_delivery": str((day - pd.Timedelta(days=ANCHOR_LAG)).date()),
                    "actual": y[i, z],
                    **{k: v[i, z] for k, v in pred.items()},
                }
            )
    pd.DataFrame(led).to_csv(
        args.output / "regional-backtest.csv", index=False, float_format="%.8f"
    )
    source_dates = es.index
    summary = {
        "schema": 1,
        "modelVersion": VERSION,
        "modelNames": MODEL_LABELS,
        "type": "historical_walk_forward_daily_recalibration",
        "zoneOrder": ZONES,
        "unit": "EUR/MWh",
        "period": {
            "validationStart": str(VALIDATION[0].date()),
            "validationEnd": str(VALIDATION[1].date()),
            "calibrationWindowDays": WINDOW,
            "calibrationDays": [min(d[1] for d in days), max(d[1] for d in days)],
            "testStart": str(dates[0].date()),
            "testEnd": str(dates[-1].date()),
            "days": len(dates),
            "scheduledDays": (TEST_END - TEST_START).days + 1,
            "zoneDays": len(dates) * 5,
            "missingDates": [],
            "sourceStart": str(source_dates[0].date()),
            "sourceEnd": str(source_dates[-1].date()),
            "sourceDays": len(source_dates),
        },
        "inputSha256": {
            args.daily.name: digest(args.daily),
            args.spot.name: digest(args.spot),
        },
        "zones": score,
        "fitAndInferenceSeconds": round(elapsed, 3),
        "model": "One equal-weight mean of four regional models, each re-estimated for every delivery day on up to 1,456 earlier days. LASSO, XGBoost and LightGBM are fitted separately in each area. NBEATSx pools the five area-tagged series.",
        "informationSet": "At 13.00 Oslo time two days before delivery, use eSett area references through D−3 and cleared NO2 prices through D−1. The same cutoffs apply on each replay date. The archive can contain later revisions.",
        "availableBaseline": "The newest area price that was public at issue, three days before delivery.",
        "observedBaselines": "Previous-day and previous-week market prices are additional ex-post venue benchmarks. They were withheld from this public-feed regional model and are excluded from its issuance receipt.",
        "scoreRule": "Equal weight per complete local day in a bidding area. A daily realized reference is the elapsed-time weighted average of every eSett interval in Europe/Oslo. The five regions share exactly the same scored dates.",
        "intervalMethod": "Paired absolute-error differences with 2,500 moving-block bootstrap draws, each made of seven-day calendar blocks. Positive means the ensemble's absolute error was lower.",
        "limitations": [
            "The historical eSett and Energy-Charts archives lack per-record original receipt or revision histories. The three-day eSett lag matches the dated live issues, whose inputs are bound to a file digest.",
            "The test period was public when these settings were chosen. They were chosen on the validation year before it, and the forecasts issued with them, from delivery on 20 December 2026, are the independent test.",
            "Price and calendar inputs only. The five-zone study has its own features, forecast horizon and test dates. Its NO2 result is separate from the established hourly NO2 ensemble.",
            "Performance scores measure mean day-ahead wholesale prices and exclude trading returns, household charges and VAT.",
        ],
        "sources": {
            "esett": "https://api.opendata.esett.com/EXP14/Prices",
            "esettTerms": "https://opendata.esett.com/terms",
            "esettHandbook": "https://www.esett.com/handbook/",
            "no2Anchor": "https://teralab.no/data/spot-daily.csv",
            "no2Credit": "Bundesnetzagentur | SMARD.de via Fraunhofer ISE Energy-Charts, CC BY 4.0",
        },
        "files": {"daily": "regional-backtest.csv", "study": "regional-study.zip"},
    }
    (args.output / "regional-study.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n"
    )
    print(summary["period"], flush=True)
    print(
        {
            k: {
                n: v["metrics"][n]["mae"]
                for n in [
                    "ensemble",
                    "availableBaseline",
                    "lastEligible",
                    "previousDayMarket",
                ]
            }
            for k, v in score.items()
        },
        elapsed,
        flush=True,
    )


if __name__ == "__main__":
    main()
