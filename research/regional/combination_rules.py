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
LIVE_VERSION = "regional-v2.0"  # the live tables count releases from this model version only
# Display order, family, architecture and specification for each model.
ARCHITECTURES = {
    "lasso": ("linear", "Sparse regression", "Penalty by AIC · 1 456 days"),
    "xgboost": ("tree", "Boosted trees", "300 trees · depth 5"),
    "lightgbm": ("tree", "Leaf-wise boosting", "150 trees · 15 leaves"),
    "quantile_forest": ("tree", "Bagged trees", "300 trees · P10/P50/P90"),
    "nbeatsx": ("neural", "Residual network", "4 members · early stopping"),
    "epf_mlp": ("neural", "Dense network", "64 units · 4 members"),
    "chronos_bolt": ("transformer", "Pretrained transformer", "Tiny · 1 024 days · NO2 adjustment"),
}

def anchor_range(prices, delivery, newest=2):
    """Range of the eight newest cleared NO2 daily prices. Version 1 saw them through D-2, version 2 through D-1."""
    day = date.fromisoformat(delivery)
    values = [prices[(day-timedelta(days=lag)).isoformat()] for lag in range(newest+7,newest-1,-1)]
    if not all(isfinite(v) for v in values):
        raise ValueError("Incomplete pre-auction NO2 observations")
    return round(max(values)-min(values), 5)

def rule_members(policy, spread):
    state = "high" if spread > policy["thresholdEURMWh"] else "low"
    return state, {"fixed":policy["fixed"], "byRange":policy[state]}

def combine(points, members):
    return round(fmean(points[m] for m in members), 4)
