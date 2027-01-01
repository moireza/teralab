"""Delt navigasjon, hurtigvalg og publiseringsdata for markedsarbeidsområdet."""
from datetime import datetime
from functools import lru_cache
from html import escape
import json
from pathlib import Path
from zoneinfo import ZoneInfo
from brand import mark_svg
from site_host import GITHUB, LINKEDIN, LINKEDIN_PAGE, repository_url


def glyph(name, extra=""):
    paths = {
        "overview": '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
        "forecast": '<path d="M3 18V5m0 13h18M6 14l4-5 4 3 6-7"/>',
        "markets": '<path d="m3 10 9-6 9 6M5 11v7m5-7v7m4-7v7m5-7v7M3 21h18"/>',
        "hydro": '<path d="M3 11q3-3 6 0t6 0 6 0M3 16q3-3 6 0t6 0 6 0M3 21q3-3 6 0t6 0 6 0M7 7l5-5 5 5"/>',
        "weather": '<path d="M7 18a4.5 4.5 0 1 1 1.1-8.9A6 6 0 0 1 20 11a3.5 3.5 0 0 1-1 7Z"/>',
        "grid": '<path d="m9 3-4 18m10-18 4 18M6 8h12M4 12h16M8 17h8m-7-14h6m-7 5 8 9m0-9-8 9"/>',
        "balance": '<path d="M3 9h17m-4-4 4 4-4 4M21 16H4m4 4-4-4 4-4"/>',
        "research": '<path d="M9 3h6m-5 0v7l-5.5 8.5A1.6 1.6 0 0 0 6 21h12a1.6 1.6 0 0 0 1.5-2.5L14 10V3M8 15h8"/>',
        "layers": '<path d="m3 8 9-5 9 5-9 5-9-5Zm0 5 9 5 9-5M3 17l9 5 9-5"/>',
        "book": '<path d="M3 4.5q5-1.5 9 2 4-3.5 9-2v14q-5-1.5-9 2-4-3.5-9-2Zm9 2v14"/>',
        "activity": '<path d="M2 12h5l3-8 4 16 3-8h5"/>',
        "products": '<path d="m4 7 8-4 8 4v10l-8 4-8-4Zm0 0 8 5 8-5m-8 5v9"/>',
        "tools": '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 7h8m-8 5h2m4 0h2m-8 5h2m4 0h2"/>',
        "bolt": '<path d="m13 2-9 12h7l-1 8 10-13h-7l1-7Z"/>',
        "company": '<path d="M3 21V9l6 3V6l6 3V3h4l2 18ZM7 17h2m4 0h2"/>',
        "trade": '<path d="M5 4v16m7-18v18m7-14v15"/><path d="M3 7h4v6H3Zm7 0h4v9h-4Zm7 4h4v6h-4Z" fill="currentColor" stroke-width="1"/>',
        "data": '<ellipse cx="12" cy="5.5" rx="8" ry="3"/><path d="M4 6v12c0 4 16 4 16 0V6M4 12c0 4 16 4 16 0"/>',
        "code": '<path d="m7 7-5 5 5 5m10-10 5 5-5 5m-4-13-3 16"/>',
        "download": '<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>',
        "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
        "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4.5 4.5"/>',
        "menu": '<path d="M3 6h18M3 12h18M3 18h13"/>',
        "close": '<path d="m6 6 12 12M6 18 18 6"/>',
        "chevron": '<path d="m8 10 4 4 4-4"/>',
        "next": '<path d="m9 6 6 6-6 6"/>',
        "plane": '<path d="m21 3-6 18-4-8-8-4 18-6ZM11 13l10-10"/>',
        "pin": '<path d="M19 9c0 5-7 12-7 12S5 14 5 9a7 7 0 1 1 14 0Z"/><circle cx="12" cy="9" r="2"/>',
        "portfolio": '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V4h8v3M3 12q9 5 18 0m-9 1v2"/>',
        "file": '<path d="M6 3h9l4 4v14H6zM14 3v5h5M9 12h7m-7 4h7"/>',
        "wind": '<path d="M2 8h11a3 3 0 1 0-3-3M3 12h15a3 3 0 1 0-3-3M5 16h7a3 3 0 1 1-3 3"/>',
        "meter": '<path d="M3 20V9m6 11V4m6 16v-8m6 8V7"/>',
    }
    return f'<svg class="glyph {escape(extra)}" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">{paths[name]}</svg>'


MARK = mark_svg(attrs=' class="teralab-mark" width="38" height="35" aria-hidden="true" focusable="false"')


def brand():
    return ('<a class="wordmark" href="/" aria-label="TeraLab forside">' + MARK
            + '<span class="tera-word">TeraLab</span></a>')


DATA = Path(__file__).resolve().parents[1] / "dist/data"


def latest(folder, pattern):
    """Delivery date of the newest dated release, read from the published files."""
    files = sorted((DATA / folder).glob(pattern))
    return files[-1].name[:10] if files else None


NATIONAL, HOURLY = latest("regional", "????-??-??.regional.forecast.json"), latest("forward", "????-??-??.forecast.json")

# One set of destinations drives the permanent rail, mobile drawer and command search.
AREAS = {"NO1": "Sørøst-Norge", "NO2": "Sørvest-Norge", "NO3": "Midt-Norge", "NO4": "Nord-Norge", "NO5": "Vest-Norge"}
MONTHS = ("jan.", "feb.", "mars", "apr.", "mai", "juni", "juli", "aug.", "sep.", "okt.", "nov.", "des.")
PAGES = {
    "overview": ("Oversikt", "/", "overview", "Arbeidsområde", "home briefing dashboard market pulse hjem oversikt dagens marked"),
    "forecast": ("Prognosesporing", "/forecasts/", "forecast", "Arbeidsområde", "live day-ahead price forecasts accuracy win rate ledger Norway national all areas prisprognose døgnmarkedet treffsikkerhet nøyaktighet Norge alle prisområder"),
    "modelportfolios": ("Modellnøyaktighet", "/forecasts/model-portfolios/", "layers", "Prognoser", "model portfolios live scores historical accuracy individual models LASSO XGBoost LightGBM NBEATSx Nordic MLP combinations blends regimes Chronos quantile forest portfolio win rate P10 P90 3D paper procurement Norway modeller nøyaktighet resultater kombinasjoner modellensemble Norge"),
    "researchmodels": ("Forskningsmodeller", "/forecasts/research-models/", "book", "Prognoser", "research models statistical LASSO autoregression seasonal component hourly factors additive model GAM quantile regression averaging P10 P90 forskningsmodeller additiv modell statistiske modeller sesongkomponent timeprisfaktorer kvantilsnitt prisintervall normalisert autoregresjon N-PIT variance stabilizing transformation variansstabilisering"),
    "dated": ("Daterte prognoser", f"/forecasts/norway/{NATIONAL}/" if NATIONAL else "/forecasts/", "file", "Prognoser", "dated daily national forecast record archive NO1 NO2 NO3 NO4 NO5 history daterte daglige prognoser arkiv historikk"),
    "hourly": ("Timesrekord for NO2", f"/forecasts/no2/{HOURLY}/" if HOURLY else "/forecasts/no2/", "clock", "Prognoser", "dated NO2 hourly study auction record ensemble Kristiansand timer auksjon rekord modellensemble"),
    "prices": ("Spotpriser", "/market/prices/", "trade", "Markeder", "day ahead wholesale electricity history NOK EUR spotpris strømpris døgnmarkedet grossist historikk kroner euro"),
    "reservoirs": ("Magasin og tilsig", "/market/", "hydro", "Markeder", "water hydro hydrology NVE magazines storage magasinfylling fyllingsgrad tilsig snømagasin vann vannkraft hydrologi"),
    "weather": ("Værstasjoner", "/weather/", "weather", "Markeder", "MET temperature wind rain Oslo Kristiansand vær temperatur vind nedbør Meteorologisk institutt"),
    "system": ("Kraftsystemet", "/market/system/", "grid", "Markeder", "Statnett Elhub generation demand exports Norway Sweden produksjon forbruk eksport kraftutveksling utenlandsforbindelser Norge Sverige"),
    "balancing": ("Balansemarkedet", "/market/balancing/", "balance", "Markeder", "eSett imbalance settlement risk volumes ubalanse ubalansepris avregning risiko volum"),
    "weatherproof": ("Værverifisering", "/weather/forward/", "wind", "Forskning", "AIFS temperature wind actual forward scorecard værvarsel temperatur vind resultatkort"),
    "models": ("Prisbacktester", "/models/", "activity", "Forskning", "LEAR XGBoost LightGBM NBEATS ensemble historical trials backtest historisk test modellensemble"),
    "catalogue": ("Åpne modeller", "/research/open-models/", "layers", "Forskning", "GitHub open source model catalogue ECMWF MLForecast CatBoost åpen kildekode modellkatalog"),
    "evidence": ("Prognoseresultater", "/research/", "book", "Forskning", "methodology raw benchmarks model evidence metode referanseprognose resultater dokumentasjon"),
    "portfolio": ("Studie av fleksibelt forbruk", "/research/flexible-demand/", "portfolio", "Forskning", "portfolio procurement savings schedules fleksibelt forbruk innkjøp besparelse tidsplan"),
    "literature": ("Forskning på prisprognoser", "/research/literature/", "book", "Forskning", "literature review meta-analysis studies research forskning litteratur studier metaanalyse forskningsoversikt LEAR LASSO naiv prognose NO1 NO2 NO3 NO4 NO5"),
    "products": ("Produktoversikt", "/products/", "products", "Ressurser", "products applications professional B2B desks produkter bruksområder profesjonelle"),
    "tools": ("Alle kalkulatorer", "/tools/", "tools", "Verktøy", "market tools calculator verktøy kalkulator regnemaskin"),
    "charging": ("Ladeplanlegger", "/tools/#household", "bolt", "Verktøy", "EV household home continuous charging window elbil lading husholdning hjemmelading billigste timer"),
    "hedge": ("Prissikring for bedrift", "/tools/#company", "company", "Verktøy", "buyer procurement industry hedge demand prissikring hedging kraftkjøper innkjøp industri forbruk"),
    "paper": ("Papirhandel med terminer", "/tools/#trader", "trade", "Verktøy", "trader trading quote bids asks strategy handel terminkontrakt bud kurs strategi"),
    "data": ("Databibliotek", "/data/", "data", "Ressurser", "datasets CSV JSON downloads API open data datasett nedlasting åpne data last ned"),
    "updates": ("Oppdateringslogg", "/updates/", "clock", "Ressurser", "latest run status update schedule freshness daily operations siste kjøring status oppdatering tidsplan daglig drift"),
    "notes": ("Nyheter", "/notes/", "file", "Nyheter", "news nyheter notater innlegg linkedin kommentar graf kilde norsk strømmarked"),
    "opensource": ("Åpen kildekode", "/open-source/", "code", "Ressurser", "open-source code licence contributing citation quickstart åpen kildekode lisens bidra referanse kom i gang"),
    "about": ("Om prosjektet", "/about/", "book", "Ressurser", "Mohammad Allahdadi author credits licences creator forfatter opphavsmann lisenser personvern"),
    "repository": ("Kildekodelager", repository_url(), "code", "Ressurser", "Git GitHub community contributions clone open source kildekode bidrag åpen kildekode"),
    "creator": ("Mohammad Allahdadi på LinkedIn", LINKEDIN, "company", "Ressurser", "author creator contact profile forfatter kontakt profil"),
    "source": ("Last ned kildekode", "https://github.com/moireza/teralab/archive/refs/heads/main.zip", "code", "Nedlastinger", "GitHub source repository python zip Apache kildekode last ned"),
    "excel": ("Last ned Excel-arbeidsbok", "/downloads/TeraLab.xlsx", "download", "Nedlastinger", "xlsx spreadsheet regneark Excel arbeidsbok last ned"),
}


@lru_cache(maxsize=1)
def recent_check():
    files = sorted((Path(__file__).resolve().parents[1] / "dist/data/runs").glob("*.json"))
    return json.loads(files[-1].read_text()) if files else {}


def oslo_time(stamp):
    if not stamp:
        return "Venter på første kontroll"
    value = datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(ZoneInfo("Europe/Oslo"))
    return f"{value.day}. {MONTHS[value.month - 1]} · {value:%H.%M %Z}"


def page_key(path):
    for key, (_, url, *_) in PAGES.items():
        if path == url:
            return key
    if path.startswith("/forecasts/norway/"):
        return "dated"
    if path.startswith("/forecasts/no2/20"):
        return "hourly"
    if path.startswith("/market/balancing/"):
        return "balancing"
    if path.startswith("/market/"):
        return "reservoirs"
    if path.startswith("/weather/"):
        return "weather"
    if path.startswith("/notes/"):
        return "notes"
    return "forecast" if path.startswith("/forecasts/") else "overview"


# Pages with one sub-page per price area list those areas under their menu entry.
ZONE_PAGES = {"forecast": "forecasts", "reservoirs": "market", "weather": "weather", "balancing": "market/balancing"}
SHORT = {"forecast": "Alle prisområder"}


def nav_item(key, current, path=""):
    label, url, icon, _, _ = PAGES[key]
    active = ' aria-current="page"' if key == current else ""
    item = f'<a class="rail-item" href="{url}"{active}>{glyph(icon)}<span>{escape(SHORT.get(key, label))}</span></a>'
    if key in ZONE_PAGES:
        item += '<div class="rail-zones">' + "".join(
            f'<a href="/{ZONE_PAGES[key]}/{zone.lower()}/" title="{escape(area)}"'
            + (' aria-current="page"' if path == f"/{ZONE_PAGES[key]}/{zone.lower()}/" else "") + f'>{zone}</a>'
            for zone, area in AREAS.items()) + '</div>'
    return item


def group(label, icon, keys, current, path=""):
    opened = " open" if current in keys else ""
    links = "".join(nav_item(key, current, path) for key in keys)
    return f'<details class="rail-group"{opened}><summary>{glyph(icon)}<span>{label}</span>{glyph("chevron","end")}</summary><div class="rail-children">{links}</div></details>'


def navigation(current, path=""):
    return ('<nav class="rail-nav" aria-label="Navigasjon for arbeidsområdet"><p class="rail-label">Arbeidsområde</p>'
            + nav_item("overview", current)
            + group("Prognosesporing", "forecast", ["forecast","modelportfolios","researchmodels","dated","hourly"], current, path)
            + group("Markeder", "markets", ["prices","reservoirs","weather","system","balancing"], current, path)
            + group("Forskning", "research", ["weatherproof","models","catalogue","portfolio","literature","evidence"], current)
            + '<p class="rail-label">Ressurser</p>' + nav_item("products", current)
            + group("Markedsverktøy", "tools", ["tools","charging","hedge","paper"], current)
            + nav_item("data", current) + nav_item("notes", current) + nav_item("opensource", current) + nav_item("updates", current)
            + nav_item("about", current) + '</nav>')


def rail_tail():
    repo = repository_url()
    label = "GitHub-lager" if repo == GITHUB else "Kildekodelager"
    return (f'<div class="rail-tail"><a class="source-mark" href="{repo}">'
            + glyph("code") + f'<span>{label}<small>Apache 2.0</small></span></a>'
            + f'<a class="creator" href="{LINKEDIN}" rel="me noreferrer" aria-label="Mohammad Allahdadi på LinkedIn"><span class="initials" aria-hidden="true">MA</span>'
              '<span>Mohammad Allahdadi<small>Utvikler · LinkedIn ↗</small></span></a></div>')


def menu_button(compact=False):
    style = 'rail-toggle' if compact else 'mobile-toggle'
    return (f'<button type="button" class="{style}" data-open-drawer aria-label="Åpne navigasjon" '
            'aria-expanded="false" aria-haspopup="dialog" aria-controls="mobile-nav" title="Åpne navigasjon">'
            + glyph("menu") + '</button>')


def slim_rail():
    items = []
    for key in ("overview", "forecast", "reservoirs", "weather", "tools"):
        label, url, icon, _, _ = PAGES[key]
        active = ' aria-current="page"' if key == "overview" else ''
        items.append(f'<a href="{url}" aria-label="{escape(label)}" title="{escape(label)}"{active}>{glyph(icon)}</a>')
    return ('<aside class="slim-rail" aria-label="Snarveier">' + menu_button(True)
            + '<nav aria-label="Mest brukte sider">' + ''.join(items) + '</nav>'
            + f'<a class="rail-code" href="{repository_url()}" aria-label="Kildekodelager" title="Kildekodelager">'
            + glyph("code") + f'</a><a href="{LINKEDIN}" rel="me noreferrer" aria-label="Mohammad Allahdadi på LinkedIn" title="Mohammad Allahdadi på LinkedIn"><span class="initials" aria-hidden="true">MA</span></a></aside>')


def chrome(path):
    key = page_key(path)
    nav = navigation(key, path)
    rail = slim_rail() if path == "/" else '<aside class="workspace-rail">' + nav + rail_tail() + '</aside>'
    run = recent_check()
    stamp = run.get("finishedAt","")
    state = "complete" if run.get("status") == "complete" else "partial" if stamp else "pending"
    state_label = {"complete": "Fullført", "partial": "Delvis", "pending": "Venter"}[state]
    full_stamp = oslo_time(stamp)
    short_stamp = full_stamp.split(' · ')[0] if stamp else 'Venter'
    check = ('<a class="top-freshness" href="/updates/" title="Se oppdateringsloggen" aria-label="Siste kontroll '+escape(full_stamp)+' · '+state_label+' · Åpne oppdateringsloggen" data-top-check="' + escape(stamp) +
             '" data-run-state="' + state + '"><i class="health-light" aria-hidden="true"></i>'
             '<span class="update-word">' + {"complete": "Siste kontroll ", "partial": "Delvis kontroll ", "pending": ""}[state] + '</span><time datetime="' + escape(stamp) + '"><span class="check-long">' + escape(full_stamp) + '</span><span class="check-short">' + escape(short_stamp) + '</span></time></a>')
    channels = [("Markeder", "/market/", "Markeder"), ("Prognoser", "/forecasts/", "Prognoser"),
                ("Forskning", "/research/", "Forskning"), ("Nyheter", "/notes/", "Nyheter"), ("Verktøy", "/tools/", "Verktøy")]
    active = "Prognoser" if key == "forecast" else PAGES[key][3]
    primary = ''.join('<a href="' + url + '"' + (' aria-current="location"' if active == group_name else '')
                      + '>' + label + '</a>' for label, url, group_name in channels)
    top = ('<header class="workspace-top"><div class="top-inner">' + brand()
           + '<nav class="mast-links" aria-label="Hovednavigasjon">' + primary + '</nav><div class="top-actions">' + check
           + '<a href="/data/" class="command-trigger" data-open-command aria-label="Søk i sider og hurtigvalg" aria-haspopup="dialog" aria-controls="command-palette">'
           + glyph("search") + '<span>Søk</span><kbd class="cmd-key">⌘ K</kbd></a>' + menu_button() + '</div></div></header>')
    drawer = ('<dialog id="mobile-nav" class="drawer" aria-label="Navigasjon for arbeidsområdet"><div class="drawer-head">' + brand() +
              '<button type="button" class="icon-btn" data-close-drawer aria-label="Lukk navigasjon">' + glyph("close") +
              '</button></div>' + nav + rail_tail() + '</dialog>')
    return rail, top, drawer


def command_palette():
    items = list(PAGES.values())
    for zone, area in AREAS.items():
        for label, section, icon in [("prisprognose","forecasts","forecast"),("magasin og tilsig","market","hydro"),("vær","weather","weather"),("balansemarked","market/balancing","balance")]:
            items.append((f"{zone} {label}",f"/{section}/{zone.lower()}/",icon,area,area + " prisområde budområde bidding zone price area"))
    actions = []
    for idx,(label, url, icon, section, keywords) in enumerate(items):
        actions.append(f'<a id="action-{idx}" role="option" aria-selected="false" tabindex="-1" href="{escape(url)}" data-terms="{escape(" ".join([label,section,keywords]).lower())}">'
                       f'{glyph(icon)}<span>{escape(label)}</span><small>{escape(section)}</small></a>')
    return ('<dialog class="command-palette" id="command-palette" aria-labelledby="command-title"><h2 id="command-title" class="sr-only">Hurtigvalg</h2>'
            '<div class="command-input">' + glyph("search") + '<input id="command-query" type="search" role="combobox" aria-label="Søk i sider og hurtigvalg" aria-expanded="true" aria-controls="command-results" aria-autocomplete="list" placeholder="Søk i markeder, verktøy og data …" autocomplete="off" spellcheck="false" autofocus>'
            '<button class="icon-btn" data-close-command type="button" aria-label="Lukk søk">' + glyph("close") + '</button></div>'
            '<div class="command-label">Hurtigvalg <span id="command-count" role="status"></span></div>'
            '<div id="command-results" role="listbox" aria-label="Treff">' + "".join(actions) + '</div>'
            '<p id="command-empty" hidden>Ingen treff. Prøv et prisområde, en modell eller en kilde.</p>'
            '<div class="command-help"><span><kbd>↑</kbd><kbd>↓</kbd> Naviger</span><span><kbd>Enter</kbd> Åpne</span><span><kbd>Esc</kbd> Lukk</span></div></dialog>')


def footer(analytics=False):
    choice = '<button type="button" class="analytics-choice" data-analytics-settings>Valg for statistikk</button>' if analytics else ""
    consent = ('<section class="analytics-consent" role="region" aria-label="Valgfri statistikk" hidden>'
               '<p><strong>Dele bruksstatistikk?</strong> Hjelp TeraLab med å måle sidevisninger, nedlastinger og bruk av verktøy med PostHog. '
               '<a href="/about/#privacy">Personvern</a></p><div><button type="button" data-analytics-choice="no">Avslå</button>'
               '<button type="button" data-analytics-choice="yes">Tillat</button></div></section>') if analytics else ""
    return (f'<footer class="workspace-footer wrap"><span>TeraLab · <a href="{LINKEDIN}" rel="me noreferrer" aria-label="Mohammad Allahdadi på LinkedIn">Mohammad Allahdadi</a></span>'
            f'<div><a href="{repository_url()}">Kildekodelager</a><a href="{LINKEDIN_PAGE}" rel="noreferrer">TeraLab på LinkedIn</a><a href="/about/#kontakt">Kontakt oss</a><a href="/data/">Åpne data</a><a href="/about/#credits">Bidragsytere</a>{choice}</div></footer>{consent}')
