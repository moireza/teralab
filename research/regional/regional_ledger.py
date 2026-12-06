"""Issue or score an immutable five-area regional price forecast."""

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

from regional_model import (
    LOOKBACK,
    MODEL_IDS,
    MODEL_LABELS,
    SETTLEMENT_LAG,
    TRAIN_END,
    TRAIN_START,
    VERSION,
    ZONES,
    predict,
    read_data,
    windows,
)
from regional_study import HERE, OSLO, digest
from build_regional_inputs import build, fetch
import numpy as np
import pandas as pd

FROZEN = {
    "regional": "2e8ca3e89346ab1438aab728269cfdc94126619f162df1082eded9901cbfa29a",
    "anchor": "d77540f8c274144298929f8fa3fb1073c90bdc6e062608bed05e0c78fd41ce2e",
}
DEPENDENCIES = {
    "torch": "2.6.0",
    "neuralforecast": "3.1.2",
    "lightgbm": "4.7.0",
    "xgboost-cpu": "3.4.1",
    "scikit-learn": "1.8.0",
    "numpy": "2.3.5",
    "pandas": "2.2.3",
}
DAY = dt.timedelta(days=1)
UTC = dt.timezone.utc


def canonical(obj):
    return (
        json.dumps(
            obj,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n"
    ).encode()


def rawhash(body):
    return hashlib.sha256(body).hexdigest()


def clock(day, hour):
    return dt.datetime.combine(day, dt.time(hour), tzinfo=OSLO)


def issue_window(target, now):
    if now.tzinfo is None:
        raise ValueError("An issue timestamp needs its timezone")
    start = clock(target - 2 * DAY, 13)
    limit = clock(target - DAY, 12)
    if not start <= now < limit:
        raise ValueError(
            f"Forecast issuance requires {start.isoformat()} through {limit.isoformat()} exclusive"
        )
    return limit


def write_once(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            os.fchmod(f.fileno(), 0o644)
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        try:
            os.link(tmp, path)
        except FileExistsError:
            return False
    finally:
        tmp.unlink(missing_ok=True)
    return True


def timestamp():
    return dt.datetime.now(UTC).isoformat()


def settled(first, last):
    # Use the same native interval validation and DST aggregation as the archive.
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        build(
            SimpleNamespace(
                start=first, through=last, out=p, cache=p / "cache", workers=1
            )
        )
        m = json.loads((p / "regional-inputs.json").read_text())
        daily = pd.read_csv(p / "regional-daily.csv")
    expected = [str(x.date()) for x in pd.date_range(first, last)]
    if daily.date.tolist() != expected or m["missingDays"]:
        raise ValueError("Regional source is incomplete in at least one area")
    if not np.isfinite(daily[ZONES].to_numpy()).all():
        raise ValueError("A regional settlement price is unavailable")
    return daily.to_dict(orient="records"), {
        "from": str(first),
        "through": str(last),
        "retrievedAt": m["createdAt"],
        "physicalHours": m["physicalHours"],
        "nativeIntervalsPerZone": m["nativeIntervalsPerZone"],
        "sourceRequests": m["sources"],
        "licence": "CC0 1.0",
        "derivedSha256": m["outputs"]["regional-daily.csv"],
    }


def no2(first, last):
    url = "https://api.energy-charts.info/v2/price?" + urlencode(
        {"bzn": "NO2", "start": str(first), "end": str(last)}
    )
    raw = fetch(url)
    report = json.loads(raw)
    retrieved = timestamp()
    licence = report.get("license", "")
    if (
        report.get("bidding_zone") != "NO2"
        or report.get("unit", "").replace(" ", "") != "EUR/MWh"
        or "CC BY 4.0" not in licence
        or "Bundesnetzagentur | SMARD.de" not in licence
    ):
        raise ValueError("Unexpected NO2 source, usage terms or units")
    obs = pd.Series(
        [r["values"]["day_ahead_price"] for r in report["data"]],
        index=pd.to_datetime([r["timestamp"] for r in report["data"]], utc=True),
        dtype=float,
    )
    if obs.index.has_duplicates:
        raise ValueError("Duplicate cleared NO2 quarter")
    expected = pd.date_range(
        clock(first, 0), clock(last + DAY, 0), freq="15min", inclusive="left"
    ).tz_convert("UTC")
    obs = obs.reindex(expected)
    if not np.isfinite(obs).all():
        raise ValueError("The anchor auction curve is incomplete")
    ds = obs.groupby(obs.index.tz_convert(OSLO).date).mean()
    rows = [{"date": str(d), "NO2": round(float(value), 5)} for d, value in ds.items()]
    return rows, {
        "from": str(first),
        "through": str(last),
        "reportedAuctionDate": str(last - DAY),
        "retrievedAt": retrieved,
        "sourceGeneratedAt": report.get("generated_at"),
        "source": url,
        "rawSha256": rawhash(raw),
        "nativeIntervals": len(obs),
        "licence": licence,
    }


def package_rows(target):
    last = target - SETTLEMENT_LAG * DAY
    with ThreadPoolExecutor(max_workers=2) as pool:
        e = pool.submit(settled, last - (LOOKBACK - 1) * DAY, last)
        a = pool.submit(no2, target - 9 * DAY, target - 2 * DAY)
        es, es_meta = e.result()
        an, an_meta = a.result()
    return {"regional": es, "anchor": an}, {"eSett": es_meta, "no2Anchor": an_meta}


def calculate(args, target, snap):
    if (
        digest(args.regional) != FROZEN["regional"]
        or digest(args.anchor) != FROZEN["anchor"]
    ):
        raise ValueError(
            "The frozen training data changed. Version revised research separately."
        )
    for package, expected in DEPENDENCIES.items():
        if version(package).split("+")[0] != expected:
            raise ValueError(f"Requires {package} {expected}")
    es, an = read_data(args.regional, args.anchor)
    es = es.loc[:TRAIN_END]
    an = an.loc[:TRAIN_END]
    e = pd.DataFrame(snap["regional"])
    e.index = pd.to_datetime(e.pop("date"))
    a = pd.DataFrame(snap["anchor"])
    a.index = pd.to_datetime(a.pop("date"))
    end = pd.Timestamp(target) - pd.Timedelta(days=SETTLEMENT_LAG)
    if not e.index.equals(
        pd.date_range(end - pd.Timedelta(days=LOOKBACK - 1), end)
    ) or not a.index.equals(
        pd.date_range(
            pd.Timestamp(target) - pd.Timedelta(days=9),
            pd.Timestamp(target) - pd.Timedelta(days=2),
        )
    ):
        raise ValueError("Recent source records violate regional issue cutoffs")
    if e.index[0] <= es.index[-1] or a.index[0] <= an.index[-1]:
        raise ValueError("Training overlaps target window")
    full_es = pd.concat([es, e[ZONES]])
    full_an = pd.concat([an, a.NO2])
    targets = pd.date_range(TRAIN_START, TRAIN_END).append(
        pd.DatetimeIndex([pd.Timestamp(target)])
    )
    mat = windows(full_es, full_an, targets)
    if mat["dates"][-1].date() != target or np.isfinite(mat["y"][-1]).any():
        raise ValueError("Target price present or target features absent")
    forecast, train = predict(mat)
    if int(train.sum()) != 1351:
        raise ValueError("Calibration dates changed")
    zones = {}
    for z, area in enumerate(ZONES):
        values = {
            k: round(float(forecast[k][-1, z]), 4) for k in [*MODEL_IDS, "ensemble"]
        }
        zones[area] = {
            "forecast": values["ensemble"],
            "availableBaseline": round(float(mat["center"][-1, z]), 4),
            "lastEligible": round(float(mat["settled"][-1, z]), 4),
            "models": values,
            "actual": None,
        }
    return zones


def issue(args):
    t = args.target
    out = args.archive / f"{t}.regional.forecast.json"
    if out.exists():
        print(f"Already issued {out}")
        return
    issue_window(t, dt.datetime.now(UTC))
    data, sources = package_rows(t)
    zones = calculate(args, t, data)
    now = dt.datetime.now(UTC)
    cutoff = issue_window(t, now)
    if any(pd.Timestamp(s["retrievedAt"]) > now for s in sources.values()):
        raise ValueError("Invalid source receipt timestamp")
    body = {
        "schema": 1,
        "type": "regional_forecast",
        "modelVersion": VERSION,
        "origin": now.isoformat(),
        "target": str(t),
        "retrospective": False,
        "auctionCutoff": cutoff.isoformat(),
        "unit": "EUR/MWh",
        "timeZone": "Europe/Oslo",
        "zoneOrder": ZONES,
        "zones": zones,
        "actual": None,
        "ensemble": "Arithmetic mean of four regional model outputs",
        "training": {
            "start": str(TRAIN_START.date()),
            "end": str(TRAIN_END.date()),
            "days": 1351,
            "sourceSha256": FROZEN,
        },
        "sourceTimestamps": sources,
        "latestEligibleSettlement": str(t - SETTLEMENT_LAG * DAY),
        "latestEligibleNo2Anchor": str(t - 2 * DAY),
        "inputSha256": rawhash(canonical(data)),
        "inputs": data,
        "modelNames": MODEL_LABELS,
        "codeSha256": {
            x: digest(HERE / x)
            for x in [
                "regional_model.py",
                "regional_ledger.py",
                "build_regional_inputs.py",
            ]
        },
    }
    if write_once(
        out,
        (
            json.dumps(body, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        ).encode(),
    ):
        print(f"Issued {out}", {z: v["forecast"] for z, v in zones.items()}, flush=True)
    else:
        print(f"A concurrent run issued {out}")


def score(args):
    t = args.target
    out = args.archive / f"{t}.regional.score.json"
    if out.exists():
        print(f"Already scored {out}")
        return
    if dt.datetime.now(UTC) < clock(t + DAY, 0):
        raise ValueError("Cannot score before the full local delivery day has ended")
    receipt = args.archive / f"{t}.regional.forecast.json"
    raw = receipt.read_bytes()
    issued = json.loads(raw)
    if (
        issued.get("retrospective") is not False
        or issued.get("target") != str(t)
        or set(issued.get("zones", {})) != set(ZONES)
        or issued.get("modelVersion") != VERSION
    ):
        raise ValueError("Invalid prospective receipt")
    issue_window(t, dt.datetime.fromisoformat(issued["origin"]))
    data, source = settled(t, t)
    actual = data[0]
    valid = {}
    for area in ZONES:
        y = float(actual[area])
        prior = issued["zones"][area]
        if not math.isfinite(y):
            raise ValueError("Missing one or more regional outcomes")
        valid[area] = {
            "actual": round(y, 6),
            "forecast": prior["forecast"],
            "absoluteError": round(abs(y - prior["forecast"]), 6),
            "baselineAbsoluteError": round(abs(y - prior["availableBaseline"]), 6),
            "modelAbsoluteErrors": {
                k: round(abs(y - v), 6) for k, v in prior["models"].items()
            },
        }
    result = {
        "schema": 1,
        "type": "regional_score",
        "modelVersion": VERSION,
        "target": str(t),
        "scoredAt": timestamp(),
        "unit": "EUR/MWh",
        "zoneOrder": ZONES,
        "zones": valid,
        "forecastSha256": rawhash(raw),
        "deliveryHours": int(actual["deliveryHours"]),
        "settlementStatus": "First complete all-area eSett reference captured by this scorer; future source revisions are possible.",
        "source": source,
    }
    if write_once(
        out,
        (
            json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        ).encode(),
    ):
        print(f"Scored {out}")


def replay(args):
    issued = json.loads(
        (args.archive / f"{args.target}.regional.forecast.json").read_text()
    )
    data = issued["inputs"]
    if rawhash(canonical(data)) != issued["inputSha256"]:
        raise ValueError("Input digest mismatch")
    result = calculate(args, args.target, data)
    if any(
        abs(result[z]["models"][k] - issued["zones"][z]["models"][k]) > 0.0001
        for z in ZONES
        for k in [*MODEL_IDS, "ensemble"]
    ):
        raise ValueError("Regional forecast replay differs from its published receipt")
    print(
        "All twenty model outputs and five ensemble forecasts match",
        {z: v["forecast"] for z, v in result.items()},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["issue", "score", "replay"])
    p.add_argument("target", type=dt.date.fromisoformat)
    p.add_argument("--regional", type=Path, default=HERE / "regional-daily.csv")
    p.add_argument("--anchor", type=Path, default=HERE / "no2-anchor.csv")
    p.add_argument("--archive", type=Path, default=HERE / "regional")
    args = p.parse_args()
    {"issue": issue, "score": score, "replay": replay}[args.action](args)
