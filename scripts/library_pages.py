"""Publish the evidence, data catalogue, provenance and public author page."""
from ui import *
from model_pages import NAMES
from current import current_panel
from individual_forecasts import LIVE_RESULTS
from site_host import GITHUB, LINKEDIN, repository_url

PHOTO='https://commons.wikimedia.org/wiki/File:Bl%C3%A5sj%C3%B8.JPG'


def prices_page():
    s=read('spot.json'); x=read('esett-reference.json'); dates=x['daily']; end=dates[-1]
    zones=list(ZONES); colours=[DARKBLUE,GREEN,CORAL,'#d3a6d8','#e4ba74']
    az=chart('area-comparison','Day-ahead reference across Norway',f'{len(dates)} complete local delivery days, calculated from the settlement reference for each available quarter-hour.',[[r['date']]+[r['mean_eur_mwh'][z] for z in zones] for r in dates],list(zip(zones,colours)),'EUR/MWh',downloads='/data/esett-reference.csv')
    hist=s['daily']['NO2'];long=chart('spot-history','NO2 spot price archive','Duration-weighted daily mean of published hourly and quarter-hourly auctions. Negative wholesale prices are retained.',[[r[0],r[1]] for r in hist],[('NO2 daily price',GREEN)],'EUR/MWh',[('30 days',30),('1 year',365),('5 years',1826),('All',len(hist))],365,'/data/spot-daily.csv')
    rec=card('Latest common delivery day',table(['Zone','EUR/MWh'],[[z,snum(end['mean_eur_mwh'][z],2)] for z in zones])+cite(f'Download {x["source_rows"]:,} area intervals','/data/esett-reference.csv'),'Completed delivery on '+day(end['date']))
    scope=card('How the two archives work',pairs([('Published NO2 auctions',str(s['counts']['completeDays'])+' complete local days'),('Daily archive',day(s['start'])+' to '+day(s['end'])),('Original intervals',snum(s['counts']['nativeIntervals'],0)),('Latest all-zone reference',day(x['delivery_end'])),('Settlement cross-check',snum(x['validation']['compared_quarters'],0)+' NO2 quarters')])+linkrow([('SMARD data use',s['sourceUrl']),('eSett open data',x['source_url']),('Energinet cross-check',x['validation']['source'])]))
    body=head('Price history by bidding zone.','Compare prices across all five Norwegian bidding zones. Explore more than a decade of native NO2 auction history.')+'<div class="start-grid">'+az+rec+'</div><div class="space">'+long+'</div><div class="cols space">'+scope+card('Auction and settlement timing','<p>For NO2 the native series uses the public SMARD auction data via Energy-Charts. The most recent available delivery day in this release is '+day(s['end'])+'. Other areas are reconstructed from eSett after delivery by subtracting the published imbalance price difference from the sales imbalance price. Those retrospective rows cannot be used as advance information in a forecast.</p><p class="footnote rule">The maximum difference against the independent Energinet series was '+snum(x['validation']['max_absolute_difference_eur_mwh'],6)+' EUR/MWh across '+snum(x['validation']['compared_quarters'],0)+' matched quarters.</p>'+linkrow([('Native interval CSV, compressed','/data/spot-intervals.csv.gz'),('Try a charging window','/tools/#household'),('Price forecast evaluation','/models/')]))+'</div>'
    body+='<div class="space">'+card('Current NO2 auctions','<p>The dated charts above use the verified release. Open the publisher’s current NO2 price feed to see the most recent auction.</p>'+cite('Open current published NO2 price data','https://api.energy-charts.info/v2/price?bzn=NO2'))+'</div>'
    full('/market/prices/','Electricity prices by bidding zone','Daily Norwegian spot histories and a verified quarter-hour price comparison across five zones.','<div class="wrap content">'+body+'</div>','Market')


def dated_forecast(release):
    delivery = release["date"]
    title = "NO2 price forecast for " + day(delivery)
    observed = release["actual"]
    value = release["models"]["ensemble"]
    stamp = release["issuedAt"].replace("T", " ")[:16] + " UTC"
    summary = f"The separate NO2 hourly study estimated a daily mean of {snum(value, 2)} EUR/MWh."
    summary += (" The auction result is pending." if observed is None else
                f" The auction cleared at {snum(observed, 2)} EUR/MWh.")
    source = read("forward/" + delivery + ".forecast.json")
    last_cleared = source.get("lastPublishedDeliveryDate") or source["priceSource"]["lastDeliveryDate"]
    metrics = [("Issued", stamp), ("Previous cleared day", day(last_cleared)),
               ("Previous-day price", snum(release["models"]["persistence"], 2) + " EUR/MWh")]
    if observed is not None:
        metrics.append(("Absolute error", snum(abs(observed - value), 2) + " EUR/MWh"))
    band = release["estimatedRange"]
    if band:
        metrics.append(("Empirical 90% range", snum(band["lower"], 2) + " to " + snum(band["upper"], 2) + " EUR/MWh"))
    links = [("Original forecast", release["forecastPath"])]
    if release["scorePath"]:
        links.append(("Verified auction", release["scorePath"]))
    proof = disclosure("Original data and integrity check",
                       linkrow(links) + '<p class="hash">SHA-256 · ' + e(release["sha256"]) + '</p>')
    rows = [(NAMES[k], snum(release["models"][k], 2)) for k in NAMES]
    body = (head(title, summary) + '<div class="cols">' + card("Auction record", pairs(metrics)) +
            card("Model estimates", table(["Model or benchmark", "EUR/MWh"], rows)) + '</div>' +
            proof + href("All forecast results", "/forecasts/"))
    full("/forecasts/no2/" + delivery + "/", title, summary, '<div class="wrap content">' + body + '</div>',
         modified=release["scoredAt"] or release["issuedAt"])


def evidence(p, live, regional):
    from regional_pages import historical_accuracy, record_url
    ensemble = next(model for model in p["models"] if model["id"] == "ensemble")
    moved = [row for row in p["history"] if abs(row["actual"] - row["persistence"]) >= 20]
    examples = sorted(moved, key=lambda row: (abs(row["actual"] - row["ensemble"]), row["date"]))[:2]
    rows = [(day(row["date"]), snum(row["persistence"], 2), snum(row["ensemble"], 2),
             snum(row["actual"], 2), snum(abs(row["ensemble"] - row["actual"]), 2)) for row in examples]
    release = next((r for r in reversed(live["releases"]) if r["actual"] is not None), live["latest"])
    record = ""
    if release:
        result = "Awaiting auction" if release["actual"] is None else snum(release["actual"], 2) + " EUR/MWh"
        name = "Hourly NO2 · latest verified auction" if release["actual"] is not None else "Hourly NO2 · latest published forecast"
        record = card(name, pairs([("NO2 delivery", day(release["date"])),
                                  ("Hourly NO2 model mean", snum(release["models"]["ensemble"], 2) + " EUR/MWh"),
                                  ("Auction", result)]) +
                      href("Dated forecast", "/forecasts/no2/" + release["date"] + "/"))
    tracker = card("Hourly NO2 live record", pairs([("Issued delivery days", str(live["issued"])),
                                         ("Verified outcomes", str(live["scored"])),
                                         ("Awaiting outcome", str(live["pending"]))]) +
                   href("Compare the hourly NO2 models", "/forecasts/no2/#hourly-study"))
    backtest = ('<section class="research-result">' + major("Selected NO2 backtest results",
                f"The hourly NO2 study beat the previous-day price on {ensemble['winsPersistence']} of {ensemble['days']} historical days.") +
                table(["NO2 delivery", "Previous day", "Forecast", "Auction", "Error"], rows) +
                '<p class="hint">EUR/MWh. The two closest forecasts among ' + str(len(moved)) +
                ' days when the price moved by at least 20 EUR/MWh.</p>' +
                href("All backtest days and model errors", "/models/") + '</section>')
    more = disclosure("Weather, water and trading studies",
                      linkrow([("Station forecasts and outcomes", "/weather/forward/"),
                               ("Weekly inflow verification", "/data/inflow-nowcasts.csv"),
                               ("Flexible demand backtest", "/research/flexible-demand/"),
                               ("Paper futures desk", "/tools/#trader")]))
    latest = regional["records"][-1]
    nationwide = card("Norwegian area forecasts", pairs([("Coverage", "NO1 to NO5"),
                  ("Latest delivery", day(latest["target"])), ("Matched delivery days", str(regional["individualTracker"]["settledDays"]))]) +
                  linkrow([("Live model accuracy", LIVE_RESULTS), ("Dated forecasts", record_url(latest["target"]))]))
    body = (head("Forecast results.", "Track dated Norwegian power forecasts and compare the models with observed prices.") +
            '<div class="cols">' + nationwide + record + '</div>' + historical_accuracy() + backtest +
            disclosure("Hourly NO2 forecast register", tracker) + more)
    full("/research/", "Norwegian power forecast results", "Dated NO2 forecasts, verified outcomes and selected historical price predictions. See every model against its benchmark.",
         '<div class="wrap content research-results">' + body + '</div>')


def catalogue(m,w):
    inflow=read('inflow-nowcasts.json')
    spot=read('spot.json')['counts']
    all_zone=read('esett-reference.json')
    flows=read('system-skagerrak.json')
    operation=read('system-statnett-day.json')
    resources=[('Market and hydrology',[(r['label'],r['file'],snum(r['rows'],0)+' rows') for r in m['downloads']]+[('NVE official inflow nowcasts and subsequent estimates','inflow-nowcasts.csv',f'{len(inflow["rows"])} verified weeks'+(' and one open outlook' if inflow['pending'] else '')),('Complete regional market snapshot','market.json','JSON'),('Market source hashes and timestamps','market-provenance.json','JSON')]),('Wholesale prices and trading',[('NO2 daily means and trading range','spot-daily.csv',snum(spot['completeDays'],0)+' local delivery days'),('NO2 original auction intervals','spot-intervals.csv.gz',snum(spot['nativeIntervals'],0)+' rows · compressed CSV'),('All five settlement-derived area curves','esett-reference.csv',snum(all_zone['source_rows'],0)+' area-quarters'),('Every scored price forecast','price-ledger.csv','365 delivery days'),('All hourly forecasts and observed prices','price-hourly-ledger.csv.gz','8,760 hours · compressed CSV'),('First NO2 price forecast','price-forecast-2026-12-07.json','Frozen record · 7 Dec 2026'),('Flexible electricity demand portfolio','flex-daily.csv','365 simulated delivery days'),('LEAR reservoir-feature test','reservoir-ablation-daily.csv','365 matched predictions with and without reservoir inputs')]),('Weather and the power system',[('All weather predictions, including missing reference slots','weather-ledger.csv','4,800 scheduled variable and station slots'),('Weather model inputs and observed reference fields','weather-inputs.csv','CSV'),('Calibrations by station and month','weather-parameters.json','JSON'),('Dated official Norwegian weather outlook','met-forecast-snapshot.json','JSON'),('Output, load and exchange for Norway','system.csv','13 months'),('Swedish cross-border monthly statistics','system-sweden.csv','CSV'),('Annual cross-border figures','system-corridors.csv','CSV'),('Quarterly Norwegian retail prices','system-retail.csv','CSV'),('Norway to Denmark physical flow','system-skagerrak.csv',snum(flows['rows'],0)+' five-minute records'),('Statnett operational balance','system-statnett-day.json','Three attributed facts · '+day(operation['period']))])]
    resources.insert(0, ("Norwegian price forecasts", [
        ("Individual model forecasts by area", "individual-price-forecasts.csv", "Dated model values and verified outcomes"),
        ("Model combination study", "model-combinations.json", "127 candidates and a later test"),
        ("Historic component groups", "regional-forecasts.csv", "Original four-model mean"),
        ("Individual live scorecard", "individual-price-scorecard.json", "Issue times, baselines and outcomes"),
        ("All historical model forecasts", "model-lab-backtest.csv.gz", snum(read("model-combinations.json")["all"]["areaDays"],0)+" area-days"),
        ("Model specifications and test results", "regional-study.json", "Original regional study"),
        ("Latest area price history", "regional-daily-latest.csv", "Updated daily · eSett · EUR/MWh"),
        ("Historical research inputs", "regional-daily.csv", "Frozen test data · daily EUR/MWh"),
        ("Native settlement reference", "regional-native.csv.gz", "eSett · hourly and quarter-hourly intervals"),
        ("Independent cross-checks", "regional-validation.json", "Matched dates, tolerances and source credits")]))
    groups=''
    for title,items in resources:
        groups+=disclosure(title,'<div class="catalog">'+''.join('<div class="downloadrow"><div>'+href(label,'/data/'+file,'textlink')+'</div><span>'+e(desc)+'</span></div>' for label,file,desc in items)+'</div>')
    src=[(a['name'],a['coverage'],a['license'],a['url']) for a in m['sources'] if a['status']=='Downloaded']
    src+=[('TeraLab','Price forecasts, model scores and procurement results','CC BY 4.0','https://creativecommons.org/licenses/by/4.0/')]
    src+=[('Bundesnetzagentur via Fraunhofer ISE','NO2 original auctions and delivery-day aggregates','CC BY 4.0','https://www.smard.de/en/datennutzung'),('eSett','All-area price history and settlement references derived from imbalance fields','CC0','https://opendata.esett.com/'),('Energinet','Five-minute Skagerrak power flows','CC BY 4.0','https://www.energidataservice.dk/terms-and-conditions'),('Statistics Norway / Statistics Sweden','Monthly power balance and flows, quarterly retail statistics','CC BY 4.0','https://www.ssb.no/en/omssb/bruk-av-statistikk'),('Statnett','Operational balance, primary dashboards and dated published facts','Attributed figures and official links','https://www.statnett.no/en/for-stakeholders-in-the-power-industry/data-from-the-power-system/')]
    src+=[(x['name'],x['data'],'CC BY 4.0',x['url']) for x in w['provenance']]+[('DWD ICON-EU via Open-Meteo','72-hour fixed-lead weather inputs for the NO2 price models','CC BY 4.0','https://open-meteo.com/en/docs/previous-runs-api')]
    refs=table(['Provider or product','Use in this release','Reuse basis'],[[href(a,url,'textlink',True),e(b),e(c)] for a,b,c,url in src],safe=True)
    official=[(x['name'],x['url']) for x in m['sources'] if x['id'] in ('capacity','svk','fingrid','entsoe')]
    api=disclosure('Browse machine-readable snapshots',linkrow([('All individual price forecasts', '/data/individual-price-forecasts.csv'), ('National model scorecard','/data/individual-price-scorecard.json'),('Release and freshness','/updates/'),('NVE latest week','/data/nve-current.json'),('Elhub latest complete day','/data/elhub-current.json'),('Market','/data/market.json'),('Weather','/data/weather.json'),('Price models','/data/price.json'),('Settlement references','/data/esett-reference.json'),('Power system','/data/system.json'),('Dataset manifest','/data/manifest.json'),('Forward model scorecard','/data/live-scorecard.json'),('Weather verification register','/data/weather-forward.json'),('Balancing market','/data/balancing.json'),('Standalone forecast replay','/downloads/price-research.zip'),('Flexible demand replay','/downloads/flex-research.zip')]))
    body=head('Data and downloads.','Download price forecasts for NO1 to NO5, power prices, reservoir levels and station weather.')+'<div class="actions">'+button('Download complete source release','/downloads/power-observatory-source.zip','solid')+button('Download Excel','/downloads/TeraLab.xlsx','outline')+button('Download Git bundle','/downloads/norway-power-observatory.bundle','outline')+'</div><div class="space">'+api+'</div>'+major('Browse by subject')+groups+disclosure('Provider attribution and reuse terms',refs)+disclosure('Further official dashboards',linkrow(official))
    full('/data/','Open Norwegian power market data catalogue','Download reservoir archives, electricity prices, hydrology, weather, price-model outputs and documentation.','<div class="wrap content">'+body+'</div>','Data')


def open_source():
    route = "/open-source/"
    folder = DIST / "open-source"
    folder.mkdir(parents=True, exist_ok=True)
    paths = [("Quickstart", "README.md"), ("Contributing", "CONTRIBUTING.md"),
             ("Citation", "CITATION.cff"), ("Code licence", "LICENSE"), ("Data licences", "NOTICE.md")]
    references = []
    for label, path in paths:
        filename = path + ".txt"
        (folder / filename).write_bytes((ROOT / path).read_bytes())
        references.append((label, route + filename))
    github = repository_url() == GITHUB
    clone = GITHUB + ".git" if github else "https://teralab.no/source.git"
    actions = (button("View on GitHub", GITHUB, "solid") if github else "") + button("Download source", "/downloads/power-observatory-source.zip", "outline" if github else "solid")
    body = (head("TeraLab source code.", "Run the forecast dashboard locally or use its daily prices in your own analysis.")
            + '<div class="actions">' + actions + button("Get the forecast CSV", "/data/individual-price-forecasts.csv", "outline") + '</div>'
            + '<div class="cols space">' + card("Clone and run", '<pre class="source-command"><code>git clone ' + e(clone)
            + ' teralab\ncd teralab\npython3 -m http.server 8000 --directory dist</code></pre><p class="hint">Open localhost on port 8000. The dashboard ships ready to run.</p>')
            + card("Work with the forecasts", linkrow([("Individual forecasts", "/forecasts/model-portfolios/"), ("Excel workbook", "/downloads/TeraLab.xlsx"), ("Release history", "/updates/")]))
            + '</div>' + disclosure("Project files and reuse terms", linkrow(references))
            + disclosure("Offline Git bundle", linkrow([("Download Git history", "/downloads/norway-power-observatory.bundle")])))
    full(route, "Open-source Norwegian power forecasting", "Clone the open TeraLab forecast models, download dated Norwegian electricity prices and reproduce the results.", '<div class="wrap content">' + body + '</div>')


def about():
    author='<div id="creator">'+card(OWNER,'<p class="team-note">Mohammad Allahdadi, PhD in Finance, built TeraLab to track Norwegian electricity forecasts against published prices.</p>'+linkrow([('LinkedIn',LINKEDIN),('Source repository',repository_url()),('Forecast results','/research/')]),'Project creator')+'</div>'
    key=card('What is measured',pairs([('Price research','Five regional daily wholesale prices in EUR/MWh, plus a separate hourly NO2 study'),('Weather research','Temperature, wind and hourly precipitation at five sites'),('Reservoirs','Five bidding zones plus the official national series'),('Hedging and paper trading','Local scenarios with user-supplied inputs')]))
    modules=[('Price models','Freeze training at 30 November 2025. Recreate hourly profiles using lagged auctions, calendar data and archived 72-hour ICON-EU weather. Score on future delivery days in order.','/downloads/price-research.zip'),('Point weather','Fit station and calendar-month corrections in 2025, freeze the coefficients, and score 2026 observations. The official MET Norway outlook is shown alongside our own release.','/data/weather.json'),('Reservoirs and power balance','NVE measures reservoir filling and estimates stored TWh from filling and current capacity. We preserve its national series and each area separately. Elhub meters, Statnett operations and SSB official monthly accounting are dated individually.','/market/system/'),('Trading evidence','Use like-for-like market area, currency, load shape and delivery hours. Freeze a signal before the permitted fill. Price comparisons use the quoted executable side and depth. Historical simulation, prospective paper orders and broker executions require separate records.','/tools/#trader')]
    method='<div class="resource-grid">'+''.join(card(t,'<p>'+e(d)+'</p>'+cite('Inspect details',u)) for t,d,u in modules)+'</div>'
    visual=card('Visual and data credits','<p>Ringedalsvatnet is photographed by Robin Stumm. The image is resized and cropped for display. The bidding-zone outline uses NVE’s area geometry. Geist, Barlow, Barlow Condensed and IBM Plex Mono are distributed with their SIL Open Font Licences. The second photograph shows Blåsjø in Rogaland and was released into the public domain by Reinhardheydt.</p>'+linkrow([('Ringedalsvatnet by Robin Stumm','https://commons.wikimedia.org/wiki/File:Ringedalsvatnet_(165533481).jpeg'),('Ringedalsvatnet licence · CC BY 3.0','https://creativecommons.org/licenses/by/3.0/'),('Blåsjø photograph',PHOTO),('NVE reservoir methodology','https://www.nve.no/energi/analyser-og-statistikk/om-magasinstatistikken/'),('Dataset licences','/data/')]))
    body=head('About TeraLab.','Open research on Norwegian electricity prices, weather and water.')+'<div class="cols">'+author+key+'</div>'+disclosure('How to reproduce the work',method)+disclosure('Visual credits and licences',visual+linkrow([('Layout reference · Inngest','https://github.com/inngest/website')]),'credits')
    settings = search_settings() if HOST == "https://teralab.no" else {}
    if "posthog" in settings:
        region = "European Union" if settings.get("region","eu") == "eu" else "United States"
        privacy = ("If you choose Allow, TeraLab sends PostHog the page, broad referral source, download type and calculator used. "
                   "PostHog receives the request in the "+region+". Form values, URL queries and visitor profiles are excluded. "
                   "Your choice stays in this browser. A random identifier lasts for the tab session. "
                   "Choose Analytics choices in the footer to withdraw. Global Privacy Control and Do Not Track disable measurement.")
    else:
        privacy = "Visitor analytics are off. TeraLab’s calculators process your inputs in your browser."
    body += disclosure("Visitor privacy","<p>"+e(privacy)+"</p>","privacy")
    full('/about/','Methods and creator Mohammad Allahdadi','Methods, attribution and open-source licences for TeraLab, created by Mohammad Allahdadi.','<div class="wrap content">'+body+'</div>')
