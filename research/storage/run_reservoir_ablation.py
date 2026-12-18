"""Matched, chronologically held-out LEAR comparison with as-of reservoir features, re-estimated before every delivery day."""

import argparse
import hashlib
import json
from pathlib import Path

# The original experiment sets its thread limits before importing model libraries.
from run_price_models import (
    AREA,
    LAST,
    SPLIT,
    WINDOW,
    build_windows,
    daily_average,
    lear,
    market_days,
    scaled_prices,
)

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

HERE = Path(__file__).resolve().parent
FEATURE_NAMES = ["fill_percent", "one_week_change_pp", "four_week_change_pp"]
SCHEDULE_SOURCE = "https://webfileservice.nve.no/API/PublishedFiles/Download/64edbe40-b965-4c90-a114-88162ffff454/201903383/3435075"
NVE_API = (
    "https://biapi.nve.no/magasinstatistikk/api/Magasinstatistikk/HentOffentligData"
)


def storage_features(target_dates, file):
    """Select the latest released Sunday observation under the conservative clock."""
    weekly = (
        pd.read_csv(file, parse_dates=["week_ending"])
        .set_index("week_ending")
        .sort_index()
    )
    if weekly.index.has_duplicates or not (weekly.index.dayofweek == 6).all():
        raise ValueError("NVE report dates must be unique Sundays")
    if (weekly.index.to_series().diff().dropna() != pd.Timedelta(days=7)).any():
        raise ValueError("Cannot rely on consecutive source weeks")
    for weeks, name in [(1, FEATURE_NAMES[1]), (4, FEATURE_NAMES[2])]:
        lagged = weekly.fill_percent.reindex(
            weekly.index - pd.Timedelta(weeks=weeks)
        ).to_numpy()
        weekly[name] = weekly.fill_percent - lagged
    # The observation measures Sunday's end. Monday at midnight is its close.
    # Start two complete local calendar weeks from that Monday, through DST.
    wait_until = (weekly.index + pd.Timedelta(days=15)).tz_localize(AREA)
    prior_schedule = pd.DatetimeIndex(
        pd.to_datetime(weekly.prior_report_next_scheduled_publication_oslo)
    ).tz_localize(AREA)
    weekly["eligible_time"] = pd.Series(wait_until, index=weekly.index).where(
        wait_until >= prior_schedule, prior_schedule
    )
    if not weekly.eligible_time.is_monotonic_increasing:
        raise ValueError("Source publication order is ambiguous")
    decision = (
        target_dates - pd.Timedelta(days=1) + pd.Timedelta(hours=10)
    ).tz_localize(AREA)
    indices = weekly.eligible_time.searchsorted(decision, side="right") - 1
    if min(indices) < 4:
        raise ValueError("A required dated reservoir input is missing")
    selected = weekly.iloc[indices].reset_index()
    if (selected.eligible_time > decision).any() or selected[
        FEATURE_NAMES
    ].isna().any().any():
        raise ValueError("Unavailable reservoir observation")
    selected["decision_time_oslo"] = decision
    selected["storage_age_days"] = (
        decision.tz_localize(None).normalize() - pd.DatetimeIndex(selected.week_ending)
    ).days
    return selected


def replay(dates, rows, prices, weather, weights, truth, storage, target):
    """The live NO2 LEAR on the WINDOW days before the target, without and with the reservoir inputs."""
    use = rows[(dates[rows] >= dates[target] - pd.Timedelta(days=WINDOW)) & (dates[rows] <= dates[target])]
    train = dates[use] < dates[target]
    scaled, level, back = scaled_prices(prices, weights, truth, prices[use[train]])
    x, _, _, centers, _ = build_windows(dates, use, scaled, weather, weights, level, train, True)
    extra = storage[np.searchsorted(rows, use)]
    with_storage = np.concatenate([x, np.broadcast_to(extra[:, None, :], (len(use), 24, extra.shape[1]))], axis=2)
    gap, q = scaled[use] - centers[:, None], weights[use]
    return [float(daily_average(back(lear(f, gap, centers, q, train))[-1:], q[-1:])[0]) for f in (x, with_storage)], int(train.sum())


def measure(y, prediction):
    e = prediction - y
    return {
        "mae": round(float(np.mean(abs(e))), 6),
        "rmse": round(float(np.sqrt(np.mean(e**2))), 6),
        "meanError": round(float(np.mean(e)), 6),
        "medianAbsoluteError": round(float(np.median(abs(e))), 6),
    }


def paired_block_interval(test_dates, gain):
    rng = np.random.default_rng(171)
    starts = [
        i for i in range(len(gain) - 6) if (test_dates[i + 6] - test_dates[i]).days == 6
    ]
    blocks = np.array([gain[i : i + 7] for i in starts])
    indices = rng.integers(0, len(blocks), size=(4000, int(np.ceil(len(gain) / 7))))
    draws = blocks[indices].reshape(4000, -1)[:, : len(gain)].mean(axis=1)
    return [round(float(x), 6) for x in np.quantile(draws, [0.025, 0.975])]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", type=Path, default=HERE / "delivery_inputs.csv.gz")
    parser.add_argument(
        "--reservoir", type=Path, default=HERE / "no2-reservoir-input.csv"
    )
    parser.add_argument("--output", type=Path, default=HERE)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    dates, prices, weather, weights, truth, coverage = market_days(args.inputs)
    ok = np.isfinite(truth)
    rows = np.array(
        [
            i
            for i in range(7, len(dates))
            if dates[i] >= pd.Timestamp("2024-02-01")
            and dates[i] <= pd.Timestamp(LAST)
            and ok[i - 7 : i].all()
            and coverage[i] >= 0.90
            and ok[i]
        ]
    )
    selected_dates = dates[rows]
    train = selected_dates < pd.Timestamp(SPLIT)
    test = ~train
    storage = storage_features(selected_dates, args.reservoir)
    values = storage[FEATURE_NAMES].to_numpy(dtype="float32")
    fits = Parallel(n_jobs=args.jobs, verbose=5)(
        delayed(replay)(dates, rows, prices, weather, weights, truth, values, t) for t in rows[test]
    )
    baseline = np.array([f[0][0] for f in fits])
    plus = np.array([f[0][1] for f in fits])
    y = truth[rows[test]]
    test_dates = selected_dates[test]
    base_score, plus_score = measure(y, baseline), measure(y, plus)
    gain = np.abs(baseline - y) - np.abs(plus - y)
    gain_mean = float(gain.mean())
    ledger = storage.loc[
        test,
        [
            "decision_time_oslo",
            "week_ending",
            "eligible_time",
            "storage_age_days",
            *FEATURE_NAMES,
        ],
    ].copy()
    ledger = ledger.rename(
        columns={
            "week_ending": "latest_storage_week_ending",
            "eligible_time": "eligible_time_oslo",
        }
    )
    ledger.insert(0, "delivery_date", test_dates)
    ledger["actual_eur_mwh"] = y
    ledger["lear_without_reservoir_eur_mwh"] = baseline
    ledger["lear_with_reservoir_eur_mwh"] = plus
    ledger["without_absolute_error_eur_mwh"] = abs(baseline - y)
    ledger["with_absolute_error_eur_mwh"] = abs(plus - y)
    ledger["error_reduction_eur_mwh"] = gain
    ledger.to_csv(
        args.output / "reservoir-ablation-daily.csv", index=False, float_format="%.8f"
    )
    ratio = 100 * gain_mean / float(np.mean(abs(baseline - y)))
    result = {
        "title": "Do delayed reservoir figures improve NO2 day-ahead price forecasts?",
        "area": "NO2",
        "candidate": "LEAR",
        "unit": "EUR/MWh",
        "studyType": "Exploratory paired holdout comparison",
        "researcher": "Mohammad Allahdadi",
        "features": FEATURE_NAMES,
        "period": {
            "trainStart": str(selected_dates[0].date()),
            "trainEnd": str((test_dates[-1] - pd.Timedelta(days=1)).date()),
            "trainDays": max(f[1] for f in fits),
            "window": WINDOW,
            "testStart": str(test_dates[0].date()),
            "testEnd": str(test_dates[-1].date()),
            "days": len(test_dates),
            "scheduledDays": (test_dates[-1] - test_dates[0]).days + 1,
        },
        "baseline": {"name": "LEAR with price, calendar and weather", **base_score},
        "withReservoir": {
            "name": "Same LEAR plus NO2 reservoir level and changes",
            **plus_score,
        },
        "deltaMae": round(gain_mean, 6),
        "changePct": round(ratio, 6),
        "gainDefinition": "Baseline absolute error minus reservoir-model absolute error. A positive number means lower error with storage.",
        "wins": int((gain > 0).sum()),
        "losses": int((gain < 0).sum()),
        "ties": int((gain == 0).sum()),
        "meanGainCI95": paired_block_interval(test_dates, gain),
        "intervalMethod": "Percentile bootstrap of the paired absolute-error difference, 4,000 resamples with seven-day consecutive blocks, seed 171. Blocks do not bridge the five missing dates.",
        "availabilityRule": "At 10.00 Europe/Oslo on D minus one, use the latest NO2 weekly Sunday close whose 14 full subsequent calendar days have elapsed. If the preceding bulletin scheduled its release later, honor that date. The fill changes use the published level one and four weeks earlier.",
        "ageDaysAtDecision": [
            int(ledger.storage_age_days.min()),
            int(ledger.storage_age_days.max()),
        ],
        "sources": {
            "nve": NVE_API,
            "nveMethods": "https://www.nve.no/energi/analyser-og-statistikk/om-magasinstatistikken/",
            "nveSchedule": SCHEDULE_SOURCE,
            "nveLicense": "https://api.nve.no/doc/magasinstatistikk",
            "price": "https://api.energy-charts.info/",
            "weather": "https://open-meteo.com/en/docs/previous-runs-api",
        },
        "examples": [
            {
                "label": label,
                "date": str(test_dates[i].date()),
                "actual": round(float(y[i]), 6),
                "withoutReservoir": round(float(baseline[i]), 6),
                "withReservoir": round(float(plus[i]), 6),
                "errorReduction": round(float(gain[i]), 6),
            }
            for label, i in [
                ("Largest error reduction", int(np.argmax(gain))),
                ("Largest error increase", int(np.argmin(gain))),
            ]
        ],
        "limitations": [
            "An archive reconstructed after delivery may contain revisions. Original receipt timestamps for individual reservoir observations are unavailable.",
            "The original chronological price holdout was previously examined to select LEAR for this follow-up. The paired comparison is exploratory.",
            "The comparison estimates error on the daily mean NO2 spot price. It does not measure futures mispricing, executed returns or the value of a full hydrological model.",
        ],
        "files": {
            "daily": "reservoir-ablation-daily.csv",
            "study": "reservoir-ablation-study.zip",
        },
        "inputSha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [args.inputs, args.reservoir]
        },
    }
    (args.output / "reservoir-ablation.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
    print(
        json.dumps(
            {
                k: result[k]
                for k in [
                    "period",
                    "baseline",
                    "withReservoir",
                    "deltaMae",
                    "changePct",
                    "wins",
                    "losses",
                    "ties",
                    "meanGainCI95",
                    "ageDaysAtDecision",
                ]
            }
        )
    )


if __name__ == "__main__":
    main()
