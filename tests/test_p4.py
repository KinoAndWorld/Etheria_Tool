import unittest
from collections import Counter

from battle_data import E, HEROES, TIAMAT_FORM
from battle_sim import Battle, OBSERVED_AI, effect_schedule
from p1.study import setup
from p4.study import Probe


class Decisions(unittest.TestCase):
    def setUp(self):
        self.blue, self.red, self.seed, _ = setup("rcs")
        self.b = Battle(self.blue, self.red, self.seed, OBSERVED_AI)

    def test_schedule_covers_skill_library(self):
        for s in [TIAMAT_FORM, *(s for hero in HEROES.values() for s in hero.skills)]:
            pre, hits, post = effect_schedule(s.effects, len(s.hits))
            self.assertEqual(len(hits), len(s.hits))
            for effect, multiplicity in Counter(s.effects).items():
                expected = dict(each=len(hits), not_last=len(hits)-1).get(effect.when, 1)
                self.assertEqual(sum(row.count(effect) for row in (pre,*hits,post)), expected * multiplicity, s.name)

    def test_dynamic_hit_count(self):
        effects = (E("a", when="each"), E("b", when="last"), E("c", when="not_last"))
        for count in (1,2,6):
            _, hits, _ = effect_schedule(effects, count)
            self.assertEqual(hits[-1], effects[:2])
            self.assertTrue(all(row == (effects[0], effects[2]) for row in hits[:-1]))
        with self.assertRaises(ValueError):
            effect_schedule((E("x", when="invalid"),), 2)

    def test_untargetable_spirit(self):
        actor, spirit = self.b.units[2], self.b.units[5]
        self.b.add_status(spirit,actor,"taunt",1)
        self.assertIs(self.b.choose_target(actor),spirit)
        spirit.flags["jolt_spirit"] = True
        self.assertIsNot(self.b.choose_target(actor),spirit)
        self.assertEqual(self.b.secondary_pool([spirit]),[])
        self.assertEqual(self.b.secondary_pool([spirit,self.b.units[4]]),[self.b.units[4]])

    def test_trace_does_not_consume_rolls(self):
        plain = Battle(self.blue, self.red, self.seed, OBSERVED_AI)
        self.b.decisions = []
        self.assertEqual(self.b.run(30), plain.run(30))
        self.assertEqual(self.b.random.getstate(), plain.random.getstate())
        lines = [s for s in self.b.decisions if s.startswith("001") and "冰冻 →" in s]
        self.assertEqual(len(lines), 8)
        self.assertTrue(all("45.0%" in s for s in lines))
        self.assertTrue(any("第2段" in s for s in lines))

    def test_local_override_and_immunity(self):
        probe = Probe(self.blue,self.red,self.seed,OBSERVED_AI)
        probe.single = True
        probe.decisions = []
        probe.buff(probe.units[0],probe.units[0],"immune",2)
        probe.run(1)
        lines = [s for s in probe.decisions if "冰冻 →" in s]
        self.assertEqual(len(lines),4)
        self.assertTrue(all("第2段" in s for s in lines))
        self.assertTrue(any("免疫" in s and "抽值" not in s for s in lines))
        self.assertEqual(self.b.cast_skill(self.b.units[4],2).effects[-1].when,"each")

    def test_mia_decision_trace(self):
        self.b.decisions = []
        mia = self.b.units[7]
        self.assertEqual(self.b.select_skill(mia),1)
        self.assertIn("最低血量",self.b.decisions[-1])
        self.b.add_status(self.b.units[0],mia,"silence",1)
        self.assertEqual(self.b.select_skill(mia),0)
        self.assertIn("强制普攻",self.b.decisions[-1])
