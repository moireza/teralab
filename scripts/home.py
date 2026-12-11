"""The opening market brief is compiled from the same releases as the individual desks."""
from ui import ZONES, chart, day, disclosure, e, full, href, read, snum, zone_map, zones
from forecast_figure import instrument
from workspace import glyph
from current import reservoir_now
from individual_forecasts import LIVE_RESULTS, live_standing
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
            '<h1 id="brief-title">Norsk<br>kraft i<br><span>grafer.</span></h1>'
            '<p class="hero-deck">Vi deler grafene som forklarer kraftmarkedet, med gode kilder og litt tørr humor. Vi lager prisprognoser for alle de fem prisområdene og følger hver modell når prisene er klare. Uten pressemeldingsspråk.</p>'
            '<div class="hero-controls"><a class="flight-cta" href="/forecasts/" aria-label="Sammenlign prognosene">'
            '<span class="flight-label"><span>Sammenlign prognosene</span><span aria-hidden="true">Finn din prognose</span></span>'
            '<span class="flight-icon">' + glyph("plane") + '</span></a>'
            f'<a class="hero-secondary" href="{repository_url()}">{"Se koden på GitHub" if repository_url() == GITHUB else "Se koden"} <span aria-hidden="true">↗</span></a></div></div>'
            '<div class="hero-field">'+instrument(latest, country)+'</div></div></section>')


def providers():
    sources = [("NVE", "https://api.nve.no/doc/magasinstatistikk"),
               ("Statnett", "https://www.statnett.no/en/for-stakeholders-in-the-power-industry/data-from-the-power-system/"),
               ("Meteorologisk institutt", "https://api.met.no/"), ("Elhub", "https://elhub.no/data-og-innsikt/datakatalog"),
               ("eSett", "https://opendata.esett.com/")]
    return ('<div class="provider-strip"><div class="wrap provider-line"><span>Åpne data fra</span>'
            + ''.join(href(label,url,"provider",True) for label,url in sources)+'</div></div>')


def area_panel(market):
    areas = {}
    for zone, name in ZONES.items():
        r = reservoir_now(market,zone)
        areas[zone] = {"name":name, "fill":r["fillPct"], "stored":r["storedTwh"], "capacity":r["capacityTwh"],
                       "median":r["medianPct"], "trend":[row["fillPct"] for row in r["history"][-12:]]}
    area = areas["NO2"]
    panel = ('<article class="atlas glass-surface"><header class="monitor-title"><div><h3>Magasinfylling</h3></div>'
             + '<a class="source-chip" href="/market/">NVE</a></header><div class="atlas-field"><div class="atlas-dots"></div><div class="atlas-map">'
             + zone_map("NO2",hero=True) + '</div><div class="atlas-reading" aria-live="polite"><p id="hero-zone">NO2 / Sørvest-Norge</p>'
             + f'<p class="atlas-number"><span id="hero-fill">{snum(area["fill"],1)}</span><small> %</small></p><p>Fyllingsgrad</p>'
             + f'<span id="hero-stock">{snum(area["stored"],2)} av {snum(area["capacity"],2)} TWh</span><a id="hero-link" href="/market/no2/">Utforsk NO2</a></div></div>'
             + '<div class="atlas-foot">' + zones("market","NO2",True) + '<small>Uken som endte ' + day(reservoir_now(market,"NO2")["date"]) + '</small></div></article>')
    return panel, areas


def market_desks():
    desks = [
        ("weather", "Vær", "Stasjonsprognoser og etterkontroll fra Meteorologisk institutt og ECMWF AIFS.", "/weather/forward/", "Sammenlign stasjonsprognosene"),
        ("hydro", "Vann og tilsig", "Ukentlig magasinfylling, medianer for årstiden og vannbalanse i alle de fem prisområdene.", "/market/", "Se hydrologien"),
        ("grid", "Kraftsystemet", "Følg produksjon, forbruk og kraftflyt over grensene med data fra Elhub, Statnett og de nordiske systemoperatørene.", "/market/system/", "Se kraftsystemet"),
        ("balance", "Balansemarkedet", "Sammenlign ubalanseprisene med spotprisene og se avviket for hvert kvarter.", "/market/balancing/", "Se ubalanseprisene")]
    rows = ''.join(f'<details class="capability" name="market-desks"><summary>{glyph(icon)}<span>{e(label)}</span>'
                   '<i class="expand-mark" aria-hidden="true"></i></summary>'
                   f'<div><p>{e(detail)}</p>{href(action,url)}</div></details>' for icon,label,detail,url,action in desks)
    return ('<section class="capabilities" aria-labelledby="desk-title"><div class="wrap capability-grid">'
            '<div><h2 id="desk-title">Inne i<br>kraftmarkedet.</h2><a class="chapter-link" href="/products/">Alle produkter '
            '<span aria-hidden="true">↗</span></a></div><div class="capability-list">'+rows+'</div></div></section>')


def live_band(regional):
    title, detail = live_standing(regional["individualTracker"])
    value = f'<strong>{e(title)}</strong><span>{e(detail)}</span>'
    return ('<aside class="record-strip" aria-label="Løpende prognoseresultater">'+glyph("forecast")+'<div>'+value+'</div>'
            + '<div class="record-links">' + href('Løpende resultater',LIVE_RESULTS,'section-link')
            + href('Prognoseresultater','/research/','section-link') + '</div></aside>')


def field_note(area):
    comparison = ""
    if area["fillPct"] is not None and area["medianPct"] is not None:
        delta = area["fillPct"] - area["medianPct"]
        relative = "over" if delta >= 0 else "under"
        comparison = (f'I uken som endte {day(area["date"])}, var fyllingsgraden i NO2 {snum(area["fillPct"],1)} prosent, '
                      f'{snum(abs(delta),1)} prosentpoeng {relative} medianen for samme uke tidligere år.')
    else:
        comparison = "Se ukentlig magasinfylling og sammenligning med tidligere år for alle de fem prisområdene."
    return ('<section class="water-story wrap" aria-labelledby="story-title"><figure><img src="/assets/ringedalsvatnet.webp" '
            'width="1760" height="1084" loading="lazy" decoding="async" alt="Bratte fjellsider på begge sider av Ringedalsvatnet på Vestlandet.">'
            '<figcaption>'+glyph("pin")+'<a href="/about/#credits">Ringedalsvatnet · Robin Stumm</a></figcaption></figure>'
            '<div><h2 id="story-title">Vann i<br>magasinene.</h2><p>'+comparison+'</p>'
            +href("Sammenlign de fem områdene","/market/","section-link")+'</div></section>')


def work_with_data():
    entries = [("bolt","Husholdninger","Planlegg når du lader","/tools/#household"),
               ("company","Kraftkjøpere","Sammenlign en prissikring","/tools/#company"),
               ("trade","Tradere","Verdsett en papirposisjon","/tools/#trader")]
    cards = ''.join(f'<a class="audience-link" href="{url}">{glyph(icon)}<h3>{label}</h3><span>{text} '
                    '<i aria-hidden="true">↗</i></span></a>' for icon,label,text,url in entries)
    details = disclosure("Data, kode og metoder",
                         '<p>Prognosene arkiveres før auksjonen. Hver kilde har sin egen publiseringsdato og enhet.</p>'
                         + '<p class="footlinks">'+href("Databibliotek","/data/")+href("Excel-arbeidsbok","/downloads/TeraLab.xlsx")
                         +href("Kildekode",repository_url())+href("Metoder og forfatter","/about/")+'</p>')
    return ('<section class="usecases" aria-labelledby="tools-title"><div class="wrap"><h2 id="tools-title">Bruk dataene.</h2>'
            '<div class="audience-grid">'+cards+'</div>'+details+'</div></section>')


def home(market, live, regional):
    area = reservoir_now(market,"NO2")
    balancing = read("balancing.json")
    latest_balance = balancing["latest_day"]["zones"]["NO2"]["metrics"]
    prices = read("spot.json")["daily"]["NO2"]
    curve = [[row[0],row[1]] for row in prices[-90:]]
    atlas, areas = area_panel(market)
    pulse = (metric("Spotpris","trade",snum(prices[-1][1],2),"€/MWh","NO2 · "+day(prices[-1][0]),
                    "/market/prices/",[r[1] for r in curve[-20:]],"coral")
             +metric("Magasinfylling","hydro",snum(area["fillPct"],1),"%","NO2 · uken som endte "+day(area["date"]),
                     "/market/no2/",areas["NO2"]["trend"],"periwinkle")
             +metric("Ubalansepris mot spot","balance",snum(latest_balance["mean_abs_spread_eur_mwh"],2),"€/MWh",
                     "NO2 · gjennomsnittlig absolutt avvik · "+day(balancing["latest_complete_date"]),"/market/balancing/no2/",
                     [r["zones"]["NO2"]["mean_abs_spread_eur_mwh"] for r in balancing["daily"][-14:]],"sea"))
    price_chart = chart("spot-monitor","Strømpriser","NO2 · Sørvest-Norge",curve,[("Spotpris","#ff8174")],
                        "EUR/MWh",[("7 d",7),("30 d",30),("90 d",90)],30,"/data/spot-daily.csv")
    body = (hero(live["latest"], regional["records"][-1])+providers()+'<section class="market-snapshot wrap" id="market-pulse" aria-labelledby="snapshot-title">'
            '<h2 id="snapshot-title">Markedet nå.</h2>'+live_band(regional)+'<div class="pulse-grid">'+pulse+'</div>'
            '<div class="monitors">'+price_chart+atlas+'</div></section>'
            +market_desks()+field_note(area)+work_with_data())
    full("/", "TeraLab", "Grafer og prognoser for norsk kraft: prisprognoser for NO1–NO5, magasinfylling, vær og balansedata. Se hvordan prognosene til Mohammad Allahdadi treffer de faktiske auksjonsprisene.",
         body,payload={"areas":areas})
