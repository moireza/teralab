"""Validate counterpart receipts using only the standard library, before scoring or rendering."""
from datetime import date, datetime, time, timedelta
from hashlib import sha256
import json
from math import isfinite
from zoneinfo import ZoneInfo

from .combination_rules import LIVE_VERSION
from .lab_metrics import LAB_MODELS, ZONES, allocation, observation

OSLO = ZoneInfo("Europe/Oslo")
DAY = timedelta(days=1)

def counted(record):
    """True for a settled release of the current model version. Older releases stay listed but leave the live scores."""
    return bool(record.get("actuals")) and record.get("version") == LIVE_VERSION

def digest(raw):
    return sha256(raw).hexdigest()

def timestamp(text):
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        raise ValueError("A receipt timestamp needs its UTC offset")
    return moment

def bounds(day):
    return (datetime.combine(day-2*DAY,time(13),OSLO), datetime.combine(day-DAY,time(12),OSLO))

def checked_parent(raw, target):
    issue = json.loads(raw)
    start, cutoff = bounds(target)
    if (issue.get("type") != "regional_forecast" or issue.get("retrospective") is not False
            or issue.get("target") != target.isoformat() or set(issue.get("zones",{})) != set(ZONES)
            or timestamp(issue["auctionCutoff"]) != cutoff or not start <= timestamp(issue["origin"]) < cutoff
            or issue.get("actual") is not None):
        raise ValueError("Invalid parent issue or auction cutoff")
    body = (json.dumps(issue["inputs"],sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)+"\n").encode()
    if digest(body) != issue["inputSha256"]:
        raise ValueError("Parent inputs do not match the frozen digest")
    for feed in issue["sourceTimestamps"].values():
        if timestamp(feed["retrievedAt"]) > timestamp(issue["origin"]):
            raise ValueError("Source acquired after parent issue")
    return issue

def checked_issue(raw, parent_raw, target):
    parent = checked_parent(parent_raw, target)
    issue = json.loads(raw)
    start, cutoff = bounds(target)
    origin = timestamp(issue["origin"])
    if (issue.get("type") != "model_lab_forecast" or issue.get("retrospective") is not False
            or issue.get("target") != target.isoformat() or not start <= timestamp(parent["origin"]) <= origin < cutoff
            or timestamp(issue["auctionCutoff"]) != cutoff or issue.get("parentSha256") != digest(parent_raw)
            or issue.get("inputSha256") != parent["inputSha256"] or set(issue["zones"]) != set(ZONES)):
        raise ValueError("Invalid model-lab issue or parent link")
    for area, models in issue["zones"].items():
        if set(models) != set(LAB_MODELS): raise ValueError("Missing challenger in " + area)
        for model, q in models.items():
            keys = ("p50",) if model == "epf_mlp" else ("p10","p50","p90")
            if set(q)!=set(keys) or not all(isfinite(q[k]) for k in keys) or list(q[k] for k in keys)!=sorted(q.values()):
                raise ValueError("Invalid challenger quantiles in " + area)
    for name in LAB_MODELS:
        if issue["paperShareNO1"][name] != allocation(issue["zones"]["NO1"][name]["p50"],issue["zones"]["NO2"][name]["p50"]):
            raise ValueError("Invalid frozen paper allocation")
    return issue, parent

def checked_settlement(raw, parent_raw, target):
    settled = json.loads(raw)
    if (settled.get("type")!="regional_score" or settled.get("target")!=target.isoformat()
            or settled.get("forecastSha256")!=digest(parent_raw) or set(settled["zones"])!=set(ZONES)
            or timestamp(settled["scoredAt"]) < datetime.combine(target+DAY,time.min,OSLO)
            or not all(isfinite(z["actual"]) for z in settled["zones"].values())):
        raise ValueError("Invalid complete regional settlement")
    return settled

def linked_rows(issue, parent, settled, previous=None):
    rows = []
    for z in ZONES:
        base = dict(parent["zones"][z]["models"],availableBaseline=parent["zones"][z]["availableBaseline"])
        if previous is not None:
            base["previousDayMarket"] = previous[z]
        rows.append(observation(issue["target"],z,settled["zones"][z]["actual"],issue["zones"][z],base))
    return rows

def read_archive(folder, regional):
    records, rows = [], []
    for path in sorted(folder.glob("????-??-??.lab.forecast.json")):
        target = date.fromisoformat(path.name[:10])
        tag = target.isoformat()
        raw = path.read_bytes()
        parent_raw = (regional/(tag+".regional.forecast.json")).read_bytes()
        issue, parent = checked_issue(raw,parent_raw,target)
        score_path = folder/(tag+".lab.score.json")
        score, previous = None, None
        if score_path.exists():
            score = json.loads(score_path.read_bytes())
            source = (regional/(tag+".regional.score.json")).read_bytes()
            settled = checked_settlement(source,parent_raw,target)
            if (score["type"]!="model_lab_score" or score["forecastSha256"]!=digest(raw)
                    or score["settlementSha256"]!=digest(source) or score["target"]!=tag
                    or timestamp(score["scoredAt"]) < timestamp(settled["scoredAt"])
                    or score["actuals"]!={z:settled["zones"][z]["actual"] for z in ZONES}):
                raise ValueError("Challenger score does not match its locked issue and outcome")
            reference = folder/(tag+".lab.reference.json")
            if reference.exists():
                comp = json.loads(reference.read_bytes())
                previous = comp["prices"]
                if (comp.get("type")!="previous_day_market_reference" or comp["target"]!=tag
                        or comp["referenceDay"]!=(target-DAY).isoformat() or comp["forecastSha256"]!=digest(raw)
                        or comp["settlementSha256"]!=digest(source) or set(previous)!=set(ZONES)
                        or timestamp(comp["observedAt"]) < datetime.combine(target,time.min,OSLO)
                        or not all(isfinite(x) for x in previous.values())):
                    raise ValueError("Mismatched previous-day market comparator")
            rows.extend(linked_rows(issue,parent,settled,previous))
        records.append({"target":tag,"version":parent.get("modelVersion"),"origin":issue["origin"],"cutoff":issue["auctionCutoff"],
                        "parentOrigin":parent["origin"],"parentSha256":digest(parent_raw),"sha256":digest(raw),
                        "forecastPath":"/data/model-lab/"+path.name,"scorePath":"/data/model-lab/"+score_path.name if score else None,
                        "scoredAt":score["scoredAt"] if score else None,"actuals":score["actuals"] if score else {},
                        "referencePath":"/data/model-lab/"+tag+".lab.reference.json" if previous else None,
                        "zones":issue["zones"],"incumbent":{z:parent["zones"][z]["forecast"] for z in ZONES},
                        "paperShareNO1":issue["paperShareNO1"]})
    return records, rows
