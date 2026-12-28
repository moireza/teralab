from ui import *
from current import current_panel
from individual_forecasts import LIVE_RESULTS, skill_text
from nb_text import nb

NAMES={"ensemble":"Ensemble med lik vekt","lear":"LEAR","xgboost":"XGBoost","lightgbm":"LightGBM","nbeatsx":"NBEATSx","persistence":"Forrige dag","baseline":"Samme ukedag forrige uke"}
CODES={"lear":("Regularisert lineær prismodell","24 timesvise LASSO-regresjoner på asinh-skala, med straff valgt etter AIC, basert på tidligere auksjonskurver, kalendervariabler og arkivert vær.","https://github.com/jeslago/epftoolbox"),"xgboost":("Gradientforsterkede trær","Én felles timesmodell tilpasser ikke-lineære sammenhenger mellom priser og værvarsel.","https://github.com/dmlc/xgboost"),"lightgbm":("Bladvis forsterkede trær","Den felles timesmodellen bruker de samme historiske variablene, kalenderen og utdataperiodene.","https://github.com/microsoft/LightGBM"),"nbeatsx":("Nevralt nettverk med eksterne inndata","Nixtlas NBEATSx bruker residualblokker, sju dagers tilbakeblikk og værvarsel som inndata.","https://github.com/Nixtla/neuralforecast")}
def model_table(p):
    reference = next(m["mae"] for m in p["models"] if m["id"] == "persistence")
    return table(["Prognose","Forbedring mot forrige dag","MAE","RMSE","Nærmere¹","Lenger unna¹","Uavgjort¹"],
                 [[nb(m["name"]),skill_text(m["mae"],reference),snum(m["mae"],2),snum(m["rmse"],2),
                   m["winsPersistence"],m["lossesPersistence"],m["tiesPersistence"]] for m in p["models"]])
def cases(p):
    cases=[("Største gevinst mot forrige dag","goodcase","bestVsPriorDay"),("Største tap mot forrige dag","misscase","worstVsPriorDay")]
    out=[]
    for label,cls,k in cases:
        x=p['examples'][k];ma=abs(x['ensemble']-x['actual']);base=abs(x['persistence']-x['actual'])
        out.append(f'<article class="card {cls}"><h3>{label}</h3><p class="reading-meta">{day(x["date"])}</p>'+pairs([("Publisert auksjonsgjennomsnitt",snum(x["actual"],2)+" EUR/MWh"),("Modellestimat",snum(x["ensemble"],2)),("Estimat for forrige dag",snum(x["persistence"],2)),("Absolutt feil, modell / forrige dag",f"{snum(ma,2)} / {snum(base,2)} EUR/MWh")])+'</article>')
    return '<div class="study-grid">'+''.join(out)+'</div>'
def forecast_card(p):
    f=p['forecast'];interval=f['empiricalInterval90']
    return card("Første publiserte prognose",pairs([("Leveringsdato i NO2",day(f["target"])),("Låst kjøring, UTC",f["origin"].replace("T"," ").replace("Z"," UTC")),("Prognose med lik vekt",snum(f["models"]["ensemble"],2)+" EUR/MWh"),("Empirisk 90 %-intervall",f'{snum(interval["lower"],2)} til {snum(interval["upper"],2)} EUR/MWh'),("Forrige leveringsdøgn",snum(f["models"]["persistence"],2)+" EUR/MWh"),("Verifisert resultat","Se det løpende prognoseregisteret")])+linkrow([("Åpne prognoseposten","/forecasts/no2/2026-12-07/"),("Fremtidig prognoseregister","/forecasts/")]),"Inndata og modellestimater på beslutningstidspunktet er låst i den nedlastbare filen.")
def models_page(p):
    m=p['models'][0];per=p['period'];f=p['forecast'];monthly=p['monthly']
    score=stats([("Ensemblefeil",snum(m["mae"],2),"EUR/MWh","Daglig gjennomsnittlig absoluttfeil"),("Feil, forrige dag",snum(next(x['mae'] for x in p['models'] if x['id']=='persistence'),2),"EUR/MWh","Samme datoer og leveringstimer"),("Dager nærmere",str(m["winsPersistence"]),"av "+str(m["days"]),"Mot forrige leveringsdøgn"),("Prisretning",snum(m['directionAccuracyPct'],1),"%",str(m["directionCorrect"])+" av "+str(m['directionEvaluable'])+" endringer")])
    series=[[x['date'],x['actual'],x['ensemble'],x['persistence']] for x in p['history']]
    trace=chart("price-trace","Prognose og klareringspris","Døgnmiddel i døgnmarkedet for hele det lokale leveringsdøgnet.",series,[("Klarert",GREEN),("Ensemble",CORAL),("Forrige dag",DARKBLUE)],"EUR/MWh",[("30 d",30),("90 d",90),("Hele testen",len(series))],30,"/data/price-ledger.csv")
    cards=[]
    for model in p['models']:
        mid=model['id']
        if mid not in CODES:continue
        name,details,url=CODES[mid]
        cards.append(card(model['name'],f'<p>{e(details)}</p>'+pairs([("MAE",snum(model["mae"],2)+" EUR/MWh"),("Første arkiverte prognose",snum(f["models"][mid],2)+" EUR/MWh")])+cite("Metodereferanse" if mid=="lear" else "Opprinnelig prosjekt",url),name))
    ab=table(["Modell","Med vær","Uten vær","Reduksjon i MAE"],[[nb(a['name']),snum(a['withWeatherMae'],2),snum(a['withoutWeatherMae'],2),snum(a['changeMae'],2)] for a in p['ablation']])
    monthplot=chart("monthly-errors","Feil per måned","Separate gjennomsnitt for de vurderte leveringsdøgnene i hver kalendermåned.",[[x['month'],x['ensemble'],x['persistence'],x['baseline']] for x in monthly],[("Ensemble",GREEN),("Forrige dag",CORAL),("Forrige uke",DARKBLUE)],"EUR/MWh",downloads="/data/price-ledger.csv")
    protocol=''.join('<li>'+e(nb(t))+'</li>' for t in p['protocol'])
    ints=p['intervalEvaluation'];ci=m['maeAdvantageVsPriorDayCI95']
    parts=[head("Timesvise backtester for NO2-pris.","Denne separate NO2-studien sammenligner timesmodeller. Den nasjonale modellporteføljen følger våre daglige modeller i alle fem prisområdene."),linkrow([("Løpende timesresultater for NO2","/forecasts/no2/#hourly-study"),("Løpende resultater for fem prisområder",LIVE_RESULTS),("Gjennomgang av modeller på GitHub","/research/open-models/")]),
           score, f'<div class="start-grid">{trace}{forecast_card(p)}</div>',
           major("Timesmodeller for NO2",f'Modellene estimeres på nytt før hvert testdøgn, på opptil {per["window"]} foregående leveringsdøgn. Testperioden går fra {day(per["testStart"])} til {day(per["testEnd"])}.'),
           card("Resultatkort utenfor utvalget",model_table(p)+f'<p class="footnote rule">Feil i EUR/MWh. ¹ Sammenlignet med referanseprognosen for forrige dag på identiske datoer. {per["days"]} av {per["scheduledDays"]} planlagte dager hadde brukbare inndata. Manglende værdata utelot 7. til 11. april 2026.</p>'),
           major("Modellprofiler")+'<div class="resource-grid">'+''.join(cards)+'</div>',major("Hjelper værvarselet?","Testen tilpasser hver modell på nytt på de samme datoene, med identiske kalender- og prisinndata. Værvariablene er arkiverte værvarsler for Kristiansand og Tonstad."),
           '<div class="cols">'+card("Test med og uten vær",ab,"MAE i EUR/MWh. Lavere er bedre.")+card("Usikkerhet og dekning",pairs([("Gjennomsnittlig fordel mot forrige dag",snum(next(x['mae'] for x in p['models'] if x['id']=='persistence')-m['mae'],2)+" EUR/MWh"),("95 % konfidensintervall (blokk-bootstrap)",f"{snum(ci[0],2)} til {snum(ci[1],2)} EUR/MWh"),("Nominelt prisintervall","90 %"),("Historisk dekning",f'{ints["covered"]} av {ints["evaluated"]} · {snum(ints["coveragePct"],2)} %'),("Rullerende kalibreringsvindu",str(ints["calibrationDays"])+" vurderte dager")]),"En blokk-bootstrap med sju dager bevarer den korte tidsavhengigheten i dataene.")+'</div>',
           '<div class="space">'+monthplot+'</div>',major("Gevinster og bom","Ekstreme datoer velges mekanisk fra hele evalueringen. Den fullstendige oversikten inneholder alle vurderte dager."),cases(p)]
    hydro=read('reservoir-ablation.json')
    lo,hi=hydro['meanGainCI95']
    panel=card('Forbedrer magasinfyllingen prismodellen?',pairs([('LEAR med pris, kalender og vær',snum(hydro['baseline']['mae'],3)+' EUR/MWh'),('Samme LEAR med tre magasininndata',snum(hydro['withReservoir']['mae'],3)+' EUR/MWh'),('Gjennomsnittlig reduksjon i absoluttfeil',snum(hydro['deltaMae'],3)+' EUR/MWh'),('95 % parvist konfidensintervall (blokk)',snum(lo,3)+' til '+snum(hi,3)+' EUR/MWh'),('Nærmere / lenger unna / uavgjort',f"{hydro['wins']} / {hydro['losses']} / {hydro['ties']}")])+ f'<p class="footnote rule">Begge tilpasningene bruker de samme {hydro["period"]["days"]} testdagene. De ekstra inndataene er magasinfyllingen i NO2 og endringen i den over én og fire uker. Hver observasjon var {hydro["ageDaysAtDecision"][0]} til {hydro["ageDaysAtDecision"][1]} dager gammel på beslutningstidspunktet. LEAR ble valgt for denne oppfølgingen etter den opprinnelige testen. '+('Intervallet inneholder null, så testen gir lite belegg for en tilleggsfordel i prognosene.' if lo<=0<=hi else 'Intervallet utelukker null i denne ene utforskende sammenligningen.')+'</p>'+linkrow([('Sammenlignede daglige prognoser','/data/reservoir-ablation-daily.csv'),('Gjenskap magasintesten','/downloads/reservoir-research.zip')]),'Utforskende oppfølging.')
    parts.insert(next(i for i,part in enumerate(parts) if 'Feil per måned' in part),disclosure('Magasininndata og prisnøyaktighet',panel))
    ledgerrows=[[r["date"],snum(r["actual"],2),snum(r["ensemble"],2),snum(r["persistence"],2),snum(abs(r["ensemble"]-r["actual"]),2)] for r in reversed(p["history"][-12:])]
    parts.extend([major("Daglig prognoselogg"),'<div class="card"><div class="model-toggle"><label class="select-label">Modell<select id="ledger-model" aria-label="Modell">'+''.join(f'<option value="{k}">{e(v)}</option>' for k,v in NAMES.items() if k not in ("baseline","persistence"))+'</select></label><label class="select-label">Mot forrige dag<select id="ledger-outcome" aria-label="Mot forrige dag"><option value="all">Alle utfall</option><option value="win">Nærmere</option><option value="loss">Lenger unna</option><option value="tie">Uavgjort</option></select></label><label class="select-label">Periode<select id="ledger-count" aria-label="Periode"><option value="30">Siste 30 vurderte datoer</option><option value="90">Siste 90 vurderte datoer</option><option value="9999">Hele testen</option></select></label></div><div id="ledger-table" aria-live="polite">'+table(["Levering","Faktisk","Ensemble","Forrige dag","Absolutt feil"],ledgerrows,"scrollbox")+'</div>'+linkrow([("Daglig CSV","/data/price-ledger.csv"),("Timesvis CSV, komprimert","/data/price-hourly-ledger.csv.gz"),("Full modellutdata","/data/price.json")])+'</div>',
          '<details class="details"><summary>Protokoll, tidsstempler og begrensninger</summary><ol>'+protocol+'</ol><ul>'+''.join('<li>'+e(nb(i))+'</li>' for i in p['limitations'])+'</ul>'+linkrow([("Bruk av SMARD-data","https://www.smard.de/en/datennutzung"),("Værarkiv med fast ledetid","https://open-meteo.com/en/docs/previous-runs-api"),("Fullstendig modellkode","https://github.com/moireza/teralab/archive/refs/heads/main.zip")])+'</details>'])
    full("/models/","Prismodeller","NO2-prisprognoser, reproduserbare testresultater, værtest og daterte åpne prognoser.",'<div class="wrap content">'+''.join(parts)+'</div>',"Models",{"ledger":p["history"]})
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
        description = "Sammenlign værvarsler for temperatur og vind fra Meteorologisk institutt for fem stasjoner i det norske kraftmarkedet."
        body = (head("Vær i Norge.", description) +
                card("Stasjonsvarsler", table(["Område og stasjon", "Kl. 12 UTC", "Temperatur, °C", "Vind, m/s"], stations, safe=True),
                     "Hver rad viser det siste arkiverte varselet fra Meteorologisk institutt for stasjonen.") +
                href("Sammenlign modeller og observert vær", "/weather/forward/") +
                disclosure("Stasjonsmetoder og data", linkrow([("Offisielle værvarsler", "/data/weather-forward.json"),
                           ("Historisk stasjonsstudie", "/data/weather.json")])))
        full("/weather/", "Værvarsler for det norske kraftmarkedet per stasjon", description,
             '<div class="wrap content">' + body + '</div>')
        return
    station=w['locations'][zone]
    official=read('met-forecast-snapshot.json')['locations'][zone]
    future=station['forecast']
    recent=read('weather-forward.json')['latest'].get(zone,{}).get('calibrated')
    vals=future['values']
    live_temp=recent['temperature_c'] if recent else vals['temperature']['value']
    live_wind=recent['wind_ms'] if recent else vals['wind']['value']
    interval=day(recent['target_at'] if recent else future['valid_utc'])+" · kl. 12 UTC"
    metrics=station['metrics']; globalm=w['metrics'];temp=metrics['temperature'];wind=metrics['wind'];rain=metrics['rain']
    stat=stats([("Lufttemperatur",snum(live_temp,1),"°C",interval),("Vindhastighet",snum(live_wind,1),"m/s",interval),("MAE for lufttemperatur",snum(temp['mae'],2),"°C",str(temp['n'])+" historiske stasjonsdøgn"),("MAE for vindhastighet",snum(wind['mae'],2),"m/s",str(wind['n'])+" historiske stasjonsdøgn")])
    historic=[[r['date'],r['observed'],r['model'],r['baseline']] for r in station['history']]
    hist=chart("station-history","Stasjonstemperatur","Siste publiserte evalueringsprøver. Én måling per aktuell dato kl. 12 UTC.",historic,[("Stasjon",GREEN),("Kalibrert",CORAL),("Persistens",DARKBLUE)],"°C",downloads="/data/weather-ledger.csv")
    officialtab=table(["Dato","12 UTC °C","12 UTC m/s","Nedbør mm¹"],[[day(r['date']),snum(r['temperature_c'],1),snum(r['wind_ms'],1),snum(r['precipitation_24h_mm'],1)] for r in official['daily']])
    compare=[]
    for metric,label in [("temperature","Temperatur"),("wind","Vind"),("rain","Nedbør")]:
        row=metrics[metric]
        compare.append([label+' ('+row['unit']+')',snum(row['mae'],2),snum(row['raw_mae'],2),snum(row['baseline_mae'],2),row['n'],row['wins'],row['losses'],row['ties']])
    pooled=table(["Variabel","Kalibrert","Rå","Persistens","Dekning"],[[name+' ('+globalm[k]['unit']+')',snum(globalm[k]['mae'],3),snum(globalm[k]['raw_mae'],3),snum(globalm[k]['baseline_mae'],3),str(globalm[k]['n'])+' / '+str(globalm[k]['scheduled'])] for k,name in [("temperature","Temperatur"),("wind","Vind"),("rain","Nedbør")]])
    score='Flyplassmålinger verifiserer temperatur og vind. Den felles referansen for nedbør er timesvis ERA5-reanalyse på rutenett. Dette er lokale verifikasjonssteder, og forskjeller mellom innland, kyst og fjell kan ha betydning for kraftprisene.'
    parts=[head("Vær i "+station['name']+".","Sammenlign det offisielle varselet fra Meteorologisk institutt med stasjonskalibrerte værvarsler og deres historiske feil."),
           '<div class="subbar">'+zones("weather",zone)+'<p class="hint">Ett verifikasjonssted per prisområde · temperatur og vind kl. 12 UTC</p></div>',stat,
           linkrow([('Resultatkort for værvarsler fremover','/weather/forward/'),('Åpne værmodeller','/research/open-models/')]),
           current_panel('weather',zone,official['source'],'Gjeldende punktvarsel fra Meteorologisk institutt',station['lat'],station['lon']),
           '<div class="cols">'+card("Opprinnelig kalibreringseksempel",pairs([("Sted",station['name']),("Måltidspunkt",future['valid_utc'].replace('T',' ').replace('Z',' UTC')),("Arkivert inndata","Varsel med nominell ledetid på 24 timer"),("Modell ferdig",future['computed_at'].replace('T',' ').replace('Z',' UTC')),("Tid til observasjon da modellen var ferdig",snum(future['hours_ahead_at_computation'],2)+" timer"),("Rå arkivert lufttemperatur",snum(vals['temperature']['raw'],1)+" °C"),("Rå arkivert vindhastighet",snum(vals['wind']['raw'],1)+" m/s"),("Kalibrert timesnedbør",snum(vals['rain']['value'],2)+" mm")])+cite("Last ned varselinndata og resultater","/data/weather.json"),"En låst modell bruker en stedsspesifikk korreksjon som ble utledet i 2025.")+card("Varsel fra Meteorologisk institutt",officialtab+'<p class="footnote rule">¹ Nedbør er totalen for hele UTC-døgnet der den finnes. Temperatur og vind er verdier kl. 12 UTC. Dette offisielle varselet har sitt eget utstedelsestidspunkt.</p>'+cite("Opprinnelig varseltjeneste fra Meteorologisk institutt",official['source']),"Offisielt utstedt "+official['issued_at'].replace('T',' ').replace('Z',' UTC'))+'</div>',
           '<div class="space">'+hist+'</div>',major("Verifisering av stasjonsvarsel",f'Låst kalibrering. Evalueringen går fra {day(w["test_start"])} til {day(w["test_end"])}. Seire og tap bruker persistens fra forrige dag.'),
           card("Nøyaktighet i "+zone,table(["Variabel / enhet","MAE modell","MAE rå","MAE persistens","Vurdert","Nærmere","Lenger unna","Uavgjort"],compare)+f'<p class="footnote rule">{score}</p>'),
           '<div class="cols space">'+card("Alle fem stasjoner",pooled,"Samlede absoluttfeil. Datadekningen varierer mellom variablene.")+card("Hva modellen bommet på",'<p>Temperatur og vind ble bedre enn det rå varselet på tvers av de fem stedene. Nedbørkorreksjonen økte MAE for timesnedbør fra '+snum(globalm['rain']['raw_mae'],3)+' til '+snum(globalm['rain']['mae'],3)+' mm. Et enklere varsel gjør det bedre på dette målet.</p>'+linkrow([("Verifikasjonslogg","/data/weather-ledger.csv"),("Kilder og metoder","/about/")]))+'</div>']
    parts = parts[:5] + [parts[5], disclosure("Les mer om den historiske stasjonstesten", "".join(parts[6:]))]
    path=zone_url("weather",zone)
    full(path,"Værvarsel for "+station['name'],"Offisielle og lokalt kalibrerte værvarsler, observasjoner og backtester for "+zone+".",'<div class="wrap content">'+''.join(parts)+'</div>',"Weather")
