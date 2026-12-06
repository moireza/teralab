"""Build the model portfolios and their public register from immutable releases."""
import csv
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sys

from ui import DATA, ROOT, ZONES, card, day, disclosure, e, embedded, full, head, href, linkrow, read, snum, table
from workspace import oslo_time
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
    summary = summarize(rows, (*LAB_MODELS, *INCUMBENTS), MODELS)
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

def prices(record, labels):
    body = [[z,num(record["incumbent"][z]),*[num(record["zones"][z][m]["p50"]) for m in LAB_MODELS]] for z in ZONES]
    return table(["Price area",labels["ensemble"],*[labels[m] for m in LAB_MODELS]],body)

def accuracy(summary, labels):
    rows = []
    for m in MODELS:
        s=summary["overall"][m]
        wins = "Reference" if m=="ensemble" else f'{rate(s["winRate"])} · {s["wins"]:,}/{s["areaDays"]:,}'
        rows.append([labels[m],num(s["mae"]),wins])
    return table(["Model","MAE · EUR/MWh","Closer than the four-model mean"],rows)

def market_comparison(report,labels):
    scores=report["againstPreviousDay"]
    ref=scores["previousDayMarket"]
    if not ref["areaDays"]:
        return "<p>The comparison appears once the previous-day reference and the delivery prices are archived.</p>"
    body=[]
    for m in (*MODELS,"previousDayMarket"):
        s=scores[m]
        body.append([labels[m],num(s["mae"]),rate(s["winRate"]) if m!="previousDayMarket" else "Reference"])
    return table(["Model or rule","MAE · EUR/MWh","Wins vs previous day"],body)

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
                  for m in (*MODELS,"fixedNO1","fixedNO2","flat") for s in [report["paper"][m]]])

def error_figure(labels):
    grid=read("model-lab-months.json")
    first="ensemble"
    alt="Monthly mean absolute error by delivery month and Norwegian price area for "
    options=''.join(f'<option value="{m}">{e(labels[m])}</option>' for m in MODELS)
    vals=grid["models"][first]["mae"]
    rows=[[month, str(days), *[num(value) for value in vals[i]]]
          for i,(month,days) in enumerate(zip(grid["months"],grid["daysPerMonth"],strict=True))]
    table_html=table(["Month","Days",*ZONES],rows)
    fallback=linkrow([(labels[m],f"/assets/model-error-{m}.png") for m in MODELS])
    return ('<p>Each column is the mean absolute error in one area and month. Lower is better. The four views share a scale.</p>'
            '<label class="select-label lab-picker" id="lab-figure-control" hidden>Model '
            '<select id="lab-figure-select" aria-label="Model">'+options+'</select></label>'
            '<figure class="lab-figure"><img id="lab-figure-image" src="/assets/model-error-ensemble.png" '
            'width="1250" height="700" loading="lazy" decoding="async" alt="'+e(alt+labels[first])+'.">'
            '<figcaption>Height in EUR/MWh. December 2026 contains five delivery days.</figcaption></figure>'
            '<p class="footlinks"><a id="lab-figure-download" class="textlink" download href="/assets/model-error-ensemble.png">Download figure</a>'
            +href("Monthly data","/data/model-lab-months.json")+'</p><noscript>'+fallback+'</noscript>'
            +disclosure("View as a table",'<div id="lab-month-table">'+table_html+'</div>')
            +'<script type="application/json" id="lab-figure-data">'+embedded(grid)+'</script>'
            +'<script defer src="/assets/model-lab.js"></script>')

def model_lab_page(regional):
    protocol=json.loads((RESEARCH/"lab_protocol.json").read_text())
    (DATA/"model-lab-protocol.json").write_bytes((RESEARCH/"lab_protocol.json").read_bytes())
    (DATA/"model-lab-method.md").write_bytes((RESEARCH/"MODEL-LAB.md").read_bytes())
    study=read("model-lab-study.json")
    live=register(regional,protocol)
    labels=protocol["modelLabels"]
    records=live["records"]
    parts=[head("Model portfolios.", "Compare three challengers with TeraLab’s four-model mean before the Norwegian day-ahead auction.")]
    if records:
        last=records[-1]
        latest = prices(last,labels)
        latest += linkrow([("Frozen challenger record",last["forecastPath"]),("Original four-model record",
                             "/data/regional/"+last["target"]+".regional.forecast.json"),("Forward CSV","/data/model-lab-forward.csv")])
        parts.append(card("Delivery on "+day(last["target"]),latest,
                          "Daily mean in EUR/MWh · Challengers issued "+oslo_time(last["origin"])))
    day_label = "delivery day" if live["issuedDays"] == 1 else "delivery days"
    live_text = f'{live["issuedDays"]:,} {day_label} issued · {live["settledDays"]:,} settled · {len(live["missingAfterCutoff"])} missed after cutoff.'
    if live["settledDays"]:
        live_body = accuracy(live,labels)
        zone_rows = [[z,*[num(live["zones"][z][m]["mae"]) for m in MODELS]] for z in ZONES]
        live_body += disclosure("Live error by price area",table(["Area · EUR/MWh",*[labels[m] for m in MODELS]],zone_rows))
    elif records:
        first_check = day(date.fromisoformat(records[0]["target"]) + timedelta(days=1))
        live_body = "<p>First settlement check from "+first_check+", once all five outcomes are available.</p>"
    else:
        live_body = "<p>Waiting for the first pre-auction release.</p>"
    if live["leaders"]:
        live_body += "<p>Lowest live mean absolute error · "+e(", ".join(labels[m] for m in live["leaders"]))+"</p>"
    else:
        live_body += "<p class='hint'>A live leader needs 30 matched delivery days.</p>"
    if records:
        archive=[]
        for r in reversed(records[-12:]):
            links=[("Issue",r["forecastPath"])]
            if r["scorePath"]:links.append(("Settlement",r["scorePath"]))
            if r["referencePath"]:links.append(("Prior-day reference",r["referencePath"]))
            archive.append([day(r["target"]),oslo_time(r["origin"]),"Settled" if r["scorePath"] else "Pending",
                            " · ".join(href(t,u) for t,u in links)])
        live_body += disclosure("Dated evidence",table(["Delivery","Issued in Oslo","Outcome","Files"],archive,safe=True)
                    +linkrow([("Full live scorecard","/data/model-lab-scorecard.json"),("Open workbook","/downloads/TeraLab.xlsx")]))
    if live["missingAfterCutoff"]: live_body+="<p>Missed deliveries · "+e(", ".join(live["missingAfterCutoff"]))+"</p>"
    parts.append(card("Live results",live_body,live_text))
    parts.append(card("Historical comparison",accuracy(study,labels)
        +'<p class="hint">The previous-day area price averaged '+num(study["overall"]["previousDayMarket"]["mae"])
        +' EUR/MWh in error. This stronger reference is reconstructed after delivery.</p>',
        f'{study["days"]} days · {study["areaDays"]:,} area-days · 1 Dec 2025 to 5 Dec 2026'))
    details = table(["Area",*[labels[m] for m in MODELS]],[[z,*[num(study["zones"][z][m]["mae"]) for m in MODELS]] for z in ZONES])
    details += '<p>Absolute-error wins use all matched area-days in the denominator. A positive gain means lower MAE than the four-model mean. Intervals resample seven consecutive days with all five areas together.</p>'
    details += table(["Challenger","Wins / losses / ties","MAE gain · EUR/MWh","95% interval"],
                     [[labels[m],f'{s["wins"]} / {s["losses"]} / {s["ties"]}',num(s["gain"]),
                       " to ".join(num(v) for v in s["gainCI95"])] for m in LAB_MODELS for s in [study["overall"][m]]])
    details += linkrow([("All models and weights","/data/model-lab-study.json"),("Every test forecast","/data/model-lab-backtest.csv.gz")])
    parts.append(disclosure("Errors by area and model",details,anchor="area-errors"))
    parts.append(disclosure("Compare with the previous day",
        "<p>The comparison rule is fixed before the auction. The prior local price is reconstructed later from eSett. Live scores include only dates with both references.</p>"
        +"<h3>Historical</h3>"+market_comparison(study,labels)+"<h3>Live</h3>"+market_comparison(live,labels)))
    parts.append(disclosure("Explore the 3D error chart",error_figure(labels),anchor="error-chart"))
    risk="<p>P10 to P90 is a nominal 80% interval. Coverage measures how often prices land inside it. Lower pinball loss rewards accurate, suitably narrow quantiles.</p>"
    if records:
        risk+="<h3>Latest price intervals · EUR/MWh</h3>"+table(["Area","Quantile forest","Anchored Chronos-Bolt"],
              [[z,*[num(q["p10"])+" to "+num(q["p90"]) for m in ("quantile_forest","chronos_bolt") for q in [records[-1]["zones"][z][m]]]] for z in ZONES])
    parts.append(disclosure("How reliable are the price intervals?",risk+"<h3>Historical</h3>"+bands(study,labels)+"<h3>Live</h3>"+bands(live,labels)))
    money=("<p>A buyer can run the same flat 1 MWh daily workload at a facility in NO1 or NO2. Each policy picks the cheaper forecast before the auction. The default splits the work equally.</p>"
           "<p>Net savings deduct EUR 1 per MWh diverted from the equal split. A full switch diverts 0.5 MWh and costs EUR 0.50. Grid charges, taxes and equipment costs are excluded.</p>")
    if records:
        money+="<h3>Latest paper allocations</h3>"+table(["Model","Share in NO1","Share in NO2"],
               [[labels[m],rate(v),rate(1-v)] for m,v in records[-1]["paperShareNO1"].items()])
    parts.append(disclosure("Paper portfolio · flexible procurement",
        money+"<h3>Historical cost savings</h3>"+paper(study,labels)+"<h3>Live cost savings</h3>"+paper(live,labels)
        +linkrow([("All historical decisions","/data/model-lab-procurement.csv.gz"),("Contract and quote checks","/tools/#trader")]),anchor="paper-portfolio"))
    method=("<p>The Nordic MLP is an independent five-area neural network inspired by the Nord Pool benchmark. The quantile forest estimates three price quantiles. Anchored Chronos-Bolt uses Amazon’s frozen 9 million parameter weights and the same NO2 adjustment as the benchmark.</p>"
            "<p>All competitors share the same input cutoffs. Local settlement history ends 21 days before delivery. The cleared NO2 anchor ends two days before delivery. Training ends on 10 Nov 2025. Historical revisions and the previously published test period limit the replay. Forward forecasts are frozen separately and keep their actual issue times.</p>")
    parts.append(disclosure("Methods, open-source code and research",method+linkrow([
        ("Nord Pool DNN paper","https://doi.org/10.1016/j.apenergy.2021.116983"),
        ("Quantile forest code","https://github.com/zillow/quantile-forest"),
        ("Chronos weights","https://huggingface.co/amazon/chronos-bolt-tiny")])+linkrow([
        ("Research note","/data/model-lab-method.md"),("Frozen protocol","/data/model-lab-protocol.json"),
        ("Open source","/downloads/power-observatory-source.zip"),("Open model catalogue","/research/open-models/")])))
    updated = max([r["scoredAt"] or r["origin"] for r in records],default=None)
    full(PATH,"Norwegian power model portfolios","Live five-area price calls, historical error, probability intervals and paper procurement portfolios.",
         '<div class="wrap content">'+''.join(parts)+'</div>',modified=updated)
    return live
