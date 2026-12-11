"""Present forward evidence and paper-market diagnostics without mixing historical tests (Norwegian page text)."""
from live_scorecard import MODELS
from regional_pages import area_answer, area_title, region_section
from ui import *
from update_page import OPERATORS, STATUS, step_label


def live_headline(x):
    f = x["latest"]; lead = x["leader"]
    if not f:
        return card("Neste auksjon i NO2", "<p>Fremoverarkivet venter på første utstedelse.</p>")
    value = f["models"]["ensemble"]
    delta = value - f["models"]["persistence"]
    matched = x["metrics"][0]["scored"]
    featured = (lead["label"] + " · " + snum(lead["mae"], 2) + " EUR/MWh gjennomsnittlig absoluttfeil") if lead else f'{matched} av {x["minimumForLeader"]} kontrollerte dager som trengs'
    range_ = f["estimatedRange"]
    latest = [("Utstedt", f["issuedAt"].replace("T"," ")[:16] + " UTC"),
              ("Mot forrige klarerte døgn", snum(delta,2)+" EUR/MWh"),
              ("Timesstudie · siste 90 dager",featured)]
    if range_:
        latest.insert(1,("Empirisk 90 %-intervall",snum(range_["lower"],2)+" til "+snum(range_["upper"],2)))
    return card("Siste prisprognose",f'<p class="reading-meta">NO2 · levering {day(f["date"])}</p><p class="forecast-big">{snum(value,2)} <small>EUR/MWh</small></p>'+pairs(latest)+linkrow([("Datert prognose","/forecasts/no2/"+f["date"]+"/"),("Opprinnelige data",f["forecastPath"])]))


def live_health(x):
    run=x["lastCompletedRun"]
    if run:
        mark=run["finishedAt"]
        body=f'<p data-desk-checked="{e(mark)}" class="reading-meta">Siste publiserte kontroll · {e(mark[:16].replace("T"," "))} UTC</p><p>{e(STATUS.get(run["status"],run["status"].title()))} · {e(OPERATORS.get(run["operator"],run["operator"].title()))} kjøring</p>'
    else:
        body='<p>Venter på første kvittering fra en kjøring.</p>'
    return body + '<p class="hint">Det daglige målet oppdateres etter ettermiddagsauksjonen. En forsinkelse hos en kilde forblir synlig til resultatet foreligger.</p>'


def live_page(x, regional):
    status = stats([("Utstedte prognoser",str(x["issued"]),"dager","Arkivert før auksjonen"),
                    ("Auksjonsutfall",str(x["scored"]),"kontrollert","Samme observerte priser for alle modeller"),
                    ("Venter på utfall",str(x["pending"]),"dager",str(len(x["missing"]))+" måldatoer uten prognose"),
                    ("Rangering etter",str(x["minimumForLeader"]),"kontrollerte dager","Kun fremoverresultater")])
    recent = table(["Levering","Utstedt i UTC","Modellensemble","Klarert","Dokumentasjon"],[
        [e(day(a["date"])),e(a["issuedAt"][:16].replace("T"," ")),snum(a["models"]["ensemble"],2),snum(a["actual"],2),
         href("Datert prognose","/forecasts/no2/"+a["date"]+"/")+(" · "+href("Resultat",a["scorePath"]) if a["scorePath"] else " · Venter")]
        for a in reversed(x["releases"])],safe=True)
    metrics = table(["Prognose","Sammenlignede dager","MAE EUR/MWh","Seire","Tap","Uavgjort","Seiersandel","Retning"],[
        [m["label"],m["scored"],snum(m["mae"],2),m["wins"],m["losses"],m["ties"],
         snum(m["winRatePct"],1)+" %" if m["scored"] else "Venter",str(m["directionCorrect"])+" / "+str(m["directionEligible"])]
         for m in x["metrics"]])
    rows = [[a["date"],a["actual"],a["models"]["ensemble"],a["models"]["persistence"]] for a in x["releases"] if a["actual"] is not None]
    if len(rows) >= 2:
        comparison = chart("live-prices","Fremoverprognoser mot auksjonen","Kun ekte prognosekvitteringer med kontrollert auksjon er tegnet inn.",rows,
                           [("Auksjon",GREEN),("Modellensemble",CORAL),("Forrige døgn",DARKBLUE)],"EUR/MWh",downloads="/data/forward-evaluation.csv")
    else:
        comparison = card("Fremoverregister",pairs([("Kontrollerte auksjoner",str(x["scored"])),("Venter på klarering",str(x["pending"])),("Minimum for rangering",str(x["minimumForLeader"])+" kontrollerte dager")])+linkrow([("Se oppdateringsloggen","/updates/")]))
    runs = table(["Ferdig i UTC","Mål","Kildekontroller","Modus"],[[r["finishedAt"][:16].replace("T"," "),r["target"],
        " · ".join(step_label(s["step"])+" "+STATUS.get(s["status"],s["status"]) for s in r["steps"]),OPERATORS.get(r["operator"],r["operator"])] for r in x["recentRuns"]])
    failed = " · ".join(x["missing"][-10:]) if x["missing"] else "Ingen registrert"
    proof = card("Publiseringsmetode", "<p>Prognose-JSON skrives én gang. Et resultat legges til separat etter auksjonen og bærer prognosens SHA-256. Utgivelser av nettstedet og Git-historikken bevarer de offentlige versjonene. En hash bekrefter at filen er uendret. Den offentlige utgivelseshistorikken viser når den var synlig.</p>"
                 "<p class=\"footnote rule\">Forrige leveringsdøgn er en observerbar referanse. En handlebar kjøps- eller salgskurs på terminer for samme kontrakt krever lisensierte kurser fra før beslutningen og faktiske forutsetninger for gjennomføring.</p>"
                 + linkrow([("Markedsregler","https://www.nordpoolgroup.com/en/the-power-market/Day-ahead-market/"),("Papirhandel med terminer","/tools/#trader"),("Alle historiske tester","/models/")]))
    description = area_answer("NO2", regional)
    body = head(area_title("NO2")+".", description)
    body += region_section("NO2", regional) + major("Timesstudie av prisen",anchor="hourly-study")
    body += '<div class="start-grid">' + live_headline(x) + comparison + '</div>'
    f=x["latest"]
    if f:
        cleared="Auksjonen venter" if f["actual"] is None else snum(f["actual"],2)+" EUR/MWh"
        model_rows=[[MODELS[k],snum(f["models"][k],2),snum(f["models"][k]-f["models"]["persistence"],2),
                     snum(abs(f["models"][k]-f["actual"]),2) if f["actual"] is not None else "Venter"] for k in MODELS]
        body+=major("Siste prognose per modell","Levering "+day(f["date"])+" · "+cleared)
        body+=card("Prognose og uenighet",table(["Modell eller referanse","EUR/MWh","Avvik fra forrige klarering","Absoluttfeil"],model_rows),
                   "Et positivt avvik betyr en høyere pris enn forrige leveringsdøgn. Når auksjonen er klarert, vises alle feil mot samme observerte resultat.")
    body += major("Sammenligning av modeller fremover","Det glidende 90-dagersvinduet bruker de samme leveringsdatoene for alle modeller.")
    bounds=x["rangeCoverage"]
    bounds_note='<p class="hint rule">Empirisk dekning av intervallet · '+str(bounds["covered"])+' av '+str(bounds["scored"])+' fremoverutfall med publisert intervall.</p>' if bounds["scored"] else '<p class="hint rule">Dekning av prognoseintervallet venter på første kontrollerte auksjon.</p>'
    score_body=metrics+bounds_note+'<p class="hint">En seier betyr lavere absoluttfeil enn å videreføre forrige klarerte døgn. Uavgjort teller med i nevneren.</p>'
    if x["scored"]:
        body += card("Resultattabell",score_body)
    else:
        body += '<p>Venter på første auksjonsresultat.</p>'+disclosure("Les reglene for poengberegning og den tomme resultattabellen", score_body)
    body += major("Opprinnelige utgivelser")+card("Register over prognoser og resultater",recent+linkrow([("Resultater som CSV","/data/forward-evaluation.csv"),("Maskinlesbart resultatkort","/data/live-scorecard.json")]))
    body += disclosure("Relaterte data og studier",linkrow([("Timesvis gjentakelse av første utstedelse","/data/forward/2026-12-07.hourly-replay.json"),("Resultatkort for værvarsler fremover","/weather/forward/"),("Balansepriser og risiko","/market/balancing/"),("Gjennomgang av åpne modeller","/research/open-models/")]))
    trial=read("challenger.json")
    c=trial["metrics"]; comparison=trial["comparisons"]["ensemble"]
    text=(pairs([("CatBoost-utfordrer",snum(c["challenger"]["mae"],2)+" EUR/MWh"),("Modellensemble med fire modeller",snum(c["ensemble"]["mae"],2)+" EUR/MWh"),
                 ("Nærmere / lenger unna / likt",f'{comparison["wins"]} / {comparison["losses"]} / {comparison["ties"]} sammenlignede dager')])
          +'<p class="hint">Gjennomsnittlig absoluttfeil på de samme leveringsdagene. '
          +("Hovedensemblet beholdes.</p>" if c["challenger"]["mae"]>=c["ensemble"]["mae"] else "Utfordreren ligger foran. Hovedensemblet beholdes til neste planlagte vurdering.</p>"))
    shadow_rows=[]
    for path in sorted((DATA/"forward").glob("*.challenger.forecast.json"),reverse=True)[:30]:
        item=json.loads(path.read_text()); target=item["target"]; result=path.with_name(target+".challenger.score.json");verified=json.loads(result.read_text()) if result.exists() else None
        shadow_rows.append([e(day(target)),e(item["origin"][:16].replace("T"," ")),snum(item["models"]["mlforecast_catboost"],2),href("Original", "/data/forward/"+path.name),href("Utfall", "/data/forward/"+result.name) if verified else "Venter"])
    if shadow_rows:
        text+=table(["Levering","Utstedt i UTC","EUR/MWh","Register","Resultat"],shadow_rows,safe=True)
    body += disclosure("Les mer om CatBoost-utfordreren",text+linkrow([("Daglige prognoser fra utfordreren","/data/challenger-daily.csv"),("Metode og målt kjøretid","/data/challenger.json"),("Gjennomgang av åpne modeller","/research/open-models/")]))
    body += disclosure("Slik kontrolleres utgivelsene",proof)+disclosure("Kjøringshistorikk og dekning",live_health(x)+status+runs+f'<p class="footnote rule">Nylig manglende måldatoer · {e(failed)}</p>'+href("Hele oppdateringsloggen","/updates/"))
    full("/forecasts/no2/",area_title("NO2"),description,
         '<div class="wrap content">'+body+'</div>',"Models")
