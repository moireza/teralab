"""The OLS reference, its interval calibration and the scoring helpers."""
from datetime import date, timedelta
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from research.regional import reference_model as model
from reference_page import block_interval, rating, summary


class ReferenceModel(unittest.TestCase):
    def test_self_check(self):
        model.demo()

    def test_forecast_uses_only_inputs_known_at_issue(self):
        start, day = date(2024, 1, 1), timedelta(days=1)
        prices = {start + i * day: {z: 40.0 + (i * 7 % 11) + n for n, z in enumerate(model.ZONES)} for i in range(400)}
        anchor = {d: p["NO2"] for d, p in prices.items()}
        target = start + 399 * day
        expected = model.predict(prices, anchor, "NO1", target)
        # Local prices one and two days before delivery are not published under an open licence at issue.
        for lag in (0, 1, 2):
            prices[target - lag * day] = {z: 9999.0 for z in model.ZONES}
        self.assertAlmostEqual(model.predict(prices, anchor, "NO1", target), expected, places=9)
        del anchor[target - day]
        with self.assertRaises(ValueError):
            model.predict(prices, anchor, "NO1", target)

    def test_rating_scale(self):
        self.assertEqual([rating(v) for v in (33, 25, 10.3, 7, 0, -5, -44.7)],
                         ["Svært bra", "Bra", "Lovende", "Moderat", "Begrenset", "Svak", "Svært svak"])

    def test_summary_and_interval(self):
        row = {"actual": 100.0, "previousDay": 90.0, "ols": 104.0, "olsFresh": 100.0, **{m: 80.0 for m in
               ("lasso", "xgboost", "lightgbm", "nbeatsx", "quantile_forest", "chronos_bolt", "epf_mlp")}}
        scores = summary({"2026-01-01": {"NO1": row}})["models"]
        self.assertEqual((scores["ols"]["mae"], scores["ols"]["bias"], scores["ols"]["skillVsPreviousDay"]), (4.0, 4.0, 60.0))
        self.assertEqual((scores["lasso"]["skillVsPreviousDay"], scores["lasso"]["winShareVsPreviousDay"]), (-100.0, 0.0))
        self.assertEqual(block_interval([2.0] * 30), [2.0, 2.0])
        self.assertIsNone(block_interval([1.0] * 3))


if __name__ == "__main__":
    unittest.main()
