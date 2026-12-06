"""Run the frozen historical comparison and export every matched date and decision."""
import argparse
import csv
from collections import defaultdict
from gzip import GzipFile
from io import TextIOWrapper
import json
from pathlib import Path
from statistics import fmean

import numpy as np
import pandas as pd
from regional_model import TEST_START, TEST_END
from regional_study import gain_band
from lab_models import HERE, PROTOCOL, design, file_hash, frozen_data, model_values, predict, versions
from lab_metrics import INCUMBENTS, LAB_MODELS, ZONES, observation, paper_day, summarize

DATA = HERE.parents[1] / "dist/data"
VISIBLE = ("ensemble", *LAB_MODELS)
ALL = (*VISIBLE, *INCUMBENTS[1:], "previousDayMarket")

def export_csv(path, header, lines):
    # Fixed gzip timestamp and no local path in the file header.
    with path.open("wb") as raw, GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as packed:
        with TextIOWrapper(packed, encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(lines)

def run(out):
    out.mkdir(parents=True, exist_ok=True)
    es, an = frozen_data()
    dates = pd.date_range(TEST_START, TEST_END)
    design_matrix = design(es, an, dates)
    cube = predict(es, an, design_matrix)
    with (DATA / "regional-backtest.csv").open() as f:
        published = {(r["date"],r["zone"]): r for r in csv.DictReader(f)}
    expected = {(str(t.date()), area) for t in dates for area in ZONES}
    if set(published) != expected:
        raise ValueError("Historical incumbent and challenger samples differ")
    rows, by_date, monthly = [], defaultdict(dict), defaultdict(list)
    for i, day in enumerate(dates):
        day_s = str(day.date())
        for z, area in enumerate(ZONES):
            old = published[(day_s,area)]
            y = float(es.at[day,area])
            if abs(y - float(old["actual"])) > 1e-6 or abs(design_matrix["center"][i,z]-float(old["availableBaseline"]))>0.0001:
                raise ValueError("Incumbent outcome or cutoff-matched inputs differ")
            forecasts = model_values(cube, i, z)
            parent = {m:old[m] for m in (*INCUMBENTS,"previousDayMarket")}
            r = observation(day_s,area,y,forecasts,parent)
            rows.append(r)
            by_date[day_s][area] = r
            monthly[(day_s[:7],area)].append(r)
    summary = summarize(rows, ALL, VISIBLE)
    for model in VISIBLE:
        daily = np.asarray([fmean(abs(r["points"]["ensemble"]-r["actual"]) - abs(r["points"][model]-r["actual"])
                                  for r in group.values()) for group in by_date.values()])
        summary["overall"][model]["gainCI95"] = gain_band(dates, daily)
    bands = [(m,key,i) for m in ("quantile_forest","chronos_bolt") for key,i in (("p10",0),("p90",2))]
    csv_path = out / "model-lab-backtest.csv.gz"
    export_csv(csv_path,["delivery","zone","actual",*ALL,*[m+"_"+key for m,key,_ in bands]],
               ([r["date"],r["zone"],r["actual"],*[r["points"][m] for m in ALL],
                 *[r["bands"][m][i] for m,_,i in bands]] for r in rows))
    paper_models = (*VISIBLE,"fixedNO1","fixedNO2","flat")
    paper_fields = ("shareNO1","flat","energyCost","movedMWh","gross","net")
    export_csv(out/"model-lab-procurement.csv.gz",["delivery","policy",*paper_fields],
               ([d,m,*[round(p[k],6) for k in paper_fields]] for d,group in by_date.items()
                for m in paper_models for p in [paper_day(group,m)]))
    months = sorted({month for month,_ in monthly})
    panel = {"months": months, "daysPerMonth":[len(monthly[(mo,ZONES[0])]) for mo in months],
             "models": {m: {"label": PROTOCOL["modelLabels"][m],
                            "mae": [[round(fmean(abs(r["points"][m]-r["actual"]) for r in monthly[(mo,z)]),4)
                                     for z in ZONES] for mo in months]} for m in VISIBLE}}
    (out/"model-lab-months.json").write_text(json.dumps(panel, indent=2, allow_nan=False)+"\n")
    study = {"type":"retrospective_fixed_weight_replay","version":PROTOCOL["version"],"dates":PROTOCOL["window"],
             "protocolSha256":file_hash(HERE/"lab_protocol.json"),"versions":versions(),"trainingInputSha256":{
                 n:file_hash(HERE/n) for n in ("regional-daily.csv","no2-anchor.csv")},
             "sourceLedgers":{"incumbent":file_hash(DATA/"regional-backtest.csv"),"challengers":file_hash(csv_path)},
             "modelNames":PROTOCOL["modelLabels"], **summary}
    (out/"model-lab-study.json").write_text(json.dumps(study,indent=2,allow_nan=False)+"\n")
    print("Historical paired dates",summary["days"],"area-days",summary["areaDays"])
    for name in VISIBLE: print(name,summary["overall"][name],summary["paper"][name])

if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=DATA)
    run(parser.parse_args().out)
