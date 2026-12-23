import unittest

from battle_sim import Battle, OBSERVED_AI
from p7.engine import Opening, PROFILES, run_profile, inspect_break
from p7.report import opening
from p7.study import inputs, CASES


class OpeningTests(unittest.TestCase):
    def test_baseline(self):
        for case in CASES:
            pair, seed, _, _ = inputs(case)
            for i in range(3):
                sim = Opening(*pair, seed+i, PROFILES["基准"], record=True)
                ref = Battle(*pair, seed+i, OBSERVED_AI)
                self.assertEqual(ref.run(100), sim.run(100))
                self.assertEqual(len(sim.actions), len(sim.queues))
                self.assertEqual(len(sim.actions), len(sim.observed))

    def test_confirmed_only(self):
        e = dict(kind="行动", side=1, hero="米娅", value="S2", verified=True)
        events = [dict(e, ignore=True), dict(e, kind="状态"), dict(e, target="月夜见"),
                  dict(e, verified=False), e]
        self.assertEqual(opening(events), ([(1,"米娅","S2")], {0:"月夜见"}))
        self.assertEqual(len(opening([e]*12)[0]), 8)

    def test_break_and_targets(self):
        pair,seed,order,known = inputs("rcs")
        base = PROFILES["基准"]
        row = run_profile(pair,seed,order,30,base,known)
        point = row["breakpoint"]
        self.assertEqual(point["index"],2)
        self.assertIn("拿鹤",inspect_break(pair,order,point)["queue"]["selected"])
        pins = {j:(order[j],target) for j,target in known.items()}
        result = run_profile(pair,seed,order,30,base,known,pins)
        self.assertGreater(result["joint"],0)
        self.assertEqual(result["joint"],result["counts"][-1])

    def test_slot_only_if_available(self):
        pair,seed,order,_ = inputs("street")
        sim = Opening(*pair,seed,PROFILES["镜棺对位＋混合"])
        actor = next(u for u in sim.units if u.side==1 and u.name=="丹弗里")
        foes = [u for u in sim.units if not u.side]
        sim.context = (0,order[0],2)
        self.assertIs(sim.rank_targets(actor,foes,False,False),foes[3])
        self.assertIn(sim.rank_targets(actor,foes[:3],False,False),foes[:3])

    def test_stop(self):
        pair,seed,order,_ = inputs("bank")
        with self.assertRaises(InterruptedError):
            run_profile(pair,seed,order,5,PROFILES["基准"],stop=lambda:True)
