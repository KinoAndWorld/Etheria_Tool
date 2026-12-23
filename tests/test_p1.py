import unittest
from unittest.mock import Mock

from battle_data import E
from battle_sim import Battle, OBSERVED_AI
from p0.engine import Rules
from p1.engine import TimelineBattle, Timing
from p1.study import setup, simulate


class InitiativeTests(unittest.TestCase):
    def setUp(self):
        self.first, self.second, self.seed, self.order = setup("street")

    def battle(self, **options):
        return TimelineBattle(self.first, self.second, self.seed, timing=Timing(**options),
                              record=True, rules=Rules("fixed"))

    def test_tick_rounds_up_once_and_does_not_charge_a_ready_queue(self):
        b = self.battle(tick=.001)
        chosen = b.next_actor(b.units, None)
        self.assertAlmostEqual(b.clock, .003)
        self.assertEqual(chosen.meter, 0)
        next_actor = b.next_actor(b.units, None)
        self.assertIsNot(next_actor, chosen)
        self.assertAlmostEqual(b.clock, .003)
        self.assertAlmostEqual(b.units[0].meter, .987)

    def test_interception_does_not_spend_skipped_turn_or_override_cooldowns(self):
        for reset in (False, True):
            b = self.battle(reset_interceptor=reset)
            k, victim = b.units[1], b.units[5]
            victim.meter = 1.1
            victim.cd[2] = 3
            k.stacks["congel"] = 3
            k.meter = .59
            self.assertIs(b.next_actor(b.units, None), k)
            self.assertEqual(victim.meter, 0)
            self.assertEqual((victim.turns, victim.cd[2]), (0, 3))
            self.assertEqual(k.stacks["congel"], 0)
            self.assertAlmostEqual(k.meter, 0 if reset else .59)
            self.assertIs(b.intercept_turn(victim), victim)

    def test_extra_turn_precedes_full_meter_and_keeps_charge(self):
        b = self.battle(tick=.001)
        u = b.units[0]
        u.flags["extra"] = True
        u.meter = .21
        b.units[-1].meter = 1.3
        self.assertIs(b.next_actor(b.units, b.grant_extra(u, None)), u)
        self.assertEqual((b.clock, u.meter), (0, .21))
        self.assertIs(b.next_actor(b.units, None), b.units[-1])

    def test_immunity_dispel_then_control_and_cleanse(self):
        b = self.battle()
        source, target = b.units[1], b.units[4]
        b.random.random = Mock(return_value=.01)
        b.buff(target, target, "immune", 2)
        b.apply_effect(source, target, E("freeze", turns=1), target)
        b.random.random.assert_not_called()
        self.assertEqual(b.timeline[-1]["reason"], "immune")
        b.apply_effect(source, target, E("dispel", amount=99), target)
        b.apply_effect(source, target, E("freeze", turns=1), target)
        self.assertIn("freeze", target.status)
        self.assertEqual(b.meter(target, .4), .2)
        self.assertEqual(b.cleanse(target, 1), 1)
        self.assertNotIn("freeze", target.status)

    def test_roll_limit_and_secondary_resist_are_distinguishable(self):
        b = self.battle()
        source, target = b.units[3], b.units[4]
        b.random.random = Mock(side_effect=[.90, .01, .05])
        self.assertTrue(b.resist(source, target))
        self.assertEqual(b.timeline[-1]["reason"], "resist")
        b.buff(target, target, "void", 1)
        self.assertTrue(b.resist(source, target))
        self.assertEqual(b.timeline[-1]["reason"], "void")
        self.assertAlmostEqual(b.timeline[-1]["initial_roll"], .01)

    def test_unpinned_sample_reproduces_two_targets_and_eight_skills(self):
        b = simulate(setup("street"), "street", "both", 2026121477, True)
        self.assertFalse(b.pin)
        self.assertEqual(b.actions[:8], self.order)
        self.assertEqual((b.rosa_target, b.kethos_target), ("闪萝", "月夜见"))
        self.assertEqual([e["turn"] for e in b.timeline if e["event"]=="夺取"][:1], [5])

    def test_default_timeline_matches_production(self):
        for i in range(5):
            base = Battle(self.first, self.second, self.seed+i, OBSERVED_AI, trace=True)
            trace = TimelineBattle(self.first, self.second, self.seed+i, trace=True,
                                   rules=Rules("fixed"), record=True)
            self.assertEqual(base.run(300), trace.run(300))
            self.assertEqual(base.events, trace.events)


if __name__ == "__main__":
    unittest.main()
