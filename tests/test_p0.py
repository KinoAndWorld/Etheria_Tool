import unittest
from etheria_tool.prediction import audit_versions
from battle_sim import Battle, HEROES, MATRIX, SHELLS, OBSERVED_AI, ROOT, load_roster
from p0.catalog import build
from p0.engine import ExperimentalBattle, Rules
from p0.study import trial


class Experiments(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.teams = load_roster(ROOT / "fixtures/roster-2026-12-14.md")
        cls.pair = cls.teams["美梦俱乐部"], cls.teams["R.C.S"]

    def test_coverage(self):
        refs, items = build()
        self.assertEqual({x["name"] for x in items}, set(HEROES) | MATRIX | SHELLS)
        for x in items:
            self.assertTrue(all(0 < i <= len(refs["sources"]) for i in x["notices"]))
            if x["kind"] == "角色":
                self.assertEqual(len(x["model"]["skills"]), 3)

    def test_fixed_control(self):
        for seed in (2026121400, 2026121402):
            base = Battle(*self.pair, seed, OBSERVED_AI, trace=True)
            other = ExperimentalBattle(*self.pair, seed, trace=True, rules=Rules("fixed"))
            self.assertEqual(base.run(300), other.run(300))
            self.assertEqual(base.events, other.events)

    def test_forced_target_and_spirit(self):
        b = ExperimentalBattle(*self.pair, 123, rules=Rules("random"))
        actor, forced, spirit = b.units[2], b.units[4], b.units[5]
        b.add_status(forced, actor, "taunt", 1)
        self.assertIs(b.choose_target(actor), forced)
        spirit.flags["jolt_spirit"] = True
        self.assertEqual(b.secondary_pool([spirit, forced]), [forced])
        self.assertEqual(b.secondary_pool([spirit]), [])

    def test_mia_hypotheses(self):
        for kind, mia, ally in [("team", .4, 0), ("self", .1, 0), ("each", .1, .1), ("off", 0, 0)]:
            b = ExperimentalBattle(*self.pair, 1, rules=Rules("fixed", kind))
            self.assertAlmostEqual(b.mia_reduction(b.units[7]), mia)
            self.assertAlmostEqual(b.mia_reduction(b.units[4]), ally)

    def test_control_samples_separate(self):
        row = trial(("rcs", "damage-team", 3))
        self.assertGreater(row["n"], 0)
        self.assertNotIn("winner_hits", row)
        self.assertIsNone(row["bonus"]["error"])

    def test_matrix_audit(self):
        def fetch(url):
            return '<a href="/moment/999999999999999999">闪断更新</a>' if "/app/" in url else "<p>调整洞悉穿刺</p>"
        result = audit_versions(self.teams, lambda: False, fetch)
        self.assertIn(["洞悉穿刺"], [x["names"] for x in result["updates"]])
