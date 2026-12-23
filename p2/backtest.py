"""Compare the same simulation budget on confirmed matches only."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean

from battle_sim import OBSERVED_AI, load_roster
from .models import PROFILES

ROOT = Path(__file__).resolve().parents[1]
# Winner indices in roster order, Q1..4, S1..2, optional final.
RESULTS = {"11-22": [0, 3, 4, 7, 0, 4], "11-24": [0, 2, 5, 6, 0, 6, 6],
           "12-14": [1, 2, 5, 7, 2, 5, 2]}


def measure(job):
    day, a, b, winner = job
    path = ROOT / f"fixtures/roster-2026-{day}.md"
    teams = load_roster(path)
    names = list(teams)
    first, second = names[a], names[b]
    seed = int("2026" + day.replace("-", "")) * 100
    outcomes = []
    for i, model in enumerate(PROFILES.values()):
        outcomes.append([model(teams[first], teams[second], seed + j, OBSERVED_AI).run(300)[0]
                         for j in (range(500) if not i else range(i*125, (i+1)*125))])
    combined = outcomes[0][:125] + sum(outcomes[1:], [])
    def score(sample):
        return sample.count(int(b == winner))/500, sample.count(None)/500
    return day, first, second, names[winner], score(outcomes[0]), score(combined)


def main():
    jobs = []
    for day, winners in RESULTS.items():
        sides = list(range(8)) + winners[:6]
        for i, winner in enumerate(winners):
            a, b = sides[2*i:2*i+2]
            assert winner in (a, b)
            jobs.append((day, a, b, winner))
    with ProcessPoolExecutor(max_workers=5) as pool:
        rows = list(pool.map(measure, jobs))
    lines = ["# P2 已知赛果回测", "", "每场各 500 局，按实际对阵单独模拟。概率列为实际胜者的模拟胜率。", "",
             "|日期|对阵|胜者|基准|多模型|基准未决|多模型未决|", "|---|---|---|---|---|---|---|"]
    for day, a, b, winner, (p,u), (q,v) in rows:
        lines.append(f"|{day}|{a} vs {b}|{winner}|{p:.1%}|{q:.1%}|{u:.1%}|{v:.1%}|")
    lines += ["", "Brier 越低越好。未决局保留，按实际胜者事件计算平方误差。高估失误指败方模拟胜率至少 90%。",
              "11 月使用当前引擎回算旧阵容，12 月 14 日参与过机制分析，均不能作为独立验证。", "",
              "|日期|方案|命中|Brier|高估失误|", "|---|---|---|---|---|"]
    for day in [*RESULTS, "合计"]:
        for col, label in [(4, "基准"), (5, "多模型")]:
            stats = [r[col] for r in rows if day in (r[0], "合计")]
            hits = sum(2*p+u > 1 for p,u in stats)
            loss = mean((1-p)**2 for p,u in stats)
            errors = sum(p+u <= .10000001 for p,u in stats)
            lines.append(f"|{day}|{label}|{hits}/{len(stats)}|{loss:.4f}|{errors}|")
    Path(__file__).with_name("回测.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
