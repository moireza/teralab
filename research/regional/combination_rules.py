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
