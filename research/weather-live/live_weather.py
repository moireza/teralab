"""Append prospective Norwegian weather calls, settle observed targets, and render a public JSON summary."""
import argparse
import csv
from datetime import datetime, time, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import statistics
import tempfile
import threading
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

UTC = timezone.utc
BASE = Path(__file__).resolve().parent
VERSION = "norway-weather-forward-v1"
PARAM_SHA = "056c1e4440f601760d07bfd89c5a612c670116ccdd5b33cdccea53cf0e345c29"
UA = "Kraftobservatoriet/1.0 (+https://teralab.no/)"
CITIES = {"NO1": ("Oslo / Gardermoen", "01384", 60.2, 11.0833),
          "NO2": ("Kristiansand / Kjevik", "01452", 58.2, 8.0833),
          "NO3": ("Trondheim / Værnes", "01271", 63.4667, 10.9333),
          "NO4": ("Tromsø / Langnes", "01025", 69.6833, 18.9167),
          "NO5": ("Bergen / Flesland", "01311", 60.2833, 5.2333)}
SENSORS = {"temperature": ("temp", "°C", "temperature_c"), "wind": ("wspd", "m/s", "wind_ms")}
OBSERVED = {"isd_lite", "ghcnh", "metar", "dwd_poi"}
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
METHOD = {"official": "MET Norway Locationforecast",
          "calibrated": "Frozen station correction, MET Nordic 24-hour source forecast",
          "aifs": "ECMWF AIFS Single, Open-Meteo point forecast"}


def now():
    return datetime.now(UTC).replace(microsecond=0)


def iso(stamp):
    return stamp.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def json_bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def qualified(day, zone, name):
    return f"{day}/{zone}-{name}.json"


def publish_file(path, data, immutable):
    """Fully write and fsync a temp file, then link without replacing any retained record."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".new-", delete=False) as temp:
        tpath = Path(temp.name)
        try:
            os.fchmod(temp.fileno(),0o644)
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
        except BaseException:
            tpath.unlink(missing_ok=True)
            raise
    try:
        if immutable:
            try:
                os.link(tpath, path)
            except FileExistsError:
                return False
        else:
            os.replace(tpath, path)
        return True
    finally:
        tpath.unlink(missing_ok=True)


def put(state, family, suffix, payload):
    path = state / family / suffix
    protected = {"schema": VERSION, **payload}
    doc = {**protected, "sha256": sha(json_bytes(protected))}
    publish_file(path, json_bytes(doc), immutable=True)
    return read_verified(path)


def read_verified(path):
    rec = json.loads(path.read_text(encoding="utf8"))
    sig = rec.pop("sha256")
    if rec.get("schema") != VERSION or sha(json_bytes(rec)) != sig:
        raise ValueError(f"Modified or incompatible retained record at {path}")
    rec["sha256"] = sig
    return rec


@contextmanager
def state_lock(state):
    state.mkdir(parents=True, exist_ok=True)
    with (state / ".write-lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


# Retries stop after four minutes, so the step ends well inside the publisher's 540-second limit.
RETRY_UNTIL = monotonic() + 240


def http(url):
    # Propagate status only. Customer API query strings can contain a credential.
    for attempt in range(2):
        try:
            with urlopen(Request(url, headers={"User-Agent": UA}), timeout=30) as response:
                return response.read()
        except HTTPError as exc:
            error, wait = f"Provider HTTP {exc.code}", exc.headers.get("Retry-After", "")
            if exc.code not in (429, 500, 502, 503, 504):
                break
        except (OSError, TimeoutError) as exc:
            # Slow failures are not retried, so the step stays inside the publisher's 540-second limit.
            raise RuntimeError(f"Provider unavailable ({type(exc).__name__})") from None
        if attempt or monotonic() >= RETRY_UNTIL:
            break
        # Shared runners meet rate limits; the provider answers at once, so one short wait is cheap.
        sleep(min(20, int(wait) if wait.isdecimal() else 10))
    raise RuntimeError(error) from None


class Measurements:
    """Download once per station/year per invocation. Keep 12 UTC observed values only."""
    def __init__(self):
        self.data = {}
        self.errors = {}
        self.mutex = threading.Lock()
        self.locks = {}

    def get(self, zone, day):
        station = CITIES[zone][1]
        yr = day.year
        key = (station, yr)
        with self.mutex:
            gate = self.locks.setdefault(key, threading.Lock())
        with gate:
            if key in self.errors:
                raise RuntimeError(self.errors[key])
            if key not in self.data:
                url = f"https://data.meteostat.net/hourly/{yr}/{station}.csv.gz"
                try:
                    original = http(url)
                    csvreader = csv.DictReader(io.StringIO(gzip.decompress(original).decode("utf-8-sig")))
                    records = {}
                    for line in csvreader:
                        if line["hour"] != "12":
                            continue
                        keyday = datetime(int(line["year"]), int(line["month"]), int(line["day"]), 12, tzinfo=UTC).date()
                        sample = {}
                        for field, (col, _, _) in SENSORS.items():
                            src = line.get(col+"_source", "")
                            tags = set(src.split())
                            if line.get(col, "") == "" or not tags or not tags <= OBSERVED:
                                continue
                            val = float(line[col])
                            if not math.isfinite(val) or (field == "wind" and val < 0):
                                continue
                            sample[field] = {"value": round(val / 3.6 if field == "wind" else val, 6), "source_id":src}
                        records[keyday] = sample
                    self.data[key] = (records, sha(original), iso(now()), url)
                except (RuntimeError, OSError, ValueError, KeyError) as exc:
                    self.errors[key] = f"Measurement source unavailable ({type(exc).__name__})"
                    raise RuntimeError(self.errors[key]) from None
        records, digest, seen, url = self.data[key]
        return records.get(day, {}), {"archive_sha256":digest,"retrieved_at":seen,"url":url}


def finite(value):
    return isinstance(value, (int, float)) and math.isfinite(value)


def met_fields(zone, valid):
    _, _, lat, lon = CITIES[zone]
    url = "https://api.met.no/weatherapi/locationforecast/2.0/compact?" + urlencode({"lat":lat,"lon":lon})
    body = http(url)
    captured = now()
    data = json.loads(body)["properties"]
    upstream = parse(data["meta"]["updated_at"])
    if upstream > captured or captured - upstream > timedelta(hours=18):
        raise ValueError("Stale or future-dated official forecast")
    hours = {r["time"]:r["data"] for r in data["timeseries"]}
    point = hours[iso(valid)]["instant"]["details"]
    temp, wind = point.get("air_temperature"), point.get("wind_speed")
    if not finite(temp) or not finite(wind) or wind < 0:
        raise ValueError("Incomplete official forecast")
    blocks = [hours.get(iso(valid.replace(hour=h)),{}).get("next_6_hours",{}).get("details",{}).get("precipitation_amount")
              for h in (0, 6, 12, 18)]
    return {"temperature_c": temp, "wind_ms": wind,
            "precipitation_24h_mm": round(sum(blocks), 3) if all(finite(x) and x>=0 for x in blocks) else None,
            "precipitation_hour_mm":None,
            "source_url":url,"source_issued_at":iso(upstream),"source_nominal_origin":None,
            "input_retrieved_at":iso(captured),"input_sha256":sha(body),
            "parameters_sha256":None,"source_lead_hours":round((valid-upstream).total_seconds()/3600, 4),
            "raw":None}, body


def calibrated_fields(zone, valid, coefficients):
    _, _, lat, lon = CITIES[zone]
    origin = valid-timedelta(days=1)
    if now() < origin:
        raise ValueError("24-hour source origin is in the future")
    fields = {"temperature":"temperature_2m_previous_day1","wind":"wind_speed_10m_previous_day1",
              "rain":"precipitation_previous_day1"}
    prm = {"latitude":lat,"longitude":lon,"models":"metno_nordic","timezone":"GMT","wind_speed_unit":"ms",
           "hourly":",".join(fields.values()),"start_date":valid.date().isoformat(),"end_date":valid.date().isoformat()}
    canonical_url = "https://previous-runs-api.open-meteo.com/v1/forecast?" + urlencode(prm)
    key = os.environ.get("OPEN_METEO_API_KEY")
    endpoint = canonical_url if not key else "https://customer-previous-runs-api.open-meteo.com/v1/forecast?" + urlencode({**prm,"apikey":key})
    body = http(endpoint)
    captured = now()
    data = json.loads(body)["hourly"]
    idx = data["time"].index(valid.strftime("%Y-%m-%dT%H:%M"))
    source = {f:data[col][idx] for f,col in fields.items()}
    if not all(finite(v) for v in source.values()) or source["wind"]<0 or source["rain"]<0:
        raise ValueError("Fixed-lead numerical inputs incomplete")
    adjust = {f:coefficients[zone][f]["months"][str(valid.month)] for f in fields}
    return {"temperature_c":round(source["temperature"]+adjust["temperature"],6),
            "wind_ms":round(max(0,source["wind"]+adjust["wind"]),6),
            "precipitation_hour_mm":round(max(0,source["rain"]*adjust["rain"]),6),
            "precipitation_24h_mm":None,"source_url":canonical_url,"source_issued_at":None,
            "source_nominal_origin":iso(origin),"input_retrieved_at":iso(captured),
            "source_lead_hours":24,"input_sha256":sha(body),"parameters_sha256":PARAM_SHA,"raw":source}, body


def aifs_fields(zone, valid):
    _, _, lat, lon = CITIES[zone]
    model = "ecmwf_aifs025_single"
    fields = "temperature_2m,wind_speed_10m,precipitation"
    day = valid.date().isoformat()
    params = {"latitude":lat, "longitude":lon, "models":model, "hourly":fields,
              "wind_speed_unit":"ms", "timezone":"UTC", "start_date":day, "end_date":day}
    canonical_url = "https://api.open-meteo.com/v1/forecast?" + urlencode(params)
    key = os.environ.get("OPEN_METEO_API_KEY")
    endpoint = canonical_url if not key else "https://customer-api.open-meteo.com/v1/forecast?" + urlencode({**params,"apikey":key})
    body = http(endpoint)
    captured = now()
    data = json.loads(body)
    expected = {"temperature_2m":"°C", "wind_speed_10m":"m/s", "precipitation":"mm"}
    if data.get("utc_offset_seconds") != 0 or any(data.get("hourly_units",{}).get(k)!=v for k,v in expected.items()):
        raise ValueError("Unexpected forecast timezone or units")
    hours = data["hourly"]
    index = hours["time"].index(valid.strftime("%Y-%m-%dT%H:%M"))
    temperature, wind, rain = (hours[f][index] for f in expected)
    if not finite(temperature) or not finite(wind) or wind<0:
        raise ValueError("Incomplete AIFS forecast")
    return {"temperature_c":temperature, "wind_ms":wind, "precipitation_24h_mm":None,
            "precipitation_hour_mm":rain if finite(rain) and rain>=0 else None,
            "source_url":canonical_url, "source_model":model, "source_issued_at":None,
            "source_nominal_origin":None, "source_lead_hours":None, "input_retrieved_at":iso(captured),
            "input_sha256":sha(body), "parameters_sha256":None, "raw":None,
            "source_point":{"latitude":data.get("latitude"),"longitude":data.get("longitude"),
                            "elevation_m":data.get("elevation")}}, body


def store_forecast_input(state, body, digest):
    if sha(body) != digest:
        raise ValueError("Forecast input does not match its recorded fingerprint")
    path=state/"inputs"/(digest+".json")
    publish_file(path,body,immutable=True)
    if sha(path.read_bytes()) != digest:
        raise ValueError("Previously archived source bytes have changed")


def current_baseline(measurements, zone, valid):
    prior = valid - timedelta(days=1)
    if prior > now():
        return {"valid_at":iso(prior),"observations":{},"status":"Prior noon still in the future"}
    try:
        obs, receipt = measurements.get(zone, prior.date())
    except RuntimeError:
        return {"valid_at":iso(prior),"observations":{},"status":"Station archive unavailable at issue"}
    return {"valid_at":iso(prior),"observations":obs,**receipt,
            "status":"First observed values seen at issue" if obs else "Station observations unavailable at issue"}


def issue_one(state, zone, product, valid, coefficients, measurements):
    day = valid.date().isoformat()
    suffix = qualified(day,zone,product)
    if (state / "issues" / suffix).is_file():
        read_verified(state / "issues" / suffix)
        return None
    if product == "calibrated" and now() < valid-timedelta(days=1):
        return f"{zone} calibrated: 24-hour inputs due after noon UTC"
    try:
        if product == "official":
            data,body = met_fields(zone,valid)
        elif product == "aifs":
            data,body = aifs_fields(zone,valid)
        elif product == "calibrated":
            data,body = calibrated_fields(zone,valid,coefficients)
        else:
            raise ValueError("Unrecognised weather product")
        baseline = current_baseline(measurements,zone,valid)
        recorded = now()
        if recorded >= valid or recorded.date() >= valid.date():
            return f"{zone} {product}: D+1 recording window expired"
        store_forecast_input(state,body,data["input_sha256"])
        put(state,"issues",suffix,{"id":day+"-"+zone+"-"+product,"product":product,"zone":zone,
            "station":CITIES[zone][1],"location":CITIES[zone][0],"target_at":iso(valid),"recorded_at":iso(recorded),
            "hours_ahead_at_recording":round((valid-recorded).total_seconds()/3600,4),"baseline":baseline,
            "method":METHOD[product],"source_license":LICENSE,**data})
    except (ValueError, RuntimeError, KeyError, IndexError, TypeError, OSError) as exc:
        # Details use pre-sanitized provider errors, never request URLs/keys.
        return f"{zone} {product}: {exc}"
    return None


def settle(state, measurements):
    notices = []
    records = [read_verified(path) for path in sorted((state/"issues").glob("*/*.json"))]
    for call in records:
        zone, valid = call["zone"], parse(call["target_at"])
        if now() < valid+timedelta(hours=2):
            continue
        day = valid.date().isoformat()
        for field, (_, unit, col) in SENSORS.items():
            observation_path = qualified(day, zone, field)
            score_path = qualified(day, zone, call["product"]+"-"+field)
            if (state/"scores"/score_path).is_file():
                continue
            if (state/"observations"/observation_path).is_file():
                obs=read_verified(state/"observations"/observation_path)
            else:
                try:
                    rows,source = measurements.get(zone,valid.date())
                except RuntimeError as exc:
                    notices.append(f"{zone} {day}: {exc}")
                    break
                if field not in rows:
                    continue
                measured = rows[field]
                obs=put(state,"observations",observation_path,{"id":day+"-"+zone+"-"+field,
                    "station":call["station"],"zone":zone,"field":field,"valid_at":call["target_at"],
                    "seen_at":iso(now()),"value":measured["value"],"unit":unit,"source_id":measured["source_id"],
                    "source_license":LICENSE,**source})
            observed,predicted=obs["value"],call[col]
            raw=call["raw"][field] if call["raw"] else None
            base=call["baseline"]["observations"].get(field,{}).get("value")
            put(state,"scores",score_path,{"id":call["id"]+"-"+field,"issue_id":call["id"],"issue_sha256":call["sha256"],
                "observation_id":obs["id"],"observation_sha256":obs["sha256"],"target_at":call["target_at"],
                "scored_at":iso(now()),"zone":zone,"product":call["product"],"field":field,"unit":unit,
                "forecast":predicted,"observed":observed,"error":round(predicted-observed,6),
                "absolute_error":round(abs(predicted-observed),6),
                "baseline_absolute_error":round(abs(base-observed),6) if base is not None else None,
                "raw_absolute_error":round(abs(raw-observed),6) if raw is not None else None})
    return sorted(set(notices))


def render(state, output, notices):
    dirs = {"issues":[], "scores":[], "observations":[]}
    for family in dirs:
        for path in sorted((state / family).glob("*/*.json")):
            r=read_verified(path)
            dirs[family].append({**r,"record_path":path.relative_to(state).as_posix()})
    issues, scores, observations = (dirs[k] for k in ("issues","scores","observations"))
    for issue in issues:
        source=state/"inputs"/(issue["input_sha256"]+".json")
        if not source.is_file() or sha(source.read_bytes()) != issue["input_sha256"]:
            raise ValueError(f"Missing or damaged retained forecast source for {issue['id']}")
        issue["input_path"]=source.relative_to(state).as_posix()
    issues.sort(key=lambda r:r["id"])
    observations_by_id={r["id"]:r for r in observations}
    calls_by_id={r["id"]:r for r in issues}
    for score in scores:
        if calls_by_id[score["issue_id"]]["sha256"] != score["issue_sha256"] or observations_by_id[score["observation_id"]]["sha256"] != score["observation_sha256"]:
            raise ValueError("A verification receipt does not match its referenced inputs")
    latest={z:{} for z in CITIES}
    for issue in issues:
        latest[issue["zone"]][issue["product"]]=issue
    by_product={}
    for product in METHOD:
        by_product[product]={}
        for field,(_,unit,_) in SENSORS.items():
            subset=[s for s in scores if s["product"]==product and s["field"]==field]
            n=len(subset)
            with_base=[s for s in subset if s["baseline_absolute_error"] is not None]
            with_raw=[s for s in subset if s["raw_absolute_error"] is not None]
            by_product[product][field]={"n":n,"unit":unit,"mae":round(statistics.mean(r["absolute_error"] for r in subset),6) if n else None,
                "rmse":round(math.sqrt(statistics.mean(r["error"]**2 for r in subset)),6) if n else None,
                "baseline_pairs":len(with_base),"baseline_mae_paired":round(statistics.mean(s["baseline_absolute_error"] for s in with_base),6) if with_base else None,
                "model_mae_baseline_paired":round(statistics.mean(s["absolute_error"] for s in with_base),6) if with_base else None,
                "raw_pairs":len(with_raw),"raw_mae_paired":round(statistics.mean(s["raw_absolute_error"] for s in with_raw),6) if with_raw else None,
                "model_mae_raw_paired":round(statistics.mean(s["absolute_error"] for s in with_raw),6) if with_raw else None}
    totals={"issued_products":len(issues),"issued_station_days":len({(r["zone"],r["target_at"]) for r in issues}),
            "target_days":len({r["target_at"] for r in issues}),"observed_fields":len(observations),
            "scored_temperature":sum(s["field"]=="temperature" for s in scores),
            "scored_wind":sum(s["field"]=="wind" for s in scores),"scored_fields":len(scores),
            "pending_fields":len(issues)*len(SENSORS)-len(scores)}
    payload={"schema_version":VERSION,"updated_at":iso(now()),
             "status":"Awaiting first observations" if issues and not scores else "Tracking" if issues else "No forecasts recorded",
             "totals":totals,"latest":latest,"verification":by_product,"recent":issues[-40:][::-1],
             "recent_scores":sorted(scores,key=lambda r:(r["target_at"],r["id"]))[-80:][::-1],
             "units":{"temperature":"°C","wind":"m/s","precipitation":"mm"},"notices":sorted(set(notices)),
             "rules":{"target":"Next UTC calendar day at noon at one airport per zone.",
                      "score":"Earliest source-tagged station temperature and wind observed by this process. Source revisions remain outside the locked receipt.",
                      "baseline":"The previous noon's station value must already be available when the forecast is locked.",
                      "publication":"recorded_at is the local capture time. Git publication must be independently checked before claiming a prior public call.",
                      "rain":"Official precipitation covers the full UTC day. AIFS and calibrated precipitation cover the provider's hour ending at noon. Precipitation is excluded from forward scoring.",
                      "aifs":"External ECMWF AIFS Single model via Open-Meteo. This project records acquisition time. The point response omits run initialization. Native model output has six-hour steps."},
             "sources":[{"name":"MET Norway","url":"https://api.met.no/doc/locationforecast/datamodel","license":LICENSE},
                        {"name":"MET Nordic through Open-Meteo","url":"https://open-meteo.com/en/docs/previous-runs-api","license":LICENSE},
                        {"name":"ECMWF AIFS Single forecast data","url":"https://www.ecmwf.int/en/forecasts/datasets/open-data","license":LICENSE},
                        {"name":"Open-Meteo ECMWF point forecast","url":"https://open-meteo.com/en/docs/ecmwf-api","license":LICENSE},
                        {"name":"Meteostat, NOAA, DWD and national observing services","url":"https://meteostat.net/docs/data/timeseries/hourly","license":LICENSE}]}
    publish_file(output,json_bytes(payload),immutable=False)
    return payload


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("run","issue","settle","render"),nargs="?",default="run")
    parser.add_argument("--product",choices=tuple(METHOD),help="issue this product only")
    parser.add_argument("--state-dir",type=Path,default=BASE/"state")
    parser.add_argument("--parameters",type=Path,default=BASE/"weather-parameters.json")
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    output=args.output or args.state_dir/"weather-forward.json"
    if any(folder in output.resolve().parents for folder in [(args.state_dir/d).resolve() for d in ("issues","observations","scores","inputs")]):
        parser.error("The dashboard snapshot must be outside the immutable record folders")
    notices=[]
    measurements=Measurements()
    started=now()
    valid=datetime.combine(started.date()+timedelta(days=1),time(12),tzinfo=UTC)
    with state_lock(args.state_dir):
        if args.mode in ("run","issue"):
            params=args.parameters.read_bytes()
            if sha(params)!=PARAM_SHA:
                raise ValueError("Frozen coefficients differ from the evaluated weather model")
            coef=json.loads(params)
            with ThreadPoolExecutor(max_workers=3) as pool:
                jobs=[pool.submit(issue_one,args.state_dir,z,p,valid,coef,measurements) for z in CITIES for p in ([args.product] if args.product else METHOD)]
                notices.extend(n for job in jobs if (n:=job.result()))
        if args.mode in ("run","settle"):
            notices.extend(settle(args.state_dir,measurements))
        summary=render(args.state_dir,output,notices)
    print(json.dumps({"status":summary["status"],"totals":summary["totals"],"notices":notices},ensure_ascii=False))
    # Partial missing inputs affect the affected records only. An attempted issue with no
    # official forecast for its target is an operational failure and should be retried. The morning's
    # AIFS files must not hide it. A run limited to one product needs that product instead.
    if args.mode in ("run","issue") and not any((args.state_dir/"issues"/valid.date().isoformat()).glob(f"*-{args.product or 'official'}.json")):
        raise SystemExit(2)


if __name__=="__main__":
    main()
