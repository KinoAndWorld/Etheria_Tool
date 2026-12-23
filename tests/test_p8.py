import unittest
from battle_sim import Battle, OBSERVED_AI
from p7.study import inputs, CASES
from p7.engine import PROFILES
from p8.engine import Ledger, verify
from p8.study import collect


class LedgerTests(unittest.TestCase):
    def test_same_simulation(self):
        for case in CASES:
            pair,seed,*_ = inputs(case)
            sim = Ledger(*pair,seed,PROFILES["基准"])
            ref = Battle(*pair,seed,OBSERVED_AI)
            ref.damage_events = []
            self.assertEqual(ref.run(100),sim.run(100))
            self.assertEqual(ref.random.getstate(),sim.random.getstate())
            self.assertEqual(len(sim.damage_events),len(ref.damage_events))
            for e,base in zip(sim.damage_events,ref.damage_events):
                verify(e)
                self.assertEqual({k:e[k] for k in base},base)

    def test_shield_and_immunity(self):
        pair,seed,*_ = inputs("school")
        b = Ledger(*pair,seed,PROFILES["基准"])
        src,t = b.units[0],b.units[-1]
        b.shield(t,t,500,1)
        amount = t.power("shield")
        self.assertGreater(amount,0)
        audit = {}
        self.assertAlmostEqual(b.lose_hp(src,t,amount+10,reduced=True,audit=audit),10)
        self.assertEqual(audit["shield"],amount)
        b.buff(t,t,"invincible",1)
        self.assertEqual(b.lose_hp(src,t,200,reduced=True,audit=audit),0)
        self.assertTrue(audit["prevented"])

    def test_mia_and_ward(self):
        base,bonus = collect("rcs",runs=10)
        alt, = collect("rcs","self",runs=10)
        self.assertEqual(base["n"],alt["n"])
        self.assertEqual(base["events"][0]["mia"],.4)
        self.assertEqual(alt["events"][0]["mia"],.1)
        self.assertGreater(alt["avg"][0],base["avg"][0])
        self.assertTrue(bonus["events"][0]["blocked"])
        with self.assertRaises(ValueError):
            verify(dict(base["events"][0],shield=125))

    def test_soul_ward_overflow(self):
        direct,extra = collect("street",runs=10)
        self.assertTrue(any(e["overflow"]>0 and e["hp_after"]==1
                            for e in direct["events"]+extra["events"]))
