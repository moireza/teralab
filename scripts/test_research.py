"""The research models and the scoring of their price interval."""
from importlib.util import find_spec
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research/regional"))
from research_page import intervals, live_scores, pinball, replayed_days, settlement


class ResearchPage(unittest.TestCase):
    def test_interval_scores(self):
        rows = [{"actual": "10", "qra_p10": "8", "qra_p50": "11", "qra_p90": "12"},
                {"actual": "20", "qra_p10": "21", "qra_p50": "22", "qra_p90": "25"},
                {"actual": "5", "qra_p10": "", "qra_p50": "", "qra_p90": ""}]
        box = intervals(rows)
        self.assertEqual((box["areaDays"], box["coverage80"], box["meanWidth"], box["medianMae"]), (2, 0.5, 4.0, 1.5))
        self.assertAlmostEqual(pinball(10, 8, 0.1), 0.2)
        self.assertAlmostEqual(pinball(10, 12, 0.1), 1.8)
        self.assertIsNone(intervals(rows[2:]))

    def test_dated_scores_accept_receipts_from_before_a_model_was_added(self):
        zones = ("NO1", "NO2", "NO3", "NO4", "NO5")
        old = {"actuals": {z: 10.0 for z in zones}, "zones": {z: {"lear": 12.0, "qra_p10": None, "qra_p90": None} for z in zones}}
        new = {"actuals": {z: 10.0 for z in zones}, "zones": {z: {"lear": 11.0, "gam": 14.0, "qra_p10": 9.0, "qra_p90": 12.0} for z in zones}}
        pending = {"actuals": {}, "zones": {z: {"lear": 1.0, "gam": 1.0, "qra_p10": 0.0, "qra_p90": 2.0} for z in zones}}
        old["target"] = new["target"] = pending["target"] = "2026-01-01"
        scores = live_scores([old, new, pending], ("lear", "gam"))
        self.assertEqual(scores["settledDays"], 2)
        self.assertEqual({m: (s["areaDays"], s["mae"], s["rmae"]) for m, s in scores["mae"].items()}, {"lear": (10, 1.5, None), "gam": (5, 4.0, None)})
        self.assertEqual(scores["interval"], {"areaDays": 5, "coverage80": 1.0})
        self.assertEqual(live_scores([pending], ("lear",)), {"settledDays": 0, "mae": {}, "interval": None})
        days = {"2026-01-01": {z: {"previousDay": 13.0, "naive": None if z == "NO5" else 12.0} for z in zones}}
        references = live_scores([old, new, pending], ("lear",), days)["mae"]
        self.assertEqual((references["previousDay"]["mae"], references["naive"]["areaDays"], references["naive"]["mae"]), (3.0, 8, 2.0))
        # lear misses by 2 and 1 on the eight area-days that have the naive reference, which misses by 2.
        self.assertEqual((references["lear"]["naiveAreaDays"], references["lear"]["rmae"]), (8, 0.75))

    def test_a_missing_archive_day_only_stops_the_scores_that_use_it(self):
        zones = ("NO1", "NO2", "NO3", "NO4", "NO5")
        # 26 December is missing. It is the outcome of one issue and the previous day of the next, nothing more.
        archive = {d: {z: str(p) for z in zones} for d, p in (("2026-12-20", 40), ("2026-12-25", 60), ("2026-12-27", 50), ("2026-12-28", 70), ("2026-12-29", 80))}
        naive = {("2026-12-27", z): 40.0 for z in zones} | {("2026-12-29", z): 70.0 for z in zones}
        settled = settlement(archive, naive)
        self.assertNotIn("2026-12-26", settled)
        self.assertEqual(settled["2026-12-27"]["NO1"], {"actual": 50.0, "previousDay": None, "naive": 40.0})
        self.assertEqual(settled["2026-12-29"]["NO5"], {"actual": 80.0, "previousDay": 70.0, "naive": 70.0})
        records = [{"target": d, "zones": {z: {"lear": 75.0, "qra_p10": None} for z in zones},
                    "actuals": {z: row["actual"] for z, row in settled.get(d, {}).items()}} for d in ("2026-12-26", "2026-12-27", "2026-12-29")]
        scores = live_scores(records, ("lear",), settled)
        self.assertEqual(scores["settledDays"], 2)
        self.assertEqual(scores["mae"]["lear"], {"areaDays": 10, "mae": 15.0, "naiveAreaDays": 10, "rmae": 1.5})
        self.assertEqual(scores["mae"]["previousDay"]["areaDays"], 5)

    def test_a_hole_in_a_model_column_leaves_the_day_out_for_every_model(self):
        zones = ("NO1", "NO2", "NO3", "NO4", "NO5")
        replay = {(d, z): {"actual": "10", "lear": "11", "gam": "12"} for d in ("2026-01-01", "2026-01-02") for z in zones}
        replay["2026-01-02", "NO3"]["gam"] = ""
        reference = {key: {"previousDay": "9", "ols": "10.5"} for key in replay}
        naive = {key: 8.0 for key in replay if key != ("2026-01-01", "NO2")}
        days = replayed_days(replay, reference, naive, ("lear", "gam"))
        self.assertEqual(list(days), ["2026-01-01"])
        self.assertIsNone(days["2026-01-01"]["NO2"]["naive"])
        self.assertEqual(days["2026-01-01"]["NO1"], {"actual": 10.0, "previousDay": 9.0, "ols": 10.5, "naive": 8.0, "lear": 11.0, "gam": 12.0})


@unittest.skipUnless(find_spec("numpy") and find_spec("sklearn"), "needs the model environment")
class ResearchModels(unittest.TestCase):
    def test_self_check(self):
        import research_models
        research_models.demo()


if __name__ == "__main__":
    unittest.main()
