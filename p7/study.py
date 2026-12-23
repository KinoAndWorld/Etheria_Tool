"""Run confirmed openings only, paired seeds, same simulation horizon."""
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path
import json

from battle_sim import ROOT, load_roster
from p0.study import CASES
from .engine import PROFILES, inspect_break, run_profile

OUT=Path(__file__).parent
RUNS=500


@lru_cache(None)
def inputs(case):
    day,a,b,_,order,rosa,*_ = CASES[case]
    teams=load_roster(ROOT/f"fixtures/roster-2026-12-{day}.md")
    expected=[(int(x[0]),x[1:-1],"S"+x[-1]) for x in order.split()]
    known={"street":{0:"维罗妮卡"}, "bank":{1:"多琪"}, "rcs":{3:"米娅"}}.get(case,{})
    for j,(_,hero,slot) in enumerate(expected):
        if hero=="荼蘼" and slot=="S3" and rosa:
            known[j]=rosa
        if hero=="克索司" and case=="street":
            known[j]="月夜见"
    return (teams[a],teams[b]),2026120000+day*100,expected,known


def trial(job):
    case,profile,indices=job
    pair,seed,expected,known=inputs(case)
    pins={j:(expected[j],known[j]) for j in indices}
    return run_profile(pair,seed,expected,RUNS,PROFILES[profile],known,pins)


def main():
    jobs=[(k,p,()) for k in CASES for p in PROFILES]
    for k in CASES:
        known=inputs(k)[-1]
        groups=[(j,) for j in known]
        if len(known)>1:
            groups.append(tuple(known))
        jobs.extend((k,p,g) for p in ("基准","分步并清条") for g in groups)
    rows={k:{} for k in CASES}
    with ProcessPoolExecutor(max_workers=4) as pool:
        for (k,p,indices),result in zip(jobs,pool.map(trial,jobs)):
            label=p+"".join(f"·第{i+1}手选{inputs(k)[-1][i]}" for i in indices)
            rows[k][label]=result
    for k,values in rows.items():
        row=values["基准"]
        if "breakpoint" in row:
            pair,_,expected,_=inputs(k)
            row["sample"]=inspect_break(pair,expected,row["breakpoint"])
    (OUT/"study.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
    print([(k,r["基准"]["counts"]) for k,r in rows.items()])


if __name__=="__main__":
    main()
