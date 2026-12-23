"""Alternative AI and damage hypotheses on the production battle engine."""
from dataclasses import dataclass
from random import Random

from battle_sim import Battle, OBSERVED_AI, affinity


@dataclass(frozen=True)
class Rules:
    targets: str = "peers"
    mia: str = "team"

    def __post_init__(self):
        if self.targets not in ("fixed", "peers", "aoe", "random", "mixed"):
            raise ValueError(self.targets)
        if self.mia not in ("team", "self", "each", "off"):
            raise ValueError(self.mia)


class ExperimentalBattle(Battle):
    def __init__(self, first, second, seed, scenario=OBSERVED_AI, trace=False, *, rules=Rules()):
        self.rules = rules
        # Do not consume damage / control rolls just to break a targeting tie.
        self.selector = Random(f"target:{seed}")
        self.aoe = False
        super().__init__(first, second, seed, scenario, trace)

    def cast(self, actor, slot, primary=None, reactive=False):
        previous = self.aoe
        skill = actor.hero.skills[slot]
        self.aoe = bool(skill.hits and skill.scope == "all")
        try:
            return super().cast(actor, slot, primary, reactive)
        finally:
            self.aoe = previous

    def target_policy(self, ignore, prefer_bomb):
        kind = self.rules.targets
        if kind == "fixed" or kind == "aoe" and not self.aoe:
            return super().target_policy(ignore, prefer_bomb)
        if kind == "random" or kind == "mixed" and self.aoe or kind == "aoe":
            return "随机主目标"
        return "同克制优先级随机"

    def rank_targets(self, actor, choices, ignore, prefer_bomb):
        # Forced targets and invalid units have already been handled by choose_target.
        best = super().rank_targets(actor, choices, ignore, prefer_bomb)
        kind = self.rules.targets
        if kind == "fixed" or kind == "aoe" and not self.aoe:
            return best
        if kind in ("random", "aoe") or kind == "mixed" and self.aoe:
            pool = choices
        else:
            def priority(t):
                return affinity(actor.hero.affinity, t.hero.affinity), prefer_bomb and "bomb" in t.status
            pool = [t for t in choices if priority(t) == priority(best)]
        return self.selector.choice(pool) if len(pool) > 1 else pool[0]

    def mia_reduction(self, target):
        if self.rules.mia == "team":
            return super().mia_reduction(target)
        if self.rules.mia == "off":
            return 0
        if self.rules.mia == "self" and target.name != "米娅":
            return 0
        if self.support(target, "米娅"):
            return .10 * min(5, len(target.buffs()))
        return 0
