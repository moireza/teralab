import unittest

from compare_publishers import MODELS, ZONES, compare


class ComparePublishersTest(unittest.TestCase):
    def test_requires_every_area_and_model_to_match_exactly(self):
        full = {("2026-12-11", z, m): 100.0 for z in ZONES for m in MODELS}
        older = {("2026-12-10", "NO1", MODELS[0]): 1.0}
        self.assertEqual(compare({**full, **older}, {**full, ("2026-12-10", "NO1", MODELS[0]): 2.0}, 0.0, "2026-12-11"),
                         ("2026-12-11", 35, 0.0, []))
        drift = {**full, ("2026-12-11", "NO2", MODELS[0]): 100.004}
        self.assertEqual(compare(full, drift, 0.0, "2026-12-11")[3], [f"NO2 {MODELS[0]}: 100.0 vs 100.004"])
        self.assertEqual(compare(full, drift, 0.01, "2026-12-11")[3], [])
        partial = {k: v for k, v in full.items() if k[1] != "NO5"}
        self.assertEqual(len(compare(partial, partial, 0.0, "2026-12-11")[3]), 2 * len(MODELS))


if __name__ == "__main__":
    unittest.main()
