"""Audit published navigation, provider snapshots and model results without network access."""
import csv
import gzip
import hashlib
import json
import re
from xml.etree import ElementTree
from html.parser import HTMLParser
from pathlib import Path
from statistics import mean
from urllib.parse import unquote, urljoin, urlparse
from urllib.robotparser import RobotFileParser
from zipfile import ZipFile
from ui import DATA, DIST, HOST


class Page(HTMLParser):
    def __init__(self,path):
        super().__init__(convert_charrefs=True)
        self.ids=set();self.hrefs=[];self.lang=None;self.titles=0;self.path=path
        self.feed(path.read_text())

    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='html':self.lang=a.get('lang')
        if tag=='h1':self.titles+=1
        if a.get('id'):
            assert a['id'] not in self.ids,(self.path,'duplicate',a['id'])
            self.ids.add(a['id'])
        for key in ('src','href'):
            if a.get(key):self.hrefs.append(a[key])


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_model_portfolios():
    protocol = json.loads((DATA / "model-lab-protocol.json").read_bytes())
    study = json.loads((DATA / "model-lab-study.json").read_bytes())
    live = json.loads((DATA / "model-lab-scorecard.json").read_bytes())
    areas = set(protocol["zones"])
    models = ("ensemble", *protocol["models"])
    assert study["protocolSha256"] == sha256_file(DATA / "model-lab-protocol.json")
    for key, name in (("incumbent","regional-backtest.csv"),("challengers","model-lab-backtest.csv.gz")):
        assert study["sourceLedgers"][key] == sha256_file(DATA/name)
    with gzip.open(DATA/"model-lab-backtest.csv.gz","rt") as source:
        rows = list(csv.DictReader(source))
    assert len(rows) == study["areaDays"] == len({(r["delivery"],r["zone"]) for r in rows})
    assert len(rows) == len(areas) * study["days"]
    assert {r["zone"] for r in rows} == areas
    for model in (*models,"previousDayMarket"):
        errors = [abs(float(r[model])-float(r["actual"])) for r in rows]
        gains = [abs(float(r["ensemble"])-float(r["actual"]))-err for r,err in zip(rows,errors,strict=True)]
        metric = study["overall"][model]
        assert abs(mean(errors)-metric["mae"]) < 0.00001, model
        assert metric["wins"] == sum(g > 1e-8 for g in gains), model
        assert metric["losses"] == sum(g < -1e-8 for g in gains), model
        assert metric["wins"]+metric["losses"]+metric["ties"] == len(rows)
        if model in ("quantile_forest","chronos_bolt"):
            coverage = mean(float(r[model+"_p10"]) <= float(r["actual"]) <= float(r[model+"_p90"]) for r in rows)
            assert abs(coverage-metric["interval"]["coverage80"]) < 1e-6
    with gzip.open(DATA/"model-lab-procurement.csv.gz","rt") as source:
        decisions = list(csv.DictReader(source))
    assert len(decisions) == study["days"]*len(study["paper"])
    for policy, result in study["paper"].items():
        entries = [r for r in decisions if r["policy"]==policy]
        assert len({r["delivery"] for r in entries}) == study["days"]
        assert abs(sum(float(r["net"]) for r in entries)-result["netEUR"]) < 0.001
    months = json.loads((DATA/"model-lab-months.json").read_bytes())
    assert sum(months["daysPerMonth"]) == study["days"]
    for model in models:
        assert (DIST/"assets"/f"model-error-{model}.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
        assert len(months["models"][model]["mae"]) == len(months["months"])
    assert live["issuedDays"] == len(live["records"])
    from individual_forecasts import LIVE_VERSION  # it also puts the repository root on the path
    assert live["settledDays"] == sum(bool(r["scorePath"]) and r["version"] == LIVE_VERSION for r in live["records"])
    assert live["areaDays"] == live["settledDays"]*len(areas)
    for r in live["records"]:
        raw = DIST/r["forecastPath"].lstrip("/")
        issue = json.loads(raw.read_bytes())
        assert r["sha256"] == sha256_file(raw)
        assert r["parentSha256"] == issue["parentSha256"] == sha256_file(DIST/issue["parentPath"].lstrip("/"))
        assert issue["zones"] == r["zones"] and set(r["zones"]) == areas
        if r["scorePath"]:
            score = json.loads((DIST/r["scorePath"].lstrip("/")).read_bytes())
            assert score["forecastSha256"] == r["sha256"] and score["actuals"] == r["actuals"]
    with (DATA/"model-lab-forward.csv").open() as source:
        forward = list(csv.DictReader(source))
    assert len(forward) == live["issuedDays"]*len(areas)*len(protocol["models"])
    with ZipFile(DIST/"downloads/TeraLab.xlsx") as wb:
        directory = ElementTree.fromstring(wb.read("xl/_rels/workbook.xml.rels"))
        name = next(r.get("Target").lstrip("/") for r in directory if r.get("Id")=="rIdTeraLabAreas")
        sheet = ElementTree.fromstring(wb.read(name))
        saved = {}
        for row in sheet.findall(".//{*}row"):
            cells = {c.get("r").rstrip("0123456789"):c for c in row}
            if "P" in cells and int(row.get("r"))>3:
                def label(col):
                    return cells[col].findtext("{*}is/{*}t")
                saved[label("A"),label("B")] = (label("H"), float(cells["K"].findtext("{*}v")), label("P"))
        expected = {(r["target"],z):(r["origin"],q["quantile_forest"]["p50"],r["sha256"])
                    for r in live["records"] for z,q in r["zones"].items()}
        assert saved == expected


def verify_reference():
    """The OLS reference: the scorecard matches its replay file and every dated issue preceded its auction."""
    from datetime import datetime
    card = json.loads((DATA / "reference-scorecard.json").read_bytes())
    with (DATA / "reference-backtest.csv").open(newline="") as source:
        rows = [r for r in csv.DictReader(source) if card["later"]["from"] <= r["delivery"] <= card["later"]["through"]]
    assert len(rows) == card["later"]["areaDays"] == 5 * card["later"]["days"]
    # The matched table scores against the frozen settlement, so allow for later eSett revisions.
    for model in ("ols", "olsFresh"):
        assert abs(mean(abs(float(r[model]) - float(r["actual"])) for r in rows) - card["later"]["models"][model]["mae"]) < 0.05, model
    live = card["prospective"]
    assert live["issuedDays"] == len(live["records"]) == len(list((DATA / "reference").glob("*.reference.forecast.json")))
    for record in live["records"]:
        issue = json.loads((DIST / record["forecastPath"].lstrip("/")).read_bytes())
        assert issue["type"] == "reference_forecast" and issue["retrospective"] is False and issue["target"] == record["target"]
        assert datetime.fromisoformat(issue["origin"]) < datetime.fromisoformat(issue["auctionCutoff"])
        assert {z: v["forecast"] for z, v in issue["zones"].items()} == record["zones"]


def verify_research():
    """The research models: the scorecard matches the replay file and every dated issue preceded its auction."""
    from datetime import datetime
    card = json.loads((DATA / "research-scorecard.json").read_bytes())
    with (DATA / "research-backtest.csv").open(newline="") as source:
        rows = [r for r in csv.DictReader(source) if card["all"]["from"] <= r["delivery"] <= card["all"]["through"]]
    # The scorecard leaves out a day with a hole in any model, so allow a small difference.
    for model in card["pointModels"]:
        errors = [abs(float(r[model]) - float(r["actual"])) for r in rows if r[model]]
        assert abs(mean(errors) - card["all"]["models"][model]["mae"]) < 0.5, model
    assert card["historical"]["through"] <= "2026-12-05"
    live = card["prospective"]
    assert live["issuedDays"] == len(live["records"]) == len(list((DATA / "research").glob("*.research.forecast.json")))
    with (DATA / "regional-daily-latest.csv").open(newline="") as source:
        zones = ("NO1", "NO2", "NO3", "NO4", "NO5")
        archive = {r["date"]: {z: float(r[z]) for z in zones} for r in csv.DictReader(source) if all(r[z] for z in zones)}
    # Every issued day that is complete in the eSett archive is scored, also when a hole elsewhere stops the replay.
    assert all(record["actuals"] == archive.get(record["target"], {}) for record in live["records"])
    for record in live["records"]:
        issue = json.loads((DIST / record["forecastPath"].lstrip("/")).read_bytes())
        assert issue["type"] == "research_forecast" and issue["retrospective"] is False and issue["target"] == record["target"]
        assert datetime.fromisoformat(issue["origin"]) < datetime.fromisoformat(issue["auctionCutoff"])
    assert "Forskningsmodeller" in (DIST / "forecasts/research-models/index.html").read_text()


def verify():
    pages={p.resolve():Page(p) for p in DIST.rglob('index.html')};links=0
    for path,doc in pages.items():
        page_url='/'+path.relative_to(DIST.parent).as_posix().split('/',1)[1]
        assert doc.lang=='nb' and doc.titles==1,path
        assert {'main','mobile-nav','command-palette','command-results','command-query'} <= doc.ids,path
        for raw in doc.hrefs:
            url=urlparse(urljoin(page_url,raw))
            if url.scheme or url.netloc:continue
            target=(DIST/unquote(url.path).lstrip('/')).resolve()
            if target.is_dir():target=target/'index.html'
            assert target.is_file(),(path.relative_to(DIST),raw)
            if url.fragment and target in pages:assert unquote(url.fragment) in pages[target].ids,(path,raw)
            links+=1
    sitemap = ElementTree.parse(DIST / "sitemap.xml")
    urls = {node.text for node in sitemap.findall(".//{*}loc")}
    # Every published page is in the side menu. Dated records and single notes are reached through their index page.
    rail = re.search(r'<nav class="rail-nav".*?</nav>', (DIST/"forecasts/index.html").read_text(), re.S).group(0)
    menu = set(re.findall(r'href="([^"]+)"', rail))
    unlisted = [u for u in urls if u.removeprefix(HOST) not in menu
                and not re.fullmatch(r"/forecasts/(norway|no2)/\d{4}-\d{2}-\d{2}/|/notes/[a-z0-9-]+/", u.removeprefix(HOST))]
    assert not unlisted, unlisted
    expected_urls = set()
    titles = set()
    for path in pages:
        html = path.read_text()
        route = path.parent.relative_to(DIST)
        canonical = HOST + ("/" if str(route) == "." else "/" + route.as_posix() + "/")
        expected_urls.add(canonical)
        assert '<link rel="canonical" href="' + canonical + '">' in html, route
        title = re.search(r"<title>(.*?)</title>", html).group(1)
        assert title not in titles and title.endswith(" | TeraLab"), title
        titles.add(title)
        meta = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html).group(1))
        assert any(node.get("@type") == "WebPage" and node["url"] == canonical for node in meta["@graph"]), route
        for block in re.findall(r'<script class="plot-data" type="application/json">(.*?)</script>', html):
            spec = json.loads(block)
            if "archive" in spec:
                archive = DIST / "assets/chart-data" / (spec["archive"] + ".json")
                assert archive.is_file() and len(json.loads(archive.read_bytes())) == spec["count"]
    assert urls == expected_urls
    # Search Console reported replaced chart archives and removed files as "Not found (404)".
    assert "Disallow: /assets/chart-data/" in (DIST / "robots.txt").read_text().splitlines()
    robots = RobotFileParser(); robots.parse((DIST / "robots.txt").read_text().splitlines())
    assert not [url for url in urls if not robots.can_fetch("Googlebot", url)]
    assert not robots.can_fetch("Googlebot", HOST + "/data/runs/x.json") and robots.can_fetch("Googlebot", HOST + "/data/reservoirs.csv")
    # Google reads the search result icon from the home page and asks for a raster image larger than 48 px.
    assert '<link rel="icon" href="/assets/icon-192.png" type="image/png" sizes="192x192">' in (DIST / "index.html").read_text()
    assert (DIST / "assets/icon-192.png").is_file() and robots.can_fetch("Googlebot-Image", HOST + "/assets/icon-192.png")
    assert not [p for p in DIST.rglob("*.html") if "/assets/chart-data/" in p.read_text()]
    assert '<meta name="robots" content="noindex">' in (DIST / "404.html").read_text()
    from discovery import MANIFEST, signature
    search_pages = json.loads((DIST / MANIFEST).read_text())
    assert search_pages["origin"] == HOST
    for item in sitemap.findall("{*}url"):
        route = item.findtext("{*}loc")[len(HOST):]
        entry = search_pages["pages"][route]
        assert item.findtext("{*}lastmod") == entry["modified"]
        assert signature((DIST / route.lstrip("/") / "index.html").read_text()) == entry["sha256"], route
    for raw in (DATA / "forward").glob("????-??-??.forecast.json"):
        target = raw.name.split(".")[0]
        record = (DIST / "forecasts/no2" / target / "index.html").read_text()
        assert hashlib.sha256(raw.read_bytes()).hexdigest() in record and raw.name in record
    for status_name, expected in (("fundamentals-status.json",8),("official-statistics-status.json",3)):
        status=json.loads((DATA/status_name).read_text())
        assert len({row["id"] for row in status["sources"]}) == expected
        for row in status["sources"]:
            assert row["period"] or row["status"] == "unavailable"
            assert row["source"].startswith("https://")
    manifest=json.loads((DATA/'manifest.json').read_text()); assert all(hashlib.sha256((DIST/r['path'][1:]).read_bytes()).hexdigest()==r['sha256'] for r in manifest['files'])
    prices=json.loads((DATA/'price.json').read_text()); rows=list(csv.DictReader((DATA/'price-ledger.csv').open()));assert len(rows)==365
    for mod in prices['models']:
        col=mod['id']; observed=[float(a['actual']) for a in rows]; pred=[float(a[col]) for a in rows]
        assert abs(mean(abs(a-b) for a,b in zip(observed,pred))-mod['mae'])<0.0007,(col,mod['mae'])
    assert sum(abs(float(r['actual'])-float(r['ensemble'])) < abs(float(r['actual'])-float(r['persistence'])) for r in rows)==next(m['winsPersistence'] for m in prices['models'] if m['id']=='ensemble')
    with gzip.open(DATA/'price-hourly-ledger.csv.gz','rt') as handle:
        hourly=list(csv.DictReader(handle));assert sum(int(r['deliveryHours']) for r in hourly)==8760
    inventory=json.loads((DATA/'market.json').read_text())
    res=list(csv.DictReader((DATA/'reservoirs.csv').open()))
    for area, record in inventory["areas"].items():
        dates=[row["date"] for row in res if row["area"] == area]
        assert len(set(dates)) == len(dates) == record["reservoir"]["observations"]
        assert max(dates) == record["reservoir"]["date"]
    assert {r["area"] for r in res} == set(inventory["areas"])
    flex=list(csv.DictReader((DATA/'flex-daily.csv').open()));assert len(flex)==len(rows) and sum(float(x['energyMwh']) for x in flex)==365
    assert abs(sum(float(x['savingVsPreviousDayEur']) for x in flex)-json.loads((DATA/'flex.json').read_text())['comparisons']['previousDay']['grossSavingsEur'])<0.005
    assert (DATA/'forward/2026-12-07.forecast.json').read_bytes()==(DATA/'price-forecast-2026-12-07.json').read_bytes()
    w=json.loads((DATA/'weather.json').read_text());assert len(w['locations'])==5 and w['metrics']['temperature']['n']==1554
    regional = json.loads((DATA / "regional-scorecard.json").read_bytes())
    regions = {"NO1", "NO2", "NO3", "NO4", "NO5"}
    for issue in regional["records"]:
        assert set(issue["zones"]) == regions
        assert sha256_file(DIST / issue["forecastPath"].lstrip("/")) == issue["sha256"]
        assert all(abs(z["forecast"] - mean(z["models"][m] for m in ("lasso","xgboost","lightgbm","nbeatsx"))) < 0.00011 for z in issue["zones"].values())
    study = json.loads((DATA / "regional-study.json").read_bytes())
    with (DATA / "regional-backtest.csv").open() as source:
        backtest = list(csv.DictReader(source))
    assert len(backtest) == study["period"]["zoneDays"] == len({(r["date"],r["zone"]) for r in backtest})
    for zone in regions:
        sample = [r for r in backtest if r["zone"] == zone]
        for model in ("ensemble","availableBaseline","previousDayMarket"):
            assert abs(mean(abs(float(r["actual"])-float(r[model])) for r in sample)-study["zones"][zone]["metrics"][model]["mae"]) < 0.0001
    with ZipFile(DIST / "downloads/TeraLab.xlsx") as wb:
        assert wb.testzip() is None and b'Norway prices' in wb.read("xl/workbook.xml")
    with ZipFile(DIST/'downloads/Power-Observatory.xlsx') as wb:assert wb.testzip() is None
    verify_model_portfolios()
    verify_reference()
    verify_research()
    verify_individuals_and_combinations()
    print(f'Verified {len(pages)} Norwegian pages, {links} internal references, {len(manifest["files"])} data hashes, individual forecasts, combination trials and the Excel register.')


def verify_individuals_and_combinations():
    from individual_forecasts import CORE, LABELS, LIVE_RESULTS, LIVE_VERSION, MODELS, ZONES, live_standing
    from research.regional.combination_ledger import archive
    import itertools
    price=json.loads((DATA/"individual-price-scorecard.json").read_bytes())
    csv_rows=list(csv.DictReader((DATA/"individual-price-forecasts.csv").open()))
    observed={(r["delivery"],r["area"],r["model"]):r for r in csv_rows}
    assert len(observed)==len(csv_rows)
    allkeys=set()
    matched = []
    for r in price["records"]:
        issues = {}
        for path, recorded_hash in ((r["originalPath"],r["originalSha256"]),(r["additionalPath"],r["additionalSha256"])):
            if path:
                raw = (DIST/path.lstrip("/")).read_bytes()
                assert hashlib.sha256(raw).hexdigest() == recorded_hash
                issues[path] = json.loads(raw)
        if r["actuals"] and r["version"] == LIVE_VERSION:
            assert r["complete"] and set(r["actuals"]) == set(ZONES) and all(set(r["zones"][z]) == set(MODELS) for z in ZONES)
            matched.append(r)
        for z in ZONES:
            for m,v in r["zones"][z].items():
                key=(r["target"],z,m)
                allkeys.add(key)
                row=observed[key]
                path=r["originalPath"] if m in CORE else r["additionalPath"]
                issue=issues[path]
                assert row["issue_sha256"] == (r["originalSha256"] if m in CORE else r["additionalSha256"]) and row["issue_path"]==path
                assert row["issued_at"]==issue["origin"] and row["auction_cutoff"]==issue["auctionCutoff"]
                original=issue["zones"][z]["models"][m] if m in CORE else issue["zones"][z][m]["p50"]
                assert original==float(row["forecast_EUR_MWh"])==v
                if r["actuals"]:
                    assert float(row["settlement_EUR_MWh"]) == r["actuals"][z]
                    assert float(row["absolute_error_EUR_MWh"]) == round(abs(v-r["actuals"][z]),5)
    assert set(observed)==allkeys and set(price["modelLabels"])==set(MODELS)
    minimum = json.loads((DATA/"model-lab-protocol.json").read_bytes())["score"]["liveMinimumDays"]
    assert price["minimumDaysForLeader"] == minimum and price["settledDays"] == len(matched)
    assert price["areaDays"] == len(matched)*len(ZONES)
    for m in MODELS:
        errors = [abs(r["zones"][z][m]-r["actuals"][z]) for r in matched for z in ZONES]
        metric = price["accuracy"][m]
        assert metric["areaDays"] == len(errors)
        assert abs(mean(errors) - metric["mae"]) <= 0.0000051 if errors else metric["mae"] is None
    expected = set()
    if len(matched) >= minimum:
        best = min(s["mae"] for s in price["accuracy"].values())
        expected = {m for m in MODELS if price["accuracy"][m]["mae"] == best}
    assert set(price["leaders"]) == expected
    heading, detail = live_standing(price)
    home = (DIST/"index.html").read_text()
    portfolio = (DIST/"forecasts/model-portfolios/index.html").read_text()
    assert heading in home and detail in home and detail in portfolio and (not expected or heading in portfolio)
    for route in ["", "forecasts", "research", "updates", *["forecasts/"+z.lower() for z in ZONES]]:
        assert f'href="{LIVE_RESULTS}"' in (DIST/route/"index.html").read_text(), route
    for route in ["forecasts","forecasts/model-portfolios",*["forecasts/"+z.lower() for z in ZONES]]:
        html=(DIST/route/"index.html").read_text()
        assert all(label in html for label in LABELS.values()),route
    assert "/data/individual-price-forecasts.csv" in (DIST/"forecasts/index.html").read_text()
    study=json.loads((DATA/"model-combinations.json").read_bytes())
    subsets=list(csv.DictReader((DATA/"combination-subsets.csv").open()))
    assert {tuple(row["models"].split("+")) for row in subsets}=={
        g for size in range(1,8) for g in itertools.combinations(sorted(MODELS),size)}
    assert len(subsets)==127 and sum(int(s["selected_overall"]) for s in subsets)==1
    selected=next(s for s in subsets if s["selected_overall"]=="1")
    assert float(selected["selection_mae"])==min(float(s["selection_mae"]) for s in subsets)
    assert selected["models"].split("+")==study["policy"]["fixed"]
    assert study["all"]["days"]==370 and study["test"]["days"]==188 and study["selection"]["days"]==161
    assert study["policySha256"]==sha256_file(DATA/"combination-policy-v2.json")
    assert study["forecastDataSha256"]==sha256_file(DATA/"model-lab-backtest.csv.gz")
    tests=list(csv.DictReader((DATA/"combination-test-decisions.csv").open()))
    assert len(tests)==940 and len({(r["delivery"],r["area"]) for r in tests})==940
    for m in (*MODELS,"fixed","byRange","ensemble","previousDayMarket"):
        assert abs(mean(abs(float(r[m])-float(r["actual"])) for r in tests)-study["test"]["models"][m]["mae"])<=.00001
    saved=archive(DATA)
    assert saved==json.loads((DATA/"combination-scorecard.json").read_bytes())["records"]
    charts=json.loads((DATA/"individual-months.json").read_bytes())
    assert set(charts["models"])==set(MODELS)
    for m in MODELS:
        assert (DIST/"assets"/f"model-error-{m}.png").read_bytes().startswith(b"\x89PNG")
    with ZipFile(DIST/"downloads/TeraLab.xlsx") as wb:
        book=ElementTree.fromstring(wb.read("xl/workbook.xml"))
        tabs=book.findall("{*}sheets/{*}sheet")
        active=int(book.find("{*}bookViews/{*}workbookView").get("activeTab"))
        assert tabs[active].get("name")=="Individual forecasts"
        rels=ElementTree.fromstring(wb.read("xl/_rels/workbook.xml.rels"))
        path=next(r.get("Target").lstrip("/") for r in rels if r.get("Id")=="rIdTeraLabIndividual")
        sheet=ElementTree.fromstring(wb.read(path))
        body=sheet.findall("{*}sheetData/{*}row")
        title=body[0].findtext("{*}c/{*}is/{*}t")
        assert heading in title and detail in title
        headers=[c.findtext("{*}is/{*}t") for c in body[2]]
        assert headers[2:9]==[LABELS[m] for m in MODELS]
        excel_keys=set()
        for row in body[3:]:
            cells={c.get("r").rstrip("0123456789"):c for c in row}
            target,z=[cells[k].findtext("{*}is/{*}t") for k in ("A","B")]
            settled = observed[target,z,MODELS[0]]["settlement_EUR_MWh"]
            assert ("J" in cells) == bool(settled)
            if settled:
                assert float(cells["J"].findtext("{*}v")) == float(settled)
            for col,m in zip("CDEFGHI",MODELS,strict=True):
                if col in cells:
                    key=(target,z,m)
                    assert float(cells[col].findtext("{*}v"))==float(observed[key]["forecast_EUR_MWh"])
                    excel_keys.add(key)
        assert excel_keys==set(observed)

if __name__=='__main__':verify()
