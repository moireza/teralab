"""Common matched-day scoring and a physically constrained paper procurement rule."""
from collections import defaultdict
from math import isfinite, sqrt
from statistics import fmean

ZONES = ("NO1", "NO2", "NO3", "NO4", "NO5")
LAB_MODELS = ("epf_mlp", "quantile_forest", "chronos_bolt")
INCUMBENTS = ("ensemble","lasso","xgboost","lightgbm","nbeatsx","availableBaseline")
TOL = 1e-8
ROUTING_COST = 1.0

def allocation(no1, no2):
    """Share of a 1 MWh job assigned to NO1. The remainder runs in NO2."""
    if abs(no1 - no2) <= TOL:
        return 0.5
    return 1.0 if no1 < no2 else 0.0

def count_outcomes(margins):
    wins = sum(x > TOL for x in margins)
    losses = sum(x < -TOL for x in margins)
    return {"wins": wins, "losses": losses, "ties": len(margins) - wins - losses,
            "winRate": round(wins / len(margins), 6) if margins else None}

def point_metrics(rows, name, benchmark="ensemble"):
    signed = [r["points"][name] - r["actual"] for r in rows]
    errors = [abs(x) for x in signed]
    gains = [abs(r["points"][benchmark] - r["actual"]) - e for r, e in zip(rows, errors, strict=True)]
    result = {"areaDays": len(rows), **count_outcomes(gains)}
    if not rows:
        return dict(result, mae=None, rmse=None, bias=None, gain=None)
    result.update(mae=round(fmean(errors), 5), rmse=round(sqrt(fmean(x*x for x in signed)), 5),
                  bias=round(fmean(signed), 5), gain=round(fmean(gains), 5))
    if name in rows[0]["bands"]:
        covered, widths, pinball = [], [], []
        for r in rows:
            lo, med, hi = r["bands"][name]
            if not lo <= med <= hi:
                raise ValueError("Invalid quantiles")
            y = r["actual"]
            covered.append(lo <= y <= hi)
            widths.append(hi - lo)
            for q, value in zip((0.1, 0.5, 0.9), (lo, med, hi), strict=True):
                err = y - value
                pinball.append(max(q*err, (q-1)*err))
        result["interval"] = {"coverage80": round(fmean(covered), 6), "meanWidth": round(fmean(widths), 5),
                              "meanPinball": round(fmean(pinball), 5)}
    return result

def paper_day(rows, name):
    a, b = rows["NO1"], rows["NO2"]
    if name == "flat":
        share = 0.5
    elif name == "fixedNO1":
        share = 1.0
    elif name == "fixedNO2":
        share = 0.0
    else:
        share = allocation(a["points"][name], b["points"][name])
    flat = (a["actual"] + b["actual"]) / 2
    cost = share*a["actual"] + (1-share)*b["actual"]
    moved = abs(share - 0.5)
    return {"shareNO1": share, "flat": flat, "energyCost": cost, "movedMWh": moved,
            "gross": flat - cost, "net": flat - cost - ROUTING_COST*moved}

def summarize(rows, ids, paper_ids):
    by_day = defaultdict(dict)
    by_zone = defaultdict(list)
    for r in rows:
        area = r["zone"]
        if area in by_day[r["date"]] or not isfinite(r["actual"]) or not all(isfinite(r["points"][m]) for m in ids):
            raise ValueError("Duplicate or non-finite paired observation")
        by_day[r["date"]][area] = r
        by_zone[area].append(r)
    if any(set(zones) != set(ZONES) for zones in by_day.values()):
        raise ValueError("Incomplete geographic comparison")
    paper = {}
    for m in (*paper_ids, "fixedNO1", "fixedNO2", "flat"):
        decisions = [paper_day(by_day[d], m) for d in sorted(by_day)]
        net = [p["net"] for p in decisions]
        paper[m] = {"days": len(net), **count_outcomes(net),
                    "grossEUR": round(sum(p["gross"] for p in decisions), 4),
                    "netEUR": round(sum(net), 4), "netPerMWh": round(fmean(net), 5) if net else None,
                    "movedMWh": sum(p["movedMWh"] for p in decisions),
                    "flatBillEUR": round(sum(p["flat"] for p in decisions), 4)}
    market = [r for r in rows if "previousDayMarket" in r["points"]]
    return {"days": len(by_day), "areaDays": len(rows),
            "againstPreviousDay": {m: point_metrics(market,m,"previousDayMarket") for m in (*paper_ids,"previousDayMarket")},
            "overall": {m: point_metrics(rows, m) for m in ids},
            "zones": {z: {m: point_metrics(by_zone[z], m) for m in ids} for z in ZONES}, "paper": paper}

def observation(day, area, actual, predictions, parent):
    points = {name: round(float(value), 4) for name, value in parent.items()}
    points.update({name: q["p50"] for name, q in predictions.items()})
    bands = {name: [q["p10"], q["p50"], q["p90"]] for name, q in predictions.items() if "p10" in q}
    return {"date": day, "zone": area, "actual": actual, "points": points, "bands": bands}
