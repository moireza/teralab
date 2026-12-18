"""Publish the evidence, data catalogue, provenance and public author page (Norwegian)."""
from ui import *
from model_pages import NAMES
from current import current_panel
from individual_forecasts import LIVE_RESULTS
from site_host import CONTACT_EMAIL, GITHUB, LINKEDIN, SOURCE_ZIP, repository_url
from nb_text import nb

PHOTO='https://commons.wikimedia.org/wiki/File:Bl%C3%A5sj%C3%B8.JPG'


def prices_page():
    s=read('spot.json'); x=read('esett-reference.json'); dates=x['daily']; end=dates[-1]
    zones=list(ZONES); colours=[DARKBLUE,GREEN,CORAL,'#d3a6d8','#e4ba74']
    az=chart('area-comparison','Døgnmarkedsreferanse for hele Norge',f'{len(dates)} komplette lokale leveringsdøgn, beregnet fra avregningsreferansen for hvert tilgjengelige kvarter.',[[r['date']]+[r['mean_eur_mwh'][z] for z in zones] for r in dates],list(zip(zones,colours)),'EUR/MWh',downloads='/data/esett-reference.csv')
    hist=s['daily']['NO2'];long=chart('spot-history','Arkiv over spotpris i NO2','Tidsvektet døgngjennomsnitt av publiserte auksjoner per time og per kvarter. Negative engrospriser er tatt med.',[[r[0],r[1]] for r in hist],[('Døgnpris NO2',GREEN)],'EUR/MWh',[('30 d',30),('1 år',365),('5 år',1826),('Alle',len(hist))],365,'/data/spot-daily.csv')
    rec=card('Siste felles leveringsdøgn',table(['Prisområde','EUR/MWh'],[[z,snum(end['mean_eur_mwh'][z],2)] for z in zones])+cite(f'Last ned {snum(x["source_rows"],0)} områdeintervaller','/data/esett-reference.csv'),'Levering fullført '+day(end['date']))
    scope=card('Slik fungerer de to arkivene',pairs([('Publiserte NO2-auksjoner',str(s['counts']['completeDays'])+' komplette lokale døgn'),('Døgnarkiv',day(s['start'])+' til '+day(s['end'])),('Opprinnelige intervaller',snum(s['counts']['nativeIntervals'],0)),('Siste referanse for alle prisområder',day(x['delivery_end'])),('Kontroll mot avregning',snum(x['validation']['compared_quarters'],0)+' NO2-kvarter')])+linkrow([('Bruk av SMARD-data',s['sourceUrl']),('Åpne data fra eSett',x['source_url']),('Kontroll mot Energinet',x['validation']['source'])]))
    body=head('Prishistorikk per prisområde.','Sammenlign priser i alle fem norske prisområder. Utforsk over ti år med opprinnelig auksjonshistorikk for NO2.')+'<div class="start-grid">'+az+rec+'</div><div class="space">'+long+'</div><div class="cols space">'+scope+card('Tidspunkt for auksjon og avregning','<p>For NO2 bruker den opprinnelige serien offentlige SMARD-data fra auksjonen via Energy-Charts. Siste tilgjengelige leveringsdøgn i denne utgivelsen er '+day(s['end'])+'. De andre prisområdene rekonstrueres fra eSett etter levering, ved å trekke den publiserte forskjellen i ubalansepris fra salgsubalanseprisen. Disse radene er laget i ettertid og kan ikke brukes som forhåndsinformasjon i en prognose.</p><p class="footnote rule">Største avvik mot den uavhengige Energinet-serien var '+snum(x['validation']['max_absolute_difference_eur_mwh'],6)+' EUR/MWh over '+snum(x['validation']['compared_quarters'],0)+' sammenlignede kvarter.</p>'+linkrow([('CSV med opprinnelige intervaller, komprimert','/data/spot-intervals.csv.gz'),('Prøv et ladevindu','/tools/#household'),('Evaluering av prisprognoser','/models/')]))+'</div>'
    body+='<div class="space">'+card('Gjeldende NO2-auksjoner','<p>De daterte figurene over bruker den verifiserte utgivelsen. Åpne utgiverens løpende prisstrøm for NO2 for å se den siste auksjonen.</p>'+cite('Åpne gjeldende publiserte NO2-prisdata','https://api.energy-charts.info/v2/price?bzn=NO2'))+'</div>'
    full('/market/prices/','Strømpriser per prisområde','Daglig norsk spotprishistorikk og en verifisert sammenligning av kvarterspriser i fem prisområder.','<div class="wrap content">'+body+'</div>','Marked')


def dated_forecast(release):
    delivery = release["date"]
    title = "Prisprognose for NO2 " + day(delivery)
    observed = release["actual"]
    value = release["models"]["ensemble"]
    stamp = release["issuedAt"].replace("T", " ")[:16] + " UTC"
    summary = f"Den separate timesstudien for NO2 anslo et døgngjennomsnitt på {snum(value, 2)} EUR/MWh."
    summary += (" Auksjonsresultatet er ikke klart." if observed is None else
                f" Auksjonen klarerte til {snum(observed, 2)} EUR/MWh.")
    source = read("forward/" + delivery + ".forecast.json")
    last_cleared = source.get("lastPublishedDeliveryDate") or source["priceSource"]["lastDeliveryDate"]
    metrics = [("Utgitt", stamp), ("Forrige klarerte døgn", day(last_cleared)),
               ("Pris forrige døgn", snum(release["models"]["persistence"], 2) + " EUR/MWh")]
    if observed is not None:
        metrics.append(("Absoluttfeil", snum(abs(observed - value), 2) + " EUR/MWh"))
    band = release["estimatedRange"]
    if band:
        metrics.append(("Empirisk 90 %-intervall", snum(band["lower"], 2) + " til " + snum(band["upper"], 2) + " EUR/MWh"))
    links = [("Opprinnelig prognose", release["forecastPath"])]
    if release["scorePath"]:
        links.append(("Verifisert auksjon", release["scorePath"]))
    proof = disclosure("Opprinnelige data og integritetskontroll",
                       linkrow(links) + '<p class="hash">SHA-256 · ' + e(release["sha256"]) + '</p>')
    rows = [(NAMES[k], snum(release["models"][k], 2)) for k in NAMES]
    body = (head(title, summary) + '<div class="cols">' + card("Auksjonsregister", pairs(metrics)) +
            card("Modellanslag", table(["Modell eller referanse", "EUR/MWh"], rows)) + '</div>' +
            proof + href("Alle prognoseresultater", "/forecasts/"))
    full("/forecasts/no2/" + delivery + "/", title, summary, '<div class="wrap content">' + body + '</div>',
         modified=release["scoredAt"] or release["issuedAt"])


def evidence(p, live, regional):
    from regional_pages import historical_accuracy, record_url
    from reference_page import STUDY, overview
    ensemble = next(model for model in p["models"] if model["id"] == "ensemble")
    moved = [row for row in p["history"] if abs(row["actual"] - row["persistence"]) >= 20]
    examples = sorted(moved, key=lambda row: (abs(row["actual"] - row["ensemble"]), row["date"]))[:2]
    rows = [(day(row["date"]), snum(row["persistence"], 2), snum(row["ensemble"], 2),
             snum(row["actual"], 2), snum(abs(row["ensemble"] - row["actual"]), 2)) for row in examples]
    release = next((r for r in reversed(live["releases"]) if r["actual"] is not None), live["latest"])
    record = ""
    if release:
        result = "Venter på auksjon" if release["actual"] is None else snum(release["actual"], 2) + " EUR/MWh"
        name = "Timesstudie NO2 · siste verifiserte auksjon" if release["actual"] is not None else "Timesstudie NO2 · siste publiserte prognose"
        record = card(name, pairs([("NO2-levering", day(release["date"])),
                                  ("Modellgjennomsnitt for NO2 per time", snum(release["models"]["ensemble"], 2) + " EUR/MWh"),
                                  ("Auksjon", result)]) +
                      href("Datert prognose", "/forecasts/no2/" + release["date"] + "/"))
    tracker = card("Live register for NO2 per time", pairs([("Utgitte leveringsdøgn", str(live["issued"])),
                                         ("Verifiserte utfall", str(live["scored"])),
                                         ("Venter på utfall", str(live["pending"]))]) +
                   href("Sammenlign modellene for NO2 per time", "/forecasts/no2/#hourly-study"))
    backtest = ('<section class="research-result">' + major("Utvalgte backtest-resultater for NO2",
                f"Timesstudien for NO2 slo gårsdagens pris på {ensemble['winsPersistence']} av {ensemble['days']} historiske døgn.") +
                table(["NO2-levering", "Forrige døgn", "Prognose", "Auksjon", "Feil"], rows) +
                '<p class="hint">EUR/MWh. De to prognosene som traff best blant ' + str(len(moved)) +
                ' døgn der prisen endret seg med minst 20 EUR/MWh.</p>' +
                href("Alle backtest-døgn og modellfeil", "/models/") + '</section>')
    more = disclosure("Studier av vær, vann og handel",
                      linkrow([("Stasjonsprognoser og utfall", "/weather/forward/"),
                               ("Ukentlig kontroll av tilsig", "/data/inflow-nowcasts.csv"),
                               ("Backtest av fleksibelt forbruk", "/research/flexible-demand/"),
                               ("Forskning på prisprognoser", "/research/literature/"),
                               ("Papirhandel med terminer", "/tools/#trader")]))
    latest = regional["records"][-1]
    nationwide = card("Norske prognoser per prisområde", pairs([("Dekning", "NO1 til NO5"),
                  ("Siste levering", day(latest["target"])), ("Sammenlignede leveringsdøgn", str(regional["individualTracker"]["settledDays"]))]) +
                  linkrow([("Live treffsikkerhet for modellene", LIVE_RESULTS), ("Daterte prognoser", record_url(latest["target"]))]))
    body = (head("Prognoseresultater.", "Følg daterte norske kraftprognoser og sammenlign modellene med observerte priser.") +
            '<div class="cols">' + nationwide + record + '</div>' + overview(STUDY) + historical_accuracy() + backtest +
            disclosure("Prognoseregister for NO2 per time", tracker) + more)
    full("/research/", "Resultater for norske kraftprognoser", "Daterte NO2-prognoser, verifiserte utfall og utvalgte historiske prisprognoser. Se hver modell mot sin referanse.",
         '<div class="wrap content research-results">' + body + '</div>')


def catalogue(m,w):
    inflow=read('inflow-nowcasts.json')
    spot=read('spot.json')['counts']
    all_zone=read('esett-reference.json')
    flows=read('system-skagerrak.json')
    operation=read('system-statnett-day.json')
    resources=[('Marked og hydrologi',[(nb(r['label']),r['file'],snum(r['rows'],0)+' rader') for r in m['downloads']]+[('Offisielle tilsigsanslag fra NVE og senere estimater','inflow-nowcasts.csv',f'{len(inflow["rows"])} verifiserte uker'+(' og ett åpent anslag' if inflow['pending'] else '')),('Fullstendig markedsbilde per prisområde','market.json','JSON'),('Kildehasher og tidsstempler for markedsdata','market-provenance.json','JSON')]),('Engrospriser og handel',[('Døgngjennomsnitt og handelsintervall for NO2','spot-daily.csv',snum(spot['completeDays'],0)+' lokale leveringsdøgn'),('Opprinnelige auksjonsintervaller for NO2','spot-intervals.csv.gz',snum(spot['nativeIntervals'],0)+' rader · komprimert CSV'),('Alle fem områdekurver utledet fra avregning','esett-reference.csv',snum(all_zone['source_rows'],0)+' områdekvarter'),('Alle prognoser med resultat','price-ledger.csv','365 leveringsdøgn'),('Alle prognoser og observerte priser per time','price-hourly-ledger.csv.gz','8\u00a0760 timer · komprimert CSV'),('Første prisprognose for NO2','price-forecast-2026-12-07.json','Frosset registrering · 7. desember 2026'),('Portefølje for fleksibelt strømforbruk','flex-daily.csv','365 simulerte leveringsdøgn'),('Test av magasinvariabler i LEAR','reservoir-ablation-daily.csv','365 samsvarende prognoser med og uten magasindata')]),('Vær og kraftsystemet',[('Alle værprognoser, inkludert manglende referanseplasser','weather-ledger.csv','4\u00a0800 planlagte plasser for variabel og stasjon'),('Inputdata til værmodellene og observerte referansefelt','weather-inputs.csv','CSV'),('Kalibreringer per stasjon og måned','weather-parameters.json','JSON'),('Datert offisielt norsk værvarsel','met-forecast-snapshot.json','JSON'),('Produksjon, forbruk og utveksling for Norge','system.csv','13 måneder'),('Månedlig statistikk for kraftutveksling med Sverige','system-sweden.csv','CSV'),('Årlige tall for utveksling med utlandet','system-corridors.csv','CSV'),('Kvartalsvise norske sluttbrukerpriser','system-retail.csv','CSV'),('Fysisk kraftflyt fra Norge til Danmark','system-skagerrak.csv',snum(flows['rows'],0)+' femminuttersregistreringer'),('Driftsbalansen til Statnett','system-statnett-day.json','Tre kildefestede fakta · '+day(operation['period']))])]
    resources.insert(0, ("Norske prisprognoser", [
        ("Prognoser per modell og prisområde", "individual-price-forecasts.csv", "Daterte modellverdier og verifiserte utfall"),
        ("Studie av modellkombinasjoner", "model-combinations.json", "127 kandidater og en senere test"),
        ("Historiske komponentgrupper", "regional-forecasts.csv", "Opprinnelig gjennomsnitt av fire modeller"),
        ("Live resultatkort per modell", "individual-price-scorecard.json", "Utgivelsestidspunkt, referanser og utfall"),
        ("Alle historiske modellprognoser", "model-lab-backtest.csv.gz", snum(read("model-combinations.json")["all"]["areaDays"],0)+" områdedøgn"),
        ("Modellspesifikasjoner og testresultater", "regional-study.json", "Studie per prisområde"),
        ("Siste prishistorikk per prisområde", "regional-daily-latest.csv", "Oppdateres daglig · eSett · EUR/MWh"),
        ("Historiske inputdata til forskningen", "regional-daily.csv", "Fast arkiv til 5. desember 2026 · døgnpris i EUR/MWh"),
        ("Opprinnelig avregningsreferanse", "regional-native.csv.gz", "eSett · intervaller per time og kvarter"),
        ("Uavhengige kontroller", "regional-validation.json", "Samsvarende datoer, toleranser og kildehenvisninger")]))
    groups=''
    for title,items in resources:
        groups+=disclosure(title,'<div class="catalog">'+''.join('<div class="downloadrow"><div>'+href(label,'/data/'+file,'textlink')+'</div><span>'+e(desc)+'</span></div>' for label,file,desc in items)+'</div>')
    src=[(nb(a['name']),nb(a['coverage']),nb(a['license']),a['url']) for a in m['sources'] if a['status'] in ('Downloaded','Retained')]
    src+=[('TeraLab','Prisprognoser, modellresultater og innkjøpsresultater','CC BY 4.0','https://creativecommons.org/licenses/by/4.0/')]
    src+=[('Bundesnetzagentur via Fraunhofer ISE','Opprinnelige NO2-auksjoner og aggregater per leveringsdøgn','CC BY 4.0','https://www.smard.de/en/datennutzung'),('eSett','Prishistorikk for alle prisområder og avregningsreferanser utledet fra ubalansefelt','CC0','https://opendata.esett.com/'),('Energinet','Femminutters kraftflyt på Skagerrak','CC BY 4.0','https://www.energidataservice.dk/terms-and-conditions'),('SSB / Statistics Sweden','Månedlig kraftbalanse og kraftflyt, kvartalsvis sluttbrukerstatistikk','CC BY 4.0','https://www.ssb.no/en/omssb/bruk-av-statistikk'),('Statnett','Driftsbalanse, hoveddashbord og daterte publiserte fakta','Kildefestede tall og offisielle lenker','https://www.statnett.no/en/for-stakeholders-in-the-power-industry/data-from-the-power-system/')]
    src+=[(nb(x['name']),nb(x['data']),'CC BY 4.0',x['url']) for x in w['provenance']]+[('DWD ICON-EU via Open-Meteo','Værdata med faste varslingstider på 72 timer til prismodellene for NO2','CC BY 4.0','https://open-meteo.com/en/docs/previous-runs-api')]
    refs=table(['Leverandør eller produkt','Bruk i denne utgivelsen','Grunnlag for gjenbruk'],[[href(a,url,'textlink',True),e(b),e(c)] for a,b,c,url in src],safe=True)
    official=[(nb(x['name']),x['url']) for x in m['sources'] if x['id'] in ('capacity','svk','fingrid','entsoe')]
    api=disclosure('Bla i maskinlesbare uttrekk',linkrow([('Alle prisprognoser per modell', '/data/individual-price-forecasts.csv'), ('Nasjonalt resultatkort for modellene','/data/individual-price-scorecard.json'),('Utgivelse og ferskhet','/updates/'),('NVE siste uke','/data/nve-current.json'),('Elhub siste komplette døgn','/data/elhub-current.json'),('Marked','/data/market.json'),('Vær','/data/weather.json'),('Prismodeller','/data/price.json'),('Avregningsreferanser','/data/esett-reference.json'),('Kraftsystemet','/data/system.json'),('Oversikt over datasett','/data/manifest.json'),('Live resultatkort for modellene','/data/live-scorecard.json'),('Register for kontroll av værvarsler','/data/weather-forward.json'),('Balansemarkedet','/data/balancing.json'),('Frittstående gjenkjøring av prognosene','/downloads/price-research.zip'),('Gjenkjøring for fleksibelt forbruk','/downloads/flex-research.zip')]))
    body=head('Data og nedlastinger.','Last ned prisprognoser for NO1 til NO5, kraftpriser, magasinfylling og stasjonsvær.')+'<div class="actions">'+button('Last ned hele kildeutgivelsen',SOURCE_ZIP,'solid')+button('Last ned Excel','/downloads/TeraLab.xlsx','outline')+'</div><div class="space">'+api+'</div>'+major('Bla etter tema')+groups+disclosure('Kildehenvisning og vilkår for gjenbruk',refs)+disclosure('Flere offisielle dashbord',linkrow(official))
    full('/data/','Åpen datakatalog for det norske kraftmarkedet','Last ned magasinarkiver, strømpriser, hydrologi, vær, resultater fra prismodeller og dokumentasjon.','<div class="wrap content">'+body+'</div>','Data')


def open_source():
    route = "/open-source/"
    # Link the files where they live. Plain-text copies on the site cannot carry a canonical tag, and
    # Search Console reported LICENSE.txt as "Duplicate without user-selected canonical".
    paths = [("Kom i gang", "README.md"), ("Bidra", "CONTRIBUTING.md"),
             ("Siteringsfil", "CITATION.cff"), ("Kodelisens", "LICENSE"), ("Datalisenser", "NOTICE.md")]
    references = [(label, GITHUB + "/blob/main/" + path) for label, path in paths]
    clone = GITHUB + ".git"
    actions = button("Se på GitHub", GITHUB, "solid") + button("Last ned kildekoden", SOURCE_ZIP, "outline")
    body = (head("Kildekoden til TeraLab.", "Kjør prognosedashbordet lokalt, eller bruk døgnprisene i din egen analyse.")
            + '<div class="actions">' + actions + button("Hent prognose-CSV", "/data/individual-price-forecasts.csv", "outline") + '</div>'
            + '<div class="cols space">' + card("Klon og kjør", '<pre class="source-command"><code>git clone ' + e(clone)
            + ' teralab\ncd teralab\npython3 -m http.server 8000 --directory dist</code></pre><p class="hint">Åpne localhost på port 8000. Dashbordet er klart til bruk.</p>')
            + card("Arbeid med prognosene", linkrow([("Prognoser per modell", "/forecasts/model-portfolios/"), ("Excel-arbeidsbok", "/downloads/TeraLab.xlsx"), ("Utgivelseshistorikk", "/updates/")]))
            + '</div>' + disclosure("Prosjektfiler og vilkår for gjenbruk", linkrow(references)))
    full(route, "Åpen kildekode for norske kraftprognoser", "Klon de åpne prognosemodellene i TeraLab, last ned daterte norske strømpriser og gjenskap resultatene.", '<div class="wrap content">' + body + '</div>')


def about():
    contact='<div id="kontakt">'+card('Kontakt oss','<p>Partnerskap, jobb eller annet samarbeid.</p><p><a class="textlink" href="mailto:'+CONTACT_EMAIL+'">'+CONTACT_EMAIL+'</a></p>','Skriv til oss')+'</div>'
    author='<div id="creator">'+card(OWNER,'<p class="team-note">Ph.d. i finans. Har bygget TeraLab for å følge norske strømprognoser mot publiserte priser.</p>'+linkrow([('LinkedIn',LINKEDIN),('Kildekode',repository_url()),('Prognoseresultater','/research/')]),'Prosjektskaper')+'</div>'
    measures='<div class="catalog">'+''.join('<div class="downloadrow"><div>'+href(t,u,'textlink')+'</div><span>'+e(d)+'</span></div>' for t,d,l,u in [
        ('Priser','Daglige engrospriser i EUR/MWh for fem prisområder, og en egen timesstudie for NO2','Prognoser','/forecasts/'),
        ('Vær','Temperatur, vind og nedbør per time på fem steder','Vær','/weather/'),
        ('Magasiner','Fem prisområder og den offisielle nasjonale serien','Magasiner','/market/'),
        ('Prissikring og papirhandel','Lokale scenarioer med data fra brukeren','Verktøy','/tools/'),
        ('Forskning','Hva publiserte studier finner om prisprognoser','Forskning','/research/literature/')])+'</div>'
    modules=[('Prismodeller','Estimer modellene på nytt før hvert leveringsdøgn på de siste 728 dagene. Gjenskap timesprofilene med forsinkede auksjoner, kalenderdata og arkivert ICON-EU-vær for 72 timer. Mål mot fremtidige leveringsdøgn i rekkefølge.','/downloads/price-research.zip'),('Punktvær','Tilpass korreksjoner per stasjon og kalendermåned i 2025, frys koeffisientene og mål mot observasjonene i 2026. Det offisielle værvarselet fra Meteorologisk institutt vises ved siden av vår egen utgivelse.','/data/weather.json'),('Magasiner og kraftbalanse','NVE måler magasinfyllingen og anslår lagret energi i TWh ut fra fyllingsgrad og dagens kapasitet. Vi tar vare på den nasjonale serien og hvert prisområde hver for seg. Målerdata fra Elhub, driftsdata fra Statnett og SSBs offisielle månedsregnskap er datert hver for seg.','/market/system/'),('Handelsdokumentasjon','Bruk samme prisområde, valuta, lastprofil og leveringstimer. Frys et signal før den tillatte gjennomføringen. Prissammenligninger bruker den oppgitte siden som kan handles, og dybden i ordreboken. Historisk simulering, papirordrer fremover og meglerutførelser trenger egne registreringer.','/tools/#trader')]
    method='<div class="resource-grid">'+''.join(card(t,'<p>'+e(d)+'</p>'+cite('Se detaljer',u)) for t,d,u in modules)+'</div>'
    visual=card('Bilde- og datakreditering','<p>Ringedalsvatnet er fotografert av Robin Stumm. Bildet er skalert og beskåret for visning. Omrisset av prisområdene bruker NVEs områdegeometri. Geist, Barlow, Barlow Condensed og IBM Plex Mono distribueres med sine SIL Open Font-lisenser. Det andre fotografiet viser Blåsjø i Rogaland og er frigitt som fritt verk (public domain) av Reinhardheydt.</p>'+linkrow([('Ringedalsvatnet av Robin Stumm','https://commons.wikimedia.org/wiki/File:Ringedalsvatnet_(165533481).jpeg'),('Lisens for Ringedalsvatnet · CC BY 3.0','https://creativecommons.org/licenses/by/3.0/'),('Fotografi av Blåsjø',PHOTO),('NVEs metode for magasinstatistikk','https://www.nve.no/energi/analyser-og-statistikk/om-magasinstatistikken/'),('Datalisenser','/data/')]))
    body=(head('Om TeraLab.','Grafer og prognoser for norsk kraft, uten pressemeldingsspråk. Vi deler grafene som forklarer kraftmarkedet, med gode kilder og litt tørr humor.')
          +'<div class="cols">'+author+contact+'</div>'+major('Hva vi måler')+measures
          +major('Metode, kilder og personvern')+disclosure('Slik gjenskaper du arbeidet',method))+disclosure('Bildekreditering og lisenser',visual+linkrow([('Referanse for layout · Inngest','https://github.com/inngest/website')]),'credits')
    settings = search_settings() if HOST == "https://teralab.no" else {}
    if "posthog" in settings:
        region = "EU" if settings.get("region","eu") == "eu" else "USA"
        privacy = ("Hvis du velger Tillat, sender TeraLab til PostHog siden du er på, en grov henvisningskilde, type nedlasting, hvilken kalkulator du brukte og hvilket nyhetsinnlegg du likte eller åpnet på LinkedIn. "
                   "PostHog mottar forespørselen i "+region+". Skjemaverdier, URL-spørringer og besøksprofiler tas ikke med. "
                   "Valget ditt lagres i denne nettleseren. En tilfeldig identifikator varer så lenge fanen er åpen. "
                   "Velg Analysevalg i bunnteksten for å trekke samtykket tilbake. Global Privacy Control og Do Not Track slår av målingen.")
    else:
        privacy = "Besøksstatistikk er slått av. Kalkulatorene i TeraLab behandler dataene dine i nettleseren."
    body += disclosure("Personvern for besøkende","<p>"+e(privacy)+"</p>","privacy")
    full('/about/','Metoder og skaper Mohammad Allahdadi','Metoder, kildehenvisning og lisenser for åpen kildekode i TeraLab, laget av Mohammad Allahdadi.','<div class="wrap content">'+body+'</div>')
