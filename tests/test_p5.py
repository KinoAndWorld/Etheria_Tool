import unittest
from unittest.mock import Mock

from battle_sim import Battle, OBSERVED_AI, effect_probability
from p1.engine import TimelineBattle
from p1.study import setup
from p5.opening import frozen
from p5.study import MODELS


class AccuracyTests(unittest.TestCase):
    def test_bounds_and_branch(self):
        self.assertAlmostEqual(effect_probability(.45,1.63,.26),.90)
        self.assertAlmostEqual(effect_probability(.45,0,1.8),.225)
        self.assertAlmostEqual(effect_probability(.45,0,.5,model="ratio"),.30)
        self.assertAlmostEqual(effect_probability(.45,0,.5),.225)
        self.assertAlmostEqual(effect_probability(.45,1.63,.26,model="fixed"),.81)
        self.assertAlmostEqual(effect_probability(.45,1.63,.26,model="separate"),.405)
        with self.assertRaises(ValueError):
            effect_probability(.45,1,0,model="bad")

    def test_caps_and_monotonicity(self):
        for model in MODELS:
            for base in (0,.3,.75,1,1.2):
                values = [effect_probability(base,a/10,.7,.675,model) for a in range(-5,31)]
                self.assertEqual(values,sorted(values))
                self.assertTrue(all(0 <= p <= .675 for p in values))

    def test_two_hits(self):
        self.assertAlmostEqual(frozen(1.63,.26,"relative",.60,.45),.99)
        self.assertAlmostEqual(frozen(1.63,.68,"separate",.60,.45),1-.595**2)
        # Each non-lowered roll has only .45*1.95 before RES- lands.
        p = .9*.1*.1 + .1*(1-.45*1.95)*(.9*.1+.1*(1-.45*1.95))
        self.assertAlmostEqual(frozen(1.63,.68,"relative",.60,.45),1-p)

    def test_secondary_gate_and_immunity(self):
        a,b,seed,_ = setup("rcs")
        battle = TimelineBattle(a,b,seed,OBSERVED_AI,record=True)
        src, target = battle.units[4],battle.units[1]
        battle.decisions = []
        battle.effect_context = ("freeze","第1段")
        battle.buff(target,target,"immune",1)
        battle.random.random = Mock(side_effect=[.1,.88,.2])
        self.assertTrue(battle.resist(src,target,.45))
        self.assertEqual(battle.random.random.call_count,0)
        self.assertNotIn("抽值",battle.decisions[-1])
        target.status.pop("immune")
        battle.buff(target,target,"void",1)
        battle.support = Mock(return_value=target)
        self.assertTrue(battle.resist(src,target,.45))
        self.assertIn("有效命中",battle.decisions[-1])
        self.assertEqual(battle.timeline[-1]["void_roll"],.88)
        self.assertEqual(battle.timeline[-1]["oryes_roll"],.2)
        self.assertEqual(battle.timeline[-1]["reason"],"oryes")
        self.assertEqual(battle.random.random.call_count,3)

    def test_representative_unchanged(self):
        a,b,seed,_ = setup("rcs")
        plain = Battle(a,b,seed,OBSERVED_AI,trace=True)
        detailed = Battle(a,b,seed,OBSERVED_AI,trace=True)
        detailed.decisions = []
        self.assertEqual(plain.run(300),detailed.run(300))
        self.assertEqual(plain.events,detailed.events)
        self.assertEqual(plain.random.getstate(),detailed.random.getstate())
        self.assertTrue(any("达上限" in line for line in detailed.decisions))
