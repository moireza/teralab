"""Reproduce the NO2 hourly models, re-estimated before every delivery day, and their delivery-day evaluation."""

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
from joblib import Parallel, delayed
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
WINDOW = 728  # calibration days before each delivery day (Marcjasz, Serafin and Weron 2018)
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


def scaled_prices(prices, weights, truth, seen):
    """Area hyperbolic sine of prices scaled by the median and the median absolute deviation of the calibration prices
    seen, its daily level and the inverse transform (Lago et al. 2021, section 4.2)."""
    middle = float(np.nanmedian(seen))
    spread = float(1.4826 * np.nanmedian(np.abs(seen - middle))) or 1.0
    scaled = np.arcsinh((prices - middle) / spread)
    level = np.where(weights > 0, scaled, 0).sum(axis=1) / weights.sum(axis=1)
    level[~np.isfinite(truth)] = np.nan
    return scaled, level, lambda v: np.sinh(v) * spread + middle


def lear(x, gap, centers, q, train):
    """One LASSO per clock hour with the penalty chosen by AIC at every fit (Lago et al. 2021, section 4.2.2)."""
    out = np.empty(q.shape)
    for h in range(24):
        use = train & (q[:, h] > 0)
        scaler = StandardScaler().fit(x[use, h, :])
        keep = scaler.scale_ > 1e-9
        z = scaler.transform(x[:, h, :])[:, keep]
        try:
            penalty = LassoLarsIC(criterion="aic", max_iter=2500).fit(z[use], gap[use, h]).alpha_
        except ValueError:  # LARS can break on a degenerate step in float32; the same fit in float64 does not
            penalty = LassoLarsIC(criterion="aic", max_iter=2500).fit(z[use].astype("float64"), gap[use, h]).alpha_
        out[:, h] = Lasso(alpha=max(penalty, 1e-6), max_iter=5000).fit(z[use], gap[use, h]).predict(z) + centers
    return out


def train_models(dates, rows, prices, weather, weights, truth, train, include_weather):
    """Fit on the training rows and forecast every row. LEAR and LightGBM work on the area hyperbolic sine of prices scaled by
    the median and the median absolute deviation of the calibration window (Lago et al. 2021, section 4.2), and LEAR
    picks its penalty by AIC for each clock hour. XGBoost and NBEATSx keep the price scale, which fitted better on the
    validation period from March to November 2025."""
    scaled, level, back = scaled_prices(prices, weights, truth, prices[rows[train]])
    xs, hists, exog, centers, scales = build_windows(dates, rows, prices, weather, weights, truth, train, include_weather)
    xt, _, _, ct, _ = build_windows(dates, rows, scaled, weather, weights, level, train, include_weather)
    q = weights[rows]
    gap = scaled[rows] - ct[:, None]
    output = {"lear": back(lear(xt, gap, ct, q, train))}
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


def replay(dates, prices, weather, weights, truth, rows, target, include_weather):
    """Re-estimate on the WINDOW delivery days before the target, as the live issuer does, and forecast the target."""
    use = rows[(dates[rows] >= dates[target] - pd.Timedelta(days=WINDOW)) & (dates[rows] <= dates[target])]
    daily, hourly = train_models(dates, use, prices, weather, weights, truth, dates[use] < dates[target], include_weather)
    j = int(np.flatnonzero(use == target)[0])
    return {n: v[j] for n, v in daily.items()}, {n: v[j] for n, v in hourly.items()}, int((dates[use] < dates[target]).sum())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", type=Path, default=Path("delivery_inputs.csv.gz"))
    ap.add_argument("--output", type=Path, default=Path("results"))
    ap.add_argument("--record", type=Path, default=Path("results/price-forecast-2026-12-07.json"),
                    help="The archived prospective forecast for 7 December 2026, published as issued.")
    ap.add_argument("--jobs", type=int, default=1)
    args = ap.parse_args()
    record = json.loads(args.record.read_text())
    dates, prices, weather, weights, truth, coverage = market_days(args.inputs)
    ok = np.isfinite(truth)
    eligible = np.array(
        [
            i
            for i in range(7, len(dates))
            if dates[i] >= pd.Timestamp("2024-02-01") and ok[i - 7 : i].all() and coverage[i] >= 0.90 and ok[i]
        ]
    )
    rows = eligible[(dates[eligible] >= pd.Timestamp(SPLIT)) & (dates[eligible] <= pd.Timestamp(LAST))]
    holdout = np.ones(len(rows), dtype=bool)
    print("Test days", len(rows), flush=True)
    fits = Parallel(n_jobs=args.jobs, verbose=5)(
        delayed(replay)(dates, prices, weather, weights, truth, eligible, t, w) for w in (True, False) for t in rows
    )
    fitted, matched = fits[: len(rows)], fits[len(rows) :]
    predictions = {n: np.array([f[0][n] for f in fitted]) for n in fitted[0][0]}
    hourly_preds = {n: np.array([f[1][n] for f in fitted]) for n in fitted[0][1]}
    ablation = {n: np.array([f[0][n] for f in matched]) for n in matched[0][0]}
    first_window = eligible[dates[eligible] >= dates[rows[0]] - pd.Timedelta(days=WINDOW)]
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
    price_hash = hashlib.sha256(args.inputs.read_bytes()).hexdigest()
    stamp = dt.datetime.now(dt.UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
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
            "trainStart": str(dates[first_window[0]].date()),
            "trainEnd": str((dates[rows[-1]] - pd.Timedelta(days=1)).date()),
            "trainingDays": max(f[2] for f in fitted),
            "window": WINDOW,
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
            "Every model is re-estimated before each test day on up to 728 preceding delivery days (Marcjasz, Serafin and Weron 2018), as the live issuer does. All eligible test days from 1 December 2025 to 5 December 2026 are scored, and each forecast only uses auction curves cleared before its cutoff.",
            "The LEAR adaptation uses one LASSO per delivery hour on the area hyperbolic sine of prices scaled by the median and median absolute deviation of the calibration window, with the penalty chosen by AIC at each re-estimation (Uniejewski, Weron and Ziel 2018; Lago et al. 2021). Inputs are daily curve lags of 1, 2, 3 and 7 days, calendar terms and archived weather. XGBoost and LightGBM are pooled hourly gradient-boosted tree regressors, LightGBM on the same transformed scale. NBEATSx directly uses the upstream Nixtla residual network with an exogenous basis and a seven-day lookback.",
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
            "The settings were chosen on the validation period from March to November 2025, but the test period was public when they were chosen. The forecasts issued with these settings, from delivery on 19 December 2026, are the independent test.",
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
