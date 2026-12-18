"""Reproduce the frozen NO2 hourly models and day-ahead delivery-day evaluation."""

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path

for key in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[key] = "2"
import numpy as np
import pandas as pd
import torch
from lightgbm import LGBMRegressor
from neuralforecast.models import NBEATSx
from sklearn.linear_model import Lasso, LassoLarsIC
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor

SEED = 171
AREA = "Europe/Oslo"
SPLIT = "2025-12-01"
LAST = "2026-12-05"
FORWARD = "2026-12-07"
IDS = ["lear", "xgboost", "lightgbm", "nbeatsx"]
NAMES = {
    "lear": "LEAR",
    "xgboost": "XGBoost",
    "lightgbm": "LightGBM",
    "nbeatsx": "NBEATSx",
    "ensemble": "Equal-weight ensemble",
    "baseline": "Same weekday last week",
    "persistence": "Previous delivery day",
}


def local_hours(date):
    midnight = pd.Timestamp(date, tz=AREA)
    return pd.date_range(midnight, midnight + pd.DateOffset(days=1), freq="h", inclusive="left")


def interpolate_clock(values, counts):
    """Fill only the nonexistent spring clock slot for fixed-width model inputs."""
    if not np.all(counts > 0):
        clock = np.arange(24)
        for col in range(values.shape[1]):
            seen = (counts > 0) & np.isfinite(values[:, col])
            if seen.any():
                values[counts == 0, col] = np.interp(clock[counts == 0], clock[seen], values[seen, col])
    return values


def market_days(file):
    hourly = (
        file.copy()
        if isinstance(file, pd.DataFrame)
        else pd.read_csv(file, index_col=0, parse_dates=True)
    )
    hourly.index = hourly.index.tz_convert(AREA)
    days = pd.date_range(hourly.index.min().date(), hourly.index.max().date(), freq="D")
    prices = []
    weather = []
    weights = []
    truth = []
    coverage = []
    for day in days:
        ix = local_hours(day)
        rows = hourly.reindex(ix)
        counts = np.bincount(ix.hour, minlength=24).astype(float)
        block = rows.groupby(ix.hour).mean().reindex(range(24)).to_numpy()
        block = interpolate_clock(block, counts)
        prices.append(block[:, 0] if rows.price.notna().all() else np.full(24, np.nan))
        weather.append(block[:, 1:])
        weights.append(counts)
        truth.append(float(rows.price.mean()) if rows.price.notna().all() else np.nan)
        coverage.append(rows.iloc[:, 1:].notna().mean().min())
    return (
        days,
        np.array(prices),
        np.array(weather),
        np.array(weights),
        np.array(truth),
        np.array(coverage),
    )


def calendar(days):
    hour = np.arange(24)[None, :]
    annual = np.array([2 * np.pi * (d.dayofyear - 1) / 365.2425 for d in days])[:, None]
    dow = np.array(days.dayofweek)[:, None]
    ones = np.ones((len(days), 24))
    pieces = [
        ones * np.sin(2 * np.pi * hour / 24),
        ones * np.cos(2 * np.pi * hour / 24),
        ones * np.sin(annual),
        ones * np.cos(annual),
    ]
    pieces.extend([ones * (dow == n) for n in range(7)])
    return np.stack(pieces, axis=-1)


def daily_average(x, weights):
    return (x * weights).sum(axis=1) / weights.sum(axis=1)


def build_windows(dates, rows, prices, weather, weights, truth, train, include_weather):
    cal = calendar(dates)
    exog = cal
    if include_weather:
        train_weather = weather[rows[train]]
        median = np.nanmedian(train_weather, axis=(0, 1))
        wx = np.where(np.isfinite(weather), weather, median)
        exog = np.concatenate([cal, wx], axis=-1)
    # The table models and NBEATSx share lag rights and target-weather vintages.
    xrows = []
    hists = []
    nex = []
    centers = []
    scales = []
    for i in rows:
        yday = truth[i - 1]
        lag = prices[i - np.array([1, 2, 3, 7])]
        centered = (lag - yday).reshape(-1)
        rolling = prices[i - 7 : i].reshape(-1)
        part = np.concatenate(
            [
                centered,
                [yday, rolling.mean() - yday, rolling.std(), lag[0].max() - yday, lag[0].min() - yday],
            ]
        )
        repeat = np.broadcast_to(part, (24, len(part)))
        blocks = [
            repeat,
            exog[i],
            np.arange(24)[:, None],
            (lag[0] - yday)[:, None],
            (lag[-1] - yday)[:, None],
        ]
        if include_weather:
            avg = wx[i].mean(axis=0)
            blocks.append(np.broadcast_to(avg, (24, len(avg))))
        xrows.append(np.column_stack(blocks))
        # Window-specific price normalization uses only the seven known daily curves.
        scale = max(10.0, np.std(rolling))
        hists.append((rolling - yday) / scale)
        nex.append(exog[i - 7 : i + 1].reshape(192, -1))
        centers.append(yday)
        scales.append(scale)
    return tuple(np.array(a, dtype="float32") for a in [xrows, hists, nex, centers, scales])


def fit_network(hists, exog, prices, centers, scales, weights, train):
    torch.manual_seed(SEED)
    torch.set_num_threads(2)
    names = [f"x{i}" for i in range(exog.shape[2])]
    model = NBEATSx(
        h=24,
        input_size=168,
        futr_exog_list=names,
        stack_types=["identity", "exogenous", "identity"],
        n_blocks=[1, 1, 1],
        mlp_units=[[64, 64], [64, 64], [64, 64]],
        dropout_prob_theta=0,
        activation="ReLU",
        scaler_type="identity",
        random_seed=SEED,
    )
    # Fit scaling strictly to feature windows dated before the holdout.
    mu = exog[train].mean(axis=(0, 1), dtype="float64")
    sigma = np.maximum(exog[train].std(axis=(0, 1), dtype="float64"), 0.05)
    exog_t = torch.as_tensor(((exog - mu) / sigma).astype("float32"))
    hist_t = torch.from_numpy(hists[:, :, None])
    target = torch.as_tensor(((prices - centers[:, None]) / scales[:, None]).astype("float32"))
    weights_t = torch.as_tensor(weights, dtype=torch.float32)
    optimiser = torch.optim.AdamW(model.parameters(), lr=0.0007, weight_decay=0.002)
    gen = np.random.default_rng(SEED)

    def predict(indices):
        h = hist_t[indices]
        return model(
            {
                "insample_y": h,
                "insample_mask": torch.ones_like(h),
                "futr_exog": exog_t[indices],
                "hist_exog": None,
                "stat_exog": None,
            }
        ).squeeze(-1)

    model.train()
    indices = np.flatnonzero(train)
    for epoch in range(45):
        for b in np.array_split(gen.permutation(indices), int(np.ceil(len(indices) / 48))):
            pred = predict(b)
            w = weights_t[b]
            loss = (torch.abs(pred - target[b]) * w).sum() / w.sum()
            optimiser.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimiser.step()
    model.eval()
    with torch.no_grad():
        vals = np.concatenate(
            [
                predict(idx).numpy()
                for idx in np.array_split(np.arange(len(hists)), max(1, int(np.ceil(len(hists) / 64))))
            ]
        )
    return vals * scales[:, None] + centers[:, None]


def train_models(dates, rows, prices, weather, weights, truth, train, include_weather):
    xs, hists, exog, centers, scales = build_windows(
        dates, rows, prices, weather, weights, truth, train, include_weather
    )
    outcomes = prices[rows]
    q = weights[rows]
    residual = outcomes - centers[:, None]
    forecast = np.empty(outcomes.shape)
    # One LASSO per local delivery hour, using four lagged daily price curves.
    for h in range(24):
        use = train & (q[:, h] > 0)
        scaler = StandardScaler().fit(xs[use, h, :])
        m = Lasso(alpha=0.32, max_iter=5000, tol=0.0002)
        m.fit(scaler.transform(xs[use, h, :]), residual[use, h], sample_weight=q[use, h])
        forecast[:, h] = m.predict(scaler.transform(xs[:, h, :])) + centers
    output = {"lear": forecast}
    models = {
        "xgboost": XGBRegressor(
            objective="reg:squarederror",
            n_estimators=210,
            max_depth=4,
            learning_rate=0.045,
            min_child_weight=24,
            reg_lambda=10,
            subsample=0.86,
            colsample_bytree=0.70,
            random_state=SEED,
            n_jobs=2,
            tree_method="hist",
        ),
        "lightgbm": LGBMRegressor(
            n_estimators=220,
            num_leaves=21,
            max_depth=6,
            learning_rate=0.04,
            min_child_samples=65,
            reg_lambda=8,
            subsample=0.90,
            subsample_freq=1,
            colsample_bytree=0.70,
            random_state=SEED,
            n_jobs=2,
            verbosity=-1,
            force_col_wise=True,
        ),
    }
    flat_x = xs.reshape(-1, xs.shape[-1])
    eligible = np.repeat(train, 24) & (q.ravel() > 0)
    for token, m in models.items():
        m.fit(flat_x[eligible], residual.ravel()[eligible], sample_weight=q.ravel()[eligible])
        if token == "lightgbm":
            pred = m.booster_.predict(flat_x, num_threads=2)
        else:
            pred = m.predict(flat_x)
        output[token] = pred.reshape(-1, 24) + centers[:, None]
    output["nbeatsx"] = fit_network(hists, exog, outcomes, centers, scales, q, train)
    output["ensemble"] = np.mean([output[n] for n in IDS], axis=0)
    return {n: daily_average(f, q) for n, f in output.items()}, output


def train_models_v2(dates, rows, prices, weather, weights, truth, train, include_weather):
    """Version 2, re-estimated at every issue. LEAR and LightGBM work on the area hyperbolic sine of prices scaled by
    the median and the median absolute deviation of the calibration window (Lago et al. 2021, section 4.2), and LEAR
    picks its penalty by AIC for each clock hour. XGBoost and NBEATSx keep the price scale, which fitted better on the
    validation period from March to November 2025."""
    seen = prices[rows[train]]
    middle = float(np.nanmedian(seen))
    spread = float(1.4826 * np.nanmedian(np.abs(seen - middle))) or 1.0
    scaled = np.arcsinh((prices - middle) / spread)
    level = np.where(weights > 0, scaled, 0).sum(axis=1) / weights.sum(axis=1)
    level[~np.isfinite(truth)] = np.nan
    back = lambda v: np.sinh(v) * spread + middle
    xs, hists, exog, centers, scales = build_windows(dates, rows, prices, weather, weights, truth, train, include_weather)
    xt, _, _, ct, _ = build_windows(dates, rows, scaled, weather, weights, level, train, include_weather)
    q = weights[rows]
    lear = np.empty(q.shape)
    gap = scaled[rows] - ct[:, None]
    for h in range(24):
        use = train & (q[:, h] > 0)
        scaler = StandardScaler().fit(xt[use, h, :])
        keep = scaler.scale_ > 1e-9
        x = scaler.transform(xt[:, h, :])[:, keep]
        penalty = LassoLarsIC(criterion="aic", max_iter=2500).fit(x[use], gap[use, h]).alpha_
        lear[:, h] = back(Lasso(alpha=max(penalty, 1e-6), max_iter=5000).fit(x[use], gap[use, h]).predict(x) + ct)
    output = {"lear": lear}
    eligible = np.repeat(train, 24) & (q.ravel() > 0)
    flat, flat_t = xs.reshape(-1, xs.shape[-1]), xt.reshape(-1, xt.shape[-1])
    tree = LGBMRegressor(n_estimators=220, num_leaves=21, max_depth=6, learning_rate=0.04, min_child_samples=65, reg_lambda=8,
                         subsample=0.90, subsample_freq=1, colsample_bytree=0.70, random_state=SEED, n_jobs=2, verbosity=-1,
                         force_col_wise=True).fit(flat_t[eligible], gap.ravel()[eligible], sample_weight=q.ravel()[eligible])
    output["lightgbm"] = back(tree.booster_.predict(flat_t, num_threads=2).reshape(-1, 24) + ct[:, None])
    boost = XGBRegressor(objective="reg:squarederror", n_estimators=210, max_depth=4, learning_rate=0.045, min_child_weight=24,
                         reg_lambda=10, subsample=0.86, colsample_bytree=0.70, random_state=SEED, n_jobs=2, tree_method="hist")
    residual = prices[rows] - centers[:, None]
    boost.fit(flat[eligible], residual.ravel()[eligible], sample_weight=q.ravel()[eligible])
    output["xgboost"] = boost.predict(flat).reshape(-1, 24) + centers[:, None]
    output["nbeatsx"] = fit_network(hists, exog, prices[rows], centers, scales, q, train)
    output["ensemble"] = np.mean([output[n] for n in IDS], axis=0)
    return {n: daily_average(f, q) for n, f in output.items()}, output


def mscores(idx, name, fore, actual, base, pers):
    e = fore[idx] - actual[idx]
    b = np.abs(base[idx] - actual[idx])
    p = np.abs(pers[idx] - actual[idx])
    ab = np.abs(e)

    def wlt(comp):
        gap = np.round(ab - comp, 7)
        return [int((gap < 0).sum()), int((gap > 0).sum()), int((gap == 0).sum())]

    def ci(comp):
        # Moving blocks of adjacent calendar rows; do not bridge a gap in validation.
        # Evaluated pairs are mapped to a continuous delivery-day calendar upstream.
        rng = np.random.default_rng(SEED)
        n = len(e)
        l = 7
        origins = np.flatnonzero(
            np.convolve((np.diff(idx) == 1).astype(int), np.ones(l - 1, dtype=int), "valid") == l - 1
        )
        if len(origins) == 0:
            return [None, None]
        blocks = rng.choice(origins, size=(1500, int(np.ceil(n / l))), replace=True)
        sampled = (blocks[:, :, None] + np.arange(l)).reshape(1500, -1)[:, :n]
        return np.round(np.quantile((comp - ab)[sampled].mean(axis=1), [0.025, 0.975]), 3).tolist()

    w, l, t = wlt(b)
    wp, lp, tp = wlt(p)
    direction = np.sign(actual[idx] - pers[idx])
    pred_direction = np.sign(fore[idx] - pers[idx])
    eligible = direction != 0
    return {
        "id": name,
        "name": NAMES[name],
        "mae": round(float(ab.mean()), 3),
        "rmse": round(float(np.sqrt(np.mean(e * e))), 3),
        "meanError": round(float(e.mean()), 3),
        "wins": w,
        "losses": l,
        "ties": t,
        "winsPersistence": wp,
        "lossesPersistence": lp,
        "tiesPersistence": tp,
        "days": len(e),
        "improvementPct": round(float(100 * (1 - ab.mean() / b.mean())), 2),
        "improvementVsPersistencePct": round(float(100 * (1 - ab.mean() / p.mean())), 2),
        "directionCorrect": int((pred_direction[eligible] == direction[eligible]).sum()),
        "directionEvaluable": int(eligible.sum()),
        "directionAccuracyPct": round(
            float(100 * (pred_direction[eligible] == direction[eligible]).mean()), 2
        ),
        "maeAdvantageVsPriorDayCI95": ci(p),
        "maeAdvantageVsLastWeekCI95": ci(b),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", type=Path, default=Path("delivery_inputs.csv.gz"))
    ap.add_argument("--output", type=Path, default=Path("results"))
    ap.add_argument(
        "--frozen-at",
        default=None,
        help="True retrieval/run timestamp when creating the first archive; set original value when replicating.",
    )
    args = ap.parse_args()
    dates, prices, weather, weights, truth, coverage = market_days(args.inputs)
    ok = np.isfinite(truth)
    rows = np.array(
        [
            i
            for i in range(7, len(dates))
            if dates[i] >= pd.Timestamp("2024-02-01")
            and ok[i - 7 : i].all()
            and coverage[i] >= 0.90
            and (ok[i] or str(dates[i].date()) == FORWARD)
        ]
    )
    train = (dates[rows] < pd.Timestamp(SPLIT)) & ok[rows]
    holdout = (dates[rows] >= pd.Timestamp(SPLIT)) & (dates[rows] <= pd.Timestamp(LAST)) & ok[rows]
    print(
        "Training eligible",
        int(train.sum()),
        "holdout",
        int(holdout.sum()),
        "forward",
        FORWARD in dates[rows].strftime("%Y-%m-%d").values,
        flush=True,
    )
    predictions, hourly_preds = train_models(dates, rows, prices, weather, weights, truth, train, True)
    print("Fitted all four price models with forecast weather.", flush=True)
    ablation, _ = train_models(dates, rows, prices, weather, weights, truth, train, False)
    print("Fitted all four matched calendar/price ablations.", flush=True)
    actual = truth[rows]
    baseline = truth[rows - 7]
    pers = truth[rows - 1]
    predictions["baseline"] = baseline
    predictions["persistence"] = pers
    in_test = np.flatnonzero(holdout)

    # Index by absolute delivery-day offset, preserving any gaps for bootstrap blocks.
    def metrics(name, pred):
        def expanded(a):
            v = np.full(len(dates), np.nan)
            v[rows] = a
            return v

        return mscores(
            rows[in_test], name, expanded(pred), expanded(actual), expanded(baseline), expanded(pers)
        )

    metrics_with = [metrics(n, predictions[n]) for n in ["ensemble", *IDS, "persistence", "baseline"]]
    metrics_without = [metrics(n, ablation[n]) for n in ["ensemble", *IDS]]
    ld = []
    for j in in_test:
        rec = {"date": str(dates[rows[j]].date()), "actual": round(float(actual[j]), 4)}
        rec.update(
            {n: round(float(predictions[n][j]), 4) for n in ["baseline", "persistence", *IDS, "ensemble"]}
        )
        rec["hours"] = int(weights[rows[j]].sum())
        ld.append(rec)
    fa = next((j for j, i in enumerate(rows) if str(dates[i].date()) == FORWARD), None)
    if fa is None:
        raise ValueError("The prospective delivery date lacks the required inputs.")
    price_hash = hashlib.sha256(args.inputs.read_bytes()).hexdigest()
    stamp = args.frozen_at or dt.datetime.now(dt.UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    forecast_origin = pd.Timestamp(stamp)
    if not pd.Timestamp("2026-12-05T13:00Z") <= forecast_origin < pd.Timestamp("2026-12-06T11:00Z"):
        raise ValueError(
            "Pass the archived --frozen-at timestamp when reproducing this fixed historical release."
        )
    record = {
        "origin": stamp,
        "target": FORWARD,
        "retrospective": False,
        "unit": "EUR/MWh",
        "models": {k: round(float(v[fa]), 4) for k, v in predictions.items()},
        "lastPublishedDeliveryDate": "2026-12-06",
        "lastPriceAuctionDate": "2026-12-05",
        "weatherRunUpperBoundUTC": (
            local_hours(FORWARD)[-1].tz_convert("UTC") - pd.Timedelta(hours=72)
        ).isoformat(),
        "method": "Frozen before the 6 December auction. The 6 December price curve was already published in full on 5 December; no 7 December price was retrieved. Forecast weather is drawn from 72-hour fixed-lead archives.",
        "actual": None,
        "sourceInputSHA256": price_hash,
    }
    rank = sorted(ld, key=lambda r: abs(r["baseline"] - r["actual"]) - abs(r["ensemble"] - r["actual"]))
    prior_rank = sorted(
        ld, key=lambda r: abs(r["persistence"] - r["actual"]) - abs(r["ensemble"] - r["actual"])
    )
    # Each band uses only the preceding 90 already scored predictions. The first 90
    # test days warm up this separate calibration exercise and have no band.
    absolute_errors = []
    covered = 0
    bandwidths = []
    for row in ld:
        if len(absolute_errors) >= 90:
            radius = sorted(absolute_errors[-90:])[81]
            row["lower90"] = round(row["ensemble"] - radius, 4)
            row["upper90"] = round(row["ensemble"] + radius, 4)
            covered += int(row["lower90"] <= row["actual"] <= row["upper90"])
            bandwidths.append(2 * radius)
        else:
            row["lower90"] = None
            row["upper90"] = None
        absolute_errors.append(abs(row["actual"] - row["ensemble"]))
    prospective_radius = sorted(absolute_errors[-90:])[81]
    record["empiricalInterval90"] = {
        "lower": round(record["models"]["ensemble"] - prospective_radius, 4),
        "upper": round(record["models"]["ensemble"] + prospective_radius, 4),
        "calibrationDays": 90,
        "calibrationStart": ld[-90]["date"],
        "calibrationEnd": ld[-1]["date"],
    }
    added = [
        {
            "id": on["id"],
            "name": on["name"],
            "withWeatherMae": on["mae"],
            "withoutWeatherMae": off["mae"],
            "changeMae": round(off["mae"] - on["mae"], 3),
        }
        for on, off in zip(metrics_with, metrics_without, strict=False)
    ]
    frame = pd.DataFrame(ld)
    months = []
    for month, df in frame.groupby(frame.date.str.slice(0, 7)):
        months.append(
            {
                "month": month,
                "days": len(df),
                **{
                    k: round(float((df[k] - df.actual).abs().mean()), 3)
                    for k in ["ensemble", "baseline", "persistence", *IDS]
                },
            }
        )
    max_days = (pd.Timestamp(LAST) - pd.Timestamp(SPLIT)).days + 1
    public = {
        "title": "NO2 day-ahead price forecasts",
        "zone": "NO2",
        "unit": "EUR/MWh",
        "timeZone": AREA,
        "source": {
            "name": "Energy-Charts · Bundesnetzagentur | SMARD.de",
            "url": "https://api.energy-charts.info/",
            "license": "CC BY 4.0",
            "licenseUrl": "https://www.smard.de/en/datennutzung",
            "attribution": "Bundesnetzagentur | SMARD.de, via Fraunhofer ISE Energy-Charts. Original quarter-hours and hours aggregated to local delivery-day means.",
        },
        "weatherSource": {
            "name": "DWD ICON-EU via Open-Meteo",
            "url": "https://open-meteo.com/en/docs/previous-runs-api",
            "license": "CC BY 4.0",
            "licenseUrl": "https://open-meteo.com/en/terms",
            "coordinates": [
                {"place": "Kristiansand", "latitude": 58.15, "longitude": 7.99},
                {"place": "Tonstad", "latitude": 58.66, "longitude": 6.72},
            ],
            "variables": ["2 m temperature (°C)", "10 m wind speed (m/s)", "precipitation (mm per hour)"],
            "leadHours": 72,
        },
        "period": {
            "trainStart": str(dates[rows[train][0]].date()),
            "trainEnd": str(dates[rows[train][-1]].date()),
            "trainingDays": int(train.sum()),
            "testStart": SPLIT,
            "testEnd": LAST,
            "days": len(ld),
            "scheduledDays": max_days,
            "skippedDays": max_days - len(ld),
            "deliveredHours": int(weights[rows[holdout]].sum()),
            "inputHours": int(weights[ok].sum()),
            "missingDates": sorted(
                set(pd.date_range(SPLIT, LAST).strftime("%Y-%m-%d")) - set(frame.date)
            ),
        },
        "protocol": [
            "Historical decision cutoff is 10:00 Europe/Oslo on the day before delivery. Lagged prices are day-ahead auction results for yesterday or older delivery dates, cleared before this cutoff. The archived publisher does not provide original receipt timestamps or every revision.",
            "The predicted quantity is the mean day-ahead wholesale price for the full NO2 delivery day, excluding VAT. Every complete hour has equal duration. After 1 October 2025 each hour requires all four auction intervals. Missing price days are excluded.",
            "All four models produce 24 local-clock estimates and score against the true duration-weighted day. Spring days exclude the nonexistent hour. In autumn, the two repeated observations are averaged for that clock slot and receive weight two.",
            "Frozen weights were fit before 1 December 2025. All eligible test days from then to 5 December 2026 are scored with the same fixed parameters. Earlier realized auction curves are revealed chronologically for later forecasts.",
            "The LEAR adaptation uses one regularised linear LASSO per delivery hour, daily curve lags of 1, 2, 3 and 7 days, calendar terms and archived weather. XGBoost and LightGBM are pooled hourly gradient-boosted tree regressors. NBEATSx directly uses the upstream Nixtla residual network with an exogenous basis and a seven-day lookback.",
            "The ensemble is a pre-specified arithmetic mean of the four models. MAE measures absolute error in daily mean price. A win means lower daily absolute error than the named baseline. Direction compares the change from the prior delivery day. Ties are reported separately.",
            "Weather ablation separately refits each model without the six station weather variables, preserving calendar, price-lag features, dates, random seed and model settings. Missing weather cells use training-period medians. At least 90% hourly coverage per station variable is required for target weather.",
            "The 95% interval for the mean absolute-error advantage resamples 1,500 sets of contiguous seven-day blocks, conditional on the available test history.",
        ],
        "models": metrics_with,
        "history": ld,
        "forecast": record,
        "ablation": added,
        "monthly": months,
        "intervalEvaluation": {
            "nominalPct": 90,
            "calibrationDays": 90,
            "covered": covered,
            "evaluated": len(bandwidths),
            "coveragePct": round(100 * covered / len(bandwidths), 2),
            "meanWidth": round(float(np.mean(bandwidths)), 3),
            "method": "For each eligible day, add and subtract the 82nd smallest absolute error of the preceding 90 scored days from the ensemble estimate. Coverage is empirical and can change across price regimes.",
        },
        "examples": {
            "bestVsWeekly": rank[-1],
            "worstVsWeekly": rank[0],
            "bestVsPriorDay": prior_rank[-1],
            "worstVsPriorDay": prior_rank[0],
            "largestError": max(ld, key=lambda r: abs(r["ensemble"] - r["actual"])),
            "selection": "Largest and smallest advantages against each comparator and the largest absolute ensemble miss across all evaluated days.",
        },
        "limitations": [
            "Historical results are a chronological simulation using the archive available at retrieval. They are not an original, contemporaneously published forecast ledger.",
            "A score against cleared NO2 spot prices does not establish executable futures profits, mispricing, or performance in other bidding zones.",
            "Two forecast grid points proxy local weather. Reservoirs, congestion and generation are displayed elsewhere and do not enter this first price model.",
            "Fixed-lead weather is an archive reconstructed by the provider. Training-day receipt times and possible upstream revisions were not logged independently.",
        ],
        "builtAt": stamp,
        "inputsSha256": price_hash,
        "reproduce": {
            "script": "run_price_models.py",
            "sourceScript": "prepare_price_data.py",
            "inputs": "delivery_inputs.csv.gz",
            "seed": SEED,
        },
    }
    out = args.output
    out.mkdir(exist_ok=True, parents=True)
    (out / "price.json").write_text(
        json.dumps(public, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )
    frame.to_csv(out / "price-ledger.csv", index=False)
    (out / "price-forecast-2026-12-07.json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n"
    )
    frames = []
    for j in in_test:
        i = rows[j]
        for h, count in enumerate(weights[i]):
            if not count:
                continue
            frames.append(
                {
                    "date": str(dates[i].date()),
                    "hourLocal": h,
                    "deliveryHours": int(count),
                    "actual": round(float(prices[i, h]), 4),
                    **{n: round(float(hourly_preds[n][j, h]), 4) for n in [*IDS, "ensemble"]},
                }
            )
    pd.DataFrame(frames).to_csv(
        out / "price-hourly-ledger.csv.gz", index=False, compression={"method": "gzip", "mtime": 0}
    )
    print(
        json.dumps(
            {
                "period": public["period"],
                "metrics": metrics_with,
                "ablation": added,
                "forecast": record,
                "examples": public["examples"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
