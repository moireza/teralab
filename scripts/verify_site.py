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


def verify():
    pages={p.resolve():Page(p) for p in DIST.rglob('index.html')};links=0
    for path,doc in pages.items():
        assert doc.lang=='en' and doc.titles==1,path
        assert {'main','mobile-nav','command-palette','command-results','command-query'} <= doc.ids,path
        page_url='/'+str(path.relative_to(DIST.parent)).split('/',1)[1]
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
                archive = DIST / spec["archive"].lstrip("/")
                assert archive.is_file() and len(json.loads(archive.read_bytes())) == spec["count"]
    assert urls == expected_urls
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
    assert sum(abs(float(r['actual'])-float(r['ensemble'])) < abs(float(r['actual'])-float(r['persistence'])) for r in rows)==244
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
    assert abs(sum(float(x['savingVsPreviousDayEur']) for x in flex)-1091.5581)<0.005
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
    print(f'Verified {len(pages)} English pages, {links} internal references, {len(manifest["files"])} data hashes and the regional and hourly model scorecards.')

if __name__=='__main__':verify()
