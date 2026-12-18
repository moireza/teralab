"""Timestamp fixed and regime-based forecasts and link them to their actual component issues."""
import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from research.regional.combination_rules import CORE, EXTRA, ZONES, anchor_range, combine, rule_members
from research.regional.lab_records import bounds, checked_issue, checked_settlement, digest, timestamp

DATA = ROOT/"dist/data"
POLICY = {"regional-v1.0": "combination-policy-v1.json", "regional-v2.0": "combination-policy-v2.json"}

def encode(value):
    return (json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+"\n").encode()

def expected(target, data):
    label = target.isoformat()
    parent_path = data/"regional"/(label+".regional.forecast.json")
    extra_path = data/"model-lab"/(label+".lab.forecast.json")
    parent_raw, extra_raw = parent_path.read_bytes(), extra_path.read_bytes()
    trial, original = checked_issue(extra_raw,parent_raw,target)
    name = POLICY[original.get("modelVersion","regional-v1.0")]
    policy_raw = (data/name).read_bytes()
    policy = json.loads(policy_raw)
    prices = {r["date"]:r["NO2"] for r in original["inputs"]["anchor"]}
    spread = anchor_range(prices,label,policy.get("newestSignalLag",2))
    state, rules = rule_members(policy,spread)
    forecasts = {}
    for zone in ZONES:
        values = {m:original["zones"][zone]["models"][m] for m in CORE}
        values.update({m:trial["zones"][zone][m]["p50"] for m in EXTRA})
        forecasts[zone] = {name:combine(values,members) for name,members in rules.items()}
    return {"type":"combination_forecast","target":label,"unit":"EUR/MWh","retrospective":False,
            "cutoff":original["auctionCutoff"],"latestComponentAt":trial["origin"],
            "regionalSha256":digest(parent_raw),"labSha256":digest(extra_raw),"policyPath":"/data/"+name,
            "policySha256":digest(policy_raw),"no2Range":spread,"state":state,"members":rules,"zones":forecasts}

def validate(record, derived, target):
    if any(record.get(k)!=v for k,v in derived.items()):
        raise ValueError("Combination forecast differs from its frozen sources")
    earliest = timestamp(derived["latestComponentAt"])
    if not earliest <= timestamp(record["issuedAt"]) < bounds(target)[1]:
        raise ValueError("Combination rule was not issued before the auction cutoff")

def settlement(target,data,issue_raw):
    stamp=target.isoformat()
    source=(data/"regional"/(stamp+".regional.score.json")).read_bytes()
    parent=(data/"regional"/(stamp+".regional.forecast.json")).read_bytes()
    settled=checked_settlement(source,parent,target)
    return {"type":"combination_score","target":stamp,"forecastSha256":digest(issue_raw),
            "settlementSha256":digest(source),"firstSettlementAt":settled["scoredAt"],
            "actuals":{z:settled["zones"][z]["actual"] for z in ZONES}}

def validate_score(record,comparison):
    if (any(record.get(k)!=v for k,v in comparison.items())
            or timestamp(record["scoredAt"]) < timestamp(comparison["firstSettlementAt"])):
        raise ValueError("The combination score does not match the dated issue and settlement")

def archive(data=DATA):
    records=[]
    for path in sorted((data/"combinations").glob("????-??-??.blend.forecast.json")):
        raw=path.read_bytes()
        issue=json.loads(raw)
        target=date.fromisoformat(path.name[:10])
        validate(issue,expected(target,data),target)
        score_path=path.with_name(str(target)+".blend.score.json")
        score=None
        if score_path.exists():
            score=json.loads(score_path.read_bytes())
            validate_score(score,settlement(target,data,raw))
        records.append({**issue,"sha256":digest(raw),"forecastPath":"/data/combinations/"+path.name,
                        "scorePath":"/data/combinations/"+score_path.name if score else None,
                        "actuals":score["actuals"] if score else {},"scoredAt":score["scoredAt"] if score else None})
    return records

def operate(action,target,data=DATA):
    from regional_ledger import write_once
    issue_file=data/"combinations"/(str(target)+".blend.forecast.json")
    derived=expected(target,data)
    if action=="issue":
        if not issue_file.is_file():
            result=dict(derived,issuedAt=datetime.now(timezone.utc).isoformat())
            validate(result,derived,target)
            write_once(issue_file,encode(result))
        validate(json.loads(issue_file.read_bytes()),derived,target)
    else:
        raw=issue_file.read_bytes()
        validate(json.loads(raw),derived,target)
        result=settlement(target,data,raw)
        score_file=issue_file.with_name(str(target)+".blend.score.json")
        if not score_file.is_file():
            now=datetime.now(timezone.utc)
            if now<timestamp(result["firstSettlementAt"]):
                raise ValueError("Settlement is not yet observable")
            write_once(score_file,encode(dict(result,scoredAt=now.isoformat())))
        validate_score(json.loads(score_file.read_bytes()),result)
    print("Verified combination",action,str(target))

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("issue","score"))
    parser.add_argument("target",type=date.fromisoformat)
    args=parser.parse_args()
    operate(args.action,args.target)
