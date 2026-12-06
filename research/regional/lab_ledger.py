"""Publish or verify an independent challenger receipt. The original forecasts stay immutable."""
import argparse
from datetime import date, datetime, timezone, time
import json
from pathlib import Path
import sys

from regional_ledger import FROZEN, TRAIN_END, issue_window, write_once
from regional_model import LOOKBACK, SETTLEMENT_LAG
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from research.regional.lab_metrics import LAB_MODELS, ZONES, allocation
from research.regional.lab_records import (DAY, OSLO, checked_issue, checked_parent, checked_settlement, digest,
                                         timestamp)

DATA = HERE.parents[1] / "dist/data"
CODE = ("lab_models.py","lab_ledger.py","lab_records.py","lab_metrics.py","regional_model.py","regional_ledger.py")

def encoded(record):
    return (json.dumps(record,indent=2,ensure_ascii=False,allow_nan=False)+"\n").encode()

def forecast(parent, target):
    import pandas as pd
    from lab_models import design, frozen_data, model_values, predict
    es, an = frozen_data()
    snapshot = parent["inputs"]
    end = pd.Timestamp(target)
    local = pd.DataFrame(snapshot["regional"]).set_index("date")[list(ZONES)]
    local.index = pd.to_datetime(local.index)
    anchor = pd.DataFrame(snapshot["anchor"]).set_index("date")["NO2"]
    anchor.index = pd.to_datetime(anchor.index)
    if (not local.index.equals(pd.date_range(end-pd.Timedelta(days=SETTLEMENT_LAG+LOOKBACK-1),
                                            end-pd.Timedelta(days=SETTLEMENT_LAG))) or
        not anchor.index.equals(pd.date_range(end-pd.Timedelta(days=9),end-pd.Timedelta(days=2)))):
        raise ValueError("Snapshot dates violate the common pre-auction cutoffs")
    features = design(local, anchor, pd.DatetimeIndex([end]))
    for i,z in enumerate(ZONES):
        if abs(features["center"][0,i] - parent["zones"][z]["availableBaseline"]) > 0.00011:
            raise ValueError("Challenger and incumbent input windows disagree")
    output = predict(es, an, features)
    return {z:model_values(output,0,i) for i,z in enumerate(ZONES)}

def operate(action, target, folder, regional):
    tag = target.isoformat()
    issue_file = folder/(tag+".lab.forecast.json")
    parent_raw = (regional/(tag+".regional.forecast.json")).read_bytes()
    parent = checked_parent(parent_raw,target)
    if action=="issue":
        if issue_file.exists():
            checked_issue(issue_file.read_bytes(),parent_raw,target)
            print("Already issued",tag)
            return
        from lab_models import PROTOCOL, file_hash, versions
        issue_window(target,datetime.now(timezone.utc))
        zones = forecast(parent,target)
        now = datetime.now(timezone.utc)
        cutoff = issue_window(target,now)
        result = {"schema":1,"type":"model_lab_forecast","version":PROTOCOL["version"],"retrospective":False,
                  "origin":now.isoformat(),"target":tag,"auctionCutoff":cutoff.isoformat(),"unit":"EUR/MWh",
                  "zones":zones,"paperShareNO1":{m:allocation(zones["NO1"][m]["p50"],zones["NO2"][m]["p50"]) for m in LAB_MODELS},
                  "parentPath":"/data/regional/"+tag+".regional.forecast.json","parentOrigin":parent["origin"],
                  "parentSha256":digest(parent_raw),"inputSha256":parent["inputSha256"],"trainingSha256":FROZEN,
                  "protocolSha256":file_hash(HERE/"lab_protocol.json"),"codeSha256":{k:file_hash(HERE/k) for k in CODE},
                  "modelHub":PROTOCOL["modelHub"],"versions":versions(),"trainingThrough":str(TRAIN_END.date())}
        raw = encoded(result)
        checked_issue(raw,parent_raw,target)
        write_once(issue_file,raw)
        checked_issue(issue_file.read_bytes(),parent_raw,target)
        print("Frozen challenger forecasts",tag)
        return
    issued_raw = issue_file.read_bytes()
    issue,_ = checked_issue(issued_raw,parent_raw,target)
    if action=="replay":
        from lab_models import file_hash
        if issue["protocolSha256"]!=file_hash(HERE/"lab_protocol.json") or issue["codeSha256"]!={k:file_hash(HERE/k) for k in CODE}:
            raise ValueError("Replay requires the original source revision")
        values = forecast(parent,target)
        for z in ZONES:
            for m in LAB_MODELS:
                for q,v in values[z][m].items():
                    if abs(v-issue["zones"][z][m][q])>0.00011:raise ValueError("Replay differs for "+z+" "+m)
        print("Reproduced all challenger quantiles and point forecasts for",tag)
        return
    source_raw = (regional/(tag+".regional.score.json")).read_bytes()
    settled = checked_settlement(source_raw,parent_raw,target)
    now = datetime.now(timezone.utc)
    if now < datetime.combine(target+DAY,time.min,OSLO) or now < timestamp(settled["scoredAt"]):
        raise ValueError("Settlement not yet observable")
    if action=="reference":
        # The comparison rule is fixed at issue. Its number is reconstructed afterwards.
        from regional_ledger import settled as fetch_settled
        prev = target-DAY
        path = folder/(tag+".lab.reference.json")
        if path.exists():
            saved=json.loads(path.read_bytes())
            if saved["forecastSha256"]!=digest(issued_raw) or saved["settlementSha256"]!=digest(source_raw):
                raise ValueError("Conflicting previous-day comparison")
            return
        old = regional/(str(prev)+".regional.score.json")
        if old.exists():
            earlier_raw=old.read_bytes()
            earlier=checked_settlement(earlier_raw,(regional/(str(prev)+".regional.forecast.json")).read_bytes(),prev)
            prices={z:earlier["zones"][z]["actual"] for z in ZONES}
            meta={"path":"/data/regional/"+old.name,"sha256":digest(earlier_raw),"licence":"CC0 1.0"}
        else:
            data, meta=fetch_settled(prev,prev)
            prices={z:float(data[0][z]) for z in ZONES}
        result={"schema":1,"type":"previous_day_market_reference","target":tag,"referenceDay":str(prev),
                "observedAt":datetime.now(timezone.utc).isoformat(),"forecastSha256":digest(issued_raw),
                "settlementSha256":digest(source_raw),"prices":prices,"source":meta}
        write_once(path,encoded(result))
        print("Captured previous-day area reference",tag)
        return
    result = {"schema":1,"type":"model_lab_score","target":tag,"scoredAt":now.isoformat(),
              "forecastSha256":digest(issued_raw),"settlementSha256":digest(source_raw),
              "settlementPath":"/data/regional/"+tag+".regional.score.json",
              "actuals":{z:settled["zones"][z]["actual"] for z in ZONES}}
    path = folder/(tag+".lab.score.json")
    write_once(path,encoded(result))
    saved = json.loads(path.read_bytes())
    if any(saved[k]!=result[k] for k in ("forecastSha256","settlementSha256","actuals","target")):
        raise ValueError("Conflicting settlement already saved")
    print("Matched challenger forecasts to first regional settlement",tag)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("issue","score","reference","replay"))
    p.add_argument("target",type=date.fromisoformat)
    p.add_argument("--archive",type=Path,default=DATA/"model-lab")
    p.add_argument("--regional-archive",type=Path,default=DATA/"regional")
    args=p.parse_args()
    operate(args.action,args.target,args.archive,args.regional_archive)
