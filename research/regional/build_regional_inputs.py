"""Build a five-area Norwegian day-ahead reference from eSett's public single-price data."""
# SPDX-License-Identifier: Apache-2.0
import argparse, csv, gzip, hashlib, io, json, os, sys, tempfile, time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time as clock, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

UTC=timezone.utc;OSLO=ZoneInfo("Europe/Oslo");DAY=timedelta(days=1);HOUR=timedelta(hours=1)
API="https://api.opendata.esett.com/EXP14/Prices";TERMS="https://opendata.esett.com/terms"
ZONES={"NO1":"10YNO_1________2","NO2":"10YNO_2________T","NO3":"10YNO_3________J","NO4":"10YNO_4________9","NO5":"10Y1001A1001A48H"}
START=date(2021,11,1);QUARTER_START=date(2023,5,22)
AGENT="Teralab Open Power Research (+https://kraftobservatoriet-no2.moireza.chatgpt.site/)"
def iso(t):return t.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00","Z")
def stamp():return iso(datetime.now(UTC))
def midnight(d):return datetime.combine(d,clock.min,OSLO).astimezone(UTC)
def next_month(d):return (d.replace(day=28)+timedelta(days=4)).replace(day=1)
def txt(n):return format(n,"f")
def gzip_csv(rows):
    s=io.StringIO(newline="");w=csv.writer(s,lineterminator="\n");w.writerows(rows)
    out=io.BytesIO()
    with gzip.GzipFile(filename="",fileobj=out,mode="wb",mtime=0) as f:f.write(s.getvalue().encode())
    return out.getvalue()
def sha(b):return hashlib.sha256(b).hexdigest()
def query(first,stop):
    def field(d):return midnight(d).isoformat(timespec="milliseconds").replace("+00:00","Z")
    return API+"?"+urlencode({"start":field(first),"end":field(stop),"mba":list(ZONES.values())},doseq=True)
def atomic(path,body):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(body);tmp=f.name
    os.replace(tmp,path)
def fetch(url):
    for attempt in range(5):
        try:
            with urlopen(Request(url,headers={"User-Agent":AGENT,"Accept":"application/json","Accept-Encoding":"gzip"}),timeout=65) as r:
                b=r.read();return gzip.decompress(b) if r.headers.get("Content-Encoding")=="gzip" else b
        except (HTTPError,OSError,TimeoutError) as e:
            if attempt==4 or isinstance(e,HTTPError) and e.code not in (429,500,502,503,504):raise
            retry=getattr(e,"headers",{}).get("Retry-After","")
            time.sleep(min(120,int(retry) if str(retry).isdigit() else 3*(2**attempt)))
def fetch_chunk(args):
    first,stop,cache,through=args;name=f"{first}_{stop}";data=cache/(name+".csv.gz");meta=cache/(name+".json")
    if data.exists() and meta.exists() and stop<=datetime.now(UTC).astimezone(OSLO).date()-15*DAY:
        m=json.loads(meta.read_text())
        if sha(data.read_bytes())==m["derivedSha256"]:return data,m
    url=query(first,stop);raw=fetch(url); rows=json.loads(raw,parse_float=Decimal)
    start=midnight(first);end=midnight(stop);seen=set();grouped=defaultdict(dict);invalid=Counter()
    for r in rows:
        z,t=r["mba"],r["timestampUTC"]
        if z not in ZONES or (z,t) in seen:raise ValueError(f"Duplicate or unknown area at {z} {t}")
        seen.add((z,t));u=datetime.fromisoformat(t.replace("Z","+00:00"))
        if not start<=u<end:raise ValueError("Out-of-range source timestamp")
        keys=("imblSalesPrice","imblPurchasePrice","imblSpotDifferencePrice")
        if any(r.get(k) is None for k in keys):invalid["null input"]+=1;continue
        if r[keys[0]]!=r[keys[1]]:invalid["sales/purchase mismatch"]+=1;continue
        p=Decimal(r[keys[0]])-Decimal(r[keys[2]])
        if not p.is_finite():raise ValueError("Non-finite eSett reference")
        grouped[t][z]=txt(p)
    packed=gzip_csv([["interval_utc",*ZONES]]+[[t,*[v.get(z,"") for z in ZONES]]for t,v in sorted(grouped.items())])
    m={"from":str(first),"stopExclusive":str(stop),"observedAt":stamp(),"source":url,"sourceSha256":sha(raw),"sourceAreaRows":len(rows),"usableAreaRows":sum(map(len,grouped.values())),"invalid":dict(invalid),"derivedSha256":sha(packed)}
    atomic(data,packed);atomic(meta,(json.dumps(m,sort_keys=True)+"\n").encode())
    print(f'{first} {stop} {m["usableAreaRows"]}/{len(rows)}',flush=True)
    return data,m
def build(args):
    start=args.start;through=args.through or datetime.now(UTC).astimezone(OSLO).date()-DAY
    if start<START or through<start or through>=datetime.now(UTC).astimezone(OSLO).date():raise ValueError("Choose finished delivery dates on or after 1 November 2021")
    cache=args.cache;cache.mkdir(parents=True,exist_ok=True);out=args.out;out.mkdir(parents=True,exist_ok=True)
    windows=[];d=start
    while d<=through:
        end=min(next_month(d),through+DAY);windows.append((d,end,cache,through));d=end
    with ThreadPoolExecutor(max_workers=args.workers)as pool:chunks=list(pool.map(fetch_chunk,windows))
    hourly=[["hour_utc",*ZONES]];daily=[["date","deliveryHours",*ZONES]];native=[];published=[];missing=[];counts=Counter()
    for path,meta in chunks:
        published.append(meta)
        with gzip.open(path,"rt")as f:
            vals={r["interval_utc"]:[Decimal(r[z]) if r[z] else None for z in ZONES] for r in csv.DictReader(f)}
        d=date.fromisoformat(meta["from"])
        while d<date.fromisoformat(meta["stopExclusive"]):
            a,b=midnight(d),midnight(d+DAY); nh=(b-a)//HOUR;step=15 if d>=QUARTER_START else 60
            local=[];native_rows=[];incomplete=Counter()
            for h in range(nh):
                u=a+h*HOUR; samples=[]
                for m in range(0,60,step):
                    t=iso(u+timedelta(minutes=m));v=vals.get(t,[None]*5)
                    for z,x in zip(ZONES,v):
                        if x is None:incomplete[z]+=1
                    samples.append(v);native_rows.append([t,step,*[txt(x) if x is not None else "" for x in v]])
                if all(x is not None for s in samples for x in s):
                    local.append((iso(u),[sum(s[i] for s in samples)/len(samples)for i in range(5)]))
            if incomplete:missing.append({"date":str(d),"absentNativeIntervalsByArea":dict(incomplete)})
            else:
                native.extend(native_rows);hourly.extend([[u,*map(txt,v)]for u,v in local]);daily.append([str(d),nh,*[txt((sum(v[i] for _,v in local)/nh).quantize(Decimal(".000001")))for i in range(5)]])
                counts[str(nh)]+=1
            d+=DAY
    if len(daily)<2:raise ValueError("No complete all-zone delivery day available")
    header=["interval_utc","durationMinutes",*ZONES]
    products={"regional-hourly.csv.gz":gzip_csv(hourly),"regional-native.csv.gz":gzip_csv([header,*native])}
    s=io.StringIO(newline="");csv.writer(s,lineterminator="\n").writerows(daily);products["regional-daily.csv"]=s.getvalue().encode()
    dp=out/"regional-daily.csv"
    if dp.exists():
        with dp.open()as old:old_dates={r["date"] for r in csv.DictReader(old)}
        if not old_dates.issubset({r[0]for r in daily[1:]}):raise ValueError("A previously usable all-zone date disappeared; retain the published input")
    meta={"dataset":"Norwegian day-ahead settlement reference","source":"eSett Oy Open Data, EXP14 Prices","license":"CC0 1.0 Universal as declared on eSett Open Data","terms":TERMS,"schema":"https://api.opendata.esett.com/openapi.json","zoneOrder":list(ZONES),"unit":"EUR/MWh","timeZone":"Europe/Oslo","createdAt":stamp(),"requestedStart":str(start),"requestedThrough":str(through),"firstCompleteDay":daily[1][0],"lastCompleteDay":daily[-1][0],"completeDays":len(daily)-1,"physicalHours":len(hourly)-1,"nativeIntervalsPerZone":len(native),"hoursPerDayCounts":dict(counts),"missingDays":missing,"recentMutableDays":15,"outputs":{n:sha(b)for n,b in products.items()},"sources":published,"formula":"Imbalance sales price minus published imbalance-to-day-ahead difference. A source interval requires equal, non-null imbalance sales and purchase prices. Full days require all fields for all five areas.","time":"The Day-ahead reference is inferred after settlement reports arrive. A source timestamp denotes delivery, not original publication. Historical originals and timings of revisions are unavailable."}
    for name,b in products.items():atomic(out/name,b)
    atomic(out/"regional-inputs.json",(json.dumps(meta,ensure_ascii=False,indent=2)+"\n").encode())
    print({k:meta[k]for k in ("firstCompleteDay","lastCompleteDay","completeDays","physicalHours","nativeIntervalsPerZone","hoursPerDayCounts")},flush=True)
    print("excluded days",len(missing),flush=True)
if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("--start",type=date.fromisoformat,default=START);ap.add_argument("--through",type=date.fromisoformat,default=None);ap.add_argument("--out",type=Path,default=Path("."));ap.add_argument("--cache",type=Path,default=Path(".regional-cache"));ap.add_argument("--workers",type=int,choices=(1,2,3),default=3);build(ap.parse_args())
