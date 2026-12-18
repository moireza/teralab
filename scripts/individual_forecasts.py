"""Join separately issued point forecasts without changing their times or source records."""
import csv
from datetime import datetime, timezone
import json
from statistics import fmean
import sys

from ui import DATA, ROOT, ZONES, day, e, href, linkrow, snum, table
from workspace import oslo_time
sys.path.insert(0,str(ROOT))
from research.regional.combination_rules import CORE, EXTRA, LABELS, MODELS
from research.regional.combination_ledger import archive
from research.regional.lab_metrics import allocation
from research.regional.combination_ledger import POLICY
from research.regional.combination_rules import LIVE_VERSION

LIVE_RESULTS = "/forecasts/model-portfolios/#live-results"

def live_standing(tracker):
    days = tracker["settledDays"]
    if not tracker["leaders"]:
        minimum = tracker["minimumDaysForLeader"]
        return "Løpende modellnøyaktighet", f"{days} av {minimum} sammenlignede leveringsdøgn som trengs for å utpeke en leder."
    labels = ", ".join(LABELS[m] for m in tracker["leaders"])
    lowest = tracker["accuracy"][tracker["leaders"][0]]["mae"]
    title = "Lavest løpende feil" if len(tracker["leaders"]) == 1 else "Delt lavest løpende feil"
    return f"{title} · {labels}", f"{snum(lowest,2)} EUR/MWh gjennomsnittlig absoluttfeil over {days} sammenlignede leveringsdøgn."

def save(name,value):
    (DATA/name).write_text(json.dumps(value,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n")

def attach_individuals(regional, lab):
    additional={r["target"]:r for r in lab["records"]}
    members=[]
    with (DATA/"individual-price-forecasts.csv").open("w",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(["delivery","area","model","issued_at","auction_cutoff","forecast_EUR_MWh",
                         "settlement_EUR_MWh","absolute_error_EUR_MWh","issue_sha256","issue_path"])
        for rec in regional["records"]:
            target=rec["target"]
            extra=additional.get(target)
            grid={}
            for z,source in rec["zones"].items():
                points={m:source["models"][m] for m in CORE}
                if extra:
                    points.update({m:extra["zones"][z][m]["p50"] for m in EXTRA})
                grid[z]=points
                for m,value in points.items():
                    first=m in CORE
                    issued=rec["issuedAt"] if first else extra["origin"]
                    sha=rec["sha256"] if first else extra["sha256"]
                    path=rec["forecastPath"] if first else extra["forecastPath"]
                    actual=source["actual"] if first else extra["actuals"].get(z)
                    writer.writerow([target,z,m,issued,rec["cutoff"],value,actual,
                                     round(abs(value-actual),5) if actual is not None else None,sha,path])
            rec["individuals"]=grid
            rec["additional"]=extra
            members.append({"target":target,"version":rec["version"],"zones":grid,"originalIssuedAt":rec["issuedAt"],"originalPath":rec["forecastPath"],
                            "originalSha256":rec["sha256"],"additionalIssuedAt":extra["origin"] if extra else None,
                            "additionalPath":extra["forecastPath"] if extra else None,
                            "additionalSha256":extra["sha256"] if extra else None,"cutoff":rec["cutoff"],
                            "actuals":extra["actuals"] if extra else {},"complete":bool(extra),
                            "paperShareNO1":{m:allocation(grid["NO1"][m],grid["NO2"][m]) for m in grid["NO1"]}})
    settled=lab["settledDays"]
    minimum=lab["leaderMinimumDays"]
    rankings=sorted(MODELS,key=lambda m:(lab["overall"][m]["mae"],m)) if settled else []
    leaders=[m for m in rankings if lab["overall"][m]["mae"]==lab["overall"][rankings[0]]["mae"]] if settled>=minimum else []
    info={"unit":"EUR/MWh","modelLabels":LABELS,"zoneOrder":list(ZONES),"records":members,
          "completeDays":lab["issuedDays"],"settledDays":settled,"areaDays":lab["areaDays"],"leaders":leaders,
          "minimumDaysForLeader":minimum,"missedAfterCutoff":lab["missingAfterCutoff"],
          "accuracy":{m:{"mae":lab["overall"][m]["mae"],"areaDays":lab["overall"][m]["areaDays"]} for m in MODELS},
          "againstPreviousDay":{m:lab["againstPreviousDay"][m] for m in MODELS},
          "byArea":{z:{m:lab["zones"][z][m]["mae"] for m in MODELS} for z in ZONES}}
    regional["individualTracker"]=info
    regional["liveBenchmarkMaeByArea"] = {z: lab["zones"][z]["availableBaseline"]["mae"] for z in ZONES}
    save("individual-price-scorecard.json",info)
    combinations=archive(DATA)
    scored=[r for r in combinations if r["scoredAt"] and r["policyPath"]=="/data/"+POLICY[LIVE_VERSION]]
    issued={r["target"] for r in combinations}
    now=datetime.now(timezone.utc)
    missed={r["target"] for r in regional["records"] if r["target"]>="2026-12-08" and r["target"] not in issued
            and datetime.fromisoformat(r["cutoff"])<=now}
    combined={"records":combinations,"settledDays":len(scored),"issuedDays":len(combinations),"models":{},
              "missedAfterCutoff":sorted(missed|set(lab["missingAfterCutoff"]))}
    for rule in ("fixed","byRange"):
        gains=[]
        errors=[]
        for r in scored:
            matched=next(v for v in regional["records"] if v["target"]==r["target"])
            for z in ZONES:
                err=abs(r["zones"][z][rule]-r["actuals"][z])
                errors.append(err)
                gains.append(abs(matched["zones"][z]["forecast"]-r["actuals"][z])-err)
        combined["models"][rule]={"areaDays":len(errors),"mae":round(fmean(errors),5) if errors else None,
                                  "winsVsOriginal":sum(g>1e-8 for g in gains),"ties":sum(abs(g)<=1e-8 for g in gains)}
    save("combination-scorecard.json",combined)
    return info,combined

def point_table(release):
    rows=[]
    for model in MODELS:
        rows.append([LABELS[model],*[snum(release["individuals"][z][model],2) if model in release["individuals"][z]
                                     else "Venter på utstedelse" for z in ZONES]])
    return table(["Modell",*ZONES],rows)

def times(release):
    extra=release["additional"]
    first="LASSO, XGBoost, LightGBM og NBEATSx · "+oslo_time(release["issuedAt"])
    second="Quantile forest, Chronos-Bolt og Nordic MLP · "+(oslo_time(extra["origin"]) if extra else "Venter på utstedelse")
    return "<p>"+e(first)+"<br>"+e(second)+"</p>"

def skill_text(model_mae, reference_mae):
    if model_mae is None or reference_mae is None:
        return "Venter"
    if reference_mae == 0:
        return "Udefinert"
    skill = round(100 * (1 - model_mae / reference_mae), 2)
    return ("+" if skill > 0 else "") + snum(skill or 0, 2) + " %"

def single_history(study):
    full=study["all"]["models"]
    late=study["test"]["models"]
    order=sorted(MODELS,key=lambda m:late[m]["mae"])
    rows = [[LABELS[m], skill_text(late[m]["mae"], late["availableBaseline"]["mae"]),
             skill_text(late[m]["mae"], late["previousDayMarket"]["mae"]),
             snum(late[m]["mae"], 2), snum(full[m]["mae"], 2)] for m in order]
    return table(["Enkeltmodell", "Treffsikkerhet mot referanse ved utstedelse", "Treffsikkerhet mot forrige døgn",
                  f'MAE · {study["test"]["days"]} dager', f'MAE · {study["all"]["days"]} dager'], rows)
