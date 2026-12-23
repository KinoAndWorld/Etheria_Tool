from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

from p3.controls import Controlled
from p3.study import OBSERVED_AI, Rules, setup


class Probe(Controlled):
    chance = .45
    split = False

    def hit_probability(self, source, target, chance, proc_cap):
        # Isolate Nahor S3. Marginal probability only, keep the same RNG stream.
        if self.split and source.name == "拿鹤" and self.freeze_roll:
            return chance * super().hit_probability(source, target, 1, proc_cap)
        return super().hit_probability(source, target, chance, proc_cap)

    freeze_roll = False

    def apply_effect(self, actor, target, effect, primary):
        previous = self.freeze_roll
        self.freeze_roll = actor.name == "拿鹤" and effect.kind == "freeze" and effect.chance == self.chance
        try:
            return super().apply_effect(actor, target, effect, primary)
        finally:
            self.freeze_roll = previous

    def cast_skill(self, actor, slot):
        skill = super().cast_skill(actor, slot)
        if actor.name != "拿鹤" or slot != 2:
            return skill
        return replace(skill, effects=tuple(replace(e, chance=self.chance) if e.kind == "freeze" else e
                                            for e in skill.effects))


def trial(job):
    chance, mode, policy = job
    blue, red, start, expected = setup("rcs")
    wins = order = joint = freeze = 0
    for seed in range(start,start+500):
        b = Probe(blue, red, seed, OBSERVED_AI, rules=Rules("fixed" if policy=="指定" else policy),
                  force="米娅" if policy=="指定" else None)
        b.chance, b.single, b.split = chance, mode == "末段", mode == "分离"
        wins += b.run(300)[0] == 0
        if b.casts[:5] == expected:
            order += 1
            if b.rosa == "米娅":
                joint += 1
                freeze += b.frozen == sorted(["月夜见","荼蘼","丹弗里","凌罗"])
    return f"|{policy}|{chance:.0%}|{mode}|{order}|{joint}|{freeze}|{wins}|"


if __name__ == "__main__":
    jobs = [(chance,mode,p) for p in ("fixed","mixed","指定","aoe","peers")
            for chance,mode in ((.5,"每段"),(.45,"每段"),(.45,"末段"),(.45,"分离"))]
    lines = ["# P4 美梦对 R.C.S", "",
             "每组 500 局，种子 2026121400 起，300 手上限。三个条件依次累加，最右列独立统计全部胜场。",
             "fixed 为基准，mixed 为群攻随机主目标与单攻同克制随机，指定仅固定荼蘼首次群攻主目标为米娅。", "",
             "aoe 只随机群攻主目标，peers 只在同克制优先级间随机。分离试验只改拿鹤 S3 冰冻，每段按基础概率乘以一次满基础概率的命中率计算，仍只抽一次随机数。", "",
             "|选敌|基础冰冻|判定|前五手相同|再匹配米娅|再匹配冻结分布|美梦胜|",
             "|---|---|---|---|---|---|---|"]
    with ProcessPoolExecutor(max_workers=4) as pool:
        lines.extend(pool.map(trial,jobs))
    lines += ["", "按[国服满级公告](https://www.taptap.cn/moment/719291965606201620)采用 45%。每段独立判定仍为假设。仅末段判定会改变随机数消耗，指定目标的试验不可作为预测。"]
    Path(__file__).with_name("复盘.md").write_text("\n".join(lines)+"\n", encoding="utf8")
