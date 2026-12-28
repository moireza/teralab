"""Issue or score an immutable five-area regional price forecast."""

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace

from regional_model import (
    ANCHOR,
    ANCHOR_LAG,
    LOOKBACK,
    MODEL_IDS,
    MODEL_LABELS,
    SETTLEMENT_LAG,
    VERSION,
    WINDOW,
    ZONES,
    cut,
    predict,
    read_data,
)
from regional_study import HERE, OSLO, digest
from build_regional_inputs import build
from reference_model import published_means, stand_in
import numpy as np
import pandas as pd

sys.path.append(str(HERE.parent))
from no2_prices import report as no2_report

DATA = HERE.parents[1] / "dist/data"
SCORED = ("regional-v1.0", VERSION)  # an issue from the first version is still scored when it settles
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
    report, url, raw = no2_report(first, last)
    retrieved = timestamp()
    obs = pd.Series(
        [r["values"]["day_ahead_price"] for r in report["data"]],
        index=pd.to_datetime([r["timestamp"] for r in report["data"]], utc=True),
        dtype=float,
    )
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
        "provider": report["provider"],
        "source": url,
        "rawSha256": rawhash(raw),
        "nativeIntervals": len(obs),
        "licence": report["license"],
    }


def last_chance(target, now=None):
    """From midnight before the auction there may be no later run, so a weaker input is better than no forecast."""
    return (now or dt.datetime.now(UTC)) >= clock(target - DAY, 0)


def current_data(daily, spot, target, repeat=None):
    """(prices, anchor, {missing day: how it was filled}), cut at the issue-time limits."""
    prices, anchor = cut(*read_data(daily, spot), pd.Timestamp(target))
    if anchor.index[-1] != pd.Timestamp(target) - pd.Timedelta(days=ANCHOR_LAG):
        raise ValueError(f"The NO2 auction archive ends {anchor.index[-1].date()}")
    table = {d.date(): row for d, row in prices.to_dict("index").items()}
    auction = {d.date(): v for d, v in anchor[ANCHOR[0]].items()}
    filled = stand_in(table, auction, published_means(daily), target - SETTLEMENT_LAG * DAY,
                      last_chance(target) if repeat is None else repeat)
    prices = pd.DataFrame.from_dict(table, orient="index")[ZONES].sort_index()
    prices.index = pd.to_datetime(prices.index)
    return prices, anchor, filled


def rows(frame):
    return [{"date": str(d.date()), **{k: float(v) for k, v in r.items()}} for d, r in frame.iterrows()]


def snapshot(prices, anchor):
    """The recent prices every area-level feature and network window reads."""
    market = anchor.tail(LOOKBACK + SETTLEMENT_LAG)
    return {"regional": rows(prices.tail(LOOKBACK)), "anchor": rows(market.rename(columns={ANCHOR[0]: "NO2"}))}


def restore(daily, spot, target, snap):
    """The archive with the recent rows exactly as they were issued, since eSett can revise them later."""
    prices, anchor, _ = current_data(daily, spot, target, repeat=True)
    local = pd.DataFrame(snap["regional"]).set_index("date")[ZONES]
    market = pd.DataFrame(snap["anchor"]).set_index("date").rename(columns={"NO2": ANCHOR[0]})[ANCHOR]
    local.index, market.index = pd.to_datetime(local.index), pd.to_datetime(market.index)
    return (pd.concat([prices.loc[: local.index[0] - pd.Timedelta(days=1)], local]),
            pd.concat([anchor.loc[: market.index[0] - pd.Timedelta(days=1)], market]))


def training(data):
    """What the models were fitted on: the days, and a digest of every price in the calibration window."""
    days = data["days"][data["train"]]
    body = canonical({"regional": rows(data["prices"].tail(WINDOW + LOOKBACK)), "anchor": rows(data["anchor"].tail(WINDOW + LOOKBACK))})
    return {"start": str(days[0].date()), "end": str(days[-1].date()), "days": len(days), "windowDays": WINDOW,
            "estimation": "Re-estimated at every issue", "rowsSha256": rawhash(body)}


def calculate(prices, anchor, target):
    for package, expected in DEPENDENCIES.items():
        if version(package).split("+")[0] != expected:
            raise ValueError(f"Requires {package} {expected}")
    forecast, data = predict(prices, anchor, pd.Timestamp(target))
    zones = {}
    for z, area in enumerate(ZONES):
        values = {k: round(float(forecast[k][z]), 4) for k in [*MODEL_IDS, "ensemble"]}
        known = round(float(data["prices"][area].iloc[-1]), 4)
        zones[area] = {
            "forecast": values["ensemble"],
            "availableBaseline": known,
            "lastEligible": known,
            "models": values,
            "actual": None,
        }
    return zones, training(data)


def issue(args):
    t = args.target
    out = args.archive / f"{t}.regional.forecast.json"
    if out.exists():
        print(f"Already issued {out}")
        return
    issue_window(t, dt.datetime.now(UTC))
    loaded = timestamp()
    prices, anchor, filled = current_data(args.daily, args.spot, t)
    data = snapshot(prices, anchor)
    zones, fitted = calculate(prices, anchor, t)
    status = json.loads((args.daily.parent / "spot.json").read_text(encoding="utf-8"))
    sources = {
        "eSett": {"through": data["regional"][-1]["date"], "repeatedDays": list(filled.values()).count("repeated"),
                  "filledDays": filled, "retrievedAt": loaded, "licence": "CC0 1.0",
                  "source": "/data/" + args.daily.name, "sha256": digest(args.daily)},
        "no2Anchor": {"through": data["anchor"][-1]["date"], "retrievedAt": loaded, "licence": status["license"],
                      "provider": status["requests"][-1]["url"], "source": "/data/" + args.spot.name, "sha256": digest(args.spot)},
    }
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
        "training": fitted,
        "sourceTimestamps": sources,
        "latestEligibleSettlement": str(t - SETTLEMENT_LAG * DAY),
        "latestEligibleNo2Anchor": str(t - ANCHOR_LAG * DAY),
        "inputSha256": rawhash(canonical(data)),
        "inputs": data,
        "modelNames": MODEL_LABELS,
        "codeSha256": {
            x.name: digest(x)
            for x in [
                HERE / "regional_model.py",
                HERE / "regional_ledger.py",
                HERE / "build_regional_inputs.py",
                HERE.parent / "no2_prices.py",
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
        or issued.get("modelVersion") not in SCORED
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
    result, fitted = calculate(*restore(args.daily, args.spot, args.target, data), args.target)
    if issued["modelVersion"] != VERSION or fitted["rowsSha256"] != issued["training"]["rowsSha256"]:
        raise ValueError("Replay needs the code and price archives of the commit that published this forecast")
    if any(
        abs(result[z]["models"][k] - issued["zones"][z]["models"][k]) > 0.001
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
    p.add_argument("--daily", type=Path, default=DATA / "regional-daily-latest.csv")
    p.add_argument("--spot", type=Path, default=DATA / "spot-daily.csv")
    p.add_argument("--archive", type=Path, default=HERE / "regional")
    args = p.parse_args()
    {"issue": issue, "score": score, "replay": replay}[args.action](args)
