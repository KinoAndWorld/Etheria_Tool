"""Average whole brackets. Conditional odds require posterior model weights."""
from collections import defaultdict
from statistics import mean

from battle_sim import OBSERVED_AI, evaluate
from .models import PROFILES


def combine(parts):
    def matches(group):
        pairs = defaultdict(list)
        for model, result in parts.items():
            for match in group(result):
                weight = match.get("meeting_probability", 1)
                if weight > 0:
                    pairs[match["first"], match["second"]].append(
                        (model, weight, match, result["runs_per_pair"]))
        for (a, b), entries in pairs.items():
            total = sum(w for _, w, _, _ in entries)
            def rate(key):
                return sum(w * (m[key] / n) for _, w, m, n in entries) / total
            left, right = rate("first_wins"), rate("second_wins")
            side = "first_wins" if left >= right else "second_wins"
            other = "second_wins" if left >= right else "first_wins"
            rates = {name: m[side]/n for name, _, m, n in entries}
            row = dict(first=a, second=b, first_rate=left, second_rate=right,
                       unresolved_rate=rate("unresolved"), meeting_probability=total/len(parts),
                       model_rates=rates, sample_count=sum(n for _, _, _, n in entries),
                       disagreement=any(m[side] < m[other] for _, _, m, _ in entries))
            if abs(left-right) > 1e-12:
                candidates = [(abs(rates[name]-max(left, right)), -w, name, m["representative"])
                              for name, w, m, _ in entries if m[side] > m[other] and m.get("representative")]
                if candidates:
                    _, _, name, sample = min(candidates)
                    row["representative"] = dict(sample, model=name)
            yield row

    def standings(key):
        teams = dict.fromkeys(t for result in parts.values() for t in result[key])
        return {t: mean(r[key].get(t, 0) for r in parts.values()) for t in teams}

    return dict(scenario="P2", runs_per_pair=sum(r["runs_per_pair"] for r in parts.values()),
                first_round=list(matches(lambda r: r["first_round"])),
                semifinal_matchups={s: list(matches(lambda r: r["semifinal_matchups"][s]))
                                    for s in ("left", "right")},
                final_matchups=list(matches(lambda r: r["final_matchups"])),
                champions=standings("champions"), finalist_probabilities=standings("finalist_probabilities"),
                model_champions={name: r["champions"] for name, r in parts.items()},
                unresolved_bracket=mean(r["unresolved_bracket"] for r in parts.values()))


def simulate(teams, runs, seed, status, **options):
    size, extra = divmod(runs, len(PROFILES))
    if not size or extra:
        raise ValueError("多模型总局数须为 4 的正整数倍")
    parts = {}
    for i, (name, model) in enumerate(PROFILES.items()):
        def progress(count, first, second):
            status(f"多模型 {i+1}/{len(PROFILES)} · {name} · {count} 组 · {first} vs {second}")
        start = seed + i * size
        result = evaluate(teams, OBSERVED_AI, size, start, 300, battle_class=model,
                          progress=progress, include_samples=True, include_tiebreak=False, **options)
        parts[name] = dict(result, seed=start)
    return combine(parts), parts
