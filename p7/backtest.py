"""Check alternative targeting on actual matches, without replay constraints."""
from concurrent.futures import ProcessPoolExecutor
from statistics import mean
import json

from p5.study import RESULTS, RUNS, roster
from .engine import PROFILES, Opening
from .study import OUT

POLICIES=("基准","混合选敌","镜棺对位＋混合","镜棺对位＋混合分步清条")


def trial(job):
    day,i,key=job
    teams=roster(day)
    names=list(teams)
    indices=list(range(8))+RESULTS[day][:6]
    a,b=indices[2*i:2*i+2]
    winner=RESULTS[day][i]
    assert winner in (a,b)
    start=int("2026"+day.replace("-",""))*100
    count=[0,0,0]
    for seed in range(start,start+RUNS):
        sim=Opening(teams[names[a]],teams[names[b]],seed,PROFILES[key])
        result,_=sim.run(300)
        count[2 if result is None else result]+=1
    side=int(winner==b)
    return dict(day=day,a=names[a],b=names[b],winner=names[winner],policy=key,
                wins=count[side],losses=count[1-side],unresolved=count[2])


def main():
    jobs=[(day,i,key) for day,results in RESULTS.items() for i in range(len(results)) for key in POLICIES]
    with ProcessPoolExecutor(max_workers=3) as pool:
        rows=list(pool.map(trial,jobs))
    (OUT/"backtest.json").write_text(json.dumps(dict(runs=RUNS,rows=rows),ensure_ascii=False,indent=2),encoding="utf8")
    lines=["# 真实对阵回算", "",f"每场每方案 {RUNS} 局，不指定目标，模拟上限 300 手。未决不分配。Brier 为实际胜者概率与 1 之差的平方均值。历史对阵已用于研究，不能视作独立验证。",
           "", "|方案|命中|败方至少 90%|Brier↓|未决局数|","|---|---|---|---|---|"]
    for key in POLICIES:
        group=[r for r in rows if r["policy"]==key]
        hits=sum(r["wins"]>r["losses"] for r in group)
        wrong=sum(r["losses"]>=.9*RUNS for r in group)
        score=mean((1-r["wins"]/RUNS)**2 for r in group)
        lines.append(f"|{key}|{hits}/{len(group)}|{wrong}|{score:.4f}|{sum(r['unresolved'] for r in group)}|")
    lines+=["","## 各场实际胜方的模拟胜率","","|日期|对阵|实战胜方|"+"|".join(POLICIES)+"|","|---|---|---|---|---|---|---|"]
    for j in range(0,len(rows),len(POLICIES)):
        r=rows[j]
        rates="|".join(f"{row['wins']/RUNS:.1%}" for row in rows[j:j+len(POLICIES)])
        lines.append(f"|{r['day']}|{r['a']} vs {r['b']}|{r['winner']}|{rates}|")
    (OUT/"回算.md").write_text("\n".join(lines)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
