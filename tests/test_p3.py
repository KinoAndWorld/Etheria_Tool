import unittest
from unittest.mock import Mock

from battle_sim import Battle, OBSERVED_AI
from p1.study import setup


class DamageTests(unittest.TestCase):
    def setUp(self):
        self.blue, self.red, self.seed, _ = setup("rcs")
        self.b = Battle(self.blue, self.red, self.seed, OBSERVED_AI)
        self.b.index = 2
        self.rosa, self.mia = self.b.units[2], self.b.units[7]
        self.b.random.random = Mock(return_value=0)

    def test_forgotten_passive(self):
        self.b.add_status(self.mia, self.rosa, "forgetfulness", 1)
        self.b.cast(self.rosa, 2, self.mia)
        self.assertNotIn("blade", self.mia.status)
        self.assertFalse(any(a is self.rosa for a, _, _ in self.b.pending))

    def test_ward_and_shield(self):
        self.b.damage_events = []
        self.b.buff(self.rosa, self.rosa, "atk_up", 2)
        self.b.shield(self.mia, self.mia, 10000, 2)
        self.b.revelation_hit(self.rosa, self.mia)
        evt, = self.b.damage_events
        self.assertEqual(evt["kind"], "启示录")
        self.assertEqual(evt["target"], "红·米娅")
        self.assertEqual(evt["lost"], 0)
        self.assertEqual(evt["healed"], 0)
        self.assertAlmostEqual(evt["incoming"], 56033*.12*.7*.2, places=2)
        self.assertAlmostEqual(evt["blocked"], 56033*.12*.7*.8, places=2)

    def test_recording_preserves_result(self):
        def replay(record):
            b = Battle(self.blue, self.red, self.seed+2, OBSERVED_AI, trace=True)
            if record:
                b.damage_events = []
            return (b.run(300), b.events, b.random.getstate()), b.damage_events
        baseline, events = replay(False)
        self.assertIsNone(events)
        observed, events = replay(True)
        self.assertEqual(observed, baseline)
        self.assertTrue(events)
        for event in events:
            self.assertLessEqual(event["lost"], event["incoming"])
            self.assertLessEqual(event["incoming"], event["after_bloodbath"])
