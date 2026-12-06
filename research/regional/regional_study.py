"""Evaluate the registered regional model on chronologically protected daily origins."""

import argparse
import datetime as dt
import hashlib
import json
import time
from pathlib import Path
from zoneinfo import ZoneInfo

from regional_model import (
    MODEL_IDS,
    MODEL_LABELS,
    SETTLEMENT_LAG,
    TEST_END,
    TEST_START,
    TRAIN_END,
    TRAIN_START,
    VERSION,
    ZONES,
    read_data,
    predict,
    windows,
)
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--regional", type=Path, default=HERE / "regional-daily.csv")
    ap.add_argument("--anchor", type=Path, default=HERE / "no2-anchor.csv")
    ap.add_argument("--output", type=Path, default=HERE)
    args = ap.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    es, an = read_data(args.regional, args.anchor)
    days = pd.date_range(TRAIN_START, TEST_END)
    w = windows(es, an, days)
    t = time.perf_counter()
    fore, train = predict(w)
    elapsed = time.perf_counter() - t
    all_dates = w["dates"]
    test = (
        (all_dates >= TEST_START)
        & (all_dates <= TEST_END)
        & np.isfinite(w["y"]).all(axis=1)
        & np.isfinite(w["previous"]).all(axis=1)
        & np.isfinite(w["weekly"]).all(axis=1)
    )
    dates = all_dates[test]
    y = w["y"][test]
    pred = {k: v[test] for k, v in fore.items()}
    pred.update(
        availableBaseline=w["center"][test],
        lastEligible=w["settled"][test],
        previousDayMarket=w["previous"][test],
        previousWeekMarket=w["weekly"][test],
    )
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
                    "no2_latest_delivery": str((day - pd.Timedelta(days=2)).date()),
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
        "type": "historical_walk_forward_inputs_fixed_weights",
        "zoneOrder": ZONES,
        "unit": "EUR/MWh",
        "period": {
            "trainStart": str(all_dates[train][0].date()),
            "trainEnd": str(all_dates[train][-1].date()),
            "trainDays": int(train.sum()),
            "testStart": str(dates[0].date()),
            "testEnd": str(dates[-1].date()),
            "days": len(dates),
            "scheduledDays": (TEST_END - TEST_START).days + 1,
            "zoneDays": len(dates) * 5,
            "missingDates": [
                str(x.date())
                for x in pd.date_range(TEST_START, TEST_END).difference(dates)
            ],
            "sourceStart": str(source_dates[0].date()),
            "sourceEnd": str(source_dates[-1].date()),
            "sourceDays": len(source_dates),
        },
        "inputSha256": {
            args.regional.name: digest(args.regional),
            args.anchor.name: digest(args.anchor),
        },
        "zones": score,
        "fitAndInferenceSeconds": round(elapsed, 3),
        "model": "One equal-weight mean of four regional models, trained independently from the historical hourly NO2 incumbent. LASSO, XGBoost and LightGBM are fit separately in each area. The NBEATSx network pools five area-tagged series.",
        "informationSet": "At 13.00 Oslo time two days before delivery, use eSett area references only through D−21 and cleared NO2 prices through D−2. This freezes the same input cutoffs on each replay date. The archive can contain later revisions.",
        "availableBaseline": "Seven-day area mean at the eSett cutoff plus the recent NO2 price displacement times a 28-day historical area-to-NO2 sensitivity. The sensitivity is capped between zero and 1.25.",
        "observedBaselines": "Previous-day and previous-week market prices are additional ex-post venue benchmarks. They were withheld from this public-feed regional model and are excluded from its issuance receipt.",
        "scoreRule": "Equal weight per complete local day in a bidding area. A daily realized reference is the elapsed-time weighted average of every eSett interval in Europe/Oslo. The five regions share exactly the same scored dates.",
        "intervalMethod": "Paired absolute-error differences with 2,500 moving-block bootstrap draws, each made of seven-day calendar blocks. Positive means the ensemble's absolute error was lower.",
        "limitations": [
            "The historical eSett and Energy-Charts archives lack per-record original receipt or revision histories. The 21-day eSett lag is a conservative availability proxy, and the prospective input is independently bound to a retrieval and file digest.",
            "Price and calendar inputs only. The five-zone study has its own features, forecast horizon and test dates. Its NO2 result is separate from the established hourly NO2 ensemble.",
            "Performance scores measure mean day-ahead wholesale prices and exclude trading returns, household charges and VAT.",
        ],
        "sources": {
            "esett": "https://api.opendata.esett.com/EXP14/Prices",
            "esettTerms": "https://opendata.esett.com/terms",
            "esettHandbook": "https://www.esett.com/handbook/",
            "no2Anchor": "https://api.energy-charts.info/v2/price",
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
