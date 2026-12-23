"""Explain the first missing action and selected targets in a replay."""
from battle_sim import load_roster
from .engine import PROFILES, run_profile, inspect_break, action_name


def opening(events):
    actions, targets = [], {}
    for e in events:
        if e["kind"]!="行动" or e.get("ignore"):
            continue
        if not e.get("verified") or e["value"] not in ("S1","S2","S3"):
            break
        if e.get("target"):
            targets[len(actions)]=e["target"]
        actions.append((e["side"],e["hero"],e["value"]))
        if len(actions)==8:
            break
    return actions, targets


def describe(row):
    point = row.get("breakpoint")
    if not point:
        return [f"基准模拟中有 {row['counts'][-1]} 局复现全部已比较的出手。"]
    lines = [f"第 {point['index']+1} 手起没有完整匹配的基准样本。录像为 {point['expected']}。",
             f"前序一致的 {point['total']} 局中，{point['cases']} 局出现 {point['actual']}。"]
    sample = row.get("sample",{})
    q=sample.get("queue",{})
    if not q:
        return lines
    lines.append(f"样本 {point['seed']} · {q['kind']} · {q['selected']}")
    if "units" in q:
        ranked=sorted(q["units"].items(),key=lambda item:-item[1]["meter"])
        lines.append("排队时的模拟行动条（重置前）")
        lines.extend(f"  {name}  {unit['meter']:.2%}  速度 {unit['speed']:.1f}" for name,unit in ranked)
    return lines


def diagnose(folder, names, events, status, stop, runs=100):
    order,known = opening(events)
    if not order:
        raise ValueError("请先从第一手开始确认技能，误识别的行动可以排除。")
    seed = int(folder.name.replace("-",""))*100
    teams = load_roster(folder/"roster.md")
    pair = tuple(teams[name] for name in names)
    plans = ["基准","混合选敌","镜棺对位＋混合","分步并清条","混合＋分步清条","镜棺对位＋混合分步清条"]
    rows={}
    pins={i:(order[i],target) for i,target in known.items()}
    for name in plans:
        status(f"开局对照 · {name}")
        rows[name]=run_profile(pair,seed,order,runs,PROFILES[name],known,stop=stop)
    base=rows["基准"]
    if base.get("breakpoint"):
        base["sample"]=inspect_break(pair,order,base["breakpoint"])
    if known:
        for name in ("基准","分步并清条"):
            status(f"指定目标 · {name}")
            rows[f"指定目标＋{name}"]=run_profile(pair,seed,order,runs,PROFILES[name],known,pins,stop)
    lines=[folder.name+"  "+" vs ".join(names), "",
           "按顺序核对已确认的主动施法，最多八手。追击和跳过不单占一手。"]
    lines.extend(f"{i+1:02}  {action_name(action)}"+(f" → {known[i]}" if i in known else "")
                 for i,action in enumerate(order))
    lines+=["",*describe(base),"",f"每组 {runs} 局 · 各列是从第 1 手连续匹配至该手的局数"]
    for name,row in rows.items():
        joint=f"  ·  同时匹配目标 {row['joint']}" if known else ""
        lines.append(name+"    "+" / ".join(map(str,row["counts"]))+joint)
    lines+=["","指定目标仅用于对照，不能作为赛前预测。镜棺对位指优先选择与施法者站位编号相同的敌人。",
            "该对照不改变默认模型，出手一致也不代表伤害与胜负一致。"]
    from p8.engine import sample
    if stop():
        raise InterruptedError
    return "\n".join(lines + ["", *sample(pair,order,known,rows)])
