"""Server-rendered pages, charts and accessible tables for the observatory."""
from datetime import date, datetime
from html import escape
import json
import math
import os
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DIST=ROOT/"dist"
DATA=DIST/"data"
HOST=os.environ.get("OBSERVATORY_URL", "https://kraftobservatoriet-no2.moireza.chatgpt.site").rstrip("/")
BRAND="Norway Power Observatory"
OWNER="Mohammad Allahdadi"
ZONES={"NO1":"Eastern Norway","NO2":"Southwestern Norway","NO3":"Central Norway","NO4":"Northern Norway","NO5":"Western Norway"}
DARKBLUE="#2545ad"; GREEN="#24765d"; CORAL="#cf513e"; GREY="#737d72"
NAV=[("Market","/market/"),("Weather","/weather/"),("Models","/models/"),("Tools","/tools/"),("Products","/products/"),("Data","/data/")]
def e(v):return escape(str(v),quote=True)
def snum(v,d=1):
    if v is None:return "Unavailable"
    formatted=f"{v:,.{d}f}" if isinstance(v,(int,float)) and math.isfinite(v) else str(v)
    return formatted.replace("-","−")
def day(s):
    if not s:return "Unavailable"
    try:return date.fromisoformat(str(s)[:10]).strftime("%d %b %Y").lstrip("0")
    except ValueError:return str(s)
def embedded(x):return json.dumps(x,ensure_ascii=False,separators=(",",":"),allow_nan=False).replace("<","\\u003c")
def read(name):
    return json.loads((DATA/name).read_text())
def href(label,url,cl="textlink",new=False):
    return f'<a class="{e(cl)}" href="{e(url)}"'+(' target="_blank" rel="noreferrer"' if new else '')+'>'+e(label)+'</a>'
def button(label,url,cl=""):
    return href(label,url,"button "+cl)
def brand():
    return '<a class="brand" href="/"><svg viewBox="0 0 34 34" aria-hidden="true"><rect width="34" height="34" rx="5" fill="#ff776b"/><path d="M6 24V12l5-4v14l5-4V8l5-4v16l6-4V9l2-1v12l-8 6V14l-5 4v7l-5 4V17z" fill="#1c1d1b"/></svg>Norway Power Observatory</a>'
def zone_url(section,zone):
    return f"/{section}/{zone.lower()}/"
def zones(section,current="NO2",hero=False):
    buf=[]
    for z,name in ZONES.items():
        target=zone_url(section,z)
        attrs=(' aria-current="page"' if z==current else '')
        if hero:attrs+=f' data-hero-zone="{z}"'
        buf.append(f'<a href="{target}" title="{e(name)}"{attrs}>{z}</a>')
    return '<div class="zones" aria-label="Select a bidding zone">'+''.join(buf)+'</div>'
def zone_map(current,section="market",hero=False):
    geo=json.loads((DIST/"assets/bidding-zones.json").read_text())
    paths=[]
    for z,geom in geo["paths"].items():
        attr=f' data-hero-zone="{z}"' if hero else ''
        paths.append(f'<a href="{zone_url(section,z)}" aria-label="Explore {z}, {ZONES[z]}" aria-current="{str(current==z).lower()}"{attr}><title>{z}, {ZONES[z]}</title><path fill-rule="evenodd" d="{geom}"/></a>')
    return f'<svg viewBox="{geo["viewBox"]}" class="country" role="group" aria-label="Norwegian electricity bidding zones">'+''.join(paths)+'</svg>'
def layout(path,title,desc,body,active="",payload=None):
    prefix="Norwegian power, weather and open forecasts" if path=="/" else title
    nav=''.join(f'<a href="{url}"'+(' aria-current="page"' if name==active else '')+'>'+name+'</a>' for name,url in NAV)
    footnav=''.join(href(name,url,"") for name,url in NAV)
    schema={"@context":"https://schema.org","@type":"WebSite" if path=="/" else "WebPage","name":prefix,"url":HOST+path,"description":desc,"inLanguage":"en","author":{"@type":"Person","name":OWNER},"dateModified":"2026-12-05"}
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(prefix)} | {BRAND}</title><meta name="description" content="{e(desc)}"><meta name="author" content="{OWNER}"><meta name="theme-color" content="#191a19"><link rel="canonical" href="{HOST+path}"><meta property="og:title" content="{e(title)} | {BRAND}"><meta property="og:description" content="{e(desc)}"><meta property="og:url" content="{HOST+path}"><meta property="og:type" content="website"><meta property="og:image" content="{HOST}/assets/blasjon.webp"><link rel="icon" href="/assets/icon.svg" type="image/svg+xml"><link rel="stylesheet" href="/assets/site.css"><link rel="preload" href="/assets/barlow-regular.woff" as="font" type="font/woff" crossorigin><script type="application/ld+json">{embedded(schema)}</script><script src="/assets/site.js" defer></script><script src="/assets/current.js" defer></script></head>
<body><a class="skip" href="#main">Skip to content</a><header class="mast dark"><div class="wrap mastin">{brand()}<button class="navtoggle" type="button" aria-expanded="false" aria-controls="mainnav">Menu</button><nav class="navlist" id="mainnav" aria-label="Main navigation">{nav}</nav><a class="topcode" href="/downloads/power-observatory-source.zip" download><span aria-hidden="true">⌁</span> Source code</a></div></header>
<main id="main" tabindex="-1">{body}</main>
<footer class="footer dark"><div class="wrap"><div class="footgrid"><div>{brand()}<p>Independent, open research on the Norwegian power market by <a style="display:inline" href="/about/">{OWNER}</a>.</p></div><div><h3>Explore</h3>{footnav}</div><div><h3>Research</h3>{href("Evidence archive","/research/","")}{href("Forward forecasts","/forecasts/","")}{href("Flexible demand portfolio","/research/flexible-demand/","")}{href("Methods and author","/about/","")}{href("Download Excel","/downloads/Power-Observatory.xlsx","")}{href("Open-source release","/downloads/power-observatory-source.zip","")}</div></div><div class="footend"><span>© 2026 {OWNER}. Original code under Apache 2.0.</span><span>Layout reference · <a href="https://github.com/inngest/website" rel="noreferrer">Inngest</a></span></div></div></footer>
<script id="page-data" type="application/json">{embedded(payload or {})}</script></body></html>'''
def full(path,title,desc,body,active="",payload=None):
    filename=DIST/path.lstrip("/")/"index.html"
    filename.parent.mkdir(parents=True,exist_ok=True)
    filename.write_text(layout(path,title,desc,body,active,payload))
def head(eyebrow,title,desc):
    return f'<div class="pagehead"><p class="eyebrow">{e(eyebrow)}</p><h1>{e(title)}</h1><p class="lede">{e(desc)}</p></div>'
def major(t,d=''):
    return '<header class="major"><h2>'+e(t)+'</h2>'+('<p>'+e(d)+'</p>' if d else '')+'</header>'
def card(t,body,caption="",extra=""):
    c=f'<p class="hint">{e(caption)}</p>' if caption else ""
    return f'<article class="card {extra}"><header class="card-top"><div><h2>{e(t)}</h2>{c}</div></header>{body}</article>'
def pairs(rows):
    return '<dl>'+''.join('<div class="pair"><dt>'+e(k)+'</dt><dd>'+e(v)+'</dd></div>' for k,v in rows)+'</dl>'
def table(headers,rows,classes="",safe=False):
    thead=''.join(f'<th scope="col">{e(h)}</th>' for h in headers)
    body=''.join('<tr>'+''.join(f'<td>{str(c) if safe else e(c)}</td>' for c in row)+'</tr>' for row in rows)
    return f'<div class="tablewrap {e(classes)}"><table><thead><tr>{thead}</tr></thead><tbody>{body}</tbody></table></div>'
def stats(rows):
    return '<section class="stats" aria-label="Key figures">'+''.join(f'<div class="stat"><h2>{e(k)}</h2><strong>{e(v)} <small>{e(unit)}</small></strong><p>{e(d)}</p></div>' for k,v,unit,d in rows)+'</section>'
def cite(text,url):
    return '<p class="source-note rule">'+href(text,url,"textlink",url.startswith("http"))+'</p>'
def linkrow(links):
    return '<p class="footlinks rule">'+''.join(href(t,u,"textlink",u.startswith('http')) for t,u in links)+'</p>'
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
    if len(rows)<2:return '<p class="hint">Fewer than two observations are available.</p>'
    values=[v for r in rows for v in r[1:] if isinstance(v,(int,float)) and math.isfinite(v)]
    if not values:return '<p class="hint">No observations available for this selection.</p>'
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
        paths.append(f'<path class="series" stroke="{color}" {dash} d="{" ".join(seg)}"><title>{e(label)}</title></path>')
    return f'<svg role="img" viewBox="0 0 {w} {h}" class="chart" aria-label="{e(aria+", "+unit)}">'+''.join(ticks+paths)+'</svg>'
def chart(key,title,description,rows,series,unit,periods=(),start=None,downloads=None):
    start=start or (periods[0][1] if periods else len(rows))
    data=rows[-start:] if start else rows
    controls=''.join(f'<button type="button" data-last="{n}" aria-pressed="{str(n==start).lower()}">{e(label)}</button>' for label,n in periods)
    spec={"rows":rows,"series":series,"unit":unit,"title":title}
    tabrows=[[r[0]]+[snum(v,2) for v in r[1:]] for r in reversed(data[-12:])]
    dt='<a href="'+e(downloads)+'" download>Download data</a>' if downloads else ''
    return f'''<article class="paper-card plot" id="{e(key)}"><div class="plot-head"><div><h2>{e(title)}</h2><p class="hint">{e(description)}</p></div><div class="seg">{controls}</div></div>{legend(series)}<div class="chart-wrap">{svg_plot(data,series,unit,title)}</div><div class="chart-foot"><span>{e(unit)}</span>{dt}</div><details class="chart-table"><summary>Read plotted values</summary><div class="plot-table">{table(["Date / period"]+[v[0] for v in series],tabrows,"scrollbox")}</div></details><script class="plot-data" type="application/json">{embedded(spec)}</script></article>'''
def spark(values):
    lo,hi=min(values),max(values)
    path=' '.join(('M' if i==0 else 'L')+f'{i*170/max(1,len(values)-1):.1f},{34-(v-lo)*29/(hi-lo or 1):.1f}' for i,v in enumerate(values))
    return f'<svg class="spark" viewBox="0 0 170 38" aria-hidden="true"><path d="{path}" fill="none" stroke="#ff8878" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>'
