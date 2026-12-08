from ui import *
from current import current_panel
from individual_forecasts import LIVE_RESULTS, skill_text

NAMES={"ensemble":"Equal-weight ensemble","lear":"LEAR","xgboost":"XGBoost","lightgbm":"LightGBM","nbeatsx":"NBEATSx","persistence":"Previous day","baseline":"Same weekday last week"}
CODES={"lear":("Regularised linear price model","24 hourly LASSO regressions using earlier auction curves, calendar variables and archived weather.","https://github.com/jeslago/epftoolbox"),"xgboost":("Gradient-boosted trees","One pooled hourly regressor fits nonlinear relationships between prices and forecast weather.","https://github.com/dmlc/xgboost"),"lightgbm":("Leaf-wise boosted trees","The pooled hourly estimator uses the same historical features, calendar and output periods.","https://github.com/microsoft/LightGBM"),"nbeatsx":("Neural model with exogenous inputs","Nixtla’s NBEATSx uses residual blocks, a seven-day lookback and forecast weather inputs.","https://github.com/Nixtla/neuralforecast")}
def model_table(p):
    reference = next(m["mae"] for m in p["models"] if m["id"] == "persistence")
    return table(["Forecast","Skill vs previous day","MAE","RMSE","Closer¹","Further¹","Ties¹"],
                 [[m["name"],skill_text(m["mae"],reference),snum(m["mae"],2),snum(m["rmse"],2),
                   m["winsPersistence"],m["lossesPersistence"],m["tiesPersistence"]] for m in p["models"]])
def cases(p):
    cases=[("Largest gain over the previous day","goodcase","bestVsPriorDay"),("Largest loss against the previous day","misscase","worstVsPriorDay")]
    out=[]
    for label,cls,k in cases:
        x=p['examples'][k];ma=abs(x['ensemble']-x['actual']);base=abs(x['persistence']-x['actual'])
        out.append(f'<article class="card {cls}"><h3>{label}</h3><p class="reading-meta">{day(x["date"])}</p>'+pairs([("Published auction mean",snum(x["actual"],2)+" EUR/MWh"),("Model estimate",snum(x["ensemble"],2)),("Previous-day estimate",snum(x["persistence"],2)),("Absolute error, model / previous day",f"{snum(ma,2)} / {snum(base,2)} EUR/MWh")])+'</article>')
    return '<div class="study-grid">'+''.join(out)+'</div>'
def forecast_card(p):
    f=p['forecast'];interval=f['empiricalInterval90']
    return card("First published call",pairs([("Delivery date in NO2",day(f["target"])),("Frozen run, UTC",f["origin"].replace("T"," ").replace("Z"," UTC")),("Equal-weight forecast",snum(f["models"]["ensemble"],2)+" EUR/MWh"),("Empirical 90% range",f'{snum(interval["lower"],2)} to {snum(interval["upper"],2)} EUR/MWh'),("Previous delivery day",snum(f["models"]["persistence"],2)+" EUR/MWh"),("Verified result","See the live forecast register")])+linkrow([("Open forecast record","/forecasts/no2/2026-12-07/"),("Forward register","/forecasts/")]),"Decision-time inputs and model estimates are fixed in the downloadable record.")
def models_page(p):
    m=p['models'][0];per=p['period'];f=p['forecast'];monthly=p['monthly']
    score=stats([("Ensemble error",snum(m["mae"],2),"EUR/MWh","Daily mean absolute error"),("Previous-day error",snum(next(x['mae'] for x in p['models'] if x['id']=='persistence'),2),"EUR/MWh","Same dates and delivery hours"),("Days closer",str(m["winsPersistence"]),"of "+str(m["days"]),"Against the previous delivery day"),("Price direction",snum(m['directionAccuracyPct'],1),"%",str(m["directionCorrect"])+" of "+str(m['directionEvaluable'])+" changes")])
    series=[[x['date'],x['actual'],x['ensemble'],x['persistence']] for x in p['history']]
    trace=chart("price-trace","Forecast and clearing price","Day-ahead mean for the whole local delivery day.",series,[("Cleared",GREEN),("Ensemble",CORAL),("Previous day",DARKBLUE)],"EUR/MWh",[("30 days",30),("90 days",90),("Full test",len(series))],30,"/data/price-ledger.csv")
    cards=[]
    for model in p['models']:
        mid=model['id']
        if mid not in CODES:continue
        name,details,url=CODES[mid]
        cards.append(card(model['name'],f'<p>{e(details)}</p>'+pairs([("MAE",snum(model["mae"],2)+" EUR/MWh"),("First archived forecast",snum(f["models"][mid],2)+" EUR/MWh")])+cite("Method reference" if mid=="lear" else "Upstream project",url),name))
    ab=table(["Model","With weather","Without weather","Reduction in MAE"],[[a['name'],snum(a['withWeatherMae'],2),snum(a['withoutWeatherMae'],2),snum(a['changeMae'],2)] for a in p['ablation']])
    monthplot=chart("monthly-errors","Error by month","Separate means for the scored delivery days in each calendar month.",[[x['month'],x['ensemble'],x['persistence'],x['baseline']] for x in monthly],[("Ensemble",GREEN),("Previous day",CORAL),("Previous week",DARKBLUE)],"EUR/MWh",downloads="/data/price-ledger.csv")
    protocol=''.join('<li>'+e(t)+'</li>' for t in p['protocol'])
    ints=p['intervalEvaluation'];ci=m['maeAdvantageVsPriorDayCI95']
    parts=[head("NO2 hourly price backtests.","This separate NO2 study compares hourly models. The national portfolio tracks our daily models in all five areas."),linkrow([("Hourly NO2 live results","/forecasts/no2/#hourly-study"),("Five-area live results",LIVE_RESULTS),("GitHub model review","/research/open-models/")]),
           score, f'<div class="start-grid">{trace}{forecast_card(p)}</div>',
           major("Hourly NO2 models",f'Weights were fitted on {per["trainingDays"]} days ending {day(per["trainEnd"])}. The following holdout spans {day(per["testStart"])} to {day(per["testEnd"])}.'),
           card("Out-of-sample scorecard",model_table(p)+f'<p class="footnote rule">Errors in EUR/MWh. ¹ Compared with the previous-day benchmark on identical dates. {per["days"]} of {per["scheduledDays"]} scheduled days had usable inputs. Missing weather excluded 7 to 11 April 2026.</p>'),
           major("Model profiles")+'<div class="resource-grid">'+''.join(cards)+'</div>',major("Does forecast weather help?","The ablation refits each model on the same dates, with identical calendar and price inputs. The weather variables are archived forecasts for Kristiansand and Tonstad."),
           '<div class="cols">'+card("Weather ablation",ab,"MAE in EUR/MWh. Lower is better.")+card("Uncertainty and coverage",pairs([("Mean advantage over previous day",snum(next(x['mae'] for x in p['models'] if x['id']=='persistence')-m['mae'],2)+" EUR/MWh"),("95% block-bootstrap interval",f"{snum(ci[0],2)} to {snum(ci[1],2)} EUR/MWh"),("Nominal price interval","90%"),("Historical coverage",f'{ints["covered"]} of {ints["evaluated"]} · {snum(ints["coveragePct"],2)}%'),("Rolling calibration window",str(ints["calibrationDays"])+" scored days")]),"A seven-day block bootstrap preserves short-run serial dependence.")+'</div>',
           '<div class="space">'+monthplot+'</div>',major("Gains and misses","Extreme dates are selected mechanically from the entire evaluation. The complete ledger includes every scored day."),cases(p)]
    hydro=read('reservoir-ablation.json')
    lo,hi=hydro['meanGainCI95']
    panel=card('Do reservoir levels improve the price model?',pairs([('LEAR with price, calendar and weather',snum(hydro['baseline']['mae'],3)+' EUR/MWh'),('Same LEAR with three reservoir inputs',snum(hydro['withReservoir']['mae'],3)+' EUR/MWh'),('Mean reduction in absolute error',snum(hydro['deltaMae'],3)+' EUR/MWh'),('95% paired block interval',snum(lo,3)+' to '+snum(hi,3)+' EUR/MWh'),('Closer / further / tied',f"{hydro['wins']} / {hydro['losses']} / {hydro['ties']}")])+ f'<p class="footnote rule">Both fits use the same {hydro["period"]["days"]} holdout days. The additional inputs are NO2 reservoir filling and its changes over one and four weeks. Every observation was {hydro["ageDaysAtDecision"][0]} to {hydro["ageDaysAtDecision"][1]} days old at the decision. LEAR was chosen for this follow-up after the original test. '+('The interval includes zero, so this test gives little evidence of an incremental forecasting advantage.' if lo<=0<=hi else 'The interval excludes zero for this single exploratory comparison.')+'</p>'+linkrow([('Matched daily predictions','/data/reservoir-ablation-daily.csv'),('Reproduce the reservoir test','/downloads/reservoir-research.zip')]),'Exploratory follow-up. Original forecasts and their scores are preserved.')
    parts.insert(next(i for i,part in enumerate(parts) if 'Error by month' in part),disclosure('Reservoir inputs and price accuracy',panel))
    ledgerrows=[[r["date"],snum(r["actual"],2),snum(r["ensemble"],2),snum(r["persistence"],2),snum(abs(r["ensemble"]-r["actual"]),2)] for r in reversed(p["history"][-12:])]
    parts.extend([major("Daily prediction ledger"),'<div class="card"><div class="model-toggle"><label class="select-label">Model<select id="ledger-model" aria-label="Model">'+''.join(f'<option value="{k}">{e(v)}</option>' for k,v in NAMES.items() if k not in ("baseline","persistence"))+'</select></label><label class="select-label">Against previous day<select id="ledger-outcome" aria-label="Against previous day"><option value="all">All outcomes</option><option value="win">Closer</option><option value="loss">Further</option><option value="tie">Tie</option></select></label><label class="select-label">Period<select id="ledger-count" aria-label="Period"><option value="30">Last 30 scored dates</option><option value="90">Last 90 scored dates</option><option value="9999">Full test</option></select></label></div><div id="ledger-table" aria-live="polite">'+table(["Delivery","Actual","Ensemble","Previous day","Absolute error"],ledgerrows,"scrollbox")+'</div>'+linkrow([("Daily CSV","/data/price-ledger.csv"),("Hourly CSV, compressed","/data/price-hourly-ledger.csv.gz"),("Full model output","/data/price.json")])+'</div>',
          '<details class="details"><summary>Protocol, timestamps and limitations</summary><ol>'+protocol+'</ol><ul>'+''.join('<li>'+e(i)+'</li>' for i in p['limitations'])+'</ul>'+linkrow([("SMARD data use","https://www.smard.de/en/datennutzung"),("Fixed-lead weather archive","https://open-meteo.com/en/docs/previous-runs-api"),("Complete modelling source","https://github.com/moireza/teralab/archive/refs/heads/main.zip")])+'</details>'])
    full("/models/","Price models","NO2 price forecasts, reproducible holdout results, weather ablation and dated open forecasts.",'<div class="wrap content">'+''.join(parts)+'</div>',"Models",{"ledger":p["history"]})
def weather_page(w,zone,overview=False):
    if overview:
        forward = read("weather-forward.json")["latest"]
        stations = []
        for code, region in ZONES.items():
            release = forward.get(code, {}).get("official", {})
            place = w["locations"][code]["name"]
            stations.append([href(code + " · " + place, zone_url("weather", code)),
                             day(release.get("target_at")), snum(release.get("temperature_c"), 1),
                             snum(release.get("wind_ms"), 1)])
        description = "Compare MET Norway temperature and wind forecasts for five stations across the Norwegian power market."
        body = (head("Weather across Norway.", description) +
                card("Station outlooks", table(["Area and station", "Noon UTC", "Temperature, °C", "Wind, m/s"], stations, safe=True),
                     "Each row shows the latest archived MET Norway outlook for that station.") +
                href("Compare models and observed weather", "/weather/forward/") +
                disclosure("Station methods and data", linkrow([("Official forecasts", "/data/weather-forward.json"),
                           ("Historical station study", "/data/weather.json")])))
        full("/weather/", "Norwegian power market weather forecasts by station", description,
             '<div class="wrap content">' + body + '</div>')
        return
    station=w['locations'][zone]
    official=read('met-forecast-snapshot.json')['locations'][zone]
    future=station['forecast']
    recent=read('weather-forward.json')['latest'].get(zone,{}).get('calibrated')
    vals=future['values']
    live_temp=recent['temperature_c'] if recent else vals['temperature']['value']
    live_wind=recent['wind_ms'] if recent else vals['wind']['value']
    interval=day(recent['target_at'] if recent else future['valid_utc'])+" · 12 UTC"
    metrics=station['metrics']; globalm=w['metrics'];temp=metrics['temperature'];wind=metrics['wind'];rain=metrics['rain']
    stat=stats([("Air temperature",snum(live_temp,1),"°C",interval),("Wind speed",snum(live_wind,1),"m/s",interval),("Air temperature MAE",snum(temp['mae'],2),"°C",str(temp['n'])+" historical station-days"),("Wind speed MAE",snum(wind['mae'],2),"m/s",str(wind['n'])+" historical station-days")])
    historic=[[r['date'],r['observed'],r['model'],r['baseline']] for r in station['history']]
    hist=chart("station-history","Station temperature","Latest published evaluation samples. One measurement per eligible date at 12 UTC.",historic,[("Station",GREEN),("Calibrated",CORAL),("Persistence",DARKBLUE)],"°C",downloads="/data/weather-ledger.csv")
    officialtab=table(["Date","12 UTC °C","12 UTC m/s","Precip. mm¹"],[[day(r['date']),snum(r['temperature_c'],1),snum(r['wind_ms'],1),snum(r['precipitation_24h_mm'],1)] for r in official['daily']])
    compare=[]
    for metric,label in [("temperature","Temperature"),("wind","Wind"),("rain","Precipitation")]:
        row=metrics[metric]
        compare.append([label+' ('+row['unit']+')',snum(row['mae'],2),snum(row['raw_mae'],2),snum(row['baseline_mae'],2),row['n'],row['wins'],row['losses'],row['ties']])
    pooled=table(["Target","Calibrated","Raw","Persistence","Coverage"],[[name+' ('+globalm[k]['unit']+')',snum(globalm[k]['mae'],3),snum(globalm[k]['raw_mae'],3),snum(globalm[k]['baseline_mae'],3),str(globalm[k]['n'])+' / '+str(globalm[k]['scheduled'])] for k,name in [("temperature","Temperature"),("wind","Wind"),("rain","Precipitation")]])
    score='Airport measurements verify temperature and wind. The common precipitation reference is hourly ERA5 gridded reanalysis. These are local verification sites; differences between inland, coastal and mountain weather can matter for power prices.'
    parts=[head(station['name']+" weather.","Compare the official MET Norway outlook with station-calibrated forecasts and their historical errors."),
           '<div class="subbar">'+zones("weather",zone)+'<p class="hint">One verification location per bidding zone · temperatures and wind at 12 UTC</p></div>',stat,
           linkrow([('Forward weather scorecard','/weather/forward/'),('Open weather models','/research/open-models/')]),
           current_panel('weather',zone,official['source'],'Current MET Norway point forecast',station['lat'],station['lon']),
           '<div class="cols">'+card("Original calibration example",pairs([("Location",station['name']),("Target time",future['valid_utc'].replace('T',' ').replace('Z',' UTC')),("Archived input","Forecast at nominal 24-hour lead"),("Model completed",future['computed_at'].replace('T',' ').replace('Z',' UTC')),("Time to observation at completion",snum(future['hours_ahead_at_computation'],2)+" hours"),("Raw archived air temperature",snum(vals['temperature']['raw'],1)+" °C"),("Raw archived wind speed",snum(vals['wind']['raw'],1)+" m/s"),("Calibrated hourly precipitation",snum(vals['rain']['value'],2)+" mm")])+cite("Download forecast inputs and results","/data/weather.json"),"A frozen model applies a site-specific correction learned in 2025.")+card("MET Norway outlook",officialtab+'<p class="footnote rule">¹ Precipitation is the complete UTC-day total where available. Temperature and wind are values at 12 UTC. This official run has its own issue time.</p>'+cite("Original MET forecast service",official['source']),"Official issue "+official['issued_at'].replace('T',' ').replace('Z',' UTC'))+'</div>',
           '<div class="space">'+hist+'</div>',major("Station forecast verification",f'Frozen calibration. The evaluation runs from {day(w["test_start"])} to {day(w["test_end"])}. Wins and losses use previous-day persistence.'),
           card("Accuracy in "+zone,table(["Target / unit","Model MAE","Raw MAE","Persistence MAE","Scored","Closer","Further","Ties"],compare)+f'<p class="footnote rule">{score}</p>'),
           '<div class="cols space">'+card("All five stations",pooled,"Pooled absolute errors. Data coverage differs by variable.")+card("What the model missed",'<p>Temperature and wind improved on the raw forecast across the five sites. The rain correction raised the hourly precipitation MAE from '+snum(globalm['rain']['raw_mae'],3)+' to '+snum(globalm['rain']['mae'],3)+' mm. A simpler forecast performs better on this measure.</p>'+linkrow([("Verification ledger","/data/weather-ledger.csv"),("Sources and methods","/about/")]))+'</div>']
    parts = parts[:5] + [parts[5], disclosure("Read more about the historical station test", "".join(parts[6:]))]
    path=zone_url("weather",zone)
    full(path,station['name']+" weather forecast","Official and locally calibrated weather forecasts, observations and backtests for "+zone+".",'<div class="wrap content">'+''.join(parts)+'</div>',"Weather")
