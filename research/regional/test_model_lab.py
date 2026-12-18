"""Regression checks for time cutoffs, conditional scores, immutable receipts and allocations."""
from contextlib import redirect_stdout
from datetime import date, datetime, time
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import pandas as pd

from lab_ledger import DATA, encoded, operate
from lab_metrics import LAB_MODELS, ZONES, paper_day, point_metrics, summarize
from regional_model import cut, design, read_data
from research.regional.lab_records import DAY, OSLO, bounds, checked_issue, checked_settlement, digest, read_archive


class ModelBoundaries(unittest.TestCase):
    def test_prices_after_each_input_cutoff_cannot_change_the_forecast_inputs(self):
        areas, anchor = read_data(DATA/"regional-daily-latest.csv", DATA/"spot-daily.csv")
        target = pd.Timestamp("2026-05-05")
        expected = design(areas, anchor, target)
        changed_areas, changed_anchor = areas.copy(), anchor.copy()
        changed_areas.loc[changed_areas.index > target - pd.Timedelta(days=3)] = -16081
        changed_anchor.loc[changed_anchor.index > target - pd.Timedelta(days=1)] = 27691
        actual = design(changed_areas, changed_anchor, target)
        for key in ("x", "base", "train"):
            np.testing.assert_array_equal(actual[key], expected[key])
        changed_anchor.loc[target - pd.Timedelta(days=1)] += 100
        self.assertFalse(np.array_equal(design(changed_areas, changed_anchor, target)["x"], expected["x"]))

    def test_the_cut_keeps_only_what_is_public_at_issue(self):
        areas, anchor = read_data(DATA/"regional-daily-latest.csv", DATA/"spot-daily.csv")
        target = pd.Timestamp("2026-05-05")
        local, market = cut(areas, anchor, target)
        self.assertEqual((local.index[-1], market.index[-1]), (target - pd.Timedelta(days=3), target - pd.Timedelta(days=1)))

    def test_wins_ties_and_interval_coverage(self):
        rows = [{"actual": actual, "points": {"ensemble": 0, "forest": 2}, "bands": {"forest": [1,2,3]}}
                for actual in (2,0,1)]
        scores = point_metrics(rows, "forest")
        self.assertEqual([scores[k] for k in ("wins","losses","ties","areaDays")], [1,1,1,3])
        self.assertAlmostEqual(scores["winRate"], 1/3, places=6)
        self.assertAlmostEqual(scores["interval"]["coverage80"], 2/3, places=6)

    def test_movement_cost_is_charged_only_on_the_mwh_moved(self):
        inputs = {"NO1": {"actual":100,"points":{"net":99}}, "NO2": {"actual":120,"points":{"net":120}}}
        dispatch = paper_day(inputs, "net")
        self.assertEqual((dispatch["gross"],dispatch["net"],dispatch["movedMWh"]), (10,9.5,0.5))
        inputs["NO1"]["points"]["net"] = 120
        self.assertEqual(paper_day(inputs,"net")["net"], 0)
        inputs["NO1"]["points"]["net"] = 130
        self.assertEqual(paper_day(inputs,"net")["net"], -10.5)


class DatedEvidence(unittest.TestCase):
    def test_real_issue_rejects_late_timestamps_and_mismatched_parent(self):
        delivery = date(2026,12,8)
        parent = (DATA/"regional/2026-12-08.regional.forecast.json").read_bytes()
        issue = (DATA/"model-lab/2026-12-08.lab.forecast.json").read_bytes()
        checked_issue(issue, parent, delivery)
        value = json.loads(issue)
        with self.assertRaises(ValueError):
            checked_issue(encoded(dict(value, origin=value["auctionCutoff"])), parent, delivery)
        with self.assertRaises(ValueError):
            checked_issue(encoded(dict(value, parentSha256="0"*64)), parent, delivery)

    def test_settle_and_capture_prior_day_once_using_local_receipts(self):
        target = date(2026,1,15)
        price = {z:100+i*3 for i,z in enumerate(ZONES)}
        start, cutoff = bounds(target)
        inputs = {"testFixture": True}
        parent = {"type":"regional_forecast", "modelVersion":"regional-v2.0", "retrospective":False, "target":str(target),
                  "origin":start.isoformat(), "auctionCutoff":cutoff.isoformat(), "inputs":inputs,
                  "inputSha256":digest(b'{"testFixture":true}\n'), "sourceTimestamps":{},
                  "zones":{z:{"forecast":99,"models":{"ensemble":99},"availableBaseline":99} for z in ZONES}}
        parent_raw = encoded(parent)
        bands = {"p10":95,"p50":99,"p90":105}
        issue = {"type":"model_lab_forecast","retrospective":False,"target":str(target),"origin":start.isoformat(),
                 "auctionCutoff":cutoff.isoformat(),"parentSha256":digest(parent_raw),"inputSha256":parent["inputSha256"],
                 "zones":{z:{"epf_mlp":{"p50":99},"quantile_forest":bands,"chronos_bolt":bands} for z in ZONES},
                 "paperShareNO1":{m:0.5 for m in LAB_MODELS}}

        def settlement(day, corresponding_parent, actuals):
            return {"type":"regional_score","target":str(day),"forecastSha256":digest(corresponding_parent),
                    "scoredAt":datetime.combine(day+DAY,time.min,OSLO).isoformat(),
                    "zones":{z:{"actual":value} for z,value in actuals.items()}}

        settled = settlement(target, parent_raw, price)
        with self.assertRaises(ValueError):
            checked_settlement(encoded(dict(settled,scoredAt=start.isoformat())),parent_raw,target)
        with self.assertRaises(ValueError):
            checked_settlement(encoded(dict(settled,forecastSha256="0"*64)),parent_raw,target)
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            folder,regional = Path(tmp)/"challengers", Path(tmp)/"regional"
            folder.mkdir()
            regional.mkdir()
            (folder/f"{target}.lab.forecast.json").write_bytes(encoded(issue))
            (regional/f"{target}.regional.forecast.json").write_bytes(parent_raw)
            (regional/f"{target}.regional.score.json").write_bytes(encoded(settled))
            previous = target-DAY
            prev_raw = encoded({"target":str(previous), "fixture":True})
            (regional/f"{previous}.regional.forecast.json").write_bytes(prev_raw)
            (regional/f"{previous}.regional.score.json").write_bytes(encoded(settlement(previous,prev_raw,price)))
            for action in ("score","reference"):
                operate(action,target,folder,regional)
            locked = {f:f.read_bytes() for f in folder.glob("*.json")}
            for action in ("score","reference"):
                operate(action,target,folder,regional)
            self.assertEqual(locked,{f:f.read_bytes() for f in folder.glob("*.json")})
            records, rows = read_archive(folder, regional)
            scores = summarize(rows, ("ensemble",*LAB_MODELS), ("ensemble",*LAB_MODELS))
            self.assertEqual((len(records),scores["days"],scores["areaDays"]), (1,1,5))
            self.assertTrue(records[0]["referencePath"])
            self.assertEqual(scores["againstPreviousDay"]["previousDayMarket"]["mae"],0)
            self.assertEqual(scores["overall"]["quantile_forest"]["interval"]["coverage80"],0.4)
            (regional/f"{target}.regional.score.json").write_bytes(encoded(dict(settled,forecastSha256="0"*64)))
            with self.assertRaises(ValueError):
                read_archive(folder, regional)


if __name__ == "__main__":
    unittest.main()
