"""Verify saved P1 studies and the pre-refactor production trace fingerprint."""
from hashlib import sha256
import json

from battle_sim import Battle, OBSERVED_AI, ROOT, load_roster
from .study import OUT


def main():
    study = json.loads((OUT/"500/study.json").read_text(encoding="utf8"))
    for name, expected in study["hashes"].items():
        if sha256((ROOT/name).read_bytes()).hexdigest() != expected:
            raise RuntimeError(f"{name} 已变更，请重跑 python -m p1.study")
    for case, rows in study["results"].items():
        for profile, data in rows.items():
            if sum(data["prefix"].values()) != study["runs"]:
                raise RuntimeError(f"{case}/{profile} 样本计数不一致")
    daily = ROOT/"fixtures/roster-2026-12-14.md"
    teams = load_roster(daily)
    digest = sha256()
    for i in range(75):
        for blue, red in [("海德拉银行", "美梦俱乐部"), ("美梦俱乐部", "R.C.S"), ("踯躅街", "美梦俱乐部")]:
            battle = Battle(teams[blue], teams[red], 2026121400+i, OBSERVED_AI, trace=True)
            digest.update(str((battle.run(300), battle.events)).encode())
    if digest.hexdigest() != "360d013c9fd8220e6ae6034683cb8cd5fbfa0a066d08e43328b17451fffb2b59":
        raise RuntimeError("默认模型与 12 月 14 日备份的 225 局逐手结果不同，请核对改动。")
    print("P1 输入指纹、样本总数及原基准 225 局逐手日志一致。")


if __name__ == "__main__":
    main()
