from dataclasses import dataclass
from math import ceil, isfinite

from p0.engine import ExperimentalBattle


@dataclass(frozen=True)
class Timing:
    tick: float = 0
    reset_interceptor: bool = False
    speed_first: bool = False
    split_resist: bool = False

    def __post_init__(self):
        if not isfinite(self.tick) or self.tick < 0:
            raise ValueError("tick must be finite and nonnegative")


def label(unit):
    return ("蓝·" if unit.side == 0 else "红·") + unit.name


class TimelineBattle(ExperimentalBattle):
    def __init__(self, *args, timing=Timing(), record=False, **kwargs):
        self.timing = timing
        self.timeline = [] if record else None
        self.clock = 0.0
        self.effect_name = None
        self.active = None
        super().__init__(*args, **kwargs)

    def note(self, kind, **details):
        if self.timeline is not None:
            self.timeline.append(dict(turn=self.index, time=self.clock, event=kind, **details))

    def next_ready(self, alive):
        speeds = {u: u.stat("spd") for u in alive}
        delta = min(max(0, 1-u.meter) / speeds[u] for u in alive)
        tick = self.timing.tick
        if tick and delta:
            delta = max(1, ceil(delta/tick - 1e-10)) * tick
        self.clock += delta
        for u in alive:
            u.meter += speeds[u] * delta
        ready = [u for u in alive if u.meter > 1-1e-9]

        def priority(u):
            meter = round(u.meter, 9)
            order = (speeds[u], meter) if self.timing.speed_first else (meter, speeds[u])
            return (*order, self.random.random())

        winner = max(ready, key=priority)
        if self.timeline is not None:
            self.note("排队", delta=delta, selected=label(winner), units={
                label(u): dict(meter=u.meter, speed=speeds[u], hp=u.hp,
                               status=list(u.status)) for u in alive})
        return winner

    def intercept_turn(self, actor):
        chosen = super().intercept_turn(actor)
        if chosen is not actor:
            before = chosen.meter
            if self.timing.reset_interceptor:
                chosen.meter = 0
            self.note("夺取", skipped=label(actor), actor=label(chosen), before=before, after=chosen.meter)
        return chosen

    def next_actor(self, alive, extra):
        self.active = super().next_actor(alive, extra)
        self.note("行动", actor=label(self.active), extra=bool(extra and extra.live))
        return self.active

    def meter(self, unit, value, mirror=True):
        old = unit.meter
        result = super().meter(unit, value, mirror)
        if self.timeline is not None:
            self.note("进度", target=label(unit), requested=value, before=old, after=unit.meter,
                      source=label(self.active) if self.active else None,
                      reason=self.effect_name if mirror else "镜棺")
        return result

    def apply_effect(self, actor, target, effect, primary):
        previous = self.effect_name
        self.effect_name = effect.kind
        try:
            return super().apply_effect(actor, target, effect, primary)
        finally:
            self.effect_name = previous

    def hit_probability(self, source, target, chance, proc_cap):
        if self.timing.split_resist:
            # Separate 10% floor as a sensitivity test, not an extra roll after an existing cap.
            return min(proc_cap, .90 * super().hit_probability(source, target, chance, 1.0))
        return super().hit_probability(source, target, chance, proc_cap)

    def effect_result(self, source, target, chance, dispelling, reason, probability=None, roll=None,
                      cap=None, void_roll=None, oryes_roll=None):
        blocked = super().effect_result(source, target, chance, dispelling, reason, probability, roll,
                                        cap, void_roll, oryes_roll)
        if self.timeline is not None:
            acc, res = self.accuracy_stats(source, target)
            self.note("判定", source=label(source), target=label(target), effect=self.effect_name,
                      dispelling=dispelling, base=chance, reason=reason, initial_probability=probability,
                      initial_roll=roll, blocked=blocked, accuracy=acc, resistance=res,
                      cap=cap, void_roll=void_roll, oryes_roll=oryes_roll)
        return blocked

    def dispel(self, source, target, limit, steal=False):
        before = target.buffs()
        super().dispel(source, target, limit, steal)
        self.note("偷取增益" if steal else "驱散", source=label(source), target=label(target),
                  removed=[s for s in before if s not in target.status])

    def cleanse(self, target, limit):
        before = {s: target.power(s) for s in target.debuffs()}
        count = super().cleanse(target, limit)
        self.note("净化", target=label(target), count=count,
                  changed=[s for s in before if s not in target.status or before[s] != target.power(s)])
        return count

    def log(self, text):
        if self.timeline is not None:
            self.note("日志", message=text, active=label(self.active) if self.active else None)
        return super().log(text)
