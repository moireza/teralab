"""Common pre-auction inputs and arithmetic for the seven-model comparison."""
from datetime import date, timedelta
from math import isfinite
from statistics import fmean

CORE = ("lasso", "xgboost", "lightgbm", "nbeatsx")
EXTRA = ("quantile_forest", "chronos_bolt", "epf_mlp")
MODELS = CORE + EXTRA
LABELS = {"lasso":"LASSO", "xgboost":"XGBoost", "lightgbm":"LightGBM", "nbeatsx":"NBEATSx",
          "quantile_forest":"Quantile forest", "chronos_bolt":"Anchored Chronos-Bolt", "epf_mlp":"Nordic MLP"}
ZONES = ("NO1","NO2","NO3","NO4","NO5")
# Display order, family, architecture and specification for each model.
ARCHITECTURES = {
    "lasso": ("linear", "Sparse regression", "L1 penalty · α = 0.7"),
    "xgboost": ("tree", "Boosted trees", "190 trees · depth 3"),
    "lightgbm": ("tree", "Leaf-wise boosting", "175 trees · 12 leaves"),
    "quantile_forest": ("tree", "Bagged trees", "128 trees · P10/P50/P90"),
    "nbeatsx": ("neural", "Residual network", "3 stacks · exogenous inputs"),
    "epf_mlp": ("neural", "Dense network", "48 / 24 ReLU units"),
    "chronos_bolt": ("transformer", "Pretrained transformer", "Tiny · NO2 adjustment"),
}

def anchor_range(prices, delivery):
    day = date.fromisoformat(delivery)
    values = [prices[(day-timedelta(days=lag)).isoformat()] for lag in range(9,1,-1)]
    if not all(isfinite(v) for v in values):
        raise ValueError("Incomplete pre-auction NO2 observations")
    return round(max(values)-min(values), 5)

def rule_members(policy, spread):
    state = "high" if spread > policy["thresholdEURMWh"] else "low"
    return state, {"fixed":policy["fixed"], "byRange":policy[state]}

def combine(points, members):
    return round(fmean(points[m] for m in members), 4)
