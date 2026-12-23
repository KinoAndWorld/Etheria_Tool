"""Reproduce labelled segments using the archived rosters and P7 action labels."""
import json
from pathlib import Path
from statistics import mean
from collections import defaultdict

from p0.engine import Rules
from p7.study import inputs, CASES
from p7.engine import PROFILES
from .engine import Ledger, verify

OUT = Path(__file__).parent
SCHOOL = [
    ("魁洛→逆翎 S3 后两段", "魁洛", "逆翎", 2, [16742,20861]),
    ("博尔涅→魁洛 墨月约值", "博尔涅", "魁洛", -1, [15500,16000]),
    ("博尔涅→赫同 S3", "博尔涅", "赫同", 2, [17859,10344]),
]


def collect(case, mia="team", runs=500, audit=None, offset=0):
    pair,start,order,known = inputs(case)
    school = case=="school"
    limit = 5 if school else next(i+1 for i,a in enumerate(order) if a[1]=="荼蘼")
    pins = {j:(order[j],t) for j,t in known.items() if j<limit}
    target,red,white = CASES[case][5:]
    groups = defaultdict(list)
    for seed in range(start+offset,start+offset+runs):
        sim = Ledger(*pair,seed,PROFILES["基准"],pins)
        sim.rules = Rules("fixed",mia)
        sim.run(limit)
        if sim.actions!=order[:limit] or any(sim.observed[j]!=t for j,(_,t) in pins.items()):
            continue
        for e in sim.damage_events:
            verify(e)
        if school:
            for label,src,dst,slot,truth in SCHOOL:
                hits = [e for e in sim.damage_events if e["source"][2:]==src and e["target"][2:]==dst
                        and e.get("slot")==slot and not e["reactive"] and not e["prevented"]]
                if slot==2 and src=="魁洛":
                    hits = [e for e in hits if e["segment"] in (2,3) and e["critical"]]
                if len(hits)==2:
                    groups[label].append((seed,truth,hits))
            continue
        events = [e for e in sim.damage_events if e["turn"]==limit and e["source"][2:]=="荼蘼"
                  and e["target"][2:]==target]
        hits = events[-6:]
        if len(hits)!=6 or any(e["prevented"] for e in hits):
            continue
        if not all(e.get("slot")==0 and e["reactive"] and e["critical"] for e in hits[::2]):
            continue
        if not all(e["kind"]=="启示录" for e in hits[1::2]):
            continue
        if ("block" in hits[0]["attacker_status"]) != (case=="bank"):
            continue
        label = target + ("（仅自身增益试验）" if mia=="self" else "")
        groups[label+" 追击"].append((seed,red,hits[::2]))
        if mia=="team":
            groups[label+" 附伤"].append((seed,white or [916],hits[1::2] if white else hits[1:2]))
    if school and audit is not None:
        passing = []
        audit.extend(["", "## 高校场同局检查", "",
                      "以下按目标是否降防、逆羽层数分组，列出每组各段同时偏差不超过 5% 的样本数与合格总数。"])
        for label,*_ in SCHOOL:
            by_state = defaultdict(list)
            good = set()
            for seed,truth,hits in groups[label]:
                matched = all(abs(e["incoming"]/t-1)<=.05 for e,t in zip(hits,truth))
                if matched:
                    good.add(seed)
                state = ("有降防" if "def_down" in hits[0]["defender_status"] else "无降防")
                by_state[state+f"逆羽{hits[0]['quill']}层"].append(matched)
            passing.append(good)
            audit.append("- "+label+"　"+"，".join(f"{s} {sum(v)}/{len(v)}" for s,v in sorted(by_state.items())))
        joint = sorted(set.intersection(*passing))
        audit.extend(["",f"三次攻击共六段同时符合的有 {len(joint)}/{runs} 局。"
                      + (f"首个种子 {joint[0]}。" if joint else "")])
        if joint:
            audit.extend(["","|种子|逆翎后两段|魁洛墨月两段|赫同两段|赫同段后生命|",
                          "|---|---|---|---|---|"])
            for seed in joint:
                hits = [next(h for s,_,h in groups[label] if s==seed) for label,*_ in SCHOOL]
                nums = ["、".join(f"{e['incoming']:.0f}" for e in pair_hits) for pair_hits in hits]
                audit.append(f"|{seed}|"+"|".join(nums)+f"|{hits[-1][-1]['hp_after']:.1f}|")
    return [summarize(label,samples) for label,samples in groups.items()]


def summarize(label,samples):
    seed,truth,events = samples[0]
    totals = [sum(e["incoming"] for e in hits) for _,_,hits in samples]
    avg = [mean(hits[i]["incoming"] for _,_,hits in samples) for i in range(len(truth))]
    return dict(label=label,n=len(samples),truth=truth,avg=avg,error=sum(avg)/sum(truth)-1,
                low=min(totals),high=max(totals),seed=seed,events=events,
                joint5=sum(all(abs(e["incoming"]/t-1)<=.05 for e,t in zip(hits,truth))
                           for _,_,hits in samples))


def main():
    audit = []
    rows = [row for k in CASES for row in collect(k,audit=audit)] + collect("rcs","self")
    (OUT/"study.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
    lines = ["# P8 逐段伤害核验", "",
             "每场 500 个开局，按日期乘 100 起算。固定已标主目标，要求出手与已标目标连续一致到对应行动，娱乐场要求前五手。荼蘼追击要求三段暴击且仅银行场有禁增益。未用跳字挑种子。",
             "", "|目标和来源|合格局|实战各段|模拟各段均值|合计偏差|模拟合计范围|各段同时在 ±5% 内|",
             "|---|---:|---|---|---:|---|---:|"]
    for r in rows:
        vals = lambda xs:"、".join(f"{n:.0f}" for n in xs)
        lines.append(f"|{r['label']}|{r['n']}|{vals(r['truth'])}|{vals(r['avg'])}|{r['error']:+.1%}|{r['low']:.0f}–{r['high']:.0f}|{r['joint5']}|")
    lines += ["","实战数值沿用项目内人工复盘。白字按启示录推定，米娅只辨认出一个白字，以首段对照。墨月为近似读数。比较入盾前伤害，扣血另列。±5% 仅为对照阈值。每组只有一段录像，模拟局数不等于独立实战次数。",
              "", "各组首个合格样本的公式参数、增减益、盾吸收、溢出和回复见 [study.json](study.json)。运行 python -m p8.study 更新。"]
    lines.extend(audit)
    extra = []
    collect("school",runs=2500,audit=extra,offset=500)
    lines.extend(["","使用随后 2500 个种子复查同一场录像。",*extra[7:]])
    (OUT/"逐段核验.md").write_text("\n".join(lines),encoding="utf8")
    print("\n".join(audit))


if __name__=="__main__":
    main()
