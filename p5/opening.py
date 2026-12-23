"""Exact two-hit probability at one replay-compatible pre-cast snapshot."""
from collections import Counter
from math import prod
from pathlib import Path

from battle_sim import effect_probability
from p3.controls import Controlled
from .study import MODELS, OBSERVED_AI, Rules, roster


def frozen(acc, res, model, down, freeze):
    # Carry the unfrozen mass forward. RES- from hit one also affects hit two.
    alive = {False: 1.0}
    for _ in range(2):
        next_mass = Counter()
        for lowered, mass in alive.items():
            p = 1 if lowered else effect_probability(down, acc, res, model=model)
            for new, weight in ((False, 1-p), (True, p)):
                proc = effect_probability(freeze, acc, res - .40 * new, model=model)
                next_mass[new] += mass * weight * (1-proc)
        alive = next_mass
    return 1 - sum(alive.values())


class Snapshot(Controlled):
    stats = None

    def cast(self, actor, slot, primary=None, reactive=False):
        if (not reactive and actor.name == "拿鹤" and slot == 2 and self.rosa == "米娅"
                and self.casts == "0月夜见3 0荼蘼3 1米娅2 0丹弗里3".split()):
            targets = self.team(actor, enemy=True)
            assert len(targets)==4 and all(
                not self.effect_gate(actor,t,False,False) and not {"res_down","void"} & t.status.keys()
                and not self.support(t,"欧里亚斯") for t in targets)
            self.stats = {t.name:self.accuracy_stats(actor,t) for t in targets}
            self.effects = {e.kind:e.chance for e in self.cast_skill(actor,slot).effects}
        return super().cast(actor,slot,primary,reactive)


def calculate():
    teams = roster("12-14")
    b = Snapshot(teams["美梦俱乐部"],teams["R.C.S"],2026121402,OBSERVED_AI,rules=Rules("fixed"),force="米娅")
    b.run(5)
    assert b.stats and b.frozen is not None
    lines = ["# 拿鹤 S3 冰冻分布", "",
             "种子 2026121402。指定荼蘼首轮群攻选择米娅，提取模拟第五手拿鹤出手前面板，各模型使用同一快照。",
             "保持其他状态不变，每段先判降抵抗，再判冰冻。计入首段降抵抗延续到第二段，假设四人存活且判定独立。", "",
             "|目标|有效命中|抵抗|"+"|".join(MODELS.values())+"|", "|---|---|---|---|---|---|---|"]
    results = {}
    for name,(a,r) in b.stats.items():
        values = [frozen(a,r,m,b.effects["res_down"],b.effects["freeze"]) for m in MODELS]
        results[name] = values
        lines.append(f"|{name}|{a:.0%}|{r:.0%}|"+"|".join(f"{p:.3%}" for p in values)+"|")
    exact = [prod(v[i] for name,v in results.items()) for i in range(len(MODELS))]
    lines.append("|四人均冻|—|—|"+"|".join(f"{p:.3%}" for p in exact)+"|")
    lines.append("|重复 60 次均未复现|—|—|"+"|".join(f"{(1-p)**60:.2%}" for p in exact)+"|")
    lines += ["", "表内角色行表示至少中一次冰冻。末行是假设独立重复同一快照，实际不同种子的状态可能不同。该快照来自模拟，不能用一次录像倒推游戏公式。"]
    return "\n".join(lines)+"\n"


if __name__ == "__main__":
    Path(__file__).with_name("冻结概率.md").write_text(calculate(),encoding="utf8")
