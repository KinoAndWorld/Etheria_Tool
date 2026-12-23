"""Replay opening comparisons. No hypothesis is installed in production by this module."""
from collections import Counter
from dataclasses import dataclass

from battle_sim import OBSERVED_AI, affinity
from p0.engine import Rules
from p1.engine import TimelineBattle, Timing, label


@dataclass(frozen=True)
class Profile:
    targets: str = "fixed"
    timing: Timing = Timing()
    meter_priority: bool = False
    mirror_slot: bool = False


BOTH = Timing(.001, True)
PROFILES = {
    "基准": Profile(),
    "同克制随机": Profile("peers"),
    "仅群攻随机": Profile("aoe"),
    "混合选敌": Profile("mixed"),
    "控条优先满条": Profile("mixed", meter_priority=True),
    "仅分步计时": Profile(timing=Timing(.001)),
    "仅夺取清条": Profile(timing=Timing(reset_interceptor=True)),
    "分步并清条": Profile(timing=BOTH),
    "混合＋分步": Profile("mixed", Timing(.001)),
    "混合＋清条": Profile("mixed", Timing(reset_interceptor=True)),
    "混合＋分步清条": Profile("mixed", BOTH),
    "镜棺对位＋混合": Profile("mixed",mirror_slot=True),
    "镜棺对位＋混合分步清条": Profile("mixed",BOTH,mirror_slot=True),
}


def action_name(action):
    if not action:
        return "未观察到主动施法"
    side,hero,slot = action
    return ("蓝·" if not side else "红·")+hero+" "+slot


class Opening(TimelineBattle):
    def __init__(self, blue, red, seed, profile, pins=None, record=False):
        self.actions = []
        self.targets = []
        self.observed = []
        self.last_cast = None
        self.pins = pins or {}
        self.profile = profile
        self.context = None
        self.queues = []
        self.queue = {}
        super().__init__(blue,red,seed,OBSERVED_AI,rules=Rules(profile.targets),
                         timing=profile.timing,record=record)

    def cast(self, actor, slot, primary=None, reactive=False):
        previous = self.context
        action = (actor.side, actor.name, f"S{slot+1}")
        self.context = None if reactive else (len(self.actions),action,slot)
        try:
            target = super().cast(actor,slot,primary,reactive)
            if not reactive:
                self.actions.append(action)
                self.targets.append(target.name if target and actor.hero.skills[slot].hits else None)
                self.last_cast = (self.index,actor)
                actual = self.targets[-1]
                if actor.name=="丹弗里" and slot==2:
                    actual = next((u.name for u in self.team(actor,enemy=True)
                                   if "casket" in u.status and u.status["casket"].source is actor),None)
                if actor.name=="荼蘼" and slot==2:
                    actual = None  # the visible follow-up, not just an AoE selection
                self.observed.append(actual)
                if self.timeline is not None:
                    self.queues.append(self.queue)
            elif (actor.name=="荼蘼" and slot==0 and self.last_cast==(self.index,actor)
                  and self.actions[-1][2]=="S3" and target):
                self.observed[-1]=target.name
            return target
        finally:
            self.context = previous

    def rank_targets(self, actor, choices, ignore, prefer_bomb):
        if self.context is not None:
            number,action,slot = self.context
            pin = self.pins.get(number)
            if pin and pin[0]==action:
                chosen = next((u for u in choices if u.name==pin[1]),None)
                if chosen is not None:
                    super().rank_targets(actor,choices,ignore,prefer_bomb)
                    return chosen
            skill = actor.hero.skills[slot]
            if self.profile.mirror_slot and any(e.kind=="casket" for e in skill.effects):
                lineup = [u for u in self.units if u.side==actor.side]
                foes = [u for u in self.units if u.side!=actor.side]
                pos = lineup.index(actor)
                if pos<len(foes) and foes[pos] in choices:
                    # Preserve the mixed selector's next draw if only this choice changes.
                    super().rank_targets(actor,choices,ignore,prefer_bomb)
                    return foes[pos]
            if self.profile.meter_priority and any(
                    e.kind in ("meter_down","steal_meter","steal_meter_group","casket_steal")
                    for e in skill.effects):
                # Only break ties inside the best affinity class for single attacks.
                super().rank_targets(actor,choices,ignore,prefer_bomb)
                return max(choices,key=lambda u: (0 if self.aoe else affinity(actor.hero.affinity,u.hero.affinity),
                                                  round(u.meter,9),u.stat("spd")))
        return super().rank_targets(actor,choices,ignore,prefer_bomb)

    def next_actor(self, alive, extra):
        if self.timeline is not None:
            self.note("行动位")
        chosen = super().next_actor(alive,extra)
        if self.timeline is not None:
            if extra and extra.live:
                self.queue = dict(kind="额外行动",selected=label(chosen))
            else:
                q = next(e for e in reversed(self.timeline) if e["event"]=="排队")
                self.queue = dict(kind="普通排队" if q["selected"]==label(chosen) else "夺取",
                                  selected=label(chosen),original=q["selected"],units=q["units"])
            self.queue["turn"]=self.index
        return chosen


def prefix(actual, expected):
    return next((i for i,action in enumerate(expected) if i>=len(actual) or actual[i]!=action),len(expected))


def run_profile(pair, seed, expected, runs, profile, known=None, pins=None, stop=lambda:False):
    if not expected or runs<1:
        raise ValueError("需要开局行动和正数样本量")
    known = known or {}
    counts = [0]*len(expected)
    failures = [Counter() for _ in expected]
    first = {}
    joint = 0
    best = -1
    best_joint = -1
    for i in range(runs):
        if stop():
            raise InterruptedError
        b = Opening(*pair,seed+i,profile,pins)
        b.run(len(expected)+4)
        n = prefix(b.actions,expected)
        for j in range(n):
            counts[j] += 1
        if n<len(expected):
            actual = b.actions[n] if n<len(b.actions) else None
            failures[n][actual] += 1
            first.setdefault((n,actual),seed+i)
        good = n==len(expected) and all(b.observed[j]==name for j,name in known.items())
        joint += good
        matched = min([n] + [j for j,t in known.items() if j<n and b.observed[j]!=t])
        if matched > best_joint:
            best_joint, ledger_seed = matched, seed+i
        if n+int(good)>best:
            best = n+int(good)
            example = seed+i
    result = dict(counts=counts, joint=joint, seed=example, runs=runs)
    result["ledger_seed"] = ledger_seed
    if not counts[-1]:
        j = counts.index(0)
        actual,number = failures[j].most_common(1)[0]
        result["breakpoint"] = dict(index=j,expected=action_name(expected[j]),actual=action_name(actual),
                                   cases=number,total=sum(failures[j].values()),seed=first[j,actual])
    return result


def inspect_break(pair, expected, point):
    b = Opening(*pair,point["seed"],PROFILES["基准"],record=True)
    b.run(len(expected)+4)
    index=point["index"]
    if index>=len(b.queues):
        return {}
    return dict(queue=b.queues[index],targets=b.targets[:index],
                actions=list(map(action_name,b.actions[:index+1])),
                changes=[e for e in b.timeline if e["event"] in ("进度","夺取")
                         and e["turn"]<b.queues[index]["turn"]])
