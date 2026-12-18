"""Five-area daily price models, re-estimated at every issue on a rolling window.

Version 2 follows the best practice in Lago, Marcjasz, De Schutter and Weron (2021): daily recalibration, an area
hyperbolic sine transform and settings chosen on a validation year before the test period. Version 1 was fitted once
on data through November 2025, saw area prices 21 days old and worked in EUR/MWh, which gave negative NO4 forecasts
that the market never had. MODEL-LAB.md lists the source of every setting.
"""

import os

for key in (
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ.setdefault(key, "2")
import numpy as np
import pandas as pd
import torch
from dateutil.easter import easter
from lightgbm import LGBMRegressor
from neuralforecast.models import NBEATSx
from sklearn.linear_model import Lasso, LassoLarsIC
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor

from combination_rules import LIVE_VERSION

ZONES = ["NO1", "NO2", "NO3", "NO4", "NO5"]
MODEL_IDS = ["lasso", "xgboost", "lightgbm", "nbeatsx"]
MODEL_LABELS = {
    "lasso": "Daily LASSO",
    "xgboost": "XGBoost",
    "lightgbm": "LightGBM",
    "nbeatsx": "NBEATSx",
    "ensemble": "Equal-weight regional ensemble",
}
VERSION = LIVE_VERSION
VALIDATION = (pd.Timestamp("2024-12-01"), pd.Timestamp("2025-11-30"))  # every setting below was chosen on this year
TEST_START = pd.Timestamp("2025-12-01")
TEST_END = pd.Timestamp("2026-12-05")
SETTLEMENT_LAG = 3  # days from the newest local price that is public at issue to delivery
ANCHOR_LAG = 1  # the NO2 auction for the day before delivery has cleared when the issue window opens
LOOKBACK = 56  # days of local prices in the network and in the receipt
WINDOW = 1456  # calibration days: the longest window in Lago et al.
SEED = 171
THREADS = 2
ANCHOR = ["mean", "min", "max"]
XGBOOST = dict(n_estimators=300, max_depth=5, learning_rate=0.03, min_child_weight=5, reg_lambda=10, subsample=0.8,
               colsample_bytree=0.5, tree_method="hist", objective="reg:squarederror", random_state=SEED)
LIGHTGBM = dict(n_estimators=150, num_leaves=15, learning_rate=0.03, min_child_samples=20, reg_lambda=10, subsample=0.8,
                subsample_freq=1, colsample_bytree=0.5, random_state=SEED, verbosity=-1, force_col_wise=True)
NETWORK = dict(units=128, rate=0.001, batch=256, decay=1e-5, steps=2000, check=50, patience=10, members=4)


def day(count):
    return pd.Timedelta(days=count)


def read_data(daily, spot):
    """(five area prices, NO2 auction mean, minimum and maximum), one row per delivery day."""
    prices = pd.read_csv(daily, parse_dates=["date"]).set_index("date").sort_index()
    anchor = pd.read_csv(spot, parse_dates=["delivery_date_oslo"]).set_index("delivery_date_oslo").sort_index()
    anchor = anchor.rename(columns={f"{name}_eur_mwh": name for name in ANCHOR})
    if prices.index.has_duplicates or anchor.index.has_duplicates or not set(ZONES) <= set(prices.columns):
        raise ValueError("Duplicate source dates or incomplete area schema")
    return prices[ZONES].astype(float), anchor[ANCHOR].astype(float)


def cut(prices, anchor, target):
    """Only what is public when the forecast for target is issued."""
    return prices.loc[: target - day(SETTLEMENT_LAG)], anchor.loc[: target - day(ANCHOR_LAG)]


def holiday(date):
    date = date.date()
    return float(
        (date.month, date.day) in {(1, 1), (5, 1), (5, 17), (12, 25), (12, 26)}
        or (date - easter(date.year)).days in {-3, -2, 0, 1, 39, 49, 50}
    )


def calendar(days):
    annual = 2 * np.pi * (days.dayofyear.to_numpy() - 1) / 365.2425
    return np.column_stack([np.sin(annual), np.cos(annual), np.eye(7)[days.dayofweek], [holiday(d) for d in days]])


def design(prices, anchor, target):
    """Regressors for the calibration days and the target, on the area hyperbolic sine scale.

    Every level is measured from the newest local price known at issue (base), so a forecast is a change from today's
    price level. Each row uses only what was public when its own day would have been issued.
    """
    prices, anchor = cut(prices, anchor, target)
    days = pd.date_range(max(prices.index[0], target - day(WINDOW + SETTLEMENT_LAG - 1)), target)
    span = pd.date_range(prices.index[0], target)
    local, market = np.arcsinh(prices.reindex(span)), np.arcsinh(anchor.reindex(pd.date_range(anchor.index[0], target)))
    auction = market["mean"]
    x, base = [], []
    for zone in ZONES:
        own = local[zone]
        latest = own.shift(SETTLEMENT_LAG)
        levels = {f"own{k}": own.shift(k) for k in (4, 5, 6, 7, 8, 9, 10, 14, 21, 28)}
        levels |= {f"no2_{k}": auction.shift(k).reindex(span) for k in (1, 2, 3, 4, 7, 8)}
        levels |= {f"no2_{name}": market[name].shift(1).reindex(span) for name in ("min", "max")}
        levels |= {f"{other}_{k}": local[other].shift(k) for other in ZONES if other != zone for k in (3, 7)}
        levels |= {f"mean{k}": latest.rolling(k).mean() for k in (7, 28)}
        levels["no2_mean7"] = auction.shift(1).rolling(7).mean().reindex(span)
        table = pd.DataFrame(levels).sub(latest, axis=0)
        table["level"] = latest
        table["spread28"] = latest.rolling(28).std()
        table["no2_move"] = levels["no2_1"] - levels["no2_3"]
        x.append(np.column_stack([table.reindex(days).to_numpy(), calendar(days)]))
        base.append(latest.reindex(days).to_numpy())
    x, base = np.stack(x, axis=1), np.column_stack(base)
    y = local.reindex(days).to_numpy() - base
    train = np.isfinite(x).all(axis=(1, 2)) & np.isfinite(y).all(axis=1)
    if not np.isfinite(x[-1]).all():
        raise ValueError(f"An input price is missing for {target.date()}")
    if train[-1] or train.sum() < 300:
        raise ValueError("The target price is present or the calibration history is too short")
    return {"days": days, "x": x, "y": y, "base": base, "train": train, "prices": prices, "anchor": anchor}


def lasso(x, y, now):
    """LASSO with the penalty chosen by AIC at every fit (Lago et al., section 4.2.2)."""
    scale = StandardScaler().fit(x)
    penalty = LassoLarsIC(criterion="aic", max_iter=2500).fit(scale.transform(x), y).alpha_
    return Lasso(alpha=max(penalty, 1e-6), max_iter=5000).fit(scale.transform(x), y).predict(scale.transform(now))[0]


def network_windows(data):
    """Past local changes and known future inputs for one pooled network. The delivery day has no NO2 price yet,
    so it repeats the price of the day before."""
    span = pd.date_range(data["prices"].index[0], data["days"][-1])
    local = np.arcsinh(data["prices"].reindex(span)).to_numpy()
    auction = np.arcsinh(data["anchor"]["mean"].reindex(span)).to_numpy()
    clocks, lag = calendar(span), SETTLEMENT_LAG
    past, known, level, spread, future, used = [], [], [], [], [], []
    for i in range(span.get_loc(data["days"][0]), len(span)):
        first = i - lag - LOOKBACK + 1
        if first < 0:
            continue
        h = local[first : i - lag + 1]
        a = np.r_[auction[first:i], auction[i - 1]]
        if not np.isfinite(h).all() or not np.isfinite(a).all():
            continue
        scale = np.maximum(h.std(axis=0), 0.1)
        past.append(((h - h[-1]) / scale).T)
        known.append([np.column_stack([clocks[first : i + 1], (a - a[-1 - lag]) / scale[z], np.tile(np.eye(5)[z], (len(a), 1))])
                      for z in range(5)])
        level.append(h[-1])
        spread.append(scale)
        future.append(((local[i - lag + 1 : i + 1] - h[-1]) / scale).T)
        used.append(span[i])
    if used[-1] != data["days"][-1]:
        raise ValueError("The network window is incomplete")
    to = lambda v: torch.tensor(np.array(v), dtype=torch.float32)
    return to(past), to(known), np.array(level), np.array(spread), to(future)


def network(data):
    """Mean of four NBEATSx members, each stopped early on the newest fifth of the calibration days
    (Olivares et al. 2023, sections 4.3.3 to 4.3.5)."""
    past, known, level, spread, future = network_windows(data)
    torch.set_num_threads(THREADS)
    torch.use_deterministic_algorithms(True)
    train = np.flatnonzero(torch.isfinite(future).all(dim=2).all(dim=1).numpy())
    held = train[-len(train) // 5 :]
    fitted = train[: -len(held)]
    mean, sd = known[train].mean(dim=(0, 1, 2)), known[train].std(dim=(0, 1, 2)).clamp(min=0.05)
    known = (known - mean) / sd
    flat = lambda t, rows: t[rows].flatten(0, 1)
    val = [flat(t, held) for t in (past, known, future)]
    pool = [flat(t, fitted) for t in (past, known, future)]
    result = []
    for member in range(NETWORK["members"]):
        torch.manual_seed(SEED + member)
        rng = np.random.default_rng(SEED + member)
        model = NBEATSx(
            h=SETTLEMENT_LAG, input_size=LOOKBACK, futr_exog_list=[f"v{i}" for i in range(known.shape[-1])],
            stack_types=["identity", "exogenous", "identity"], n_blocks=[1, 1, 1], mlp_units=[[NETWORK["units"]] * 2] * 3,
            dropout_prob_theta=0, activation="ReLU", scaler_type="identity", random_seed=SEED + member)

        def run(h, x):
            return model({"insample_y": h[..., None], "insample_mask": torch.ones_like(h)[..., None], "futr_exog": x,
                          "hist_exog": None, "stat_exog": None})[..., 0]

        adam = torch.optim.Adam(model.parameters(), lr=NETWORK["rate"], weight_decay=NETWORK["decay"])
        decay = torch.optim.lr_scheduler.StepLR(adam, NETWORK["steps"] // 3, 0.5)
        best, weights, waited = np.inf, None, 0
        for step in range(1, NETWORK["steps"] + 1):
            rows = torch.as_tensor(rng.choice(len(pool[0]), NETWORK["batch"]))
            adam.zero_grad()
            loss = (run(pool[0][rows], pool[1][rows]) - pool[2][rows]).abs().mean()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            adam.step()
            decay.step()
            if step % NETWORK["check"] == 0:
                with torch.no_grad():
                    error = (run(val[0], val[1])[:, -1] - val[2][:, -1]).abs().mean().item()
                waited += 1
                if error < best - 1e-5:
                    best, waited = error, 0
                    weights = {k: v.clone() for k, v in model.state_dict().items()}
                if waited >= NETWORK["patience"]:
                    break
        model.load_state_dict(weights)
        with torch.no_grad():
            result.append(run(past[-1], known[-1])[:, -1].numpy())
    return np.mean(result, axis=0) * spread[-1] + level[-1]


def predict(prices, anchor, target):
    """{model: five area prices} for one delivery day."""
    data = design(prices, anchor, target)
    train, base = data["train"], data["base"][-1]
    output = {name: np.empty(5) for name in MODEL_IDS}
    for z in range(5):
        x, y, now = data["x"][train, z], data["y"][train, z], data["x"][-1:, z]
        output["lasso"][z] = base[z] + lasso(x, y, now)
        output["xgboost"][z] = base[z] + XGBRegressor(**XGBOOST, n_jobs=THREADS).fit(x, y).predict(now)[0]
        tree = LGBMRegressor(**LIGHTGBM, n_jobs=THREADS).fit(x, y)
        output["lightgbm"][z] = base[z] + tree.booster_.predict(now, num_threads=THREADS)[0]
    output["nbeatsx"] = network(data)
    output = {name: np.sinh(value) for name, value in output.items()}
    if not all(np.isfinite(v).all() for v in output.values()):
        raise ValueError("Non-finite regional forecast")
    output["ensemble"] = np.mean([output[name] for name in MODEL_IDS], axis=0)
    return output, data
