"""Replay evidence and conditional comparisons, stored separately from forecasts."""
from collections import Counter
from hashlib import sha256
import json
import re

from battle_sim import Battle, OBSERVED_AI, load_roster
from .model import ROOT, write_json, write_text
from .replay import scan


class OpeningBattle(Battle):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.actions=[]

    def cast(self,actor,slot,primary=None,reactive=False):
        if not reactive:
            self.actions.append((actor.side,actor.name,f"S{slot+1}"))
        return super().cast(actor,slot,primary,reactive)


def compare(folder, names, events, stop=lambda:False, runs=100):
    actions=[]
    for e in events:
        if e["kind"]!="行动" or e.get("ignore"):
            continue
        if e["value"] not in ("S1","S2","S3"):
            break
        actions.append((e["side"],e["hero"],e["value"]))
        if len(actions)==8:
            break
    if not actions:
        return "开局有未确认的技能，校对后可重新比较。"
    teams=load_roster(folder/"roster.md")
    seed=int(folder.name.replace("-",""))*100
    counts=Counter()
    for i in range(runs):
        if stop():
            raise InterruptedError
        sim=OpeningBattle(teams[names[0]],teams[names[1]],seed+i,OBSERVED_AI)
        sim.run(len(actions)+4)
        for j,expected in enumerate(actions):
            if len(sim.actions)<=j or sim.actions[j]!=expected:
                break
            counts[j]+=1
    return "基准模拟与录像候选连续一致的局数（共 "+str(runs)+" 局）  "+"  ·  ".join(
        f"前{i+1}手 {counts[i]}" for i in range(len(actions)))


def archive(path, folder, names):
    stat=path.stat()
    key=json.dumps([str(path.resolve()),stat.st_size,stat.st_mtime_ns,folder.name,list(names),
                    sha256((folder/"roster.md").read_bytes()).hexdigest()])
    return ROOT/"复盘"/"自动复盘"/(folder.name+"-"+sha256(key.encode()).hexdigest()[:16])


def save(dest, data):
    dest.mkdir(parents=True,exist_ok=True)
    lines=[f"# {data['date']} {' vs '.join(data['teams'])}", "", data['comparison'], "",
           "时间为录像秒数。行动按头像与冷却推断，S1? 表示未看到新冷却。冰冻仅记录蓝方图标的可见区间。暴击数字可能重叠，不能直接累加。", "",
           "|秒|类型|角色|读数|证据|状态|","|---|---|---|---|---|---|"]
    for e in data["events"]:
        flag="排除" if e.get("ignore") else "已确认" if e.get("verified") else "候选"
        target=" → "+e["target"] if e.get("target") else ""
        lines.append(f"|{e['time']:.2f}|{e['kind']}|{e['hero']}|{e['value']}{target}|{e['note']}|{flag}|")
    write_text(dest/"时间线.md","\n".join(lines)+"\n")
    write_json(dest/"复盘.json",data)


def analyze(path,folder,names,status,stop):
    dest=archive(path,folder,names)
    record=dest/"复盘.json"
    if record.is_file():
        return dest,json.loads(record.read_text(encoding="utf8"))
    events=scan(path,folder,names,status,stop)
    status("正在与基准模拟比较开局")
    data=dict(video=str(path.resolve()),date=folder.name,teams=list(names),events=events,
              comparison=compare(folder,names,events,stop))
    if stop():
        raise InterruptedError
    save(dest,data)
    return dest,data


def suggested_day(path,days):
    match=re.search(r"(?<!\d)(1[0-2]|0[1-9])[-.]?([0-3]\d)(?!\d)",path.stem)
    if match:
        return next((d for d in days if d.endswith("-".join(match.groups()))),None)
