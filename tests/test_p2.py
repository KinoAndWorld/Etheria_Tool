import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from etheria_tool.daily import read_json
from etheria_tool.model import ROOT, Session
from etheria_tool.prediction import current_picks, predict, saved_summary
from p2.ensemble import combine


def part(meeting, left, right):
    sample = {"winner": "A" if left > right else "B"}
    match = dict(first="A", second="B", first_wins=left, second_wins=right,
                 unresolved=10-left-right, meeting_probability=meeting, representative=sample)
    return dict(runs_per_pair=10, first_round=[], semifinal_matchups=dict(left=[], right=[]),
                final_matchups=[match] if meeting else [],
                champions={"A": meeting*left/10, "B": meeting*right/10},
                finalist_probabilities={}, unresolved_bracket=1-meeting*(left+right)/10)


class EnsembleTests(unittest.TestCase):
    def test_conditional_weights_and_unreachable_model(self):
        data = combine({"a": part(.75, 8, 1), "b": part(.25, 0, 10), "c": part(0, 0, 0)})
        match, = data["final_matchups"]
        self.assertAlmostEqual(match["meeting_probability"], 1/3)
        self.assertAlmostEqual(match["first_rate"], .6)
        self.assertAlmostEqual(match["second_rate"], .325)
        self.assertAlmostEqual(match["unresolved_rate"], .075)
        self.assertAlmostEqual(data["champions"]["A"], .2)
        self.assertAlmostEqual(sum(data["champions"].values()) + data["unresolved_bracket"], 1)
        self.assertEqual(match["sample_count"], 20)
        self.assertTrue(match["disagreement"])
        self.assertEqual(match["representative"], dict(winner="A", model="a"))
        self.assertFalse(combine({"a": part(0,0,0)})["final_matchups"])

    def test_tie_has_no_sample(self):
        data = combine({"a": part(1, 9, 1), "b": part(1, 1, 9)})
        self.assertNotIn("representative", data["final_matchups"][0])

    def test_priority(self):
        fragile = dict(current=True, pick="A", primary_rate=.7, model_rates={"a": 1, "b": .4})
        stable = dict(current=True, pick="B", primary_rate=.6, model_rates={"a": .6, "b": .6})
        self.assertEqual(current_picks([fragile, stable], 1), [stable])

    def test_saved_bracket(self):
        session = Session.from_roster(ROOT / "fixtures/roster-2026-12-11.md")
        session.advances[:6] = list(session.names[::2]) + list(session.names[::4])
        session.stage = "决赛"
        with TemporaryDirectory() as folder:
            summary = predict(session, folder, lambda: False, lambda _: None,
                              base_runs=8, ensemble=True, check_updates=False)
            payload = read_json(Path(folder) / "simulation.json")
            self.assertEqual(saved_summary(payload, session), summary)
            self.assertEqual(len(payload["components"]), 4)
            self.assertEqual(len(summary["rows"]), 7)
            final, = [r for r in summary["rows"] if r["current"]]
            self.assertEqual((final["first"], final["second"]), session.names[::4])
            self.assertEqual(final["sample_count"], 8)
            for row in summary["rows"]:
                if row["pick"]:
                    self.assertEqual(row["representative"]["winner"], row["pick"])
                    self.assertIn(row["representative"]["model"], payload["components"])
