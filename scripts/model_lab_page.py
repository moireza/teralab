"""Build the model portfolios and their public register from immutable releases."""
import csv
from datetime import date, datetime, timedelta
import json
from pathlib import Path
from statistics import fmean
import sys

from ui import DATA, ROOT, ZONES, card, day, disclosure, e, embedded, full, head, href, linkrow, read, snum, table
from workspace import oslo_time
from individual_forecasts import attach_individuals, live_standing, point_table, single_history, times
from research.regional.combination_rules import CORE, LABELS, MODELS as INDIVIDUALS
sys.path.insert(0,str(ROOT))
from research.regional.lab_metrics import INCUMBENTS, LAB_MODELS, summarize
from research.regional.lab_records import OSLO, bounds, read_archive

PATH = "/forecasts/model-portfolios/"
RESEARCH = ROOT / "research/regional"
MODELS = ("ensemble", *LAB_MODELS)

def num(x, places=2):
    return "Pending" if x is None else snum(x, places)

def rate(v):
    return "Pending" if v is None else snum(100*v,1)+"%"

def register(regional, protocol):
    records, rows = read_archive(DATA/"model-lab", DATA/"regional")
    summary = summarize(rows, (*LAB_MODELS, *INCUMBENTS), (*MODELS, *CORE))
    projected = {r["target"] for r in records}
    known = {r["target"] for r in regional["records"]}
    now = datetime.now(OSLO)
    start = date.fromisoformat(protocol["firstForwardTarget"])
    latest_closed = now.date() + timedelta(days=1 if now.hour >= 12 else 0)
    stop = max([latest_closed, start, *[date.fromisoformat(s) for s in known|projected]])
    missing = []
    for i in range((stop-start).days+1):
        target = start+timedelta(days=i)
        if target.isoformat() not in projected and bounds(target)[1] <= now:
            missing.append(target.isoformat())
    leader = []
    if summary["days"] >= protocol["score"]["liveMinimumDays"]:
        best = min(summary["overall"][m]["mae"] for m in MODELS)
        leader = [m for m in MODELS if summary["overall"][m]["mae"]==best]
    live = {"type":"prospective_model_comparison","unit":"EUR/MWh","records":records,
            "issuedDays":len(records),"settledDays":summary["days"],"missingAfterCutoff":missing,
            "leaderMinimumDays":protocol["score"]["liveMinimumDays"],"leaders":leader, **summary}
    (DATA/"model-lab-scorecard.json").write_text(json.dumps(live,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n")
    with (DATA/"model-lab-forward.csv").open("w", newline="") as dest:
        writer=csv.writer(dest)
        writer.writerow(["delivery","zone","model","issued_at","auction_cutoff","p10","point","p90","incumbent","observed",
                         "absolute_error","share_of_1MWh_job_in_NO1","issue_sha256","parent_sha256"])
        for rec in records:
            for zone in ZONES:
                actual=rec["actuals"].get(zone)
                for m, q in rec["zones"][zone].items():
                    writer.writerow([rec["target"],zone,m,rec["origin"],rec["cutoff"],q.get("p10"),q["p50"],q.get("p90"),
                                     rec["incumbent"][zone],actual,round(abs(q["p50"]-actual),5) if actual is not None else None,
                                     rec["paperShareNO1"][m],rec["sha256"],rec["parentSha256"]])
    return live

def bands(report, labels):
    scores=report["overall"]
    if not report["days"]:
        return "<p>Coverage is pending the first matched settlement.</p>"
    return table(["Model","Within P10–P90","Mean width · EUR/MWh","Pinball loss"],
                 [[labels[m],rate(scores[m]["interval"]["coverage80"]),num(scores[m]["interval"]["meanWidth"]),
                   num(scores[m]["interval"]["meanPinball"])] for m in ("quantile_forest","chronos_bolt")])

def paper(report, labels):
    titles={**labels,"fixedNO1":"Always NO1","fixedNO2":"Always NO2","flat":"Equal split"}
    if not report["days"]: return "<p>Prospective savings start with the first settled delivery.</p>"
    return table(["Dispatch rule","Gross saving · EUR","Net saving · EUR","Net · EUR/MWh","Days saving money"],
                 [[titles[m],num(s["grossEUR"]),num(s["netEUR"]),num(s["netPerMWh"]),rate(s["winRate"]) if m!="flat" else "Reference"]
                  for m in (*INDIVIDUALS,"fixedNO1","fixedNO2","flat") for s in [report["paper"][m]]])

def error_figure(labels):
    grid=read("individual-months.json")
    first="lasso"
    alt="Monthly mean absolute error by delivery month and Norwegian price area for "
    options=''.join(f'<option value="{m}">{e(labels[m])}</option>' for m in INDIVIDUALS)
    vals=grid["models"][first]["mae"]
    rows=[[month, str(days), *[num(value) for value in vals[i]]]
          for i,(month,days) in enumerate(zip(grid["months"],grid["daysPerMonth"],strict=True))]
    table_html=table(["Month","Days",*ZONES],rows)
    fallback=linkrow([(labels[m],f"/assets/model-error-{m}.png") for m in INDIVIDUALS])
    return ('<p>Each column is the mean absolute error in one area and month. Lower is better. All views share a scale.</p>'
            '<label class="select-label lab-picker" id="lab-figure-control" hidden>Model '
            '<select id="lab-figure-select" aria-label="Model">'+options+'</select></label>'
            '<figure class="lab-figure"><img id="lab-figure-image" src="/assets/model-error-lasso.png" '
            'width="1250" height="700" loading="lazy" decoding="async" alt="'+e(alt+labels[first])+'.">'
            '<figcaption>Height in EUR/MWh. December 2026 contains five delivery days.</figcaption></figure>'
            '<p class="footlinks"><a id="lab-figure-download" class="textlink" download href="/assets/model-error-lasso.png">Download figure</a>'
            +href("Monthly data","/data/individual-months.json")+'</p><noscript>'+fallback+'</noscript>'
            +disclosure("View as a table",'<div id="lab-month-table">'+table_html+'</div>')
            +'<script type="application/json" id="lab-figure-data">'+embedded(grid)+'</script>'
            +'<script defer src="/assets/model-lab.js"></script>')


def research_figure(name, height, alt):
    path = f"/assets/regional-{name}.svg"
    return (f'<figure class="lab-figure"><a href="{path}"><img src="{path}" width="860" height="{height}" '
            f'loading="lazy" decoding="async" alt="{e(alt)}"></a></figure>')


def combinations_panel(study, forward):
    scores=study["test"]["models"]
    contrast=study["comparisons"]["fixedVsOriginal"]
    policy=study["policy"]
    def names(members):
        return ", ".join(LABELS[m] for m in members)
    rows=[["Original four-model mean",names(CORE),num(scores["ensemble"]["mae"])],
          ["Selected fixed mean",names(policy["fixed"]),num(scores["fixed"]["mae"])],
          ["Price-range rule","Selects a group using the latest NO2 price range",num(scores["byRange"]["mae"])]]
    body=("<p>A mean gives each included forecast the same weight. High and low misses can offset. "
          "The original four estimates fell on both sides of the outcome in 543 of 1,850 area-days.</p>"
          +table(["Combination","Members or rule","Later MAE · EUR/MWh"],rows)
          +"<p>The original mean scored "+num(study["all"]["models"]["ensemble"]["mae"])+" over the full period. "
          "LASSO scored "+num(study["all"]["models"]["lasso"]["mae"])+". On the later dates LASSO scored "
          +num(scores["lasso"]["mae"])+" and the original mean scored "+num(scores["ensemble"]["mae"])+".</p>"
          +"<p>The five-model mean improved on the original by "+num(contrast["gain"])+" EUR/MWh in the later test. "
          "Its paired 95% interval was "+num(contrast["interval95"][0])+" to "+num(contrast["interval95"][1])+".</p>")
    single=study["comparisons"]["fixedVsSelectedSingle"]
    body+="<p>XGBoost led the individual models in the selection period. The fixed five-model mean beat that early choice by "+num(single["gain"])+" EUR/MWh on later dates (95% interval "+num(single["interval95"][0])+" to "+num(single["interval95"][1])+").</p>"
    selection=("<p>All 127 nonempty subsets were compared on 161 days ending 10 May 2026. "
               "We skipped 21 days so the selection outcomes would have been available. "
               "The weights and rules then stayed fixed for 188 days from 1 June to 5 December.</p>"
               +table(["Number of models","Best group in selection","Later MAE · EUR/MWh"],
                      [[g["size"],names(g["members"]),num(g["testMAE"])] for g in study["bySize"]])
               +"<p>The range rule uses the highest minus the lowest of eight NO2 prices available before issue. "
               "At or below "+num(policy["thresholdEURMWh"])+" EUR/MWh it averages "+e(names(policy["low"]))+
               ". Above that level it averages "+e(names(policy["high"]))+". "
               f'The high range occurred on {study["selection"]["highDays"]} of 161 selection days and {study["test"]["highDays"]} of 188 later days.</p>'
               +"<p>The later period was already public and covers part of a seasonal cycle. "
               "Intervals resample seven consecutive days with the five areas together. They apply to the named comparison.</p>"
               +linkrow([("All 127 subsets","/data/combination-subsets.csv"),("All later predictions","/data/combination-test-decisions.csv"),
                         ("Selection policy","/data/combination-policy-v1.json")]))
    body+=disclosure("Selection dates, group sizes and regimes",selection)
    if forward["records"]:
        r=forward["records"][-1]
        body+="<h3>Forward test</h3><p>Issued "+e(oslo_time(r["issuedAt"]))+" for delivery on "+e(day(r["target"]))+".</p>"
        body+=table(["Combination · EUR/MWh",*ZONES],[[t,*[num(r["zones"][z][m]) for z in ZONES]]
                  for m,t in (("fixed","Fixed five-model mean"),("byRange","Price-range rule"))])
        if forward["settledDays"]:
            body+=table(["Forward rule","Area-days","MAE · EUR/MWh","Wins vs original mean"],
                        [[t,forward["models"][m]["areaDays"],num(forward["models"][m]["mae"]),forward["models"][m]["winsVsOriginal"]]
                         for m,t in (("fixed","Fixed mean"),("byRange","Price-range rule"))])
        else:
            body+="<p>Awaiting the first verified combination outcome.</p>"
        body+=linkrow([("Dated combination forecast",r["forecastPath"]),("All forward results","/data/combination-scorecard.json")])
    if forward["missedAfterCutoff"]:
        body+="<p>Missed issues · "+e(", ".join(forward["missedAfterCutoff"]))+"</p>"
    return disclosure("Do model combinations help?",body,anchor="combinations")

def live_results(individual, records):
    title, detail = live_standing(individual)
    body = f"<p><strong>{e(title)}</strong> · {e(detail)}</p>" if individual["leaders"] else f"<p>{e(detail)}</p>"
    body += "<p class='hint'>Mean absolute error since launch. Every matched delivery day and each of the five price areas count equally. Lower is better.</p>"
    if individual["settledDays"]:
        scores = individual["accuracy"]
        order = sorted(INDIVIDUALS, key=lambda m: scores[m]["mae"]) if individual["leaders"] else INDIVIDUALS
        rows = []
        for model in order:
            reference = individual["againstPreviousDay"][model]
            wins = f'{rate(reference["winRate"])} ({reference["wins"]}/{reference["areaDays"]})' if reference["areaDays"] else "Pending"
            rows.append([LABELS[model], num(scores[model]["mae"]), scores[model]["areaDays"], wins])
        body += table(["Individual model", "MAE · EUR/MWh", "Matched area-days", "Closer than previous day"], rows)
        body += disclosure("Error by price area", table(["MAE · EUR/MWh", *ZONES],
            [[LABELS[m], *[num(individual["byArea"][z][m]) for z in ZONES]] for m in order]))
        settled = [r for r in individual["records"] if r["actuals"]]
        daily = [[day(r["target"]), *[num(fmean(abs(r["zones"][z][m] - r["actuals"][z]) for z in ZONES))
                                      for m in INDIVIDUALS]] for r in reversed(settled[-14:])]
        body += disclosure("Error by delivery day", "<p>Mean absolute error across the five areas, in EUR/MWh. Latest 14 settled days.</p>"
            + table(["Delivery", *[LABELS[m] for m in INDIVIDUALS]], daily)
            + href("Download the full daily record", "/data/individual-price-forecasts.csv"))
    elif records:
        body += "<p>First settlement check from " + day(date.fromisoformat(records[0]["target"]) + timedelta(days=1)) + ", once all five outcomes are available.</p>"
    else:
        body += "<p>Awaiting the first complete model release.</p>"
    links = [("Individual scorecard", "/data/individual-price-scorecard.json"), ("Open workbook", "/downloads/TeraLab.xlsx")]
    body += disclosure("Dated evidence", table(["Delivery", "Component releases", "Outcome"], [
        [day(r["target"]), href("Original four", "/data/regional/"+r["target"]+".regional.forecast.json") + " · " + href("Additional three", r["forecastPath"]),
         href("Settlement", r["scorePath"]) if r["scorePath"] else "Pending"] for r in reversed(records[-12:])], safe=True) + linkrow(links))
    if individual["missedAfterCutoff"]:
        body += "<p>Missed after cutoff · " + e(", ".join(individual["missedAfterCutoff"])) + "</p>"
    count = individual["completeDays"]
    caption = f'{count} complete {"release" if count == 1 else "releases"} · {individual["settledDays"]} settled'
    return card("Live results", body, caption, anchor="live-results")


def model_lab_page(regional):
    protocol=json.loads((RESEARCH/"lab_protocol.json").read_text())
    for source,dest in (("lab_protocol.json","model-lab-protocol.json"),("MODEL-LAB.md","model-lab-method.md"),
                        ("COMBINATIONS.md","model-comparison-method.md")):
        (DATA/dest).write_bytes((RESEARCH/source).read_bytes())
    legacy=read("model-lab-study.json")
    study=read("model-combinations.json")
    lab=register(regional,protocol)
    individual, forward=attach_individuals(regional,lab)
    current=regional["records"][-1]
    records=lab["records"]
    parts=[head("Model portfolios.","Our models estimate the daily wholesale price in each Norwegian price area."),
           card("Delivery on "+day(current["target"]),point_table(current)
                +disclosure("Issue times and source files",times(current)+linkrow([("Model CSV","/data/individual-price-forecasts.csv"),
                          ("Original model release",current["forecastPath"])]+([("Additional model release",current["additional"]["forecastPath"])] if current["additional"] else []))),
                "Daily mean · EUR/MWh")]
    parts.append(live_results(individual, records))
    parts.append(card("Historical accuracy",single_history(study)
                     +"<p class='hint'>Mean absolute price error in EUR/MWh. Lower is better. "
                     "Carrying forward the previous local price gave "+num(study["all"]["models"]["previousDayMarket"]["mae"])
                     +" across all dates and "+num(study["test"]["models"]["previousDayMarket"]["mae"])+" on the later dates. "
                     "That reference is reconstructed from eSett after delivery.</p>",
                     "Five areas · 1,850 area-days · 1 Dec 2025 to 5 Dec 2026"))
    details=table(["Individual model",*ZONES],[[LABELS[m],*[num(study["test"]["models"][m]["zones"][z]) for z in ZONES]]
                                               for m in INDIVIDUALS])
    wins=study["test"]["models"]
    details+=table(["Later test","Wins vs previous day","Ties","Area-days"],[[LABELS[m],wins[m]["wins"],wins[m]["ties"],wins[m]["areaDays"]] for m in INDIVIDUALS])
    details+="<p>A win means a strictly smaller absolute error than the previous local price. Every matched area-day counts, including ties.</p>"
    accuracy = research_figure("historical-accuracy", 566,
        "Historical mean absolute errors across five price areas and paired 95% intervals for the reduction in error against the issue-time benchmark.")
    parts.append(disclosure("Later results by model and area",accuracy+details+linkrow([
        ("Matched forecasts and outcomes","/data/combination-test-decisions.csv"),
        ("Every historical forecast","/data/model-lab-backtest.csv.gz")]),anchor="area-errors"))
    parts.append(combinations_panel(study, forward))
    parts.append(disclosure("Explore the 3D error chart",error_figure(LABELS),anchor="error-chart"))
    risk="<p>P10 to P90 is a nominal 80% interval. Coverage counts how often prices fall inside it.</p>"
    if current["additional"]:
        risk+="<h3>Latest intervals · EUR/MWh</h3>"+table(["Area","Quantile forest","Anchored Chronos-Bolt"],
              [[z,*[num(q["p10"])+" to "+num(q["p90"]) for m in ("quantile_forest","chronos_bolt")
                      for q in [current["additional"]["zones"][z][m]]]] for z in ZONES])
    parts.append(disclosure("How reliable are the price intervals?",risk+"<h3>Historical</h3>"+bands(legacy,LABELS)+"<h3>Live</h3>"+bands(lab,LABELS)))
    money=("<p>A buyer can run a flat 1 MWh daily workload in NO1 or NO2. Each individual model chooses the cheaper area. "
           "The default splits the work equally. Net savings deduct EUR 1 per MWh moved from that split. "
           "Grid charges, taxes and equipment costs are excluded.</p>")
    shares=individual["records"][-1]["paperShareNO1"]
    money+=disclosure("Latest allocations for the 1 MWh workload",table(["Individual model","NO1 share","NO2 share"],
                      [[LABELS[m],rate(v),rate(1-v)] for m,v in shares.items()]))
    parts.append(disclosure("Paper portfolio · flexible procurement",money+"<h3>Historical cost savings</h3>"
                 +paper({"days":study["all"]["days"],"paper":study["paper"]},LABELS)+"<h3>Forward cost savings</h3>"+paper(lab,LABELS)
                 +linkrow([("Every model decision","/data/individual-procurement.csv"),("Futures contract checks","/tools/#trader")]),anchor="paper-portfolio"))
    method = research_figure("forecast-method", 402,
        "How regional prices and calendar inputs become a dated pre-auction forecast and how the first complete five-area settlement is scored.")
    parts.append(disclosure("Methods, data and source code",method+
        "<p>The models use the same regional price history, cleared NO2 prices and calendar information. "
        "Historical inputs may have been revised. Each forward forecast preserves the inputs and the time it was issued.</p>"
        +linkrow([("Scoring protocol","/data/model-lab-protocol.json"),("Model comparison","/data/model-comparison-method.md"),
                  ("Model implementations","/data/model-lab-method.md"),("Complete study","/data/model-combinations.json"),
                  ("Open source","/downloads/power-observatory-source.zip")]),anchor="forecast-method"))
    stamps=[r["scoredAt"] or r["issuedAt"] for r in forward["records"]]+[r["scoredAt"] or r["origin"] for r in records]+[current["issuedAt"]]
    full(PATH,"Norwegian power model portfolios","Compare individual power price forecasts, daily live scores and dated tests of model combinations.",
         '<div class="wrap content">'+''.join(parts)+'</div>',modified=max(stamps))
    return lab
