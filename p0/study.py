"""Replay experiments. Only writes into p0/results, never into prediction history."""
import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import partial
from hashlib import sha256
from pathlib import Path
from statistics import mean

from battle_sim import OBSERVED_AI, ROOT, evaluate, load_roster
from .engine import ExperimentalBattle, Rules

OUT = Path(__file__).parent / "results"
# Explicit side on every action, including both Danverys. Follow-ups do not take a turn.
CASES = {
    "street": (14, "踯躅街", "美梦俱乐部", 1, "1丹弗里3 0维罗妮卡3 1月夜见3 1荼蘼3 0克索司3 1丹弗里2 0维罗妮卡2 1月夜见2",
               "闪萝", [2788, 2894, 2892], [2106, 2124, 1985]),
    "rcs": (14, "美梦俱乐部", "R.C.S", 0, "0月夜见3 0荼蘼3 1米娅2 0丹弗里3 1拿鹤3",
            "米娅", [787, 755, 760], []),
    "bank": (14, "海德拉银行", "美梦俱乐部", 0, "0海因里希3 1丹弗里3 1月夜见3 1荼蘼3 1凌罗3 0多琪3 0丹弗里3 1月夜见2",
             "多琪", [1036, 1072, 1044], [1187, 1309, 1200]),
    "school": (13, "DOKI娱乐", "十三区高校", 1, "1逆翎3 0艾莉尔3 1拂秋3 0魁洛3 1博尔涅3",
               None, [], []),
}


class Audit(ExperimentalBattle):
    def __init__(self, *args, force=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.force = force
        self.actions = []
        self.rosa_target = None
        self.hits = []
        self.critical = []
        self.snapshot = {}
        self.first_death = None

    def log(self, message):
        if not self.first_death and message.endswith(" 倒下"):
            self.first_death = message.split()[0]
        super().log(message)

    def rank_targets(self, actor, choices, ignore, prefer_bomb):
        if actor.name == "荼蘼" and self.aoe and not self.rosa_target and self.force:
            match = next((x for x in choices if x.name == self.force), None)
            if match:
                return match
        return super().rank_targets(actor, choices, ignore, prefer_bomb)

    def cast(self, actor, slot, primary=None, reactive=False):
        if not reactive:
            self.actions.append(f"{actor.side}{actor.name}{slot+1}")
        result = super().cast(actor, slot, primary, reactive)
        if actor.name == "荼蘼" and slot == 2 and result and not self.rosa_target:
            self.rosa_target = result.name
            self.rosa_turn = self.index
        return result

    def damage_hit(self, source, target, *args, **kwargs):
        inspect = source.name == "荼蘼" and self.reaction and self.index == getattr(self, "rosa_turn", -1)
        if inspect and not self.hits:
            self.snapshot = dict(atk=source.stat("atk"), defense=target.stat("def"),
                                 buffs=source.buffs(), target_buffs=target.buffs(),
                                 blocked="block" in source.status, mia=self.mia_reduction(target))
        result = super().damage_hit(source, target, *args, **kwargs)
        if inspect:
            self.critical.append(result[0])
        return result

    def lose_hp(self, source, target, amount, **kwargs):
        if (source.name == "荼蘼" and self.reaction and target.name == self.rosa_target
                and self.index == getattr(self, "rosa_turn", -1)):
            self.hits.append(amount)
        return super().lose_hp(source, target, amount, **kwargs)


def trial(job):
    key, policy, runs = job
    day, blue, red, winner, order, target, direct, bonus = CASES[key]
    teams = load_roster(ROOT / f"fixtures/roster-2026-12-{day}.md")
    expected = order.split()
    control = policy.startswith("damage-")
    rules = Rules("fixed", policy[7:]) if control else Rules("mixed" if policy == "tactical" else policy)
    scenario = replace(OBSERVED_AI, policy="tactical") if policy == "tactical" else OBSERVED_AI
    prefix, targets, deaths, divergences = Counter(), Counter(), Counter(), Counter()
    limit = expected.index("1荼蘼3" if red == "美梦俱乐部" else "0荼蘼3")+1 if control else 300
    wins = draws = joint = 0
    samples = []
    for seed in range(2026120000 + day * 100, 2026120000 + day * 100 + runs):
        b = Audit(teams[blue], teams[red], seed, scenario, rules=rules, force=target if control else None)
        end, _ = b.run(limit)
        length = 0
        for a, e in zip(b.actions, expected):
            if a != e:
                break
            length += 1
        if not control:
            prefix[length] += 1
            if length < len(expected):
                actual = b.actions[length] if length < len(b.actions) else "结束"
                divergences[f"{length+1} {expected[length]} → {actual}"] += 1
            targets[b.rosa_target or "无"] += 1
            deaths[b.first_death or "无"] += 1
            wins += end == winner
            draws += end is None
            joint += length == len(expected) and b.rosa_target == target
        elif (length == limit and b.rosa_target == target and b.critical == [True]*3
              and len(b.hits) == 6 and b.snapshot["blocked"] == (key == "bank")):
            samples.append(dict(seed=seed, direct=b.hits[::2], bonus=b.hits[1::2], **b.snapshot))
    if not control:
        return dict(matches=prefix[len(expected)], joint=joint, prefix=dict(prefix), targets=dict(targets),
                    divergence=dict(divergences.most_common()),
                    first_death=dict(deaths), winner_hits=wins, unresolved=draws)
    result = {"n": len(samples), "samples": samples}
    if samples:
        for group, observed in (("direct", direct), ("bonus", bonus)):
            values = [sum(s[group]) for s in samples]
            result[group] = dict(observed=observed, mean=mean(values), minimum=min(values), maximum=max(values),
                                 error=mean(values)/sum(observed)-1 if observed else None)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=500)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--bracket", type=Path, help="Optional roster.md for a separate experimental bracket")
    parser.add_argument("--seed", type=int, default=2026121400, help="Bracket seed only")
    args = parser.parse_args()
    if min(args.runs, args.workers) < 1:
        parser.error("runs and workers must be positive")
    OUT.mkdir(exist_ok=True)
    def save(name, data):
        (OUT/name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    if args.bracket:
        result = evaluate(load_roster(args.bracket), replace(OBSERVED_AI, name="P0 同克制随机"),
                          args.runs, args.seed, 300, battle_class=partial(ExperimentalBattle, rules=Rules()),
                          include_samples=True, include_tiebreak=False)
        save("bracket.json", dict(seed=args.seed, roster=str(args.bracket), result=result))
        return
    jobs = [(k, p, args.runs) for k in CASES for p in ("fixed", "peers", "aoe", "random", "mixed", "tactical")]
    jobs += [(k, "damage-"+p, args.runs) for k in ("bank", "street", "rcs")
             for p in (("team", "self", "each", "off") if k == "rcs" else ("team",))]
    results = {k: {} for k in CASES}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for (k, p, _), row in zip(jobs, pool.map(trial, jobs)):
            results[k][p] = row
            print(k, p, row.get("matches"), row.get("joint"), row.get("winner_hits"), row.get("n"),
                  row.get("direct", {}).get("mean"), flush=True)
    files = ["battle_sim.py", "battle_data.py", "p0/engine.py", "p0/study.py",
             "fixtures/roster-2026-12-13.md", "fixtures/roster-2026-12-14.md"]
    save(f"study-{args.runs}.json", dict(runs=args.runs, cases=CASES, results=results,
         hashes={f: sha256((ROOT/f).read_bytes()).hexdigest() for f in files}))


if __name__ == "__main__":
    main()
