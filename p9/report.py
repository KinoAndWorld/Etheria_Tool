"""Refresh the local audit from executable contracts, code and paired simulations."""
import inspect
import json
from pathlib import Path

from battle_sim import ROOT, HEROES
from .probes import CHECKS, run

OUT=Path(__file__).parent
# Guide sections may describe an active skill, an intrinsic passive, or a named status.
LINKED=set("莉莉斯 玄骊 克洛斯 络薇 丹弗里 宁芙涅 伯诺瓦 彼安汀 柯洛罗 赫尔基德 皮耶娜 月夜见 多琪 梨梨 拿鹤".split())
CHANGES={
    "罗魍":"真正阵亡时清除自己的诛恶，保命时保留",
    "梨梨":"阵亡清理双生绑定，避免复活后继续拉条",
    "吉安克":"追击概率、增伤按开场生命档数固定，封血不再重算",
    "凌罗":"治疗前先判定净化，再检查禁疗",
    "逆翎":"逆羽改在实际挂上减益后检查，覆盖专用技能与被动，梦寐抵消时不叠",
    "桑提克":"同回合首次暴击按桑提克计数，多个队友不再各加一层",
    "艾罗安":"护卫转移不再偷取黄泉之花",
    "弥瑟亚":"击杀触发限定敌方",
}
FORGOT=set("夏妲 凌罗 赫妍 莉露摩卡 弥瑟亚 水生绫 米娅 赫同 贝兹比 奥萨尔 炼 吉安克 桑提克 莎朗 罗喉 夜离 千羽 柯卡尔迪 克索司".split())
QUESTIONS={
    "米娅":"图鉴倾向全队增益为本人减伤。录像单段口径有冲突，保留基准",
    "闪萝":"雷灵状态的特殊选敌例外与追击红字仍需核验",
    "光狩谛听":"小额格挡后的治疗基数仍未知",
    "赫妍":"击杀复活人数、生命基数与同次反击叠层",
    "逆翎":"额外逆羽独立抵抗、多来源同一技能计次仍待核",
    "维罗妮卡":"拉条次数按自身行动重置，实际重置边界待核",
    "奥萨尔":"智壳独立致命、队友最低留血、禁疗先后",
    "玄骊":"结界持续及玉符刷新边界",
    "桑提克":"追击是否视为独立回合仍需录像",
    "夏妲":"心火初始层和开场增益获取顺序",
    "柯卡尔迪":"遗忘期间行动计数是否继续、追加触发时机需录像",
    "克索司":"遗忘期间保留已攒凝血，解除后夺取的时机待核",
    "丹弗里":"偷条成功率上限、镜棺优先目标未实证",
    "艾莉尔":"S2/S3 冷却仍有假设",
    "拂秋":"附伤、分摊与月迷津的触发顺序",
    "罗喉":"忿火助战概率按用户提供的 60%，协战与控制同时出现待核",
    "赫尔基德":"帷幕破裂后蔑视能否持续至原定回合",
    "拿鹤":"各段减益是否独立随机",
    "席琳丝":"雨幕反伤的附加减益与同段致命顺序",
    "皮耶娜":"随机增益是否对全队共用一次抽选",
    "赫同":"遗忘对已形成的开场行刑式档位是否仅暂停",
    "博尔涅":"牧夜行仅对墨月开放智壳附伤，其他智壳缺样本",
    "缇亚马特":"分摊与护卫并存时的先后",
}


def main():
    if set(CHECKS)!=set(HEROES):
        raise ValueError("角色和测试清单不一致")
    refs=json.loads((ROOT/"p0/sources.json").read_text(encoding="utf8"))
    rows=[]
    for hero,model in HEROES.items():
        run(hero)
        label,fn=CHECKS[hero]
        changes=[CHANGES[hero]] if hero in CHANGES else []
        if hero in FORGOT:
            changes.append("补遗忘判定")
        notices=refs["headings"].get(hero,[])+refs["hotfix"].get(hero,[])
        versions=" ".join(f"[{i}]({refs['sources'][i-1]['url']})" for i in notices)
        group="被动槽" if any(s.passive for s in model.skills) else ("技能联动" if hero in LINKED else "内置效果")
        guide=f"https://www.prydwen.gg/etheria-restart/characters/{model.slug}"
        lineno=inspect.getsourcelines(fn)[1]
        rows.append(f"|[{hero}]({guide})|{group}|[{label}](probes.py#L{lineno})|{'。'.join(changes) or '沿用'}|{QUESTIONS.get(hero,'—')}|{versions or '—'}|")
    old,new=[json.loads((OUT/f"{key}.json").read_text(encoding="utf8")) for key in ("before","after")]
    def correct(sample):
        return sum(r["winner"]==(r["a"] if r["wins"]>r["losses"] else r["b"]) and r["wins"]!=r["losses"] for r in sample)
    n=sum(bool(r["winner"]) for r in old)
    lines=["# 角色被动与技能联动审计 · 2026-12-15","",
           f"模拟器收录 {len(rows)} 名角色，每人至少一项定向行为检查通过。{len(CHANGES.keys()|FORGOT)} 名角色涉及专用逻辑调整。对无独立被动槽的角色检查技能内被动、专属状态或关键联动。每行只验证列出的行为，未验证所有倍率、AI、控制及装备组合。",
           "", "## 依据与边界","",
           "角色链接指向本次读取的国际服图鉴。版本号链接沿用本地公告索引，1 至 7 为公测至 SS7，后续编号为热修。版本栏表示公告涉及该角色，未必调整该行的被动。国服有更新时优先国服数值。破折号表示没有单列记录。",
           "", "按[遗忘说明](https://www.prydwen.gg/etheria-restart/guides/buffs-debuffs)限制新触发，另参考[国服修复记录](https://www.taptap.cn/moment/797914391717610969)。既有增益不统一清空。持续属性和被动计数在遗忘期间如何处理仍有假设。罗魍按 SS5，梨梨按 SS4，吉安克按 SS6，逆翎按 SS7。凌罗与桑提克的触发时序按图鉴，尚无独立国服录像验证。",
           "", "## 同种子回算","",
           f"采用单一基准，原奥萨尔修正已在对照组内。每场各 125 局，300 手上限，已知结果命中 {correct(old)}/{n} → {correct(new)}/{n}。未决保留，比较双方胜场，平手不算命中。历史场次已用于开发，不能据此推断未来准确率。",
           "", "|日期|对阵|实战胜者|改前左胜|改后左胜|改后右胜|未决|","|---|---|---|---:|---:|---:|---:|"]
    for a,b in zip(old,new,strict=True):
        if any(a[k]!=b[k] for k in ("day","a","b","winner")):
            raise ValueError("对阵不匹配")
        lines.append(f"|{a['day']}|{a['a']} vs {a['b']}|{a['winner'] or '未纳入'}|{a['wins']}|{b['wins']}|{b['losses']}|{b['ties']}|")
    control,actual=json.loads((OUT/"sensitivity.json").read_text(encoding="utf8"))
    lines+=["",f"11 月 24 日 R.C.S 对美梦另做单因素检查。只放开柯卡尔迪的遗忘触发限制时，R.C.S 胜 {control['wins']} 局，追加 S2 共 {control['casts']} 次。启用限制后胜 {actual['wins']} 局，追加 S2 共 {actual['casts']} 次。该对局对遗忘非常敏感。",
            "", "另按 12 月 15 日 11:01 的单基准存档独立复核四场首轮，每场 500 局。双方胜场均与存档相同。美梦俱乐部 487 胜、协会 500 胜、DOKI娱乐 500 胜、十三区高校 385 胜。未覆盖原始存档。此条为当日记录，不随重跑更新。",
            "", "## 逐角色清单","", "|角色与图鉴|检查类型|通过的行为检查|本次处理|待核边界|公告|","|---|---|---|---|---|---|",*rows,
            "", "在项目根目录运行 `python -m unittest tests.test_p9` 检查行为。运行 `python -m p9.compare` 更新回算，再以 `python -m p9.report` 刷新本文。修改前结果固定在 before.json。"]
    (OUT/"全角色被动审计.md").write_text("\n".join(lines)+"\n",encoding="utf8")
    print(lines[2],lines[10])


if __name__=="__main__":
    main()
