"""Render every page from the distributed snapshots. Run from any directory."""
from hashlib import sha256
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from discovery import write_discovery
from home import home
from library_pages import about, catalogue, dated_forecast, evidence, open_source, prices_page
from market_pages import market_page, system_page
from model_pages import models_page, weather_page
from portfolio import flexible
from literature_page import literature
from live_scorecard import build_live
from live_pages import live_page
from market_live import balance_pages, weather_forward_page
from product_pages import product_pages
from tools_page import tools_page
from regional_pages import regional_register, national_pages, regional_area_pages
from market_workbook import build_workbook
from model_lab_page import model_lab_page
from notes import build_notes
from update_page import update_page
from ui import CHART_FILES, DATA, DIST, HOST, ZONES, head, layout, linkrow, read


def build():
    CHART_FILES.clear()
    market, prices, weather = (read(n+'.json') for n in ('market','price','weather'))
    live=build_live()
    regional = regional_register()
    lab = model_lab_page(regional)
    national_pages(regional)
    regional_area_pages(regional)
    build_workbook(regional["records"], lab["records"], regional["individualTracker"])
    home(market, live, regional)
    models_page(prices)
    for zone in ZONES:
        market_page(market, zone)
        weather_page(weather, zone)
    market_page(market,'NO2',True)
    weather_page(weather,'NO2',True)
    system_page(market)
    prices_page()
    for release in live["releases"]:
        dated_forecast(release)
    evidence(prices,live,regional)
    flexible()
    literature()
    live_page(live, regional)
    update_page(live, regional)
    balance_pages()
    weather_forward_page()
    product_pages()
    catalogue(market,weather)
    tools_page()
    about()
    open_source()
    build_notes()
    # GitHub Pages serves this file, with status 404, for every address that does not exist.
    missing=layout('/404.html','Fant ikke siden','Siden finnes ikke eller er flyttet.',head('Fant ikke siden','Adressen finnes ikke eller er flyttet.')+linkrow([('Oversikt','/'),('Prognoser','/forecasts/'),('Databibliotek','/data/'),('Nyheter','/notes/')]))
    (DIST/'404.html').write_text(missing.replace('<meta name="description"','<meta name="robots" content="noindex"><meta name="description"',1))
    for obsolete in (DIST / 'assets/chart-data').glob('*.json'):
        if obsolete not in CHART_FILES:
            obsolete.unlink()
    version_dates=[prices['builtAt'][:10]]
    for p in (DATA/'forward').glob('*.json'):
        record=json.loads(p.read_text());stamp=record.get('scoredAt',record.get('origin',''))
        if stamp:version_dates.append(stamp[:10])
    if live['lastCompletedRun']:
        version_dates.append(datetime.fromisoformat(live['lastCompletedRun']['finishedAt']).astimezone(ZoneInfo("Europe/Oslo")).date().isoformat())
    release=max(version_dates)
    output=[]
    for path in sorted(DATA.rglob('*')):
        if path.is_file() and not any(part.startswith('.') for part in path.relative_to(DATA).parts) and path.name!='manifest.json':
            output.append({'path':'/'+path.relative_to(DIST).as_posix(),'bytes':path.stat().st_size,'sha256':sha256(path.read_bytes()).hexdigest()})
    (DATA/'manifest.json').write_text(json.dumps({'publishedThrough':release,'files':output},indent=2)+'\n')
    write_discovery(DIST, HOST)
    print(f'{len(list(DIST.rglob("index.html")))} Norwegian pages and {len(output)} downloadable datasets')

if __name__=='__main__':build()
