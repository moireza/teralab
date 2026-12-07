"""Present forward evidence and paper-market diagnostics without mixing historical tests."""
from live_scorecard import MODELS
from regional_pages import area_answer, area_title, region_section
from ui import *


def live_headline(x):
    f = x["latest"]; lead = x["leader"]
    if not f:
        return card("Next NO2 auction", "<p>The prospective archive is waiting for its first issue.</p>")
    value = f["models"]["ensemble"]
    delta = value - f["models"]["persistence"]
    matched = x["metrics"][0]["scored"]
    featured = (lead["label"] + " · " + snum(lead["mae"], 2) + " EUR/MWh mean absolute error") if lead else f'{matched} of {x["minimumForLeader"]} verified days needed'
    range_ = f["estimatedRange"]
    latest = [("Issued at", f["issuedAt"].replace("T"," ")[:16] + " UTC"),
              ("Versus previous cleared day", snum(delta,2)+" EUR/MWh"),
              ("Hourly study · last 90 days",featured)]
    if range_:
        latest.insert(1,("Empirical 90% range",snum(range_["lower"],2)+" to "+snum(range_["upper"],2)))
    return card("The latest price forecast",f'<p class="reading-meta">NO2 · {day(f["date"])} delivery</p><p class="forecast-big">{snum(value,2)} <small>EUR/MWh</small></p>'+pairs(latest)+linkrow([("Dated forecast","/forecasts/no2/"+f["date"]+"/"),("Original data",f["forecastPath"])]))


def live_health(x):
    run=x["lastCompletedRun"]
    if run:
        mark=run["finishedAt"]
        body=f'<p data-desk-checked="{e(mark)}" class="reading-meta">Latest published check · {e(mark[:16].replace("T"," "))} UTC</p><p>{e(run["status"].title())} · {e(run["operator"].title())} run</p>'
    else:
        body='<p>Waiting for the first pipeline run receipt.</p>'
    return body + '<p class="hint">Daily expected target is updated after the afternoon auction in Oslo. A source delay stays visible until the result becomes available.</p>'


def live_page(x, regional):
    status = stats([("Forecasts released",str(x["issued"]),"days","Archived before their auction"),
                    ("Auction outcomes",str(x["scored"]),"verified","Same observed prices for every model"),
                    ("Awaiting outcome",str(x["pending"]),"days",str(len(x["missing"]))+" target dates without a forecast"),
                    ("Rank after",str(x["minimumForLeader"]),"verified days","Forward results only")])
    recent = table(["Delivery","Issue in UTC","Ensemble","Cleared","Evidence"],[
        [e(day(a["date"])),e(a["issuedAt"][:16].replace("T"," ")),snum(a["models"]["ensemble"],2),snum(a["actual"],2),
         href("Dated forecast","/forecasts/no2/"+a["date"]+"/")+(" · "+href("Score",a["scorePath"]) if a["scorePath"] else " · Pending")]
        for a in reversed(x["releases"])],safe=True)
    metrics = table(["Forecast","Matched days","MAE EUR/MWh","Wins","Losses","Ties","Win rate","Direction"],[
        [m["label"],m["scored"],snum(m["mae"],2),m["wins"],m["losses"],m["ties"],
         snum(m["winRatePct"],1)+"%" if m["scored"] else "Pending",str(m["directionCorrect"])+" / "+str(m["directionEligible"])]
         for m in x["metrics"]])
    rows = [[a["date"],a["actual"],a["models"]["ensemble"],a["models"]["persistence"]] for a in x["releases"] if a["actual"] is not None]
    if len(rows) >= 2:
        comparison = chart("live-prices","Forward prices against the auction","Only real forecast receipts with a verified auction are plotted.",rows,
                           [("Auction",GREEN),("Ensemble",CORAL),("Previous day",DARKBLUE)],"EUR/MWh",downloads="/data/forward-evaluation.csv")
    else:
        comparison = card("Forward record",pairs([("Verified auctions",str(x["scored"])),("Awaiting clearance",str(x["pending"])),("Minimum for ranking",str(x["minimumForLeader"])+" verified days")])+linkrow([("View the update log","/updates/")]))
    runs = table(["Completion in UTC","Target","Source checks","Mode"],[[r["finishedAt"][:16].replace("T"," "),r["target"],
        " · ".join(s["step"]+" "+s["status"] for s in r["steps"]),r["operator"]] for r in x["recentRuns"]])
    failed = " · ".join(x["missing"][-10:]) if x["missing"] else "None recorded"
    proof = card("Publication method", "<p>Forecast JSON is written once. A score is added separately after the auction and carries the forecast’s SHA-256. Site releases and the Git history preserve public versions. A hash verifies file integrity. The public release history establishes when it was visible.</p>"
                 "<p class=\"footnote rule\">The previous delivery day is an observable benchmark. An executable futures bid or ask for the same contract would require licensed pre-decision quotes and actual execution assumptions.</p>"
                 + linkrow([("Market rules","https://www.nordpoolgroup.com/en/the-power-market/Day-ahead-market/"),("Paper futures desk","/tools/#trader"),("Complete historical tests","/models/")]))
    description = area_answer("NO2", regional)
    body = head(area_title("NO2")+".", description)
    body += region_section("NO2", regional) + major("Hourly price study",anchor="hourly-study")
    body += '<div class="start-grid">' + live_headline(x) + comparison + '</div>'
    f=x["latest"]
    if f:
        cleared="Auction pending" if f["actual"] is None else snum(f["actual"],2)+" EUR/MWh"
        model_rows=[[MODELS[k],snum(f["models"][k],2),snum(f["models"][k]-f["models"]["persistence"],2),
                     snum(abs(f["models"][k]-f["actual"]),2) if f["actual"] is not None else "Pending"] for k in MODELS]
        body+=major("The latest call by model",day(f["date"])+" delivery · "+cleared)
        body+=card("Forecast and disagreement",table(["Model or reference","EUR/MWh","Gap to previous clearing","Absolute error"],model_rows),
                   "A positive gap projects a higher price than the preceding delivery day. Once the auction clears, every error appears against the same observed result.")
    body += major("Forward model comparison","The rolling 90-day window uses the same delivery dates for every model.")
    bounds=x["rangeCoverage"]
    bounds_note='<p class="hint rule">Empirical interval coverage · '+str(bounds["covered"])+' of '+str(bounds["scored"])+' forward outcomes with a published range.</p>' if bounds["scored"] else '<p class="hint rule">Forecast range coverage awaits the first verified auction.</p>'
    score_body=metrics+bounds_note+'<p class="hint">A win means a lower absolute error than carrying forward the previous cleared day. Ties count in the denominator.</p>'
    if x["scored"]:
        body += card("Leaderboard",score_body)
    else:
        body += '<p>Awaiting the first auction result.</p>'+disclosure("Read the scoring rules and empty leaderboard", score_body)
    body += major("Original releases")+card("Forecast and result register",recent+linkrow([("CSV results","/data/forward-evaluation.csv"),("Machine-readable scorecard","/data/live-scorecard.json")]))
    body += disclosure("Related data and studies",linkrow([("Hourly replay of the first issue","/data/forward/2026-12-07.hourly-replay.json"),("Forward weather scorecard","/weather/forward/"),("Balancing prices and risk","/market/balancing/"),("Open model review","/research/open-models/")]))
    trial=read("challenger.json")
    c=trial["metrics"]; comparison=trial["comparisons"]["ensemble"]
    text=(pairs([("CatBoost challenger",snum(c["challenger"]["mae"],2)+" EUR/MWh"),("Four-model ensemble",snum(c["ensemble"]["mae"],2)+" EUR/MWh"),
                 ("Closer / further / tied",f'{comparison["wins"]} / {comparison["losses"]} / {comparison["ties"]} matched days')])
          +'<p class="hint">Mean absolute error on the same delivery days. '
          +("The main ensemble remains in place.</p>" if c["challenger"]["mae"]>=c["ensemble"]["mae"] else "The challenger is ahead. The main ensemble stays until a scheduled review.</p>"))
    shadow_rows=[]
    for path in sorted((DATA/"forward").glob("*.challenger.forecast.json"),reverse=True)[:30]:
        item=json.loads(path.read_text()); target=item["target"]; result=path.with_name(target+".challenger.score.json");verified=json.loads(result.read_text()) if result.exists() else None
        shadow_rows.append([e(day(target)),e(item["origin"][:16].replace("T"," ")),snum(item["models"]["mlforecast_catboost"],2),href("Original", "/data/forward/"+path.name),href("Outcome", "/data/forward/"+result.name) if verified else "Pending"])
    if shadow_rows:
        text+=table(["Delivery","Issued in UTC","EUR/MWh","Record","Score"],shadow_rows,safe=True)
    body += disclosure("Read more about the CatBoost challenger",text+linkrow([("Daily challenger predictions","/data/challenger-daily.csv"),("Method and measured runtime","/data/challenger.json"),("Open model review","/research/open-models/")]))
    body += disclosure("How releases are verified",proof)+disclosure("Run history and coverage",live_health(x)+status+runs+f'<p class="footnote rule">Recent missing targets · {e(failed)}</p>'+href("Full update log","/updates/"))
    full("/forecasts/no2/",area_title("NO2"),description,
         '<div class="wrap content">'+body+'</div>',"Models")
