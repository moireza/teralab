"""Build the model portfolios and their public register from immutable releases."""
import csv
from datetime import date, datetime, timedelta
import json
from pathlib import Path
from statistics import fmean
import sys

from ui import DATA, ROOT, ZONES, card, day, disclosure, e, embedded, full, head, href, linkrow, pairs, read, snum, table
from workspace import oslo_time
from individual_forecasts import attach_individuals, live_standing, point_table, single_history, skill_text, times
from procurement_view import procurement_view
from research.regional.combination_rules import ARCHITECTURES, CORE, LABELS, MODELS as INDIVIDUALS
sys.path.insert(0,str(ROOT))
from research.regional.lab_metrics import INCUMBENTS, LAB_MODELS, paper_day, summarize
from research.regional.lab_records import OSLO, bounds, read_archive
from research.regional.procurement_figures import expected_shortfall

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

def paper(report, labels, live_records=None):
    titles={**labels,"fixedNO1":"Always NO1","fixedNO2":"Always NO2","flat":"Equal split"}
    if not report["days"]: return "<p>Prospective savings start with the first settled delivery.</p>"
    headers = ["Dispatch rule","Gross saving · EUR","Net saving · EUR","Bill saving","Net · EUR/MWh","Days saving money"]
    if live_records is not None:
        matched = [{z: {"actual": r["actuals"][z], "points": r["zones"][z]} for z in ("NO1","NO2")}
                   for r in live_records if r["actuals"]]
        if len(matched) != report["days"]:
            raise ValueError("Forward procurement needs the same matched deliveries as the live scorecard")
        headers.append("95% ES · EUR/MWh")
    rows = []
    for m in (*INDIVIDUALS,"fixedNO1","fixedNO2","flat"):
        s = report["paper"][m]
        bill = s["flatBillEUR"]
        row = [titles[m],num(s["grossEUR"]),num(s["netEUR"]),num(100*s["netEUR"]/bill)+"%" if bill>0 else "Undefined",
               num(s["netPerMWh"]),rate(s["winRate"]) if m!="flat" else "Reference"]
        if live_records is not None:
            row.append(num(expected_shortfall([paper_day(d, m)["net"] for d in matched])))
        rows.append(row)
    note = (f'<p class="hint">{len(matched)} settled days · The 5% tail covers {num(len(matched)*0.05)} days.</p>'
            if live_records is not None else "")
    return table(headers, rows) + note

def error_figure(labels):
    grid=read("individual-months.json")
    first="lasso"
    alt="Monthly mean absolute error by delivery month and Norwegian price area for "
    options=''.join(f'<option value="{m}">{e(labels[m])}</option>' for m in INDIVIDUALS)
    vals=grid["models"][first]["mae"]
    rows=[[month, str(days), *[num(value) for value in vals[i]]]
          for i,(month,days) in enumerate(zip(grid["months"],grid["daysPerMonth"],strict=True))]
    table_html=table(["Month","Days",*ZONES],rows)
    figures = []
    for model in INDIVIDUALS:
        image = f'/assets/model-error-{model}.png'
        figures.append(f'<figure class="lab-figure lab-chart" data-model="{model}"><noscript><img src="{image}" width="1250" height="700" '
                      f'loading="lazy" decoding="async" alt="{e(alt+labels[model])}."></noscript>'
                      f'<figcaption>{e(labels[model])}</figcaption></figure>')
    control = ('<label class="select-label lab-picker" id="lab-figure-control" hidden>Model '
               '<select id="lab-figure-select">'+options+'</select></label>')
    return ('<p class="hint lab-hint" hidden>Drag a panel to turn all seven. Point at a bar for its value, or select a panel to list its months.</p>'
            '<div class="model-atlas">'+''.join(figures)+'</div>'
            +disclosure("Monthly values",control+'<div id="lab-month-table">'+table_html+'</div>'
                        +href("All models and months","/data/individual-months.json"))
            +'<script type="application/json" id="lab-figure-data">'+embedded(grid)+'</script>'
            +'<script defer src="/assets/model-lab.js"></script>')


def model_profiles(protocol):
    window, minimum = protocol["window"], protocol["score"]["liveMinimumDays"]
    stages = pairs([
        ("Input cutoffs", f'eSett {window["regionalContextDays"]}d to D−{window["settlementLagDays"]} · '
                          f'NO2 anchor {window["anchorContextDays"]}d to D−{window["anchorLagDays"]} · Delivery calendar'),
        ("Forecast locked", "Before noon on D−1 · Timestamp and input hashes"),
        ("Settlement", "First complete eSett prices · Equal area weights"),
        ("Live leader", f"Lowest MAE across {minimum}+ matched days")])
    return ('<p class="hint">NO1–NO5 · Daily mean power price · D is the Oslo delivery day</p>'
            + table(["Model", "Architecture", "Specification"],
                    [[LABELS[m], architecture, spec] for m, (_, architecture, spec) in ARCHITECTURES.items()])
            + stages)


def skill_figure(test):
    """Pooled and local skill with paired bootstrap intervals, drawn in the page."""
    data = json.loads((RESEARCH/"historical-skill.json").read_text(encoding="utf-8"))
    if (data["from"], data["through"], data["days"]) != (test["from"], test["through"], test["days"]):
        raise ValueError("The historical skill table must match the later test period")
    image = "/assets/regional-historical-accuracy"
    return ('<figure class="lab-figure lab-chart" id="skill-chart"><noscript><picture>'
            f'<source media="(max-width: 600px)" srcset="{image}-narrow.svg" width="390" height="616">'
            f'<img src="{image}.svg" width="860" height="566" loading="lazy" decoding="async" '
            'alt="Percentage reduction in mean absolute error against the issue-time benchmark, with paired 95% intervals and results for NO1 to NO5.">'
            '</picture></noscript><script type="application/json" class="lab-data">' + embedded(data) + '</script>'
            '<figcaption>Positive skill means lower error than the issue-time benchmark. Whiskers are paired 95% intervals '
            f'from {data["draws"]:,} resamples of {data["blockDays"]}-day blocks. Previous-day prices are recovered after delivery.</figcaption></figure>')


def signed(value):
    return ("+" if value > 0 else "") + num(value)


def combinations_panel(study, forward):
    scores=study["test"]["models"]
    policy=study["policy"]
    overall, selection, later = study["all"], study["selection"], study["test"]
    if date.fromisoformat(later["from"]) - date.fromisoformat(selection["through"]) != timedelta(days=policy["embargoDays"]+1):
        raise ValueError("The embargo must separate the selection and later periods")
    def names(members):
        return ", ".join(LABELS[m] for m in members)
    def span(period):
        return f'{day(period["from"])} to {day(period["through"])} · {period["days"]} days'
    titles={**LABELS,"ensemble":"Original four-model mean","fixed":"Selected fixed mean","byRange":"Price-range rule"}
    rows=[[titles["ensemble"],names(CORE),num(scores["ensemble"]["mae"])],
          [titles["fixed"],names(policy["fixed"]),num(scores["fixed"]["mae"])],
          [titles["byRange"],"Selects a group using the latest NO2 price range",num(scores["byRange"]["mae"])]]
    paired=[]
    for key,c in study["comparisons"].items():
        period,label=(overall,"Full period") if key.endswith("Full") else (later,"Later test")
        model,reference=period["models"][c["model"]]["mae"],period["models"][c["reference"]]["mae"]
        if abs(reference-model-c["gain"])>0.0001:
            raise ValueError(f"Comparison {key} does not match the {label.lower()} errors")
        against=titles[c["reference"]]+(" (best single model in selection)" if c["reference"]==study["bySize"][0]["members"][0] else "")
        paired.append([titles[c["model"]],against,label,num(model),num(reference),signed(c["gain"]),
                       num(c["interval95"][0])+" to "+num(c["interval95"][1])])
    straddle=study["whyAverage"]
    body=(f'<p>A mean gives each included forecast the same weight, so high and low misses can offset. The original four estimates '
          f'fell on both sides of the outcome on {snum(straddle["straddledAreaDays"],0)} of {snum(straddle["areaDays"],0)} area-days.</p>'
          +f'<h3>Later test · {e(span(later))}</h3>'
          +table(["Combination","Members or rule","MAE · EUR/MWh"],rows)
          +"<h3>Paired comparisons</h3>"
          +table(["Forecast","Reference","Period","MAE","Reference MAE","Gain","95% interval"],paired)
          +f'<p class="hint">Values are in EUR/MWh. Full period: {e(span(overall))}. '
           'Gain is the reference error minus the named forecast’s error, so a positive value favours the named forecast. '
           "Intervals resample seven consecutive days with the five areas together and apply only to the named comparison.</p>")
    threshold=num(policy["thresholdEURMWh"])+" EUR/MWh"
    selection=(pairs([("Candidates",f'{policy["candidates"]} nonempty groups of the {len(INDIVIDUALS)} models'),
                      ("Selection",span(selection)),
                      ("Embargo",f'{policy["embargoDays"]} days, so every selection outcome was known'),
                      ("Later test",span(later)+" · rules fixed"),
                      ("Rule",policy["selection"]),
                      ("Weights",policy["weights"]),
                      (f"Range at or below {threshold}",names(policy["low"])),
                      (f"Range above {threshold}",names(policy["high"])),
                      ("High-range days",f'{selection["highDays"]} of {selection["days"]} in selection · {later["highDays"]} of {later["days"]} later')])
               +'<p class="hint">Range signal: '+e(policy["signal"])+"</p>"
               +table(["Number of models","Best group in selection","Later MAE · EUR/MWh"],
                      [[g["size"],names(g["members"]),num(g["testMAE"])] for g in study["bySize"]])
               +'<p class="hint">The later period was already public and covers part of a seasonal cycle.</p>'
               +linkrow([(f'All {policy["candidates"]} groups',"/data/combination-subsets.csv"),("All later predictions","/data/combination-test-decisions.csv"),
                         ("Selection policy","/data/combination-policy-v1.json")]))
    body+=disclosure("Selection dates, group sizes and regimes",selection)
    if forward["records"]:
        r=forward["records"][-1]
        body+='<h3>Forward test</h3><p class="hint">Issued '+e(oslo_time(r["issuedAt"]))+" for delivery on "+e(day(r["target"]))+".</p>"
        body+=table(["Combination · EUR/MWh",*ZONES],[[t,*[num(r["zones"][z][m]) for z in ZONES]]
                  for m,t in ((k,titles[k]) for k in ("fixed","byRange"))])
        if forward["settledDays"]:
            body+=table(["Forward rule","Area-days","MAE · EUR/MWh","Wins vs original mean"],
                        [[t,forward["models"][m]["areaDays"],num(forward["models"][m]["mae"]),forward["models"][m]["winsVsOriginal"]]
                         for m,t in ((k,titles[k]) for k in ("fixed","byRange"))])
        else:
            body+='<p class="hint">Awaiting the first verified combination outcome.</p>'
        body+=linkrow([("Dated combination forecast",r["forecastPath"]),("All forward results","/data/combination-scorecard.json")])
    if forward["missedAfterCutoff"]:
        body+='<p class="hint">Missed issues · '+e(", ".join(forward["missedAfterCutoff"]))+"</p>"
    return disclosure("Do model combinations help?",body,anchor="combinations")

def live_results(individual, lab):
    records = lab["records"]
    title, detail = live_standing(individual)
    body = f"<p><strong>{e(title)}</strong> · {e(detail)}</p>" if individual["leaders"] else f"<p>{e(detail)}</p>"
    if individual["settledDays"]:
        scores = individual["accuracy"]
        order = sorted(INDIVIDUALS, key=lambda m: scores[m]["mae"]) if individual["leaders"] else INDIVIDUALS
        rows = []
        for model in order:
            reference = individual["againstPreviousDay"][model]
            wins = f'{rate(reference["winRate"])} ({reference["wins"]}/{reference["areaDays"]})' if reference["areaDays"] else "Pending"
            rows.append([LABELS[model], skill_text(scores[model]["mae"], lab["overall"]["availableBaseline"]["mae"]),
                         skill_text(reference["mae"], lab["againstPreviousDay"]["previousDayMarket"]["mae"]),
                         num(scores[model]["mae"]), wins])
        body += table(["Individual model", "Skill vs issue time", "Skill vs previous day", "MAE · EUR/MWh",
                       "Closer than previous day"], rows)
        body += (f'<p class="hint">Equal weight across {individual["areaDays"]} area-days. '
                 f'The previous-day reference covers {lab["againstPreviousDay"]["previousDayMarket"]["areaDays"]} of them.</p>')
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
    menu = '<nav class="toolnav" aria-label="Model portfolio sections">' + ''.join(
        href(label, "#" + anchor, "pill") for label, anchor in (
            ("Model profiles","forecast-method"), ("Live scores","live-results"),
            ("Historical accuracy","historical-accuracy"), ("Procurement risk","procurement-risk"))) + '</nav>'
    method = model_profiles(protocol)
    parts=[head("Model portfolios.","Our models estimate the daily wholesale price in each Norwegian price area."), menu,
           card("Delivery on "+day(current["target"]),point_table(current)
                +disclosure("Issue times and source files",times(current)+linkrow([("Model CSV","/data/individual-price-forecasts.csv"),
                          ("Original model release",current["forecastPath"])]+([("Additional model release",current["additional"]["forecastPath"])] if current["additional"] else []))),
                "Daily mean · EUR/MWh"),
           card("Model profiles",method+linkrow([("Model specifications","/data/model-lab-method.md"),
                ("Open model catalogue","/research/open-models/#price")]),anchor="forecast-method")]
    parts.append(live_results(individual, lab))
    later = study["test"]
    accuracy = skill_figure(later)
    parts.append(card("Historical accuracy",accuracy+single_history(study)
        +"<p class='hint'>Skill is the percentage reduction in mean absolute error against the named reference. "
         "Positive values mean a smaller error. The previous-day local price is recovered after delivery. MAE is in EUR/MWh.</p>"
        +linkrow([("Matched forecasts and outcomes","/data/combination-test-decisions.csv"),
                  ("Relative MAE methodology","https://doi.org/10.1016/j.apenergy.2021.116983")]),
        f'{day(later["from"])} to {day(later["through"])} · {later["days"]} matched days · Five areas',
        anchor="historical-accuracy"))
    details=table(["Individual model",*ZONES],[[LABELS[m],*[num(study["test"]["models"][m]["zones"][z]) for z in ZONES]]
                                               for m in INDIVIDUALS])
    wins=study["test"]["models"]
    details+=table(["Later test","Wins vs previous day","Ties","Area-days"],[[LABELS[m],wins[m]["wins"],wins[m]["ties"],wins[m]["areaDays"]] for m in INDIVIDUALS])
    details+="<p>A win means a strictly smaller absolute error than the previous local price. Every matched area-day counts, including ties.</p>"
    parts.append(disclosure("Later results by model and area",details+linkrow([
        ("Every historical forecast","/data/model-lab-backtest.csv.gz")]),anchor="area-errors"))
    parts.append(combinations_panel(study, forward))
    risk="<p>P10 to P90 is a nominal 80% interval. Coverage counts how often prices fall inside it.</p>"
    if current["additional"]:
        risk+="<h3>Latest intervals · EUR/MWh</h3>"+table(["Area","Quantile forest","Anchored Chronos-Bolt"],
              [[z,*[num(q["p10"])+" to "+num(q["p90"]) for m in ("quantile_forest","chronos_bolt")
                      for q in [current["additional"]["zones"][z][m]]]] for z in ZONES])
    parts.append(disclosure("How reliable are the price intervals?",risk+"<h3>Historical</h3>"+bands(legacy,LABELS)+"<h3>Live</h3>"+bands(lab,LABELS)))
    money=("<p>Each model sends a 1 MWh daily load to the cheaper forecast area, NO1 or NO2. "
           "Savings are measured against a 50/50 split, after EUR 1 per MWh moved. "
           "The calculation covers wholesale energy and the switching cost.</p>")
    shares=individual["records"][-1]["paperShareNO1"]
    allocations = disclosure("Latest allocations for the 1 MWh workload",table(["Individual model","NO1 share","NO2 share"],
                             [[LABELS[m],rate(v),rate(1-v)] for m,v in shares.items()]))
    parts.append(card("Procurement performance and risk",money+procurement_view()
                 +"<h3>Forward cost savings</h3>"+paper(lab,LABELS,individual["records"])+allocations
                 +disclosure("Full historical procurement test",paper({"days":study["all"]["days"],"paper":study["paper"]},LABELS))
                 +linkrow([("Futures return scenarios","/tools/#futures-return")]),anchor="paper-portfolio"))
    months=read("individual-months.json")
    last=date.fromisoformat(months["months"][-1]+"-01")
    length=((last.replace(day=28)+timedelta(days=4)).replace(day=1)-last).days
    partial=f' {last:%B %Y} covers {months["daysPerMonth"][-1]} days.' if months["daysPerMonth"][-1]<length else ""
    parts.append(card("Monthly error by model",error_figure(LABELS),
        "Mean absolute error in EUR/MWh by month and area. Every panel uses the same scale."+partial,anchor="error-chart"))
    parts.append(disclosure("Methods, data and source code",
        "<p>The models use the same regional price history, cleared NO2 prices and calendar information. "
        "Historical inputs may have been revised. Each forward forecast preserves the inputs and the time it was issued.</p>"
        +linkrow([("Scoring protocol","/data/model-lab-protocol.json"),("Model comparison","/data/model-comparison-method.md"),
                  ("Model implementations","/data/model-lab-method.md"),("Complete study","/data/model-combinations.json"),
                  ("Open source","https://github.com/moireza/teralab/archive/refs/heads/main.zip")])))
    stamps=[r["scoredAt"] or r["issuedAt"] for r in forward["records"]]+[r["scoredAt"] or r["origin"] for r in records]+[current["issuedAt"]]
    full(PATH,"Norwegian power model portfolios","Compare individual power price forecasts, daily live scores and dated tests of model combinations.",
         '<div class="wrap content">'+''.join(parts)+'</div><script defer src="/assets/lab-charts.js"></script>',modified=max(stamps))
    return lab
