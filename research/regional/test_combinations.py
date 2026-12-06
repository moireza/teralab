"""Keep policy selection and live forecasts inside their information windows."""
from datetime import date, datetime, timedelta
import json
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from combination_ledger import DATA, archive, expected, operate, validate, validate_score
from combination_rules import anchor_range, combine, rule_members
from combination_study import ALL_SUBSETS, DISCOVERY_END, TEST_START, choose

class SelectionClock(unittest.TestCase):
    def test_future_errors_cannot_change_selection(self):
        early=np.array([True,True,False,False])
        groups=[("first",),("second",)]
        errors={groups[0]:np.array([[1],[2],[20],[50]]),groups[1]:np.array([[2],[3],[1],[1]])}
        winner=choose(errors,early,groups)
        self.assertEqual(winner,groups[0])
        for v in errors.values():
            v[~early]=10**6
        self.assertEqual(choose(errors,early,groups),winner)
        self.assertEqual(len(set(ALL_SUBSETS)),127)
        self.assertEqual((date.fromisoformat(TEST_START)-date.fromisoformat(DISCOVERY_END)).days-1,21)

    def test_state_uses_only_eight_available_prices(self):
        target=date(2026,12,8)
        prices={str(target-timedelta(days=k)):float(k) for k in range(18)}
        self.assertEqual(anchor_range(prices,str(target)),7)
        for k in (0,1,10,17):
            prices[str(target-timedelta(days=k))]=8000
        self.assertEqual(anchor_range(prices,str(target)),7)
        policy={"thresholdEURMWh":7,"fixed":["a","b"],"low":["a"],"high":["b"]}
        self.assertEqual(rule_members(policy,7),("low",{"fixed":["a","b"],"byRange":["a"]}))
        self.assertEqual(rule_members(policy,7.001)[0],"high")
        self.assertEqual(combine({"a":13,"b":-3},policy["fixed"]),5)

    def test_live_issue_has_its_own_time_and_reproducible_members(self):
        target=date(2026,12,8)
        stored=json.loads((DATA/"combinations/2026-12-08.blend.forecast.json").read_bytes())
        derived=expected(target,DATA)
        validate(stored,derived,target)
        self.assertGreater(stored["issuedAt"],stored["latestComponentAt"])
        for key,value in (("issuedAt",stored["cutoff"]),("issuedAt","2020-01-01T00:00:00+00:00"),
                          ("policySha256","00"*32),("state","unobserved")):
            with self.assertRaises(ValueError):
                validate(dict(stored,**{key:value}),derived,target)

    def test_score_must_follow_the_linked_settlement(self):
        expected_score={"firstSettlementAt":"2026-12-09T06:00:00+00:00","forecastSha256":"abc","actuals":{"NO1":122.3}}
        score=dict(expected_score,scoredAt="2026-12-09T07:00:00+00:00")
        validate_score(score,expected_score)
        with self.assertRaises(ValueError):
            validate_score(dict(score,scoredAt="2026-12-06T06:00:00+00:00"),expected_score)
        with self.assertRaises(ValueError):
            validate_score(dict(score,actuals={"NO1":122.4}),expected_score)

    def test_settlement_in_a_temporary_archive_is_immutable_on_retry(self):
        # Exercise a future delivery with synthetic outcomes only in an isolated directory.
        target=date(2026,12,8)
        label=str(target)
        with TemporaryDirectory() as temporary:
            data=Path(temporary)
            for sub,filename in (("regional",label+".regional.forecast.json"),
                                 ("model-lab",label+".lab.forecast.json"),
                                 ("combinations",label+".blend.forecast.json")):
                (data/sub).mkdir()
                copy2(DATA/sub/filename,data/sub/filename)
            copy2(DATA/"combination-policy-v1.json",data/"combination-policy-v1.json")
            original=archive(data)[0]
            self.assertIsNone(original["scorePath"])
            score={"type":"regional_score","target":label,"forecastSha256":original["regionalSha256"],
                   "scoredAt":"2026-12-09T08:00:00+00:00","zones":{z:{"actual":19+i} for i,z in enumerate(original["zones"])}}
            (data/"regional"/(label+".regional.score.json")).write_text(json.dumps(score))
            with patch("combination_ledger.datetime") as clock:
                clock.now.return_value=datetime.fromisoformat("2026-12-09T09:00:00+00:00")
                operate("score",target,data)
                path=data/"combinations"/(label+".blend.score.json")
                first=path.read_bytes()
                clock.now.return_value=datetime.fromisoformat("2026-12-10T09:00:00+00:00")
                operate("score",target,data)
                self.assertEqual(first,path.read_bytes())
            ready=archive(data)[0]
            self.assertEqual(ready["actuals"],{z:v["actual"] for z,v in score["zones"].items()})
            self.assertEqual(ready["sha256"],original["sha256"])

if __name__=="__main__":
    unittest.main()
