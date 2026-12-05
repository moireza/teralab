"""Fit station-specific corrections and score fixed-lead weather forecasts out of sample."""
import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import random
import statistics as st
from collections import defaultdict
from pathlib import Path

from fetch_weather import FIELDS, LICENSE, LOCATIONS, ROOT

TRAIN_START, TRAIN_END = "2025-01-01", "2025-12-15"
TEST_START, TEST_END = "2026-01-15", "2026-11-30"
UNITS = {"temperature": "°C", "wind": "m/s", "rain": "mm"}
NAMES = {"temperature": "Air temperature at 2 m", "wind": "Wind speed at 10 m",
         "rain": "Hourly precipitation ending at 12 UTC"}
ROUND = 6


def number(record, key):
    value = record.get(key)
    return None if value in ("", None) else float(value)


def write_json(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")


def fit(rows, field):
    samples = []
    by_month = defaultdict(list)
    for row in rows:
        observed, raw = number(row, field + "_observed"), number(row, field + "_raw")
        if TRAIN_START <= row["date"] <= TRAIN_END and observed is not None and raw is not None:
            entry = (raw, observed)
            samples.append(entry)
            by_month[int(row["date"][5:7])].append(entry)
    if not samples:
        raise ValueError(f"No training pairs for {field}")
    adjustment = {}
    if field == "rain":
        # Anchor the station-total multiplicative correction to unity by 10 mm.
        factor = (10 + sum(y for _, y in samples)) / (10 + sum(x for x, _ in samples))
        for month in range(1, 13):
            sub = by_month[month]
            observed, raw = sum(y for _, y in sub), sum(x for x, _ in sub)
            # The monthly ratio is pooled towards the station-wide correction by 10 mm.
            adjustment[month] = max(0, (observed + 10 * factor) / (raw + 10))
    else:
        overall = st.median(y - x for x, y in samples)
        for month in range(1, 13):
            sub = by_month[month]
            med = st.median(y - x for x, y in sub) if sub else overall
            adjustment[month] = (len(sub) * med + 12 * overall) / (len(sub) + 12)
    return len(samples), adjustment


def forecast(field, raw, month, coefficients):
    if raw is None:
        return None
    adjustment = coefficients[month]
    if field == "rain":
        result = max(0, raw * adjustment)
    elif field == "wind":
        result = max(0, raw + adjustment)
    else:
        result = raw + adjustment
    return round(result, ROUND)


def metrics(records, field):
    selected = [r for r in records if r["field"] == field and r["status"] == "scored"]
    if not selected:
        raise ValueError(f"No scored samples for {field}")
    n = len(selected)
    abs_model = [abs(r["model"] - r["observed"]) for r in selected]
    abs_raw = [abs(r["raw"] - r["observed"]) for r in selected]
    abs_base = [abs(r["persistence"] - r["observed"]) for r in selected]
    mae, raw_mae, baseline = map(st.mean, (abs_model, abs_raw, abs_base))
    wins = sum(m < b - 1e-6 for m, b in zip(abs_model, abs_base))
    losses = sum(m > b + 1e-6 for m, b in zip(abs_model, abs_base))
    scheduled = sum(r["field"] == field for r in records)
    result = {"n": n, "scheduled": scheduled, "unit": UNITS[field],
              "mae": round(mae, 5), "raw_mae": round(raw_mae, 5),
              "baseline_mae": round(baseline, 5),
              "skill_pct": round(100 * (1 - mae / baseline), 3) if baseline else None,
              "wins": wins, "losses": losses, "ties": n - wins - losses,
              "win_pct": round(100 * wins / n, 2),
              "rmse": round(math.sqrt(st.mean(e * e for e in abs_model)), 5),
              "bias": round(st.mean(r["model"] - r["observed"] for r in selected), 5),
              "coverage_pct": round(n / scheduled * 100, 2),
              "first": min(r["date"] for r in selected), "last": max(r["date"] for r in selected)}
    if field == "rain":
        threshold = 1.0
        wet = sum(r["observed"] >= threshold for r in selected)
        wetpred = sum(r["model"] >= threshold for r in selected)
        wetcorrect = sum(r["model"] >= threshold and r["observed"] >= threshold for r in selected)
        result.update(wet_threshold_mm=threshold, observed_wet=wet, predicted_wet=wetpred,
                      wet_hits=wetcorrect, wet_misses=wet-wetcorrect, wet_false_alarms=wetpred-wetcorrect,
                      zero_forecast_mae=round(st.mean(r["observed"] for r in selected), 5))
    return result


def example(row):
    names = ["date", "zone", "field", "model", "raw", "observed", "persistence", "delta_abs_error"]
    return {key: row[key] for key in names}


def week_uncertainty(records, field, replicates=2000):
    """Resample complete weekly groups across stations to preserve within-week co-movement."""
    weekly = defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    for r in records:
        if r["field"] != field or r["status"] != "scored":
            continue
        week = dt.date.fromisoformat(r["date"]).isocalendar()[:2]
        group = weekly[week]
        group[0] += 1
        for index, column in enumerate(("model", "persistence", "raw"), 1):
            group[index] += abs(r["observed"] - r[column])
    groups = list(weekly.values())
    prng = random.Random(4715)
    gain_base, gain_raw = [], []
    for _ in range(replicates):
        draw = prng.choices(groups, k=len(groups))
        count, model, baseline, raw = (sum(col) for col in zip(*draw))
        gain_base.append((baseline-model)/count)
        gain_raw.append((raw-model)/count)
    def central_interval(values):
        cuts = st.quantiles(values, n=1000, method="inclusive")
        return [round(cuts[24],5), round(cuts[974],5)]
    return {"blocks":len(groups),"replicates":replicates, "method":"Paired resampling by ISO calendar week across all stations.",
            "mae_reduction_vs_persistence_95":central_interval(gain_base),
            "mae_reduction_vs_raw_95":central_interval(gain_raw)}


def gauge_check(ledger, daymap):
    """Assess the precipitation forecast on the independent observed rain subset."""
    pairs = []
    for r in ledger:
        if r["field"] != "rain" or r["model"] is None:
            continue
        gauge = number(daymap[r["date"]], "rain_gauge")
        previous = dt.date.fromisoformat(r["date"]) - dt.timedelta(days=1)
        persistence = number(daymap.get(previous.isoformat(), {}), "rain_gauge")
        if gauge is not None and persistence is not None:
            pairs.append((r["model"], gauge, persistence))
    if not pairs:
        return {"n": 0,"model_mae_mm":None,"persistence_mae_mm":None,"wet_gauge_observations":0}
    return {"n":len(pairs),
            "model_mae_mm":round(st.mean(abs(y-p) for p,y,_ in pairs),4),
            "persistence_mae_mm":round(st.mean(abs(y-b) for _,y,b in pairs),4),
            "wet_gauge_observations":sum(y>=1 for _,y,_ in pairs)}


def evaluate(locations, input_rows):
    station_panel = {}
    total = []
    parameters = {}
    for zone, (name, station, lat, lon) in LOCATIONS.items():
        rows = [row for row in input_rows if row["zone"] == zone]
        daymap = {row["date"]: row for row in rows}
        params = {field: fit(rows, field) for field in FIELDS}
        parameters[zone] = {field: {"n_train": n, "months": m} for field, (n, m) in params.items()}
        ledger = []
        for day, row in sorted(daymap.items()):
            if not TEST_START <= day <= TEST_END:
                continue
            date = dt.date.fromisoformat(day)
            previous = (date - dt.timedelta(days=1)).isoformat()
            prior = daymap.get(previous, {})
            for field in FIELDS:
                raw, observed = number(row, field+"_raw"), number(row, field+"_observed")
                model = forecast(field, raw, date.month, params[field][1])
                base = number(prior, field+"_observed")
                missing = []
                if raw is None: missing.append("archive forecast missing")
                if observed is None: missing.append("station observation unavailable")
                if base is None: missing.append("persistence observation unavailable")
                status = "scored" if not missing else " | ".join(missing)
                delta = round(abs(observed-base)-abs(observed-model), ROUND) if not missing else None
                ledger.append({"date":day, "valid_utc":day+"T12:00:00Z",
                               "nominal_origin_utc":previous+"T12:00:00Z", "zone":zone, "station":station,
                               "field":field,"unit":UNITS[field], "observed":observed,"raw":raw,
                               "model":model,"persistence":base,"delta_abs_error":delta, "status":status,
                               "observed_source":row.get(field+"_source", ""), "persistence_source":prior.get(field+"_source", "")})
        temperature = [r for r in ledger if r["field"] == "temperature" and r["status"] == "scored"]
        aggregate = {field:metrics(ledger,field) for field in FIELDS}
        calibrated = {}
        for field in FIELDS:
            futuredate = locations["future_target"]
            if futuredate not in daymap:
                continue
            projected = daymap[futuredate]
            value = number(projected, field+"_raw")
            corrected = forecast(field,value,int(futuredate[5:7]),params[field][1])
            calibrated[field] = {"value":corrected, "raw":value, "unit":UNITS[field]}
        station_panel[zone] = {"name":name, "station":station, "lat":lat, "lon":lon,
                               "official":locations["locations"][zone],
                               "forecast":{"valid_utc":locations["future_target"]+"T12:00:00Z",
                                           "nominal_lead_hours":24,"values":calibrated},
                               "metrics":aggregate,
                               "rain_gauge_sensitivity":gauge_check(ledger,daymap),
                               "history":[{"date":r["date"],"observed":r["observed"],"model":r["model"],
                                           "raw":r["raw"],"baseline":r["persistence"]} for r in temperature[-32:]],
                               "examples":{
                                   "largest_gain":example(max(temperature,key=lambda r:r["delta_abs_error"])),
                                   "largest_loss":example(min(temperature,key=lambda r:r["delta_abs_error"])),
                               }}
        total.extend(ledger)
    return station_panel, total, parameters


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--input-dir",type=Path,default=ROOT)
    p.add_argument("--output-dir",type=Path,default=ROOT)
    args = p.parse_args()
    args.output_dir.mkdir(parents=True,exist_ok=True)
    source = args.input_dir/"weather-inputs.csv"
    with source.open(encoding="utf8",newline="") as handle:
        rows = list(csv.DictReader(handle))
    if len({(r["date"],r["zone"]) for r in rows}) != len(rows): raise ValueError("Duplicate station dates")
    dates = sorted({r["date"] for r in rows if TEST_START <= r["date"] <= TEST_END})
    if len(dates) != (dt.date.fromisoformat(TEST_END)-dt.date.fromisoformat(TEST_START)).days+1:
        raise ValueError("A holdout date is absent from the input calendar")
    official = json.loads((args.input_dir/"met-forecast-snapshot.json").read_text())
    asof = dt.datetime.fromisoformat(official["retrieved_at"].replace("Z", "+00:00"))
    next_noon = asof.replace(hour=12, minute=0, second=0, microsecond=0)
    if next_noon <= asof:
        next_noon += dt.timedelta(days=1)
    official["future_target"] = next_noon.date().isoformat()
    zones, ledger, params = evaluate(official,rows)
    combined_inputs = hashlib.sha256(source.read_bytes() + (args.input_dir/"met-forecast-snapshot.json").read_bytes()).hexdigest()
    existing_run = args.input_dir / "weather-run.json"
    run = json.loads(existing_run.read_text()) if existing_run.is_file() else None
    if not run or run.get("combined_inputs_sha256") != combined_inputs:
        generated_at = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
        run = {"generated_at":generated_at.isoformat().replace("+00:00","Z"),
               "combined_inputs_sha256":combined_inputs, "model_id":"met-nordic-station-correction-v1"}
    computed = dt.datetime.fromisoformat(run["generated_at"].replace("Z","+00:00"))
    remaining = round((next_noon-computed).total_seconds()/3600,3)
    for station in zones.values():
        station["forecast"].update(
            source_nominal_origin_utc=(next_noon-dt.timedelta(days=1)).isoformat().replace("+00:00","Z"),
            source_lead_hours=24, computed_at=run["generated_at"], hours_ahead_at_computation=remaining,
            status="Prospective at computation" if remaining>0 else "Retrospective computation")
        issued_time=dt.datetime.fromisoformat(station["official"]["issued_at"].replace("Z","+00:00"))
        for day in station["official"]["daily"]:
            valid_time=dt.datetime.fromisoformat(day["date"]+"T12:00:00+00:00")
            day["lead_hours_from_official_issue"]=round((valid_time-issued_time).total_seconds()/3600,3)
    write_json(args.output_dir/"weather-run.json",run)
    past = sorted(set(r["date"] for r in ledger))
    if max(past) >= official["future_target"]: raise ValueError("Forecast overlaps held-out data")
    ledger_path = args.output_dir/"weather-ledger.csv"
    with ledger_path.open("w",encoding="utf8",newline="") as f:
        wr = csv.DictWriter(f,fieldnames=list(ledger[0]),lineterminator="\n")
        wr.writeheader();wr.writerows(ledger)
    write_json(args.output_dir/"weather-parameters.json",params)
    panel = {"as_of":official["retrieved_at"],"computed_at":run["generated_at"], "model_id":"met-nordic-station-correction-v1",
             "method":"Frozen monthly station correction of the 24-hour MET Nordic forecast. One 12 UTC target per station and day.",
             "train_start":TRAIN_START,"train_end":TRAIN_END,"test_start":TEST_START,"test_end":TEST_END,
             "train_observations":"Temperature and wind use ISD Lite, GHCNh, DWD POI or METAR observations. Precipitation uses gridded ERA5 reanalysis to handle missing gauge reports.",
             "baseline":"Yesterday at the same UTC hour. Station measurement for temperature and wind; archived ERA5 for precipitation. Each pair uses identical samples.",
             "coverage":"Airport station proxies within the five Norwegian bidding zones. A point forecast is geographically local.",
             "ledger_url":"weather-ledger.csv","inputs_url":"weather-inputs.csv",
             "fields":{k:{"label":NAMES[k],"unit":UNITS[k],"verification":"Copernicus ERA5 gridded reanalysis" if k=="rain" else "Airport station observation"} for k in FIELDS},
             "metrics":{f:metrics(ledger,f) for f in FIELDS}, "locations":zones,
             "uncertainty":{f:week_uncertainty(ledger,f) for f in FIELDS},
             "monthly":[{"month":month, "metrics":{f:metrics([r for r in ledger if r["date"].startswith(month)], f)
                                                       for f in FIELDS}}
                        for month in sorted({r["date"][:7] for r in ledger})],
             "provenance":[
                 {"name":"MET Norway via Open-Meteo","data":"Archived MET Nordic fixed 24-hour model forecasts",
                  "url":"https://open-meteo.com/en/docs/previous-runs-api","license":LICENSE},
                 {"name":"Meteostat, national observing services, NOAA and DWD","data":"Hourly airport observations with source filtering",
                  "url":"https://meteostat.net/docs/data/timeseries/hourly","license":LICENSE},
                 {"name":"Copernicus Climate Change Service / ECMWF via Open-Meteo","data":"ERA5 gridded hourly precipitation reference",
                  "url":"https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels","license":LICENSE},
                 {"name":"MET Norway","data":"Issued seven-day Locationforecast point outlook",
                  "url":"https://api.met.no/weatherapi/locationforecast/2.0/documentation","license":LICENSE}],
             "ledger_sha256":hashlib.sha256(ledger_path.read_bytes()).hexdigest(),
             "input_sha256":hashlib.sha256(source.read_bytes()).hexdigest()}
    write_json(args.output_dir/"weather.json",panel)
    print(json.dumps(panel["metrics"],ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
