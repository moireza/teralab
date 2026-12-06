"""The opening market brief is compiled from the same releases as the individual desks."""
from ui import ZONES, chart, day, disclosure, e, full, href, read, snum, zone_map, zones
from forecast_figure import instrument
from workspace import glyph
from current import reservoir_now
from individual_forecasts import LABELS
from site_host import GITHUB, repository_url


def mini_trace(values, tone):
    values = [v for v in values if v is not None]
    if len(values) < 2:
        return ""
    lo, hi = min(values), max(values)
    height = hi - lo or 1
    line = " ".join(f'{"M" if i == 0 else "L"}{1 + i * 94 / (len(values)-1):.2f},{3 + (hi-v) * 26 / height:.2f}' for i,v in enumerate(values))
    return (f'<svg class="mini-trace {tone}" viewBox="0 0 96 34" aria-hidden="true"><path class="trace-wash" d="{line} L95,33 L1,33Z"/>'
            f'<path class="trace-line" d="{line}"/></svg>')


def metric(label, icon, value, unit, period, url, values, tone):
    return (f'<a class="metric-glass {tone}" href="{url}"><span class="metric-label"><span class="metric-icon">{glyph(icon)}</span>{e(label)}</span>'
            f'<span class="metric-number">{e(value)} <small>{e(unit)}</small></span>'
            + mini_trace(values,tone) + f'<span class="metric-period">{e(period)}</span></a>')


def hero(latest, country):
    return ('<section class="brief-hero" aria-labelledby="brief-title"><div class="wrap hero-inner"><div class="hero-copy">'
            '<h1 id="brief-title">Norway’s<br>power<br><span>outlook.</span></h1>'
            '<p class="hero-deck">Compare seven day-ahead price forecasts across Norway’s five power markets. Track each model as prices settle.</p>'
            '<div class="hero-controls"><a class="flight-cta" href="/forecasts/" aria-label="Compare forecasts">'
            '<span class="flight-label"><span>Compare forecasts</span><span aria-hidden="true">Find my forecast</span></span>'
            '<span class="flight-icon">' + glyph("plane") + '</span></a>'
            f'<a class="hero-secondary" href="{repository_url()}">{"View on GitHub" if repository_url() == GITHUB else "Explore the code"} <span aria-hidden="true">↗</span></a></div></div>'
            '<div class="hero-field">'+instrument(latest, country)+'</div></div></section>')


def providers():
    sources = [("NVE", "https://api.nve.no/doc/magasinstatistikk"),
               ("Statnett", "https://www.statnett.no/en/for-stakeholders-in-the-power-industry/data-from-the-power-system/"),
               ("MET Norway", "https://api.met.no/"), ("Elhub", "https://elhub.no/data-og-innsikt/datakatalog"),
               ("eSett", "https://opendata.esett.com/")]
    return ('<div class="provider-strip"><div class="wrap provider-line"><span>Public data from</span>'
            + ''.join(href(label,url,"provider",True) for label,url in sources)+'</div></div>')


def area_panel(market):
    areas = {}
    for zone, name in ZONES.items():
        r = reservoir_now(market,zone)
        areas[zone] = {"name":name, "fill":r["fillPct"], "stored":r["storedTwh"], "capacity":r["capacityTwh"],
                       "median":r["medianPct"], "trend":[row["fillPct"] for row in r["history"][-12:]]}
    area = areas["NO2"]
    panel = ('<article class="atlas glass-surface"><header class="monitor-title"><div><h3>Reservoir levels</h3></div>'
             + '<a class="source-chip" href="/market/">NVE</a></header><div class="atlas-field"><div class="atlas-dots"></div><div class="atlas-map">'
             + zone_map("NO2",hero=True) + '</div><div class="atlas-reading" aria-live="polite"><p id="hero-zone">NO2 / Southwestern Norway</p>'
             + f'<p class="atlas-number"><span id="hero-fill">{snum(area["fill"],1)}</span><small> %</small></p><p>Reservoir filling</p>'
             + f'<span id="hero-stock">{snum(area["stored"],2)} of {snum(area["capacity"],2)} TWh</span><a id="hero-link" href="/market/no2/">Explore NO2</a></div></div>'
             + '<div class="atlas-foot">' + zones("market","NO2",True) + '<small>Week ending ' + day(reservoir_now(market,"NO2")["date"]) + '</small></div></article>')
    return panel, areas


def market_desks():
    desks = [
        ("weather", "Weather", "Station forecasts and verification from MET Norway and ECMWF AIFS.", "/weather/forward/", "Compare station forecasts"),
        ("hydro", "Water and inflow", "Weekly reservoir filling, seasonal medians and water balance in all five bidding zones.", "/market/", "Explore hydrology"),
        ("grid", "Power system", "Trace generation, consumption and cross-border flows using data from Elhub, Statnett and the Nordic system operators.", "/market/system/", "Explore the grid"),
        ("balance", "Balancing market", "Compare settlement prices with day-ahead prices and inspect the spread for each quarter-hour.", "/market/balancing/", "See settlement prices")]
    rows = ''.join(f'<details class="capability" name="market-desks"><summary>{glyph(icon)}<span>{e(label)}</span>'
                   '<i class="expand-mark" aria-hidden="true"></i></summary>'
                   f'<div><p>{e(detail)}</p>{href(action,url)}</div></details>' for icon,label,detail,url,action in desks)
    return ('<section class="capabilities" aria-labelledby="desk-title"><div class="wrap capability-grid">'
            '<div><h2 id="desk-title">Inside the<br>power market.</h2><a class="chapter-link" href="/products/">All products '
            '<span aria-hidden="true">↗</span></a></div><div class="capability-list">'+rows+'</div></div></section>')


def live_band(regional):
    tracker=regional["individualTracker"]
    if tracker["leaders"]:
        labels=", ".join(LABELS[m] for m in tracker["leaders"])
        first=tracker["leaders"][0]
        value=(f'<strong>{e(labels)} · lowest live error</strong><span>{snum(tracker["accuracy"][first]["mae"],2)} EUR/MWh '
               f'over {tracker["settledDays"]} matched delivery days.</span>')
    else:
        release_label="release" if tracker["completeDays"]==1 else "releases"
        value=(f'<strong>Seven models · five price areas</strong><span>{tracker["completeDays"]} complete {release_label} · '
               f'{tracker["settledDays"]} verified delivery days.</span>')
    return ('<aside class="record-strip" aria-label="Forward record">'+glyph("forecast")+'<div>'+value+'</div>'
            + '<div class="record-links">' + href('Live scorecard','/forecasts/model-portfolios/','section-link')
            + href('Forecast results','/research/','section-link') + '</div></aside>')


def field_note(area):
    comparison = ""
    if area["fillPct"] is not None and area["medianPct"] is not None:
        delta = area["fillPct"] - area["medianPct"]
        relative = "above" if delta >= 0 else "below"
        comparison = (f'At the end of the week on {day(area["date"])}, reservoirs in NO2 were {snum(area["fillPct"],1)}% full, '
                      f'{snum(abs(delta),1)} percentage points {relative} the seasonal median.')
    else:
        comparison = "Explore weekly reservoir levels and seasonal comparisons for all five bidding zones."
    return ('<section class="water-story wrap" aria-labelledby="story-title"><figure><img src="/assets/ringedalsvatnet.webp" '
            'width="1760" height="1084" loading="lazy" decoding="async" alt="Mountain walls rise on both sides of Ringedalsvatnet in western Norway.">'
            '<figcaption>'+glyph("pin")+'<a href="/about/#credits">Ringedalsvatnet · Robin Stumm</a></figcaption></figure>'
            '<div><h2 id="story-title">Water in<br>storage.</h2><p>'+comparison+'</p>'
            +href("Compare the five areas","/market/","section-link")+'</div></section>')


def work_with_data():
    entries = [("bolt","Households","Plan a charging window","/tools/#household"),
               ("company","Energy buyers","Compare a hedge","/tools/#company"),
               ("trade","Trading desks","Price a paper position","/tools/#trader")]
    cards = ''.join(f'<a class="audience-link" href="{url}">{glyph(icon)}<h3>{label}</h3><span>{text} '
                    '<i aria-hidden="true">↗</i></span></a>' for icon,label,text,url in entries)
    details = disclosure("Data, code and methods",
                         '<p>Forecasts are archived before the auction. Each source has its own publication date and unit.</p>'
                         + '<p class="footlinks">'+href("Data library","/data/")+href("Excel workbook","/downloads/TeraLab.xlsx")
                         +href("Source repository",repository_url())+href("Methods and author","/about/")+'</p>')
    return ('<section class="usecases" aria-labelledby="tools-title"><div class="wrap"><h2 id="tools-title">Work with the data.</h2>'
            '<div class="audience-grid">'+cards+'</div>'+details+'</div></section>')


def home(market, live, regional):
    area = reservoir_now(market,"NO2")
    balancing = read("balancing.json")
    latest_balance = balancing["latest_day"]["zones"]["NO2"]["metrics"]
    prices = read("spot.json")["daily"]["NO2"]
    curve = [[row[0],row[1]] for row in prices[-90:]]
    atlas, areas = area_panel(market)
    pulse = (metric("Cleared spot price","trade",snum(prices[-1][1],2),"€/MWh","NO2 · "+day(prices[-1][0]),
                    "/market/prices/",[r[1] for r in curve[-20:]],"coral")
             +metric("Reservoir filling","hydro",snum(area["fillPct"],1),"%","NO2 · week ending "+day(area["date"]),
                     "/market/no2/",areas["NO2"]["trend"],"periwinkle")
             +metric("Imbalance spread","balance",snum(latest_balance["mean_abs_spread_eur_mwh"],2),"€/MWh",
                     "NO2 · absolute mean · "+day(balancing["latest_complete_date"]),"/market/balancing/no2/",
                     [r["zones"]["NO2"]["mean_abs_spread_eur_mwh"] for r in balancing["daily"][-14:]],"sea"))
    price_chart = chart("spot-monitor","Day-ahead prices","NO2 · Southwestern Norway",curve,[("Cleared price","#ff8174")],
                        "EUR/MWh",[("7D",7),("30D",30),("90D",90)],30,"/data/spot-daily.csv")
    body = (hero(live["latest"], regional["records"][-1])+providers()+'<section class="market-snapshot wrap" id="market-pulse" aria-labelledby="snapshot-title">'
            '<h2 id="snapshot-title">Market snapshot.</h2><div class="pulse-grid">'+pulse+'</div>'
            '<div class="monitors">'+price_chart+atlas+'</div>'+live_band(regional)+'</section>'
            +market_desks()+field_note(area)+work_with_data())
    full("/", "TeraLab", "Day-ahead electricity price forecasts for NO1 to NO5, Norwegian reservoir levels, weather and balancing data. See how forecasts by Mohammad Allahdadi compare with actual auction prices.",
         body,payload={"areas":areas})
