"""The opening market brief is compiled from the same releases as the individual desks."""
from ui import DATA, ZONES, chart, day, disclosure, e, full, href, read, snum, zone_map, zones
from workspace import glyph
from current import reservoir_now


def section_bar(title, label, url, anchor=""):
    return (f'<header class="section-bar"'+(f' id="{anchor}"' if anchor else '')+f'><h2>{e(title)}</h2>'
            + href(label,url,"section-link") + '</header>')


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


def hero():
    return ('<section class="brief-hero" aria-labelledby="brief-title"><img class="hero-image" src="/assets/ringedalsvatnet.webp" width="1760" height="1084" alt="" fetchpriority="high">'
            '<div class="hero-copy"><p class="hero-kicker"><span></span>Market briefing</p><h1 id="brief-title">Norway’s power<br><em>outlook.</em></h1>'
            '<p class="hero-deck">Track prices, weather and water across Norway’s five power markets.</p>'
            '<div class="hero-controls"><a class="flight-cta" href="/forecasts/" aria-label="Open forecast tracker">'
            '<span class="flight-label"><span>Open forecast tracker</span><span aria-hidden="true">Get the latest call</span></span>'
            '<span class="flight-icon">' + glyph("plane") + '</span></a><a class="hero-secondary" href="#market-pulse">Explore the data</a></div></div>'
            '<a class="photo-place" href="/about/#credits">' + glyph("pin") + '<span>Ringedalsvatnet, Norway</span></a></section>')


def area_panel(market):
    areas = {}
    for zone, name in ZONES.items():
        r = reservoir_now(market,zone)
        areas[zone] = {"name":name, "fill":r["fillPct"], "stored":r["storedTwh"], "capacity":r["capacityTwh"],
                       "median":r["medianPct"], "trend":[row["fillPct"] for row in r["history"][-12:]]}
    area = areas["NO2"]
    panel = ('<article class="atlas glass-surface"><header class="monitor-title"><div><p class="panel-kicker">Hydropower</p><h3>Reservoir monitor</h3></div>'
             + '<a class="source-chip" href="/market/">NVE</a></header><div class="atlas-field"><div class="atlas-dots"></div><div class="atlas-map">'
             + zone_map("NO2",hero=True) + '</div><div class="atlas-reading" aria-live="polite"><p id="hero-zone">NO2 / Southwestern Norway</p>'
             + f'<p class="atlas-number"><span id="hero-fill">{snum(area["fill"],1)}</span><small> %</small></p><p>Reservoir filling</p>'
             + f'<span id="hero-stock">{snum(area["stored"],2)} of {snum(area["capacity"],2)} TWh</span><a id="hero-link" href="/market/no2/">Explore NO2</a></div></div>'
             + '<div class="atlas-foot">' + zones("market","NO2",True) + '<small>Week ending ' + day(reservoir_now(market,"NO2")["date"]) + '</small></div></article>')
    return panel, areas


def tools_directory():
    entries = [
        ("weather","Weather stations","Wind, temperature and precipitation","/weather/forward/"),
        ("balance","Balancing market","Quarter-hourly settlement and spreads","/market/balancing/"),
        ("grid","Power system","Generation, demand and cross-border flows","/market/system/"),
        ("research","Model research","Compare methods, errors and assumptions","/research/open-models/"),
        ("portfolio","Tools for energy buyers","Test a hedge or schedule a charge","/tools/"),
        ("trade","Paper futures desk","Price a position using your own quote","/tools/#trader")]
    return '<div class="desk-links">' + ''.join(
        f'<a class="desk-link" href="{url}"><span class="desk-icon">{glyph(icon)}</span><span><strong>{e(title)}</strong><small>{e(copy)}</small></span>{glyph("next","end")}</a>'
        for icon,title,copy,url in entries) + '</div>'


def live_band(live):
    lead = live["leader"]
    if lead:
        results = (f'<strong>{e(lead["label"])}</strong><span>{snum(lead["mae"],2)} EUR/MWh mean absolute error · '
                   f'{snum(lead["winRatePct"],1)}% of {lead["scored"]} matched days beat the previous-day price.</span>')
    else:
        results = (f'<strong>{live["issued"]} {"forecast" if live["issued"] == 1 else "forecasts"} issued · {live["scored"]} verified</strong>'
                   f'<span>Model rankings open after {live["minimumForLeader"]} matched auction outcomes.</span>')
    return ('<div class="record-strip"><span class="desk-icon">'+glyph("forecast")+'</span><div><p class="panel-kicker">Forward record</p>'
            +results+'</div>'+href('View scorecard','/forecasts/','section-link')+'</div>')


def home(m, p, weather, live):
    latest = live["latest"]
    area = reservoir_now(m,"NO2")
    balancing = read("balancing.json")
    balance = balancing["latest_day"]["zones"]["NO2"]["metrics"]
    prices = read("spot.json")["daily"]["NO2"]
    curve = [[row[0], row[1]] for row in prices[-90:]]
    atlas, areas = area_panel(m)
    hourly = []
    if latest:
        original = read(latest["forecastPath"].removeprefix("/data/"))
        hourly = original.get("hourly", [])
        replay = DATA / "forward" / (latest["date"]+".hourly-replay.json")
        if not hourly and replay.is_file():
            extra = read("forward/"+replay.name)
            if extra.get("originalForecastSHA256") == latest["sha256"]:
                hourly = extra.get("hourly",[])
    sampled = [r["ensemble"] for r in hourly] if hourly else [r["models"]["ensemble"] for r in live["releases"][-24:]]
    pulse = (metric("Day-ahead forecast","forecast",snum(latest["models"]["ensemble"],2) if latest else "Pending","€/MWh",
                    "NO2 · "+day(latest["date"])+" delivery" if latest else "Awaiting issue","/forecasts/",sampled,"sea")
             + metric("Reservoir filling","hydro",snum(area["fillPct"],1),"%","NO2 · week ending "+day(area["date"]),
                      "/market/no2/",areas["NO2"]["trend"],"blue")
             + metric("Imbalance spread","balance",snum(balance["mean_abs_spread_eur_mwh"],2),"€/MWh",
                      "NO2 · absolute mean · "+day(balancing["latest_complete_date"]),"/market/balancing/no2/",
                      [row["zones"]["NO2"]["mean_abs_spread_eur_mwh"] for row in balancing["daily"][-14:]],"amber"))
    price_chart = chart("spot-monitor","Day-ahead prices","NO2 · Southwestern Norway",curve,[("Cleared price","#137b69")],
                        "EUR/MWh",[("7D",7),("30D",30),("90D",90)],30,"/data/spot-daily.csv")
    price_chart = price_chart.replace('<div class="plot-head">','<p class="panel-kicker">Spot market</p><div class="plot-head">',1)
    sources = [("NVE","https://api.nve.no/doc/magasinstatistikk"),("Statnett","https://www.statnett.no/en/for-stakeholders-in-the-power-industry/data-from-the-power-system/"),
               ("MET Norway","https://api.met.no/"),("Elhub","https://elhub.no/data-og-innsikt/datakatalog"),("eSett","https://opendata.esett.com/")]
    credits = '<div class="provider-line"><span>Public data from</span>' + ''.join(href(label,url,"",True) for label,url in sources) + '</div>'
    notes = disclosure("Read more about the data and methods",
            '<p>Each reading links to its source, unit and delivery period. NVE publishes reservoir levels weekly. Auction and settlement data arrive on different schedules.</p>'
            '<p>Forecasts are archived before the auction. The scorecard keeps each outcome, including ties and misses.</p>'
            + href("Methods and author","/about/")+' · '+href("Source dates and update history","/updates/"))
    body = ('<div class="wrap briefing">'+hero()+section_bar("Market pulse","Source dates","/updates/","market-pulse")+
            '<div class="pulse-grid">'+pulse+'</div>'+live_band(live)+section_bar("Market monitors","All market data","/market/")+
            '<div class="monitors">'+price_chart+atlas+'</div>'+section_bar("Explore the desks","All products","/products/")+
            tools_directory()+notes+credits+'</div>')
    full("/", "Norway Power Observatory", "Norwegian day-ahead price forecasts, reservoir levels, weather and balancing data. Explore timestamped market research by Mohammad Allahdadi.",
         body,payload={"areas":areas})
