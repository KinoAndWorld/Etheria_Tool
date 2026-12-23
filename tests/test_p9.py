import unittest
from battle_data import HEROES
from p9.probes import CHECKS, run, setup


class PassiveContracts(unittest.TestCase):
    def test_roster(self):
        self.assertEqual(set(CHECKS),set(HEROES))

    def test_forgotten_prevents_action_triggers(self):
        for name in ("莎朗","千羽","柯卡尔迪"):
            with self.subTest(name=name):
                b=setup(name)
                a,f,t=b.units[:3]
                b.add_status(t,a,"forgetfulness",2)
                a.stacks["calamity"]=12
                b.after_turn(a,t,0)
                self.assertFalse(b.pending)
                self.assertFalse(b.damage_events)
                self.assertNotIn("immune",f.status)

    def test_forgotten_lingluo_cannot_cleanse(self):
        b=setup("凌罗")
        a,f,t=b.units[:3]
        b.add_status(t,a,"forgetfulness",2)
        b.add_status(t,f,"wound",2)
        f.hp=100
        b.heal(a,f,500)
        self.assertEqual(f.hp,100)
        self.assertIn("wound",f.status)

    def test_forgotten_kethos_keeps_stacks_without_intercept(self):
        b=setup("克索司")
        a,_,t=b.units[:3]
        a.stacks["congel"]=3
        b.add_status(t,a,"forgetfulness",2)
        self.assertIs(b.intercept_turn(t),t)
        b.cleanse(a,1)
        self.assertIs(b.intercept_turn(t),a)

    def test_forgotten_rahu_no_followup(self):
        b=setup("罗喉")
        a,f,t=b.units[:3]
        b.add_status(t,a,"forgetfulness",2)
        b.cast(f,0,t)
        self.assertNotIn((a,0,t),b.pending)
        self.assertEqual(a.stacks["wrath"],4)

    def test_quill_requires_debuff_that_sticks(self):
        b=setup("逆翎")
        a,f,t=b.units[:3]
        b.buff(t,t,"dreamweave",1,1)
        b.add_status(f,t,"stun",1)
        self.assertFalse(t.stacks["quill"])
        b.add_status(f,t,"stun",1)
        self.assertEqual(t.stacks["quill"],1)

    def test_jolt_ignore_passives(self):
        b=setup("闪萝")
        a,_,t=b.units[:3]
        b.lose_hp(t,a,100000,ignore_passives=True)
        self.assertFalse(a.live)
        self.assertFalse(a.flags.get("jolt_spirit"))


def contract(name):
    def test(self):
        run(name)
    return test


for hero in CHECKS:
    setattr(PassiveContracts,"test_"+hero,contract(hero))
