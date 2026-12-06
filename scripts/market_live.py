"""Five-area balancing dashboard and forward weather records."""
from ui import *


def short_utc(stamp):
    return str(stamp)[:16].replace("T", " ")


def balance_pages():
    data = read("balancing.json")
    latest = data["latest_day"]
    window = data["window"]
    source = data["source"]
    risk = data["risk"]
    historical = risk["historical"]
    prospective = risk.get("previously_issued",[])
    forecast = risk["future"]
    for zone, area in ZONES.items():
        item = latest["zones"][zone]
        values = item["metrics"]
        zone_compare = table(["Zone","Mean spread EUR/MWh","Mean absolute spread","Quarters ≥ 50 EUR/MWh","Up","Down"],
            [[name,snum(row["metrics"]["mean_spread_eur_mwh"],2),snum(row["metrics"]["mean_abs_spread_eur_mwh"],2),
              row["metrics"]["large_spread_quarters"],
              row["metrics"]["direction_quarters"].get("up",0),row["metrics"]["direction_quarters"].get("down",0)] for name,row in latest["zones"].items()])
        dst = latest["utc"]
        rows = [[short_utc(t),a,b] for t,a,b in zip(dst,item["imbalance_eur_mwh"],item["day_ahead_reference_eur_mwh"],strict=True)]
        flow = chart("imbalance-day","Settlement versus the day-ahead reference","Quarter-hourly eSett outcomes for the latest complete local delivery day. Chart times are UTC.",rows,
                     [("Imbalance settlement",CORAL),("Day-ahead reference",GREEN)],"EUR/MWh",downloads="/data/balancing.csv")
        history_rows = [[d["date"],d["zones"][zone]["mean_abs_spread_eur_mwh"],d["zones"][zone]["volume_weighted_mean_abs_spread_eur_mwh"]] for d in data["daily"]]
        history_plot = chart("imbalance-history","Imbalance exposure through time","The average absolute spread per quarter and the average weighted by reported settled MWh.",history_rows,
                             [("Time-weighted",DARKBLUE),("MWh-weighted",CORAL)],"EUR/MWh",[("30 days",30),("Full window",len(history_rows))],30,"/data/balancing.csv")
        proj = forecast["zones"].get(zone)
        if proj:
            probabilities = [[short_utc(t),p*100,proj["baseline_probability"]*100] for t,p in zip(forecast["utc"],proj["probability"],strict=True)]
            forecast_plot = chart("imbalance-risk","Probability of a spread of 50 EUR/MWh or more","Next 24 hours from "+short_utc(forecast["issued_utc"])+" UTC. Probability refers to either direction.",probabilities,
                                  [("Zone and clock hour",CORAL),("Zone-only baseline",GREEN)],"% probability",downloads="/data/balancing.json")
        else:
            forecast_plot = card("Probability forecast","<p>The model is waiting for sufficient completed training days for this area.</p>")
        s = historical["zones"][zone]
        replay = card("Historical probability check",pairs([("Quarter-hours scored",snum(s["n"],0)),
             ("Occurrences",snum(s["events"],0)),("Brier score",snum(s["brier"],4)),("Area-only baseline",snum(s["baseline_brier"],4)),
             ("Relative Brier improvement",snum(s["brier_skill"]*100,2)+"%" if s["brier_skill"] is not None else "Pending")])
             +linkrow([("Every probability and outcome","/data/balancing-risk.csv")]),"Earlier records train each estimate. The retrospective evaluation compares both methods on the same intervals.")
        n = stats([("Mean imbalance price",snum(values["mean_imbalance_eur_mwh"],2),"EUR/MWh",day(latest["date"])),
                   ("Absolute spread",snum(values["mean_abs_spread_eur_mwh"],2),"EUR/MWh","Mean deviation from the day-ahead reference"),
                   ("Large-spread quarters",str(values["large_spread_quarters"]),"of "+str(values["expected_quarters"]),"Absolute spread at least 50 EUR/MWh"),
                   ("Latest complete volume",day(data["latest_complete_volume_date"]),"","All five areas")])
        nav = '<div class="zones" aria-label="Select balancing area">'+''.join(
            f'<a href="/market/balancing/{z.lower()}/"'+(' aria-current="page"' if z==zone else '')+f'>{z}</a>' for z in ZONES)+'</div>'
        body=head(zone+" imbalance prices.","Track what balance-responsible parties settled after delivery, relative to each area’s day-ahead reference.")
        body+='<div class="subbar">'+nav+'<p class="hint">Retrieved '+short_utc(data["as_of_utc"])+' UTC · eSett</p></div>'+n+flow
        body+=major("Exposure by bidding zone","All figures use the same completed local delivery day.")+card("Same-day area comparison",zone_compare+linkrow([("eSett price portal",source["price_table"]),("CC0 source terms",source["terms"])]))
        body+='<div class="space">'+history_plot+'</div>'+major("Balancing risk model","A simple daily benchmark estimates how often the imbalance spread exceeds the threshold by area and Oslo clock hour.")
        body+='<div class="start-grid">'+forecast_plot+replay+'</div>'
        if not prospective:
            body+='<p class="hint space">The first live risk release awaits settlement. It will be scored separately when the required quarters become available.</p>'
        else:
            body+=linkrow([('Prior risk forecasts and outcomes','/data/balancing.json')])
        body+=major("Settlement data scope")+card("Published price and volume vintages",'<p>eSett reports settlement prices, direction and metered imbalances. Volume arrives after the prices. Missing volume stays unavailable. Gross settled MWh can include opposing exposures and differs from activated mFRR energy.</p>'
            +pairs([("Price coverage",snum(window["price_area_quarters"],0)+" area-quarters"),("Matched volume",snum(window["volume_area_quarters"],0)+" area-quarters"),("Archive dates",day(window["from"])+" to "+day(window["through"]))])
            +linkrow([("Download full settlement data","/data/balancing.csv"),("Machine-readable snapshot","/data/balancing.json"),("Statnett mFRR market description","https://www.statnett.no/en/for-stakeholders-in-the-power-industry/news-for-the-power-industry/confirmation-of-mfrr-eam-go-live-march-4th-2025/")]))
        full(f"/market/balancing/{zone.lower()}/", area + " imbalance settlement and balancing risk",
             "Quarter-hour imbalance prices, settlement spreads and risk estimates for " + zone + ".",
             '<div class="wrap content">' + body + '</div>', "Market")
    description = "Compare imbalance prices with the day-ahead reference across all five Norwegian bidding zones."
    regions = []
    for zone, area in ZONES.items():
        m = latest["zones"][zone]["metrics"]
        regions.append([href(zone + " · " + area, f"/market/balancing/{zone.lower()}/"),
                        snum(m["mean_imbalance_eur_mwh"], 2), snum(m["mean_day_ahead_reference_eur_mwh"], 2),
                        snum(m["mean_abs_spread_eur_mwh"], 2)])
    summary = (head("Norwegian balancing prices.", description) +
               card("Settlement by area", table(["Price area", "Imbalance", "Day-ahead", "Mean absolute spread"], regions, safe=True),
                    day(data["latest_complete_date"]) + " · EUR/MWh · eSett") +
               disclosure("Settlement data and methodology", "<p>Each area uses the same local delivery date. The spread measures the gap between the imbalance settlement and its day-ahead reference.</p>" +
                          linkrow([("Download the data", "/data/balancing.csv"), ("Release dates", "/updates/")])))
    full("/market/balancing/", "Norwegian balancing market prices and settlement", description,
         '<div class="wrap content">' + summary + '</div>', "Market")


def weather_forward_page():
    w = read("weather-forward.json")
    rows = []
    for zone, models in w["latest"].items():
        for name, f in models.items():
            rows.append([zone,e(f["location"]),e("ECMWF AIFS" if name=="aifs" else name.title()),e(short_utc(f["target_at"])),snum(f["temperature_c"],2),
                        snum(f["wind_ms"],2),href("Original","/data/weather-forward/"+f["record_path"])])
    metrics = table(["Product","Variable","Verified slots","MAE","Persistence pairs","Paired persistence MAE"],[
        [name.title(),k.title(),m["n"],snum(m["mae"],2),m["baseline_pairs"],snum(m["baseline_mae_paired"],2)]
        for name, fields in w["verification"].items() for k,m in fields.items()])
    records = table(["Zone","Station","Forecast","Target in UTC","Temperature °C","Wind m/s","Record"],rows,safe=True)
    recent = []
    for score in w["recent_scores"]:
        path=score.get("record_path")
        if path:
            recent.append([e(str(score.get("id",path))),href("Score JSON","/data/weather-forward/"+path)])
    proof=card("Latest verification files",table(["Forecast observation","File"],recent,safe=True) if recent else "<p>Waiting for the first independent station observations.</p>")
    totals=w["totals"]
    body=head("Forecasts for five stations.","Follow the official MET Norway point forecast, the frozen local correction and ECMWF AIFS Single. Compare each issue with independent station observations as they arrive.")
    body+=stats([("Archived products",str(totals["issued_products"]),"records","MET, calibrated and AIFS"),("Temperature verified",str(totals["scored_temperature"]),"slots","Observation-matched"),("Wind verified",str(totals["scored_wind"]),"slots","Observation-matched"),("Latest run",short_utc(w["updated_at"])[-5:],"UTC",day(w["updated_at"]))])
    body+=card("Latest published forecasts",records,"Station targets are at 12.00 UTC. Each original record includes the data vintage, issue time and source.").strip()
    body+=major("Forecast errors","Temperature and wind are scored as the airport station archive becomes available. The historical weather study remains separate.")
    body+='<div class="cols">'+card("Forward scorecard",metrics)+proof+'</div>'+linkrow([("Download forward weather JSON","/data/weather-forward.json"),("Historical weather methods","/weather/")])
    full("/weather/forward/","Verified live weather forecasts for Norway","Dated MET and calibrated forecast releases, airport observations and weather scorecards for five Norwegian price areas.",'<div class="wrap content">'+body+'</div>',"Weather")
