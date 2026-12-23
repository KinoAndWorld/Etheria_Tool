"""Compare the four deployed profiles with labelled matches and isolated follow-ups."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
from pathlib import Path
from statistics import mean

from battle_sim import OBSERVED_AI
from p0.engine import Rules
from p0.study import Audit, CASES
from p1.study import setup
from p2.models import PROFILES

OUT = Path(__file__).parent


class Observe:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.casts = []
        self.rosa = None
        self.frozen = None

    def cast(self, actor, slot, primary=None, reactive=False):
        if not reactive:
            self.casts.append(f"{actor.side}{actor.name}{slot+1}")
        target = super().cast(actor, slot, primary, reactive)
        if not reactive and slot == 2 and target:
            if actor.name == "荼蘼" and self.rosa is None:
                self.rosa = target.name
            if actor.name == "拿鹤" and self.frozen is None:
                self.frozen = sorted(u.name for u in self.team(actor, enemy=True) if "freeze" in u.status)
        return target


def measure(job):
    case, index = job
    blue, red, start, expected = setup(case)
    winner, _, target = CASES[case][3:6]
    name, factory = list(PROFILES.items())[index]
    base, options = (factory.func, factory.keywords) if isinstance(factory, partial) else (factory, {})
    model = type("Probe", (Observe, base), {})
    counts, errors = Counter(), Counter()
    for seed in range(start+125*index, start+125*(index+1)):
        battle = model(blue, red, seed, OBSERVED_AI, **options)
        outcome, _ = battle.run(300)
        counts["win"] += outcome == winner
        counts["unresolved"] += outcome is None
        for i, action in enumerate(expected):
            actual = battle.casts[i] if i < len(battle.casts) else "结束"
            if action != actual:
                errors[f"第{i+1}手 {action} → {actual}"] += 1
                break
        else:
            counts["order"] += 1
            if battle.rosa == target:
                counts["joint"] += 1
                if case == "rcs" and battle.frozen == sorted(["月夜见","荼蘼","丹弗里","凌罗"]):
                    counts["freeze"] += 1
    return dict(case=case, model=name, counts=dict(counts), errors=dict(errors.most_common()))


def damage(case, mia):
    blue, red, start, expected = setup(case)
    target, direct, bonus = CASES[case][5:]
    limit = next(i+1 for i, action in enumerate(expected) if action.endswith("荼蘼3"))
    hits = []
    sample = None
    for seed in range(start, start+500):
        b = Audit(blue, red, seed, OBSERVED_AI, rules=Rules("fixed", mia), force=target)
        b.damage_events = []
        b.run(limit)
        if (b.actions != expected[:limit] or b.critical != [True]*3 or len(b.hits) != 6
                or b.snapshot["blocked"] != (case == "bank")):
            continue
        hits.append(b.hits)
        if sample is None:
            sample = dict(seed=seed, state=b.snapshot, events=[e for e in b.damage_events
                          if e["source"].endswith("·荼蘼") and e["target"].endswith("·"+target)][-6:])
    return dict(target=target, mia=mia, size=len(hits), observed=sum(direct),
                model=mean(sum(h[::2]) for h in hits), white=sum(bonus) if bonus else 916,
                extra=mean(sum(h[1::2]) if bonus else h[1] for h in hits), sample=sample)


def main():
    with ProcessPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(measure, [(case,i) for case in ("street","rcs","bank") for i in range(4)]))
    dmg = [damage(case, "team") for case in ("street", "rcs", "bank")] + [damage("rcs", "self")]
    (OUT/"study.json").write_text(json.dumps(dict(rows=rows, damage=dmg), ensure_ascii=False, indent=2), encoding="utf8")
    lines = ["# 12 月 14 日开局与伤害核验", "",
             "沿用 P2 的四段独立种子，各 125 局。按实战对阵单独运行，不指定目标。前缀只比较主动施法，0 为蓝方，1 为红方。", "",
             "|对局|模型|实际胜方赢|顺序一致|顺序及荼蘼主目标一致|再符合冻结分布|最常见首次分歧|",
             "|---|---|---|---|---|---|---|"]
    for r in rows:
        k = r["case"]
        c = Counter(r["counts"])
        error = next(iter(r["errors"]), "无")
        freeze = c["freeze"] if k == "rcs" else "—"
        lines.append(f"|{CASES[k][1]} vs {CASES[k][2]}|{r['model']}|{c['win']}|{c['order']}|{c['joint']}|{freeze}|{error} ({r['errors'].get(error,0)})|")
    lines += ["", "踯躅街和银行比前 8 手，R.C.S 比前 5 手及拿鹤 S3 后四人均冻结。", "",
              "## 单独指定荼蘼目标的追击试验", "",
              "每组 500 次开局，筛选主动顺序至荼蘼 S3 一致、三段追击均暴击且禁增益状态相符的样本。红字比较三段入盾前合计，白字推定为启示录，米娅只比单段。", "",
              "|目标|米娅减伤计数|合格局|实战红字|模拟红字|偏差|实战白字|模拟白字|",
              "|---|---|---|---|---|---|---|---|"]
    for d in dmg:
        policy = ("全队" if d["mia"]=="team" else "仅自身（试验）") if d["target"]=="米娅" else "—"
        lines.append(f"|{d['target']}|{policy}|{d['size']}|{d['observed']}|{d['model']:.0f}|{d['model']/d['observed']-1:+.1%}|{d['white']}|{d['extra']:.0f}|")
    lines += ["", "只按自身计数尚未写入默认规则。每个目标仅有一组实战跳字，不能按合格模拟局数推定可信度。详见 [逐段样本](study.json)。"]
    (OUT/"复盘.md").write_text("\n".join(lines)+"\n", encoding="utf8")


if __name__ == "__main__":
    main()
