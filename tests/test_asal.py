import unittest
from battle_sim import Battle, ROOT, OBSERVED_AI, load_roster
from p2.models import PROFILES


class AsalTests(unittest.TestCase):
    def setUp(self):
        teams = load_roster(ROOT/"fixtures/roster-2026-12-15.md")
        self.pair = teams["十三区高校"], teams["踯躅街"]
        self.b = Battle(*self.pair, 2026121944, OBSERVED_AI, trace=True)
        self.u = next(x for x in self.b.units if x.name=="奥萨尔")
        self.k = next(x for x in self.b.units if x.name=="赫同")

    def test_same_skill_only_once(self):
        b,u = self.b,self.u
        self.assertEqual(u.stacks["unending"],2)
        b.add_status(self.k,u,"stun",1)
        allies = b.team(u,others=True)
        before = [a.hp for a in allies]
        meter = u.meter
        b.unending_window = []
        for _ in range(3):
            b.lose_hp(self.k,u,999999,reduced=True)
            self.assertEqual(u.hp,1)
            self.assertEqual(u.stacks["unending"],1)
            self.assertIn("stun",u.status)
        b.finish_unending()
        self.assertNotIn("stun",u.status)
        self.assertAlmostEqual(u.hp,1+sum(a.max_hp*.15 for a in allies))
        self.assertAlmostEqual(u.meter,meter+.20)
        for a,hp in zip(allies,before):
            self.assertAlmostEqual(a.hp,hp-a.max_hp*.05)
        b.lose_hp(self.k,u,999999,reduced=True)
        self.assertEqual(u.stacks["unending"],0)
        b.lose_hp(self.k,u,999999,reduced=True)
        self.assertFalse(u.live)

    def test_alone(self):
        for a in self.b.team(self.u,others=True):
            a.hp=0
        self.b.lose_hp(self.k,self.u,999999,reduced=True)
        self.assertFalse(self.u.live)

    def test_cap(self):
        for _ in range(4):
            self.b.prepare_cast(self.u,0)
        self.assertEqual(self.u.stacks["unending"],3)

    def test_dec15(self):
        b = PROFILES["混合选敌与分步计时"](*self.pair,2026121944,OBSERVED_AI,trace=True)
        b.run(20)
        self.assertTrue(any(x.startswith("016 奥萨尔 不熄结算") for x in b.events))
        self.assertTrue(any(x.startswith("017 奥萨尔 施放") for x in b.events))
        self.assertTrue(next(u.live for u in b.units if u.name=="奥萨尔"))
