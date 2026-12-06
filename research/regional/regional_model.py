"""Open, issue-dated five-zone Norwegian mean day-ahead price model."""

import datetime as dt
import os
from pathlib import Path

for key in (
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ[key] = "2"
import numpy as np
import pandas as pd
import torch
from dateutil.easter import easter
from lightgbm import LGBMRegressor
from neuralforecast.models import NBEATSx
from sklearn.linear_model import Lasso
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor

ZONES = ["NO1", "NO2", "NO3", "NO4", "NO5"]
MODEL_IDS = ["lasso", "xgboost", "lightgbm", "nbeatsx"]
MODEL_LABELS = {
    "lasso": "Daily LASSO",
    "xgboost": "XGBoost",
    "lightgbm": "LightGBM",
    "nbeatsx": "NBEATSx",
    "ensemble": "Equal-weight regional ensemble",
}
TRAIN_START = pd.Timestamp("2022-03-01")
TEST_START = pd.Timestamp("2025-12-01")
TEST_END = pd.Timestamp("2026-12-05")
SETTLEMENT_LAG = 21
TRAIN_END = TEST_START - pd.Timedelta(days=SETTLEMENT_LAG)
LOOKBACK = 28
SEED = 171
VERSION = "regional-v1.0"
NO2 = 1


def read_data(regional_file, anchor_file):
    data = (
        pd.read_csv(regional_file, parse_dates=["date"]).set_index("date").sort_index()
    )
    anchor = (
        pd.read_csv(anchor_file, parse_dates=["date"])
        .set_index("date")
        .sort_index()["NO2"]
        .astype(float)
    )
    if (
        data.index.has_duplicates
        or anchor.index.has_duplicates
        or not set(ZONES) <= set(data.columns)
    ):
        raise ValueError("Duplicate source dates or incomplete area schema")
    return data[ZONES].astype(float), anchor


def holidays(day):
    day = day.date()
    e = easter(day.year)
    return float(
        (day.month, day.day) in {(1, 1), (5, 1), (5, 17), (12, 25), (12, 26)}
        or (day - e).days in {-3, -2, 0, 1, 39, 49, 50}
    )


def calendar(days):
    annual = 2 * np.pi * (days.dayofyear.to_numpy() - 1) / 365.2425
    weekday = days.dayofweek.to_numpy()
    return np.column_stack(
        [
            np.sin(annual),
            np.cos(annual),
            np.sin(2 * np.pi * weekday / 7),
            np.cos(2 * np.pi * weekday / 7),
            [holidays(d) for d in days],
        ]
    )


def windows(data, anchor, target_days):
    start = min(
        data.index.min(),
        min(target_days) - pd.Timedelta(days=SETTLEMENT_LAG + LOOKBACK + 2),
    )
    days = pd.date_range(start, max(target_days))
    clocks = calendar(days)
    history = data.reindex(days).to_numpy()
    anch = anchor.reindex(days).to_numpy()
    xx = []
    histories = []
    external = []
    centers = []
    scales = []
    actuals = []
    regional = []
    prev = []
    weekly = []
    dates = []
    for target in target_days:
        i = days.get_loc(target)
        latest = i - SETTLEMENT_LAG
        if latest < LOOKBACK - 1 or i < 9:
            continue
        # Only eSett delivery dates through D-21 and known NO2 prices through D-2 may enter a forecast.
        h = history[latest - LOOKBACK + 1 : latest + 1]
        a = anch[i - 9 : i - 1]
        if not np.isfinite(h).all() or not np.isfinite(a).all():
            continue
        zone_mean = h.mean(axis=0)
        scale = np.maximum(h.std(axis=0), 12)
        m7 = h[-7:].mean(axis=0)
        corr = ((h - zone_mean) * (h[:, NO2] - zone_mean[NO2])[:, None]).mean(axis=0)
        beta = np.clip(corr / (np.var(h[:, NO2]) + 25), 0, 1.25)
        beta[NO2] = 1
        center = m7 + beta * (a[-1] - m7[NO2])
        market = [
            a[-1],
            a[-2],
            a[0],
            a[-7:].mean(),
            a[-7:].std(),
            a[-1] - a[-2],
            a[-1] - a[0],
        ]
        bars = []
        ex = []
        allcal = clocks[latest - LOOKBACK + 1 : i + 1]
        for z in range(5):
            area_id = np.eye(5)[z]
            recent = h[:, z]
            bars.append(
                np.r_[
                    center[z],
                    beta[z],
                    *market,
                    *h[-1],
                    *h[-7:].mean(axis=0),
                    *recent[[-1, -2, -7, -8, -15, -22, -28]],
                    recent[-1] - recent[-8],
                    recent[-1] - recent[-2],
                    recent[-7:].mean(),
                    recent[-14:].mean(),
                    zone_mean[z],
                    scale[z],
                    recent.min(),
                    recent.max(),
                    center[z] - recent[-1],
                    *clocks[i],
                    *np.eye(7)[target.dayofweek],
                ]
            )
            issue = np.r_[
                (a[-1] - m7[NO2]) / max(h[:, NO2].std(), 12),
                beta[z],
                (m7[z] - m7[NO2]) / max(h[:, NO2].std(), 12),
                *area_id,
            ]
            ex.append(
                np.column_stack(
                    [allcal, np.broadcast_to(issue, (len(allcal), len(issue)))]
                )
            )
        xx.append(bars)
        external.append(ex)
        histories.append((h.T - center[:, None]) / scale[:, None])
        centers.append(center)
        scales.append(scale)
        actuals.append(history[i])
        regional.append(h[-1])
        prev.append(history[i - 1])
        weekly.append(history[i - 7])
        dates.append(target)
    arrays = [
        np.asarray(x, dtype="float32")
        for x in (xx, histories, external, centers, scales)
    ]
    return {
        "dates": pd.DatetimeIndex(dates),
        "x": arrays[0],
        "history": arrays[1],
        "exog": arrays[2],
        "center": arrays[3],
        "scale": arrays[4],
        "y": np.array(actuals),
        "settled": np.array(regional),
        "previous": np.array(prev),
        "weekly": np.array(weekly),
    }


def train_network(data, train):
    torch.manual_seed(SEED)
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    x = data["exog"]
    lookback = data["history"].shape[-1]
    mean = x[train].mean(axis=(0, 1, 2), dtype="float64")
    spread = np.maximum(x[train].std(axis=(0, 1, 2), dtype="float64"), 0.1)
    X = torch.tensor(
        ((x - mean) / spread).reshape(-1, LOOKBACK + SETTLEMENT_LAG, x.shape[-1]),
        dtype=torch.float32,
    )
    hist = torch.tensor(data["history"].reshape(-1, lookback, 1))
    resid = (data["y"] - data["center"]) / data["scale"]
    Y = torch.tensor(resid.ravel(), dtype=torch.float32)
    model = NBEATSx(
        h=SETTLEMENT_LAG,
        input_size=lookback,
        futr_exog_list=[f"v{i}" for i in range(x.shape[-1])],
        stack_types=["identity", "exogenous", "identity"],
        n_blocks=[1, 1, 1],
        mlp_units=[[48, 48], [48, 48], [48, 48]],
        dropout_prob_theta=0,
        activation="ReLU",
        scaler_type="identity",
        random_seed=SEED,
    )
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.0008, weight_decay=0.002)
    rng = np.random.default_rng(SEED)
    train_indices = np.flatnonzero(np.repeat(train, 5))

    def run(ix):
        y = hist[ix]
        outputs = model(
            {
                "insample_y": y,
                "insample_mask": torch.ones_like(y),
                "futr_exog": X[ix],
                "hist_exog": None,
                "stat_exog": None,
            }
        )
        return outputs[:, -1, 0]

    model.train()
    for _ in range(22):
        for idx in np.array_split(
            rng.permutation(train_indices), int(np.ceil(len(train_indices) / 128))
        ):
            optimizer.zero_grad()
            cost = torch.abs(run(idx) - Y[idx]).mean()
            cost.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
    model.eval()
    with torch.no_grad():
        raw = np.concatenate(
            [
                run(idx).numpy()
                for idx in np.array_split(
                    np.arange(len(hist)), int(np.ceil(len(hist) / 256))
                )
            ]
        )
    return raw.reshape(-1, 5) * data["scale"] + data["center"]


def predict(data):
    days = data["dates"]
    train = (
        (days >= TRAIN_START) & (days <= TRAIN_END) & np.isfinite(data["y"]).all(axis=1)
    )
    if train.sum() < 300:
        raise ValueError("Insufficient matched calibration history")
    output = {k: np.empty(data["y"].shape) for k in MODEL_IDS[:3]}
    for z in range(5):
        x = data["x"][:, z]
        y = data["y"][train, z] - data["center"][train, z]
        s = StandardScaler().fit(x[train])
        lasso = Lasso(alpha=0.7, max_iter=6000, tol=0.0002).fit(
            s.transform(x[train]), y
        )
        output["lasso"][:, z] = data["center"][:, z] + lasso.predict(s.transform(x))
        xgb = XGBRegressor(
            n_estimators=190,
            max_depth=3,
            learning_rate=0.035,
            min_child_weight=14,
            reg_lambda=12,
            subsample=0.85,
            colsample_bytree=0.85,
            tree_method="hist",
            objective="reg:squarederror",
            random_state=SEED,
            n_jobs=2,
        ).fit(x[train], y)
        output["xgboost"][:, z] = data["center"][:, z] + xgb.predict(x)
        lgb = LGBMRegressor(
            n_estimators=175,
            num_leaves=12,
            min_child_samples=35,
            learning_rate=0.035,
            reg_lambda=10,
            subsample=0.90,
            subsample_freq=1,
            colsample_bytree=0.85,
            random_state=SEED,
            n_jobs=2,
            verbosity=-1,
            force_col_wise=True,
        ).fit(x[train], y)
        output["lightgbm"][:, z] = data["center"][:, z] + lgb.booster_.predict(
            x, num_threads=2
        )
    output["nbeatsx"] = train_network(data, train)
    output["ensemble"] = np.mean([output[k] for k in MODEL_IDS], axis=0)
    return output, train
