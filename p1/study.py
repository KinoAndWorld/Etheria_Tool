"""Compare timing hypotheses on recorded openings without writing prediction history."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path

from battle_sim import ROOT, OBSERVED_AI, load_roster
from p0.study import Audit, CASES
from p0.engine import Rules
from .engine import TimelineBattle, Timing

OUT = Path(__file__).parent / "results"
PROFILES = {
    "continuous": Timing(),
    "reset": Timing(reset_interceptor=True),
    "tick": Timing(.001),
    "both": Timing(.001, True),
    "fine": Timing(.0005, True),
    "coarse": Timing(.00125, True),
    "speed": Timing(.001, True, True),
    "split": Timing(.001, True, split_resist=True),
    "additive": Timing(.001, True),
}


class Replay(TimelineBattle, Audit):
    """Only the labelled conditional probe may prescribe targets."""
    pin = False
    kethos_target = None

    def cast(self, actor, slot, primary=None, reactive=False):
        target = super().cast(actor, slot, primary, reactive)
        if actor.name == "克索司" and slot == 2 and not reactive and target and not self.kethos_target:
            self.kethos_target = target.name
        return target

    def rank_targets(self, actor, choices, ignore, prefer_bomb):
        if self.pin:
            wanted = {(4, "荼蘼"): "闪萝", (5, "克索司"): "月夜见"}.get((self.index, actor.name))
            for target in choices:
                if target.name == wanted:
                    return target
        return super().rank_targets(actor, choices, ignore, prefer_bomb)


def setup(case):
    if case == "nov":
        teams = load_roster(ROOT/"fixtures/roster-2026-11-21.md")
        order = "1拂秋3 1桑提克3 1桑提克2 0维罗妮卡1 1光狩谛听3 1月夜见3 0芙蕾雅1 1桑提克3"
        return teams["DOKI娱乐"], teams["踯躅街"], 2026112100, order.split()
    day, blue, red, _, order, *_ = CASES["street" if case == "pinned" else case]
    teams = load_roster(ROOT/f"fixtures/roster-2026-12-{day}.md")
    return teams[blue], teams[red], 2026120000 + day*100, order.split()


def simulate(config, case, profile, seed, record=False):
    blue, red, _, order = config
    scenario = replace(OBSERVED_AI, resistance="subtractive") if profile == "additive" else OBSERVED_AI
    battle = Replay(blue, red, seed, scenario, timing=PROFILES[profile], record=record,
                    rules=Rules("fixed" if case == "pinned" else "mixed"))
    battle.pin = case == "pinned"
    battle.run(len(order)+4)
    return battle


def trial(job):
    case, profile, runs = job
    config = setup(case)
    _, _, start, order = config
    prefix, divergence, targets = Counter(), Counter(), Counter()
    best = joint = -1
    joint_count = 0
    for seed in range(start, start+runs):
        b = simulate(config, case, profile, seed)
        n = 0
        for e, a in zip(order, b.actions):
            if a != e:
                break
            n += 1
        if n < len(order):
            divergence[f"{n+1} {b.actions[n] if n < len(b.actions) else '结束'}"] += 1
        if n > best:
            best, example = n, seed
        prefix[n] += 1
        if case in ("street", "pinned") and n >= 5:
            targets[b.rosa_target] += 1
            if n == len(order) and b.rosa_target == "闪萝" and b.kethos_target == "月夜见":
                joint_count += 1
                if joint < 0:
                    joint = seed
    return dict(matches=prefix[len(order)], longest=best, seed=example, prefix=prefix,
                joint=joint_count if case in ("street", "pinned") else None,
                joint_seed=joint if joint >= 0 else None, targets_after_five=targets,
                divergence=dict(divergence.most_common()))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=500)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if min(args.runs, args.workers) < 1:
        parser.error("runs and workers must be positive")
    cases = ["pinned", *CASES, "nov"]
    jobs = [(case, profile, args.runs) for case in cases for profile in PROFILES]
    rows = {case: {} for case in cases}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for (case, profile, _), row in zip(jobs, pool.map(trial, jobs)):
            rows[case][profile] = row
    out = OUT / str(args.runs)
    out.mkdir(parents=True, exist_ok=True)
    def save(name, data):
        (out/name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    files = ["battle_sim.py", "battle_data.py", "p0/engine.py", "p0/study.py", "p1/engine.py",
             "p1/study.py", "fixtures/roster-2026-11-21.md", "fixtures/roster-2026-12-13.md",
             "fixtures/roster-2026-12-14.md"]
    save("study.json", dict(runs=args.runs, results=rows, orders={c:setup(c)[3] for c in cases},
         timing={k:asdict(v) for k,v in PROFILES.items()},
         hashes={name:sha256((ROOT/name).read_bytes()).hexdigest() for name in files}))
    for case in cases:
        print(case, [rows[case][k]["matches"] for k in PROFILES])
        seed = rows[case]["both"]["joint_seed"] or rows[case]["both"]["seed"]
        for profile in ("continuous", "both"):
            b = simulate(setup(case), case, profile, seed, True)
            save(f"{case}-{profile}.json", dict(seed=seed, profile=profile, case=case,
                 actions=b.actions, timeline=b.timeline))


if __name__ == "__main__":
    main()
