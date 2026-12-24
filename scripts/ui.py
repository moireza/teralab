"""Server-rendered pages, charts and accessible tables for the observatory."""
from datetime import date, datetime
from html import escape
from hashlib import sha256
from discovery import integration_tags, search_settings
import json
import math
from brand import TAGLINE
from site_host import CONTACT_EMAIL, GITHUB, LINKEDIN, LINKEDIN_PAGE, public_origin, repository_url
from pathlib import Path
from workspace import chrome, command_palette, footer

ROOT=Path(__file__).resolve().parents[1]
DIST=ROOT/"dist"
DATA=DIST/"data"
CHART_FILES = set()
HOST=public_origin()
BRAND="TeraLab"
OWNER="Mohammad Allahdadi"
ZONES={"NO1":"Sørøst-Norge","NO2":"Sørvest-Norge","NO3":"Midt-Norge","NO4":"Nord-Norge","NO5":"Vest-Norge"}
MONTHS=("jan.","feb.","mars","apr.","mai","juni","juli","aug.","sep.","okt.","nov.","des.")
AREA_CITIES={"NO1":"Oslo","NO2":"Kristiansand","NO3":"Trondheim","NO4":"Tromsø","NO5":"Bergen"}
DARKBLUE="#8da6ff"; GREEN="#83d2bb"; CORAL="#ff8174"; GREY="#b4b4b4"
def e(v):return escape(str(v),quote=True)
def snum(v,d=1):
    if v is None:return "Ikke tilgjengelig"
    # Norwegian style: a no-break space between thousands and a decimal comma.
    formatted=f"{v:,.{d}f}".replace(",","\u00a0").replace(".",",") if isinstance(v,(int,float)) and math.isfinite(v) else str(v)
    return formatted.replace("-","−")
def day(s):
    if not s:return "Ikke tilgjengelig"
    try:
        d=date.fromisoformat(str(s)[:10]);return f"{d.day}. {MONTHS[d.month-1]} {d.year}"
    except ValueError:return str(s)
def embedded(x):return json.dumps(x,ensure_ascii=False,separators=(",",":"),allow_nan=False).replace("<","\\u003c")
def read(name):
    return json.loads((DATA/name).read_text())
def href(label,url,cl="textlink",new=False):
    return f'<a class="{e(cl)}" href="{e(url)}"' +(' target="_blank" rel="noreferrer"' if new else '')+'>'+e(label)+'</a>'
def button(label,url,cl=""):
    return href(label,url,"button "+cl)
def zone_url(section,zone):
    return f"/{section}/{zone.lower()}/"
def zones(section,current="NO2",hero=False):
    buf=[]
    for z,name in ZONES.items():
        target=zone_url(section,z)
        attrs=(' aria-current="page"' if z==current else '')
        if hero:attrs+=f' data-hero-zone="{z}"'
        buf.append(f'<a href="{target}" title="{e(name)}"{attrs}>{z}</a>')
    return '<div class="zones" aria-label="Velg prisområde">'+''.join(buf)+'</div>'
def zone_map(current,section="market",hero=False):
    geo=json.loads((DIST/"assets/bidding-zones.json").read_text())
    paths=[]
    for z,geom in geo["paths"].items():
        attr=f' data-hero-zone="{z}"' if hero else ''
        paths.append(f'<a href="{zone_url(section,z)}" aria-label="Utforsk {z}, {ZONES[z]}" aria-current="{str(current==z).lower()}"{attr}><title>{z}, {ZONES[z]}</title><path fill-rule="evenodd" d="{geom}"/></a>')
    return f'<svg viewBox="{geo["viewBox"]}" class="country" role="group" aria-label="Prisområdene for strøm i Norge">'+''.join(paths)+'</svg>'
def page_schema(path, title, desc, modified, article=None):
    site_id = HOST + "/#website"
    author = {"@type": "Person", "@id": HOST + "/about/#creator", "name": OWNER, "url": HOST + "/about/", "sameAs": [LINKEDIN]}
    page = {"@type": "WebPage", "@id": HOST + path + "#page", "name": title,
            "url": HOST + path, "description": desc, "inLanguage": "nb",
            "isPartOf": {"@id": site_id}, "author": {"@id": author["@id"]}}
    if modified:
        page["dateModified"] = modified
    logo = {"@type": "ImageObject", "@id": HOST + "/#logo", "url": HOST + "/assets/teralab-logo-512.png",
            "contentUrl": HOST + "/assets/teralab-logo-512.png", "width": 512, "height": 512, "caption": BRAND}
    org = {"@type": "Organization", "@id": HOST + "/#organization", "name": BRAND, "url": HOST + "/",
           "description": TAGLINE, "logo": logo, "image": {"@id": logo["@id"]}, "founder": {"@id": author["@id"]},
           "email": CONTACT_EMAIL, "contactPoint": {"@type": "ContactPoint", "contactType": "Partnere, jobb og samarbeid", "email": CONTACT_EMAIL, "availableLanguage": ["nb", "en"]},
           "sameAs": [url for url in (repository_url(), LINKEDIN_PAGE) if url.startswith("https://")]}
    graph = [{"@type": "WebSite", "@id": site_id, "url": HOST + "/", "name": BRAND, "inLanguage": "nb",
              "publisher": {"@id": org["@id"]}}, org, author, page]
    if path != "/":
        links = [("TeraLab", "/")]
        parents = [("/market/", "Kraftmarkedet"), ("/market/balancing/", "Balansemarkedet"),
                   ("/weather/", "Vær"), ("/research/", "Forskning"), ("/forecasts/", "Prognoseoversikt"),
                   ("/forecasts/no2/", "Prisprognoser for NO2"), ("/notes/", "Nyheter")]
        links.extend((name, url) for url, name in parents if path != url and path.startswith(url))
        links.append((title, path))
        crumbs = {"@type": "BreadcrumbList", "@id": HOST + path + "#breadcrumbs",
                  "itemListElement": [{"@type": "ListItem", "position": i, "name": name, "item": HOST + url}
                                      for i, (name, url) in enumerate(links, 1)]}
        graph.append(crumbs)
        page["breadcrumb"] = {"@id": crumbs["@id"]}
    catalog_ref = {"@type": "DataCatalog", "@id": HOST + "/data/#catalog", "name": "TeraLab – data fra det norske kraftmarkedet", "url": HOST + "/data/"}
    cc_by = "https://creativecommons.org/licenses/by/4.0/"
    if path == "/models/":
        dataset = {"@type": "Dataset", "@id": HOST + path + "#daily-ledger",
                   "name": "Daglige prisprognoser og auksjonspriser for NO2",
                   "description": "Historisk test av fire prismodeller og to referansemodeller for Sørvest-Norge. Hver rad i CSV-filen har leveringsdato, modellanslag og faktisk gjennomsnittspris fra auksjonen i EUR per MWh.",
                   "url": HOST + path, "creator": author, "license": cc_by, "isAccessibleForFree": True,
                   "includedInDataCatalog": catalog_ref, "inLanguage": "nb",
                   "spatialCoverage": "NO2, Sørvest-Norge", "distribution": {
                       "@type": "DataDownload", "encodingFormat": "text/csv", "contentUrl": HOST + "/data/price-ledger.csv"}}
        graph.append(dataset)
        page["mainEntity"] = {"@id": dataset["@id"]}
    if path == "/forecasts/":
        issues = read("individual-price-scorecard.json")["records"]
        record = {"@type":"Dataset", "@id":HOST + path + "#regional-register", "url":HOST + path,
                  "name":"TeraLabs register over prisprognoser for norsk strøm",
                  "description":"Prognoser fra hver modell og tilhørende avregningsreferanse i EUR per MWh for de fem norske prisområdene.",
                  "creator":author, "license":cc_by, "spatialCoverage":[{"@type":"Place","name":f"{zone}, {area}, Norge"} for zone,area in ZONES.items()],
                  "inLanguage":"nb", "isAccessibleForFree":True, "includedInDataCatalog":catalog_ref,
                  "measurementTechnique":"Tidsstemplede modellanslag for gjennomsnittsprisen i leveringsdøgnet, sammenholdt med den første komplette avregningsreferansen fra eSett.",
                  "variableMeasured":[{"@type":"PropertyValue","name":name,"unitText":"EUR/MWh"} for name in ("Modellprognose","Avregningsreferanse","Absolutt feil")],
                  "distribution":[{"@type":"DataDownload","encodingFormat":kind,"contentUrl":HOST + "/data/" + file} for kind,file in
                                  (("text/csv","individual-price-forecasts.csv"),("application/json","individual-price-scorecard.json"))]}
        if issues:
            record["temporalCoverage"] = issues[0]["target"] + "/" + issues[-1]["target"]
        graph.append(record)
        page["mainEntity"] = {"@id":record["@id"]}
    if path == "/market/":
        market = read("market.json")
        provider = next(item for item in market["sources"] if item["id"] == "reservoirs")
        series = market["areas"]["NO1"]["reservoir"]
        record = {"@type":"Dataset", "@id":HOST+path+"#reservoir-data", "url":HOST+path,
                  "name":"Ukentlig magasinfylling i norske vannkraftmagasiner",
                  "description":"Ukentlig fyllingsgrad, lagret energi og magasinkapasitet for Norge og de fem prisområdene, som nedlastbar CSV-fil.",
                  "creator":{"@type":"Organization","name":provider["source"],"url":provider["url"]},
                  "isBasedOn":provider["api"], "license":provider["terms"], "isAccessibleForFree":True,
                  "includedInDataCatalog":catalog_ref, "spatialCoverage":"Norge",
                  "temporalCoverage":series["historySince"]+"/"+series["date"],
                  "variableMeasured":[{"@type":"PropertyValue","name":name,"unitText":unit} for name,unit in
                                      (("Fyllingsgrad","prosent"),("Lagret energi","TWh"),("Magasinkapasitet","TWh"))],
                  "distribution":{"@type":"DataDownload","encodingFormat":"text/csv","contentUrl":HOST+"/data/reservoirs.csv"}}
        graph.append(record)
        page["about"] = {"@id":record["@id"]}
    if path == "/data/":
        catalog = {"@type":"DataCatalog","@id":HOST+path+"#catalog","name":"TeraLab – data fra det norske kraftmarkedet",
                   "url":HOST+path,"description":desc,"inLanguage":"nb","creator":author}
        graph.append(catalog)
        page["mainEntity"] = {"@id":catalog["@id"]}
    if path == "/open-source/":
        software = {"@type": "SoftwareSourceCode", "@id": HOST + path + "#code", "name": BRAND,
                    "programmingLanguage": "Python", "license": "https://www.apache.org/licenses/LICENSE-2.0",
                    "codeRepository": GITHUB,
                    "author": {"@id": author["@id"]}}
        graph.append(software)
        page["mainEntity"] = {"@id": software["@id"]}
    if article:
        graph.append(article)
        page["mainEntity"] = {"@id": article["@id"]}
    return {"@context": "https://schema.org", "@graph": graph}


def share_image(image=None, alt=""):
    """Open Graph and Twitter image tags. A page's own image (a note's chart) replaces the logo card."""
    if image:
        return (f'<meta property="og:image" content="{e(image)}"><meta property="og:image:alt" content="{e(alt)}">'
                f'<meta name="twitter:image" content="{e(image)}"><meta name="twitter:image:alt" content="{e(alt)}">')
    card = HOST + "/assets/og-card.png"
    return (f'<meta property="og:image" content="{card}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
            f'<meta property="og:image:alt" content="{BRAND}-logo: {e(TAGLINE)}"><meta name="twitter:image" content="{card}">')


# The front page opens with the logo once per visit (motion.css). It runs before the first paint, so nothing flashes.
INTRO = ("<script>try{if(!sessionStorage.getItem('tl-intro')&&matchMedia('(prefers-reduced-motion: no-preference)').matches)"
         "{document.documentElement.classList.add('tl-intro');sessionStorage.setItem('tl-intro','1')}}catch(e){}</script>")


def layout(path,title,desc,body,active="",payload=None,modified=None,image=None,article=None):
    prefix = "Strømpriser og prognoser for Norge" if path == "/" else title
    rail, top, drawer = chrome(path)
    schema = page_schema(path, prefix, desc, modified, article)
    settings = search_settings() if HOST == "https://teralab.no" else {}
    integrations = integration_tags(settings, path == "/")
    features = '<script src="/assets/workspace.js" defer></script><script src="/assets/motion.js" defer></script>'
    if (payload and ("areas" in payload or "ledger" in payload)) or any(tag in body for tag in ('class="plot-data"', 'class="figure-tabs"', 'data-desk-checked')):
        features += '<script src="/assets/site.js" defer></script>'
    if "data-feed=" in body:
        features += '<script src="/assets/current.js" defer></script>'
    return f'''<!doctype html>
<html lang="nb"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(prefix)} | {BRAND}</title>
<meta name="description" content="{e(desc)}"><meta name="author" content="{OWNER}"><meta name="theme-color" content="#1c1c1c"><link rel="canonical" href="{HOST+path}">
<meta property="og:site_name" content="{BRAND}"><meta property="og:locale" content="nb_NO"><meta name="twitter:card" content="summary_large_image"><meta property="og:title" content="{e(prefix)} | {BRAND}"><meta property="og:description" content="{e(desc)}"><meta property="og:url" content="{HOST+path}"><meta property="og:type" content="{"article" if article else "website"}">{share_image(image, prefix)}
<link rel="icon" href="/favicon.ico" sizes="48x48"><link rel="icon" href="/assets/icon-192.png" type="image/png" sizes="192x192"><link rel="icon" href="/assets/icon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="/assets/apple-touch-icon.png"><link rel="manifest" href="/site.webmanifest"><link rel="stylesheet" href="/assets/site.css"><link rel="stylesheet" href="/assets/workspace.css"><link rel="stylesheet" href="/assets/motion.css">
<link rel="preload" href="/assets/geist.woff" as="font" type="font/woff" crossorigin><script type="application/ld+json">{embedded(schema)}</script>
{features}{integrations}{INTRO if path == "/" else ""}</head>
<body class="{'front-page' if path=='/' else 'desk-page'}"><a class="skip" href="#main">Hopp til innhold</a>{top}{rail}<div class="workspace-body"><noscript><nav class="fallback-nav"><a href="/">Oversikt</a><a href="/forecasts/">Prognoseoversikt</a><a href="/products/">Produkter</a><a href="/data/">Databibliotek</a><a href="/updates/">Oppdateringslogg</a></nav></noscript>
<main id="main" tabindex="-1">{body}</main>{footer("posthog" in settings)}</div>{drawer}{command_palette()}
<script id="page-data" type="application/json">{embedded(payload or {})}</script></body></html>'''
def full(path,title,desc,body,active="",payload=None,modified=None):
    filename=DIST/path.lstrip("/")/"index.html"
    filename.parent.mkdir(parents=True,exist_ok=True)
    filename.write_text(layout(path,title,desc,body,active,payload,modified))
def head(title,desc):
    return f'<div class="pagehead"><h1>{e(title)}</h1><p class="lede">{e(desc)}</p></div>'
def major(t,d='',anchor=None):
    target = f' id="{e(anchor)}"' if anchor else ""
    return '<header class="major"><h2'+target+'>'+e(t)+'</h2>'+('<p>'+e(d)+'</p>' if d else '')+'</header>'
def card(t,body,caption="",extra="",anchor=None):
    c=f'<p class="hint">{e(caption)}</p>' if caption else ""
    target = f' id="{e(anchor)}"' if anchor else ""
    return f'<article class="card {extra}"{target}><header class="card-top"><div><h2>{e(t)}</h2>{c}</div></header>{body}</article>'
def pairs(rows):
    return '<dl>'+''.join('<div class="pair"><dt>'+e(k)+'</dt><dd>'+e(v)+'</dd></div>' for k,v in rows)+'</dl>'
def table(headers,rows,classes="",safe=False):
    thead=''.join(f'<th scope="col">{e(h)}</th>' for h in headers)
    body=''.join('<tr>'+''.join(f'<td>{str(c) if safe else e(c)}</td>' for c in row)+'</tr>' for row in rows)
    return f'<div class="tablewrap {e(classes)}"><table><thead><tr>{thead}</tr></thead><tbody>{body}</tbody></table></div>'
def stats(rows):
    return '<section class="stats" aria-label="Nøkkeltall">'+''.join(f'<div class="stat"><h2>{e(k)}</h2><strong>{e(v)} <small>{e(unit)}</small></strong><p>{e(d)}</p></div>' for k,v,unit,d in rows)+'</section>'
def disclosure(label, body, anchor=None, opened=False):
    target = f' id="{e(anchor)}"' if anchor else ""
    return (f'<details class="read-more"{target}' + (" open" if opened else "") + f'><summary>{e(label)}</summary><div class="read-body">{body}</div></details>')

def cite(text,url):
    return '<p class="source-note rule">'+href(text,url,"textlink",url.startswith("http"))+'</p>'
def linkrow(links):
    buttons=[href(t,u,"textlink",u.startswith('http')) for t,u in links]
    if len(buttons)<=6:
        return '<p class="footlinks rule">'+''.join(buttons)+'</p>'
    # Hick's law: a long row shows the first four and folds the rest behind one choice.
    return ('<div class="footlinks rule">'+''.join(buttons[:4])+f'<details class="more-links"><summary>{len(buttons)-4} flere</summary>'
            +''.join(buttons[4:])+'</details></div>')
def legend(series):
    return '<div class="plot-legend">'+''.join('<span><i aria-hidden="true" class="linekey '+('dash' if i>0 else '')+'" style="--color:'+e(color)+'"></i>'+e(label)+'</span>' for i,(label,color) in enumerate(series))+'</div>'
def downsample(points,limit):
    if len(points)<=limit:return list(range(len(points)))
    group=max(2,math.ceil(len(points)*max(2,len(points[0]))/limit))
    chosen={0,len(points)-1}
    for start in range(0,len(points),group):
        chunk=range(start,min(start+group,len(points)))
        for col in range(1,len(points[0])):
            valid=[i for i in chunk if points[i][col] is not None]
            if valid:chosen.update([min(valid,key=lambda i:points[i][col]),max(valid,key=lambda i:points[i][col])])
    return sorted(chosen)
def svg_plot(rows,series,unit,aria):
    w,h=690,225;left,right,top,bottom=63,18,17,32
    if len(rows)<2:return '<p class="hint">Det finnes færre enn to observasjoner.</p>'
    values=[v for r in rows for v in r[1:] if isinstance(v,(int,float)) and math.isfinite(v)]
    if not values:return '<p class="hint">Ingen observasjoner for dette utvalget.</p>'
    low,hi=min(values),max(values);spread=hi-low or max(1,abs(hi)*.2)
    low-=spread*.06;hi+=spread*.06
    xx=lambda i:left+i*(w-right-left)/(len(rows)-1); yy=lambda v:top+(hi-v)*(h-top-bottom)/(hi-low)
    ticks=[]
    for i in range(5):
        num=low+(hi-low)*i/4;y=yy(num);txt=f'{num:.0f}' if hi-low>=8 else f'{num:.1f}'
        ticks.append(f'<line class="grid" x1="{left}" x2="{w-right}" y1="{y:.1f}" y2="{y:.1f}"/><text x="{left-7}" y="{y+4:.1f}" text-anchor="end">{txt}</text>')
    for i in sorted({0,round((len(rows)-1)/3),round((len(rows)-1)*2/3),len(rows)-1}):
        txt=str(rows[i][0]);anchor='start' if i==0 else 'end' if i==len(rows)-1 else 'middle'
        ticks.append(f'<text x="{xx(i):.1f}" y="{h-5}" text-anchor="{anchor}">{e(txt)}</text>')
    indices=downsample(rows,450); paths=[]
    for j,(label,color) in enumerate(series,1):
        seg=[];pen=False
        for i in indices:
            v=rows[i][j]
            if v is None:pen=False;continue
            seg.append(f'{"L" if pen else "M"}{xx(i):.1f},{yy(v):.1f}');pen=True
        dash='stroke-dasharray="5 4"' if j>1 else ""
        if len(series) == 1 and seg and all(row[j] is not None for row in rows):
            paths.append(f'<path fill="{color}" fill-opacity=".09" d="{" ".join(seg)} L{w-right},{h-bottom} L{left},{h-bottom}Z"/>')
        paths.append(f'<path class="series" stroke="{color}" {dash} d="{" ".join(seg)}"><title>{e(label)}</title></path>')
    return f'<svg role="img" viewBox="0 0 {w} {h}" class="chart" aria-label="{e(aria+", "+unit)}">'+''.join(ticks+paths)+'</svg>'
def chart(key,title,description,rows,series,unit,periods=(),start=None,downloads=None):
    start=start or (periods[0][1] if periods else len(rows))
    data=rows[-start:] if start else rows
    controls=''.join(f'<button type="button" data-last="{n}" aria-pressed="{str(n==start).lower()}">{e(label)}</button>' for label,n in periods)
    spec={"rows":rows,"series":series,"unit":unit,"title":title}
    if len(rows) > 500:
        source = embedded(rows).encode()
        folder = DIST / "assets/chart-data"
        folder.mkdir(exist_ok=True)
        archive = folder / (sha256(source).hexdigest()[:20] + ".json")
        if not archive.exists():
            archive.write_bytes(source)
        CHART_FILES.add(archive)
        # Only the hash goes in the page: site.js builds the path. A full path in the inline JSON is a URL
        # Google crawls, and each rebuild deletes the old file, so Search Console reported it as a 404.
        spec.update(rows=rows[-90:], count=len(rows), archive=archive.stem)
    tabrows=[[r[0]]+[snum(v,2) for v in r[1:]] for r in reversed(data[-12:])]
    dt='<a href="'+e(downloads)+'" download>Last ned data</a>' if downloads else ''
    return f'''<article class="paper-card plot" id="{e(key)}"><div class="plot-head"><div><h2>{e(title)}</h2><p class="hint">{e(description)}</p></div><div class="seg">{controls}</div></div>{legend(series)}<div class="chart-wrap">{svg_plot(data,series,unit,title)}</div><div class="chart-foot"><span>{e(unit)}</span>{dt}</div><details class="chart-table"><summary>Vis verdiene i figuren</summary><div class="plot-table">{table(["Dato / periode"]+[v[0] for v in series],tabrows,"scrollbox")}</div></details><script class="plot-data" type="application/json">{embedded(spec)}</script></article>'''


def bars(rows, unit, decimals=1, marker=None):
    """Horizontal bar chart. rows: (label, [(value, colour), ...]); several values in a row are drawn as a group."""
    width, left, right = 560, 150, 56
    top = 26 if marker else 10
    per = max(len(values) for _, values in rows)
    band = 16 * per + 14
    height = top + band * len(rows) + 24
    peak = max(v for _, values in rows for v, _ in values) * 1.08
    tick_decimals = 0 if peak >= 10 else 1
    x = lambda v: left + (width - left - right) * v / peak
    parts = []
    for i in range(5):
        tick = peak * i / 4
        parts.append(f'<line class="grid" x1="{x(tick):.1f}" x2="{x(tick):.1f}" y1="{top}" y2="{height - 22}"/>'
                     f'<text x="{x(tick):.1f}" y="{height - 6}" text-anchor="middle">{snum(tick, tick_decimals)}</text>')
    for r, (name, values) in enumerate(rows):
        y0 = top + r * band + 7
        parts.append(f'<text x="{left - 10}" y="{y0 + 8 * per + 4:.1f}" text-anchor="end">{e(name)}</text>')
        for j, (value, colour) in enumerate(values):
            y = y0 + 16 * j
            parts.append(f'<rect x="{left}" y="{y}" width="{x(value) - left:.1f}" height="12" rx="2" fill="{colour}"><title>{e(name)}: {snum(value, decimals)} {e(unit)}</title></rect>'
                         f'<text x="{x(value) + 6:.1f}" y="{y + 10}">{snum(value, decimals)}</text>')
    if marker:
        value, text = marker
        parts.append(f'<line x1="{x(value):.1f}" x2="{x(value):.1f}" y1="{top - 4}" y2="{height - 22}" stroke="#ffffff" stroke-dasharray="4 4" stroke-width="1"/>'
                     f'<text x="{x(value):.1f}" y="{top - 10}" text-anchor="middle">{e(text)}</text>')
    return f'<svg role="img" class="chart" viewBox="0 0 {width} {height}" aria-label="{e(unit)}">' + "".join(parts) + "</svg>"


def figure(title, chart, foot, keys=()):
    swatches = ''.join(f'<span><i aria-hidden="true" style="display:inline-block;width:.75rem;height:.75rem;border-radius:2px;background:{colour}"></i>{e(name)}</span>' for name, colour in keys)
    return (f'<article class="paper-card"><h2>{e(title)}</h2>' + (f'<div class="plot-legend">{swatches}</div>' if keys else "")
            + f'<div class="chart-wrap">{chart}</div><p class="hint">{foot}</p></article>')
