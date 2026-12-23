"""Conditional diagnostics only. Never imported by prediction code."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

from .study import Audit, OBSERVED_AI, OUT, Observe, Rules, setup


class Controlled(Observe, Audit):
    single = False

    def cast_skill(self, actor, slot):
        skill = super().cast_skill(actor, slot)
        if not self.single or actor.name != "拿鹤" or slot != 2:
            return skill
        effects = tuple(replace(e, when="last") if e.kind == "freeze" else e for e in skill.effects)
        return replace(skill, effects=effects)


def trial(job):
    mia, single = job
    blue, red, start, order = setup("rcs")
    c = Counter()
    for seed in range(start, start+500):
        b = Controlled(blue, red, seed, OBSERVED_AI, rules=Rules("fixed", mia), force="米娅")
        b.single = single
        result, _ = b.run(300)
        c["wins"] += result == 0
        if b.casts[:5] == order and b.rosa == "米娅":
            c["prefix"] += 1
            c["ling"] += "凌罗" not in b.frozen
            c["exact"] += b.frozen == sorted(["月夜见","荼蘼","丹弗里","凌罗"])
            c["joint"] += result == 0
    return f"|{'自身' if mia=='self' else '全队'}|{'末段' if single else '每段'}|{c['prefix']}|{c['ling']}|{c['exact']}|{c['joint']}|{c['wins']}|"


if __name__ == "__main__":
    lines = ["# 美梦对 R.C.S 条件试验", "",
             "每行 500 局。只指定荼蘼首次群攻主目标为米娅，其余沿用基准选敌。前五手一致的局中统计凌罗未冻、四人均冻、美梦胜三列。末段试验仅修改拿鹤 S3 冻结次数，降防和降抵抗仍按每段。", "",
             "|米娅减伤计数|冻结判定|前五手一致|凌罗未冻|四人均冻|前五手一致且胜|全部美梦胜|",
             "|---|---|---|---|---|---|---|"]
    with ProcessPoolExecutor(max_workers=4) as pool:
        lines.extend(pool.map(trial, [(mia,single) for mia in ("team","self") for single in (False, True)]))
    lines += ["", "这是指定主目标的机制敏感性试验，不能当作预测胜率。改变判定次数会移动后续随机数序列。"]
    (OUT/"控制试验.md").write_text("\n".join(lines)+"\n", encoding="utf8")
