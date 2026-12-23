from functools import partial

from battle_sim import Battle
from p0.engine import ExperimentalBattle, Rules
from p1.engine import TimelineBattle, Timing


PROFILES = {
    "基准": Battle,
    "混合选敌": partial(ExperimentalBattle, rules=Rules("mixed")),
    "分步计时": partial(TimelineBattle, rules=Rules("fixed"), timing=Timing(.001, True)),
    "混合选敌与分步计时": partial(TimelineBattle, rules=Rules("mixed"), timing=Timing(.001, True)),
}
