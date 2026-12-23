"""Run matched production baseline seeds only, never publish a forecast."""
from pathlib import Path
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from battle_sim import Battle, ROOT, OBSERVED_AI, load_roster
from p5.study import RESULTS, roster

OUT = Path(__file__).parent


class KokardiControl(Battle):
    @staticmethod
    def can_trigger(unit, ignored=False):
        if unit.name=="柯卡尔迪":
            return not ignored
        return Battle.can_trigger(unit, ignored)


def sensitivity():
    teams=roster("11-24")
    rows=[]
    for model in (KokardiControl,Battle):
        wins=casts=0
        for seed in range(2026112400,2026112525):
            sim=model(teams["R.C.S"],teams["美梦俱乐部"],seed,OBSERVED_AI)
            wins+=sim.run(300)[0]==0
            casts+=sim.skill_counts["柯卡尔迪",2,True]
        rows.append(dict(wins=wins, casts=casts))
    return rows

def run(job):
    day,i = job
    teams = roster(day) if day in RESULTS else load_roster(ROOT/"fixtures/roster-2026-12-15.md")
    names = list(teams)
    winners = RESULTS.get(day, [])
    ids = list(range(8))+winners[:6]
    a,b = ids[i*2:i*2+2]
    seed = int("2026"+day.replace("-",""))*100
    counts = Counter(Battle(teams[names[a]],teams[names[b]],seed+j,OBSERVED_AI).run(300)[0]
                     for j in range(125))
    return dict(day=day,a=names[a],b=names[b],wins=counts[0],losses=counts[1],ties=counts[None],
                winner=names[winners[i]] if winners else "")

if __name__=="__main__":
    jobs = [(d,i) for d,w in RESULTS.items() for i in range(len(w))]+[("12-15",i) for i in range(4)]
    with ProcessPoolExecutor(max_workers=3) as pool:
        data=list(pool.map(run,jobs))
    (OUT/"after.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    (OUT/"sensitivity.json").write_text(json.dumps(sensitivity(),indent=2),encoding="utf8")
