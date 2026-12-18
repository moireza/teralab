"""Select means on the first period only, embargo three weeks and evaluate locked rules."""
import csv
from datetime import date, timedelta
import gzip
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from combination_rules import CORE, LABELS, MODELS, ZONES, anchor_range, combine
from lab_metrics import paper_day, summarize

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT/"dist/data"
DISCOVERY_END, TEST_START = "2026-05-10", "2026-06-01"
assert (date.fromisoformat(TEST_START)-date.fromisoformat(DISCOVERY_END)).days == 22
ANCHOR = DATA/"spot-daily.csv"
NEWEST = 1  # version 2 sees the NO2 auction through the day before delivery
ALL_SUBSETS = [group for k in range(1,8) for group in combinations(sorted(MODELS),k)]

def write_data(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)+"\n")

def prepare():
    ledger = DATA/"model-lab-backtest.csv.gz"
    with gzip.open(ledger,"rt") as f:
        rows = list(csv.DictReader(f))
    by_key = {(r["delivery"],r["zone"]):r for r in rows}
    days = sorted({day for day,_ in by_key})
    expected = [(d,z) for d in days for z in ZONES]
    if len(rows)!=len(expected) or set(by_key)!=set(expected) or len(days)!=370:
        raise ValueError("Incomplete paired seven-model study")
    if any(date.fromisoformat(b)-date.fromisoformat(a)!=timedelta(days=1) for a,b in zip(days,days[1:])):
        raise ValueError("Missing delivery date")
    def field(name):
        result = np.array([[float(by_key[d,z][name]) for z in ZONES] for d in days])
        if not np.isfinite(result).all():
            raise ValueError(name)
        return result
    fields = {m:field(m) for m in (*MODELS,"ensemble","previousDayMarket","availableBaseline","actual")}
    with ANCHOR.open() as f:
        prices = {r["delivery_date_oslo"]:float(r["mean_eur_mwh"]) for r in csv.DictReader(f)}
    ranges = np.array([anchor_range(prices,d,NEWEST) for d in days])
    return days, fields, ranges

def choose(errors, mask, candidates=ALL_SUBSETS):
    # The tie-break is deterministic: fewer components, then lexical identifiers.
    return min(candidates,key=lambda g:(float(errors[g][mask].mean()),len(g),g))

def paired(gains):
    daily = gains.mean(axis=1)
    rng = np.random.default_rng(171)
    blocks = np.lib.stride_tricks.sliding_window_view(daily, 7)
    draw = rng.integers(0,len(blocks),size=(2500,(len(daily)+6)//7))
    samples = blocks[draw].reshape(2500,-1)[:, :len(daily)].mean(axis=1)
    return {"gain":round(float(daily.mean()),5),
            "interval95":[round(float(v),5) for v in np.quantile(samples,[.025,.975])]}

def measures(pred, y, benchmark):
    error = np.abs(pred-y)
    diff = np.abs(benchmark-y)-error
    return {"mae":round(float(error.mean()),5), "wins":int((diff>1e-8).sum()),
            "losses":int((diff< -1e-8).sum()), "ties":int((np.abs(diff)<=1e-8).sum()),
            "areaDays":int(y.size), "zones":{z:round(float(error[:,j].mean()),5) for j,z in enumerate(ZONES)}}

def run():
    days, fields, ranges = prepare()
    dates = np.array(days)
    dev, test = dates<=DISCOVERY_END, dates>=TEST_START
    y, old = fields["actual"], fields["ensemble"]
    input_rows=[{m:float(fields[m][i,j]) for m in MODELS} for i in range(len(days)) for j in range(len(ZONES))]
    values = {g:np.array([combine(row,g) for row in input_rows]).reshape(y.shape) for g in ALL_SUBSETS}
    errors = {g:np.abs(v-y) for g,v in values.items()}
    fixed = choose(errors, dev)
    threshold = float(np.median(ranges[dev]))
    high = ranges>threshold
    low_group, high_group = choose(errors,dev&~high), choose(errors,dev&high)
    best_size = {k:choose(errors,dev,[g for g in ALL_SUBSETS if len(g)==k]) for k in range(1,8)}
    policy = {"version":"norway-seven-v2","newestSignalLag":NEWEST,"selectionStart":days[0],"selectionEnd":DISCOVERY_END,
              "firstTest":TEST_START,"embargoDays":21,"selection":"Minimum pooled MAE over five equally weighted areas",
              "weights":"Equal within each selected subset", "fixed":list(fixed), "low":list(low_group),"high":list(high_group),
              "signal":"The range of eight daily NO2 auction prices from D-8 through D-1. High is strictly above the selection-period median.",
              "thresholdEURMWh":threshold, "candidates":127}
    policy_path = DATA/"combination-policy-v2.json"
    if policy_path.exists() and json.loads(policy_path.read_bytes())!=policy:
        raise ValueError("The published selection rule is immutable. A different specification needs a new version.")
    if not policy_path.exists():
        write_data(policy_path,policy)
    fields.update(fixed=values[fixed],byRange=np.where(high[:,None],values[high_group],values[low_group]))
    tested = (*MODELS,"ensemble","previousDayMarket","availableBaseline","fixed","byRange")
    windows = {"all":np.ones(len(days),dtype=bool),"selection":dev,"test":test}
    summary = {}
    for name,mask in windows.items():
        ds = dates[mask]
        summary[name]={"from":str(ds[0]),"through":str(ds[-1]),"days":int(mask.sum()),
                       "highDays":int((mask&high).sum()),"areaDays":int(y[mask].size),
                       "models":{m:measures(fields[m][mask],y[mask],fields["previousDayMarket"][mask]) for m in tested
                                 if name!="all" or m not in ("fixed","byRange")}}
    contrasts = {}
    for title,mask,a,b in [("originalVsLassoFull",windows["all"],"ensemble","lasso"),
                            ("originalVsLassoTest",test,"ensemble","lasso"),
                            ("fixedVsOriginal",test,"fixed","ensemble"),("fixedVsLasso",test,"fixed","lasso"),
                            ("byRangeVsOriginal",test,"byRange","ensemble"),
                            ("fixedVsSelectedSingle",test,"fixed",best_size[1][0])]:
        contrasts[title] = {"model":a,"reference":b,
                            **paired(np.abs(fields[b][mask]-y[mask])-np.abs(fields[a][mask]-y[mask]))}
    candidates = DATA/"combination-subsets.csv"
    with candidates.open("w",newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["models","count","selection_mae","later_mae","selected_within_size","selected_overall"])
        for g in ALL_SUBSETS:
            writer.writerow(["+".join(g),len(g),round(float(errors[g][dev].mean()),6),
                             round(float(errors[g][test].mean()),6),int(g==best_size[len(g)]),int(g==fixed)])
    with (DATA/"combination-test-decisions.csv").open("w",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(["delivery","area","no2_range_d9_d2","state","actual",*tested])
        for i in np.flatnonzero(test):
            for j,z in enumerate(ZONES):
                writer.writerow([days[i],z,ranges[i],"high" if high[i] else "low",y[i,j],*[fields[m][i,j] for m in tested]])
    component_forecasts=np.array([fields[m] for m in CORE])
    mixed=(component_forecasts.min(axis=0)<y)&(y<component_forecasts.max(axis=0))
    summary["whyAverage"]={"straddledAreaDays":int(mixed.sum()),"areaDays":int(y.size),
                           "meanComponentMAE":round(float(np.abs(component_forecasts-y).mean()),5)}
    months=sorted({d[:7] for d in days})
    month_masks=[np.array([d.startswith(m) for d in days]) for m in months]
    write_data(DATA/"individual-months.json",{"months":months,"daysPerMonth":[int(mask.sum()) for mask in month_masks],
               "models":{m:{"label":LABELS[m],"mae":[np.abs(fields[m][mask]-y[mask]).mean(axis=0).round(4).tolist()
                                                     for mask in month_masks]} for m in MODELS}})
    matched=[]
    with (DATA/"individual-procurement.csv").open("w",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(["delivery","policy","share_NO1","gross_saving_EUR","net_saving_EUR"])
        for i,day in enumerate(days):
            group={z:{"date":day,"zone":z,"actual":float(y[i,j]),
                      "points":{m:float(fields[m][i,j]) for m in (*MODELS,"ensemble","previousDayMarket")},"bands":{}}
                   for j,z in enumerate(ZONES)}
            matched.extend(group.values())
            for m in (*MODELS,"fixedNO1","fixedNO2","flat"):
                p=paper_day(group,m)
                writer.writerow([day,m,p["shareNO1"],round(p["gross"],6),round(p["net"],6)])
    summary["paper"]=summarize(matched,MODELS,MODELS)["paper"]
    summary.update(policy=policy, comparisons=contrasts, models=LABELS,
                   policySha256=sha256(policy_path.read_bytes()).hexdigest(),
                   regimeInputSha256=sha256(ANCHOR.read_bytes()).hexdigest(),
                   forecastDataSha256=sha256((DATA/"model-lab-backtest.csv.gz").read_bytes()).hexdigest(),
                   bySize=[{"size":k,"members":list(g),"selectionMAE":round(float(errors[g][dev].mean()),5),
                            "testMAE":round(float(errors[g][test].mean()),5)} for k,g in best_size.items()])
    write_data(DATA/"model-combinations.json",summary)
    print("Development",int(dev.sum()),"test",int(test.sum()),"candidate sets",len(ALL_SUBSETS),
          "selected",fixed,"threshold",threshold,"late fixed",summary["test"]["models"]["fixed"]["mae"])

if __name__ == "__main__":
    run()
