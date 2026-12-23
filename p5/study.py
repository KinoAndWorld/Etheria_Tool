"""Run the same seeds under each global effect model, without touching daily records."""
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
import json
from pathlib import Path
from statistics import mean

from battle_sim import Battle, OBSERVED_AI, ROOT, load_roster
from p2.backtest import RESULTS
from p3.controls import Controlled
from p0.engine import Rules

OUT = Path(__file__).parent
MODELS = {"relative": "基准", "ratio": "分段", "fixed": "独立抵抗", "separate": "触发分离"}
RUNS = 125


@lru_cache(None)
def roster(day):
    path = f"fixtures/roster-2026-{day}.md"
    return load_roster(ROOT/path)


def measure(job):
    day, i, model = job
    winners = RESULTS[day]
    teams = roster(day)
    names = list(teams)
    a,b = (list(range(8))+winners[:6])[2*i:2*i+2]
    assert winners[i] in (a,b)
    start = int("2026"+day.replace("-",""))*100
    scenario = replace(OBSERVED_AI, resistance=model)
    counts = [0,0,0]
    for seed in range(start,start+RUNS):
        battle = Battle(teams[names[a]], teams[names[b]], seed, scenario)
        winner, _ = battle.run(300)
        counts[2 if winner is None else winner] += 1
    side = int(winners[i] == b)
    return dict(day=day, match=f"{names[a]} vs {names[b]}", actual=names[winners[i]], model=model,
                win=counts[side], loss=counts[1-side], unresolved=counts[2])


def opening(model):
    teams = roster("12-14")
    scenario = replace(OBSERVED_AI, resistance=model)
    order = "0月夜见3 0荼蘼3 1米娅2 0丹弗里3 1拿鹤3".split()
    matched = exact = 0
    for seed in range(2026121400,2026121900):
        b = Controlled(teams["美梦俱乐部"],teams["R.C.S"],seed,scenario,rules=Rules("fixed"),force="米娅")
        b.run(9)
        if b.casts[:5] == order and b.rosa == "米娅":
            matched += 1
            exact += b.frozen == sorted(["月夜见","荼蘼","丹弗里","凌罗"])
    return matched,exact


def report(rows, openings):
    lines = ["# P5 命中公式对照", "", f"每组 {RUNS} 局，四种模型各跑 20 场已知对阵。日期种子、阵容、技能和选敌一致，仅替换通用命中判定。", "",
             "|方案|命中场次|给败方至少 90% 的场次|Brier↓|未决局数|",
             "|---|---|---|---|---|"]
    for m, label in MODELS.items():
        data = [r for r in rows if r["model"]==m]
        hits = sum(r["win"]>r["loss"] for r in data)
        errors = sum(r["loss"]>=RUNS*.90 for r in data)
        loss = mean((1-r["win"]/RUNS)**2 for r in data)
        lines.append(f"|{label}|{hits}/{len(data)}|{errors}|{loss:.4f}|{sum(r['unresolved'] for r in data)}|")
    lines += ["", "Brier 沿用 P2 的实际胜者事件平方误差，未决不分配。11 月使用当前技能回算，12 月参与建模。样本少，胜负不能单独证明机制。", "",
              "## 美梦对 R.C.S 的开局", "", "每组另外 500 局。只指定荼蘼首次群攻主目标为米娅。比对前五次主动技能，再要求拿鹤 S3 后四人均冻。", "",
              "|方案|前五手及主目标一致|再匹配冻结分布|","|---|---|---|"]
    for m,(n,k) in openings.items():
        lines.append(f"|{MODELS[m]}|{n}/500|{k}/{n}|" if n else f"|{MODELS[m]}|0/500|无样本|")
    lines += ["", "## 实际胜者的模拟胜率", "", "|日期|对阵|实战胜方|"+"|".join(MODELS.values())+"|","|---|---|---|---|---|---|---|"]
    for i in range(0,len(rows),len(MODELS)):
        group = rows[i:i+len(MODELS)]
        r = group[0]
        lines.append(f"|{r['day']}|{r['match']}|{r['actual']}|"+"|".join(f"{g['win']/RUNS:.1%}" for g in group)+"|")
    return "\n".join(lines)+"\n"


if __name__ == "__main__":
    jobs = [(day,i,m) for day,winners in RESULTS.items() for i in range(len(winners)) for m in MODELS]
    with ProcessPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(measure,jobs))
        openings = dict(zip(MODELS,pool.map(opening,MODELS)))
    (OUT/"study.json").write_text(json.dumps(dict(runs=RUNS,rows=rows,openings=openings),ensure_ascii=False,indent=2),encoding="utf8")
    (OUT/"回测.md").write_text(report(rows,openings),encoding="utf8")
