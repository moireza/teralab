"""English names from the publisher and the research code need a Norwegian wording, because a missing one is shown in English.

The names are read from the code and the frozen price study, never from daily data, so this cannot stop a daily release.
"""
import re
import unittest

from nb_text import NB
from ui import ROOT, read
from update_page import step_label
from research.regional.combination_rules import ARCHITECTURES


class NorwegianTextTest(unittest.TestCase):
    def test_every_run_step_is_translated(self):
        code = (ROOT / "scripts/update_forecasts.py").read_text(encoding="utf-8")
        steps = set(re.findall(r'(?:run_task\(|"step": |label = |^ +\()"([A-Z][^"]+)"', code, re.M))
        self.assertGreaterEqual(len(steps), 20)
        self.assertEqual([], sorted(s for s in steps if step_label(s.strip()) == s.strip()))

    def test_model_names_and_profiles_are_translated(self):
        named = {"ensemble", "persistence", "baseline"}  # the other models keep their own names
        texts = {m["name"] for m in read("price.json")["models"] if m["id"] in named}
        texts |= {t for _, architecture, spec in ARCHITECTURES.values() for t in (architecture, spec)}
        self.assertEqual([], sorted(texts - set(NB)))


if __name__ == "__main__":
    unittest.main()
