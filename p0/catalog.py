"""Build a searchable, local rule inventory and a change notice index."""
import json
from dataclasses import asdict
from pathlib import Path

from battle_sim import HEROES, MATRIX, ROOT, SHELLS, TIAMAT_FORM

HERE = Path(__file__).parent
NOTES = {
    "玄骊": "图鉴 S1 为 260% 防御，S3 正文两回合但满级三回合。保留三回合，助战目标待核。",
    "皮耶娜": "图鉴 S1 加冷却 45%，S3 两段 140%。免疫、无敌与技能延迟的结算顺序需实测。",
    "桑提克": "图鉴 S1、S2 为 240%，首次暴击累加爆伤，暴击吸血 20%。",
    "斐莫莉安": "图鉴 S1 为 240%，追索按累计损血 8% 计层，S3 按净化种类增加效果。",
    "孽女善雅": "图鉴 S1 为 230%，S2、S3 群攻 240%。先 S2 为 AI 假设。",
    "柯洛罗": "图鉴 S1 两段 130%，S2 三段 100%，S3 为 480%。",
    "莉露摩卡": "图鉴 S1 为 260%，S2 为 280%，S3 三段 200%。",
    "米娅": "SS3 彩佑受益对象有歧义，三种口径及关闭效果分别试算。",
    "闪萝": "12 月 9 日热修涉及闪灵选取。主目标及随机单体段过滤闪灵。",
    "拿鹤": "国服公测满级公告 S3 冰冻 45%，暂按每段独立判定。降防、降抵抗各 60%。",
    "夏妲": "12 月 11 日修正开场计数，未给出精确时序。模拟器初始一层，需实测开场增益计入顺序。",
    "荼蘼": "SS2 普攻增伤 20%，每回合一次。三场录像支持本人追击，群攻主目标仍不确定。",
    "光狩谛听": "SS6 开场麟佑两回合，按格挡量一半治疗。小额伤害的治疗基数待核。",
    "丹弗里": "S3 75% 基础概率，偷 25% 平分。判定是否独立及溢出排序待核。",
    "月夜见": "SS7 自身 50%，目标 100%。拉攻击最高队友是策略假设。",
    "克索司": "SS5 覆盖 SS4，S3 每段 20% 生命，末段偷条 50%。",
    "维罗妮卡": "SS4 受击拉条 60%，重置按自身回合还是全局行动仍待核。",
    "洞悉穿刺": "回合内前三段 25%、15%、5%，同回合追击不重置，群攻按目标为推断。",
    "奋进": "受击 10%，模型独立追击再触发，多段攻击一次。",
    "收割": "SS3 生命超过 50% 时无视 40% 防御，优先于国际图鉴 30%。",
    "沸腾打击": "SS6 每次累增 40%，封顶 80%。按目标计数源自复盘。",
    "浴血之躯": "回合累计超过最大生命 20% 的部分减伤 55%，追击共享。",
    "启示录": "12% 目标生命，180% 攻击上限。浴血、麟佑、PvP 系数由复盘推断。",
}


def build():
    refs = json.loads((HERE/"sources.json").read_text(encoding="utf8"))
    code = (ROOT/"battle_sim.py").read_text(encoding="utf8").splitlines()
    old = (ROOT/"fixtures/skill-audit-2026-11-25.md").read_text(encoding="utf8").splitlines()
    old_gear = {x.split("|")[1].strip(): x.split("|")[2].strip()
                for x in old if x.startswith("| ") and x.count("|") == 3}
    catalog = []
    for kind, names in (("角色", HEROES), ("智壳", SHELLS), ("矩阵", MATRIX)):
        for name in sorted(names):
            versions = refs["headings"].get(name, []) + refs["hotfix"].get(name, [])
            item = dict(name=name, kind=kind, notices=versions, note=NOTES.get(name, ""),
                        code=[i for i, line in enumerate(code, 1) if i > 41 and name in line],
                        prior=old_gear.get(name, ""))
            if kind == "角色":
                item["model"] = asdict(HEROES[name])
                item["guide"] = "characters/" + HEROES[name].slug
                if name == "缇亚马特":
                    item["form"] = asdict(TIAMAT_FORM)
            else:
                item["guide"] = "shells" if kind == "智壳" else "matrix-effects"
            catalog.append(item)
    return refs, catalog


if __name__ == "__main__":
    refs, catalog = build()
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    (out/"catalog.json").write_text(json.dumps(dict(sources=refs["sources"], items=catalog),
                                    ensure_ascii=False, indent=2), encoding="utf8")
    lines = ["# 国服改动索引与本地规则", "",
             "编号表示公告标题或热修中有对应条目，并不保证所有技能都已验证。无命中时沿用原库。旧装备说明仅供对照，优先看本轮备注。角色参数与特殊形态见 [JSON](catalog.json)。",
             "", *[f"{i}. [{s['name']}]({s['url']})" for i, s in enumerate(refs["sources"], 1)], "",
             "| 类别 | 图鉴 | 公告编号 | 规则或待核项 |", "|---|---|---|---|"]
    for item in catalog:
        guide = "https://www.prydwen.gg/etheria-restart/" + item["guide"]
        note = item["note"] or item["prior"] or "沿用技能库"
        nums = ", ".join(map(str, item["notices"])) or "—"
        lines.append(f"| {item['kind']} | [{item['name']}]({guide}) | {nums} | {note} |")
    (out/"catalog.md").write_text("\n".join(lines)+"\n", encoding="utf8")
