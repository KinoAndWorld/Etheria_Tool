"""Offline Monte Carlo for the captured Etheria tournament bracket."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from hashlib import sha256
from functools import lru_cache
import json
from pathlib import Path
from random import Random
import re
from statistics import mean
import sys

from battle_data import E, HEROES, TIAMAT_FORM, Skill


ROOT = Path(__file__).resolve().parent
TEAM_ORDER = ("海德拉银行", "踯躅街", "十三区高校", "协会", "R.C.S", "DOKI娱乐", "莱伯茨生命", "美梦俱乐部")
ROSTER_HEADERS = ("生命", "攻击", "防御", "速度", "暴击率", "暴击伤害", "效果命中", "效果抵抗")
ADVANTAGE = {("O", "R"), ("R", "H"), ("H", "O"), ("C", "D"), ("D", "C")}
BUFFS = frozenset(("atk_up", "def_up", "spd_up", "crit_up", "crit_damage_up", "res_up",
                   "immune", "invincible", "shield", "soul_ward", "counter", "leech", "hot", "fortify",
                   "void", "dreamweave", "flower", "grace", "sanctilin",
                   "whale", "count_atk", "shell_leech", "artisan_def", "rime_damage", "alicorn_res", "rain_screen"))
CONTROL = frozenset(("stun", "freeze", "taunt", "exile", "iced", "petrify"))
DEBUFFS = CONTROL | frozenset(("atk_down", "def_down", "spd_down", "crit_down", "acc_down",
                              "vulnerable", "weakness", "wound", "chorus", "dot", "wither",
                              "hacking", "hacked", "blade", "bomb", "casket", "exaltation",
                              "block", "silence", "last_words", "chainlock", "doom_toll", "nightmare",
                               "torpor", "warded_light", "psi_sleight", "res_down", "forgetfulness"))
UNDISPELLABLE = frozenset(("exile", "iced", "exaltation", "bomb", "casket", "wither", "hacked", "doom_toll"))
RESETTABLE_EFFECTS = (BUFFS | DEBUFFS) - UNDISPELLABLE
SHELLS = frozenset(("灯塔", "死神脚步", "伯爵", "万圣节", "胡狼卫士", "千兆字节", "匠", "白獠武者",
                    "噬身之蛇", "金狮子", "厄鸦", "启示录", "万魔法典", "月魄灵兔", "天角兽", "琥珀",
                    "冠军巨鳄", "缄默法则", "天才球手", "最强音", "宝剑七", "墨月", "超新星"))
MATRIX = frozenset(("溢流", "不屈之誓", "奋进", "浴血之躯", "狂怒", "洞悉穿刺", "疾驰", "戍卫",
                    "涌泉", "时光驾驭", "战意", "亵渎", "荆棘", "收割", "乘势追击", "治愈", "逐光", "金刚", "攻势",
                    "Virulent Toxin", "沸腾打击"))
# 艾莉尔即使在全队满血时，也按 B＋1 的 S3、S2、S1 优先级施法。
HEALERS = frozenset(("凌罗", "米娅", "宁芙涅"))


def clamp(value, lo=0.0, hi=1.0):
    return max(lo, min(hi, value))


def affinity(attacker, defender):
    if (attacker, defender) in ADVANTAGE:
        return 1
    return -1 if (defender, attacker) in ADVANTAGE else 0


@lru_cache(maxsize=1024)
def effect_schedule(effects, hits):
    """Use the actual hit count including added hits, preserving effect order."""
    phases = {"pre": [], "post": []}
    steps = [[] for _ in range(hits)]
    for effect in effects:
        when = effect.when
        if when in phases:
            phases[when].append(effect)
            continue
        if when not in ("each", "first", "middle", "last", "not_last"):
            raise ValueError(f"未知技能时点 {when}")
        for i, step in enumerate(steps):
            if (when == "each" or when == "first" and i == 0 or when == "middle" and i == 1
                    or when == "last" and i == hits-1 or when == "not_last" and i < hits-1):
                step.append(effect)
    return tuple(phases["pre"]), tuple(map(tuple, steps)), tuple(phases["post"])


def effect_probability(chance, acc, res, cap=.90, model="relative"):
    """First gate only. Secondary passives and immunity are handled by Battle.resist."""
    if model == "subtractive":
        return clamp(chance + .5 * (acc - res), .5 * chance, cap)
    multiplier = clamp(1 + acc - res, .50, 2)
    if model == "ratio":
        if res > acc:
            multiplier = max(.50, 1 / (1 + res - acc))
    elif model == "separate":
        # Independent activation and hit gates, combined into a single marginal roll.
        return clamp(chance) * min(cap, multiplier)
    elif model == "fixed":
        # Replace the 90% ceiling by a 10% independent failure, never apply both.
        return min(cap, .90 * clamp(chance * multiplier))
    elif model != "relative":
        raise ValueError(f"未知命中模型 {model}")
    return clamp(chance * multiplier, 0, cap)


def direct_damage(base, coefficient, defense, critical=1, modifiers=1, defense_constant=1.05):
    return max(0.0, base * coefficient * critical * modifiers / (max(0, defense) / 1000 + defense_constant))


@dataclass(frozen=True)
class Loadout:
    name: str
    hp: int
    atk: int
    defense: int
    spd: int
    crit: float
    crit_damage: float
    acc: float
    res: float
    matrix: dict
    shell: str
    shell_level: int


def load_roster(path=ROOT / "fixtures/roster-2026-11-19.md"):
    report = Path(path).read_text(encoding="utf-8-sig")
    historical = "### 已核对阵容" in report
    segment = report.split("### 已核对阵容", 1)[1].split("### 已核对技能", 1)[0] if historical else report
    teams = {}
    row = re.compile(r"^\|\s*([^|]+?)\s*\|\s*\d")
    team = None
    for line in segment.splitlines():
        heading = re.match(r"^###\s+(.+?)（[蓝红]方[，）]", line)
        if historical and "的队伍页显示" in line:
            team = next((name for name in TEAM_ORDER if name + "（" in line), None)
            if team:
                teams[team] = []
        elif not historical and heading:
            team = heading[1]
            if team in teams:
                raise ValueError(f"Duplicate team: {team}")
            teams[team] = []
        if row.match(line):
            if team is None:
                raise ValueError("Roster entry without a team")
            name, *stats, matrix, shell = [c.strip() for c in line.strip("|").split("|")]
            points = {key: int(value) for key, value in re.findall(r"([^／]+?) \+(\d+)", matrix)}
            shell_name, shell_level = re.fullmatch(r"(.+)（(\d+)）", shell).groups()
            if (name not in HEROES or len(points) != 2 or not points.keys() <= MATRIX
                    or shell_name not in SHELLS or len(stats) != len(ROSTER_HEADERS)):
                raise ValueError(f"Cannot simulate {team}: {line}")
            values = [int(v) for v in stats[:4]] + [int(v.removesuffix("%")) / 100 for v in stats[4:]]
            teams[team].append(Loadout(name, *values, points, shell_name, int(shell_level)))
    if len(teams) != 8 or any(len(team) != 4 for team in teams.values()):
        raise ValueError("Expected eight teams in bracket order with four entries each")
    return teams


@dataclass
class Status:
    expires: int
    power: float
    source: "Unit"


@dataclass(eq=False)
class Unit:
    gear: Loadout
    side: int
    hp: float = field(init=False)
    meter: float = 0
    turns: int = 0
    shell_cd: int = 0
    cd: list = field(default_factory=lambda: [0, 0, 0])
    status: dict = field(default_factory=dict)
    stacks: Counter = field(default_factory=Counter)
    flags: dict = field(default_factory=dict)

    def __post_init__(self):
        self.hp = self.max_hp

    @property
    def name(self):
        return self.gear.name

    @property
    def hero(self):
        return HEROES[self.name]

    @property
    def max_hp(self):
        added = 8 * self.gear.atk if self.name == "博尔涅" else 0
        return max(1, (self.gear.hp + added) * (1 + .03 * (self.stacks["menace"] - self.stacks["presence"]))
                   - self.stacks["hp_seal"])

    @property
    def fraction(self):
        return self.hp / self.max_hp

    @property
    def live(self):
        return self.hp > 0

    def power(self, status):
        return self.status[status].power if status in self.status else 0

    def debuffs(self):
        return [key for key in self.status if key in DEBUFFS]

    def buffs(self):
        return [key for key in self.status if key in BUFFS]

    def stat(self, name):
        boost = .30 if "corolla" in self.status else .06 * self.stacks["seed"]
        if name == "atk":
            return self.gear.atk * max(.1, 1 + .40 * ("atk_up" in self.status) - .40 * ("atk_down" in self.status)
                                       + .03 * (self.stacks["menace"] - self.stacks["presence"])
                                       + .25 * self.stacks["flame"]
                                       + .40 * self.stacks["glance"] + self.power("silence_atk") + boost) + self.power("count_atk")
        if name == "def":
            return self.gear.defense * max(.1, 1 + .60 * ("def_up" in self.status) - .60 * ("def_down" in self.status)
                                           + .03 * (self.stacks["menace"] - self.stacks["presence"]) + .05 * self.stacks["wrath"]
                                           + boost) + self.power("artisan_def")
        if name == "spd":
            base = self.gear.spd * (1 + .30 * ("spd_up" in self.status) - .30 * ("spd_down" in self.status)
                                    + boost + .015 * self.stacks["calamity"]
                                    - .20 * (self.power("last_words") >= 4))
            base += 5 * self.stacks["lightwing"] - 3 * self.stacks["quill"]
            return max(1, base + self.power("spd_steal") + self.stacks["ouro_spd"] + self.power("codex_spd")
                       + 3 * self.stacks["data_stream"])
        return self.max_hp


@dataclass(frozen=True)
class Scenario:
    name: str
    policy: str = "tactical"
    targeting: str = "finish"
    awakened: bool = True
    resistance: str = "relative"
    defense_constant: float = 1.05
    pvp_damage: float = .70
    healer_hp_floor: float | None = None
    airon_guard_priority: bool = False
    sania_s2_priority: bool = False
    danvery_steal_cap: float = .90
    close_combat: bool = False


SCENARIOS = (
    Scenario("条件优先"),
    Scenario("三技能优先", policy="s3"),
    Scenario("二技能优先", policy="s2"),
    Scenario("条件优先・先控威胁", targeting="threat"),
    Scenario("条件优先・智壳未觉醒（对照）", awakened=False),
    Scenario("条件优先・抵抗替代估计", resistance="subtractive"),
)
OBSERVED_AI = Scenario("B＋1・满血保治疗・克制优先", policy="s3",
                       targeting="affinity_first", healer_hp_floor=.90, airon_guard_priority=True,
                       sania_s2_priority=True)


class Battle:
    audit_hits = False
    def __init__(self, first, second, seed, scenario=SCENARIOS[0], trace=False):
        self.units = [Unit(entry, side) for side, team in enumerate((first, second)) for entry in team]
        self.random = Random(seed)
        self.scenario = scenario
        self.index = 0
        self.events = [] if trace else None
        self.skill_counts = Counter()
        self.pending = []
        self.damage_events = None
        self.unending_window = None
        self.decisions = None
        self.effect_context = None
        self.chain = 0
        self.reaction = False
        self.active_actions = 0
        self.close_combat_stacks = 0
        for unit in self.units:
            if unit.gear.matrix.get("戍卫", 0) >= 8:
                self.buff(unit, unit, "immune", 1)
            if unit.gear.matrix.get("溢流", 0) >= 8:
                for ally in self.team(unit):
                    self.shield(unit, ally, ally.max_hp * .20, 2)
            if unit.name == "席琳丝":
                for ally in self.team(unit):
                    self.shield(unit, ally, unit.max_hp * .40, 2)
            if unit.name == "艾罗安" and len(self.team(unit)) > 1:
                self.guard(unit, min(self.team(unit, others=True), key=lambda x: x.max_hp), 1)
            if unit.name == "奥萨尔":
                unit.stacks["unending"] = 2
            if unit.name == "夏妲":
                unit.stacks["flame"] = 1
            if unit.name == "玄骊":
                unit.stacks["jade_sigil"] = 2
            if unit.name == "艾莉尔":
                self.buff(unit, unit, "shroud", 1)
            if unit.name == "千羽":
                unit.stacks["lightwing"] = 2
            if unit.name == "芙蕾雅":
                for ally in self.team(unit):
                    self.buff(unit, ally, "dreamweave", 2, 1)
            if unit.gear.shell == "月魄灵兔":
                unit.stacks["essence"] = 1
                unit.shell_cd = 3
            if unit.gear.shell == "匠":
                unit.shell_cd = 1
            if unit.gear.shell == "缄默法则":
                self.buff(unit, unit, "void", 1)
                unit.shell_cd = 4
            if unit.name == "罗喉":
                unit.stacks["wrath"] = 4
            if unit.name == "赫同":
                unit.stacks["execution_mode"] = min(10, int(unit.stat("def") / 500))
            if unit.name == "吉安克":
                unit.flags["gianc_steps"] = int(unit.max_hp / 10000)
            if unit.name == "光狩谛听":
                for ally in self.team(unit):
                    self.buff(unit, ally, "sanctilin", 2, 1.10)
        for unit in self.units:
            if unit.name == "莎朗":
                unit.flags["sharon_start_hp"] = unit.max_hp

    def team(self, unit, enemy=False, others=False):
        side = 1 - unit.side if enemy else unit.side
        return [x for x in self.units if x.live and x.side == side and (not others or x is not unit)]

    def support(self, unit, name):
        return next((ally for ally in self.team(unit) if ally.name == name and self.can_trigger(ally)), None)

    @staticmethod
    def can_trigger(unit, ignored=False):
        """For new passive triggers only. Existing statuses keep their own lifetime."""
        return not ignored and "forgetfulness" not in unit.status

    def claim(self, unit, count):
        unit.stacks["claim"] += count
        while unit.stacks["claim"] >= 8:
            unit.stacks["claim"] -= 8
            unit.flags["extra"] = True
            for ally in self.team(unit):
                self.heal(unit, ally, unit.max_hp * .15)

    def spend_status(self, unit, key):
        state = unit.status[key]
        state.power -= 1
        if state.power <= 0:
            unit.status.pop(key)

    def dream_meter(self, freya, target, amount, direction):
        key = f"dream_{direction}"
        mark, count = target.flags.get(key, (-1, 0))
        count = count if mark == self.index else 0
        if count < 3:
            target.flags[key] = (self.index, count + 1)
            self.meter(target, amount * (2 if target is freya else 1))

    def moonlit(self, caster, target, forced=False):
        if not forced:
            if target.flags.get("moonlit_trigger") == self.index:
                return
            target.flags["moonlit_trigger"] = self.index
        self.heal(caster, target, target.max_hp * .09)
        if target is not caster:
            self.meter(target, .10)

    def bloodshed(self, unit, amount):
        if unit.name != "缇亚马特" or not unit.live:
            return
        total = unit.stacks["bloodshed_hp"] + amount
        gained, unit.stacks["bloodshed_hp"] = divmod(total, unit.max_hp * .13)
        unit.stacks["bloodshed"] = min(20, unit.stacks["bloodshed"] + int(gained))
        if unit.stacks["bloodshed"] >= 8 and not unit.flags.get("tiamat_form"):
            unit.flags["tiamat_form"] = True
            unit.flags["extra"] = True
            unit.stacks["tiamat_form_turns"] = 0
            self.heal(unit, unit, unit.max_hp * .10)

    def gain_wrath(self, unit, amount=1):
        for _ in range(amount):
            unit.stacks["wrath"] = min(12, unit.stacks["wrath"] + 1)
            self.cleanse(unit, 1)

    def fallen_allies(self, unit):
        return [ally for ally in self.units if ally.side == unit.side and not ally.live
                and not ally.flags.get("revive_ban")]

    def revive(self, unit, fraction, meter):
        unit.status.clear()
        unit.hp = unit.max_hp * fraction
        unit.meter = meter

    def beyontin_turn(self, caster):
        fallen = self.fallen_allies(caster)
        if fallen:
            ally = max(fallen, key=lambda unit: unit.gear.atk)
            if caster.power("flower"):
                self.spend_status(caster, "flower")
                self.revive(ally, .50, 0)
            else:
                self.revive(ally, .50, 0)
                ally.flags["temporary_revival"] = True
            self.lower_cd(ally, -1, include_shell=False)
        else:
            candidates = self.team(caster, others=True)
            if not candidates:
                return
            ally = max(candidates, key=lambda unit: (unit.stat("atk"), unit.meter))
            self.lower_cd(ally, -2, include_shell=False)
        caster.flags["extra_ally"] = ally

    def log(self, text):
        if self.events is not None:
            self.events.append(f"{self.index:03d} {text}")

    def choose_target(self, actor, ignore=False, prefer_bomb=False):
        foes = [x for x in self.team(actor, enemy=True) if not x.flags.get("jolt_spirit")]
        if not foes:
            return None
        forced = actor.status.get("taunt")
        if forced and forced.source in foes and not {"exile", "void"} & forced.source.status.keys():
            return self.target_decision(actor, forced.source, "嘲讽")
        selectable = [x for x in foes if not {"exile", "iced", "void"} & x.status.keys()]
        choices = selectable or foes
        if len(foes) > 1:
            choices = [x for x in choices if x.name != "柯卡尔迪"] or [
                x for x in foes if x.name != "柯卡尔迪"
            ]
        threatened = next((unit for unit in choices if "threat" in unit.status), None)
        if threatened:
            return self.target_decision(actor, threatened, "威胁")
        choices = [x for x in choices if "invincible" not in x.status] or choices

        picked = self.rank_targets(actor, choices, ignore, prefer_bomb)
        if self.decisions is not None:
            self.target_decision(actor, picked, self.target_policy(ignore, prefer_bomb)
                                 + " · 候选 " + "、".join(x.name for x in choices))
        return picked

    def target_policy(self, ignore, prefer_bomb):
        if self.scenario.targeting == "affinity_first":
            return "克制优先" + ("、炸弹优先" if prefer_bomb else "") + ("、低血盾" if ignore else "、低有效生命")
        return "威胁评分" if self.scenario.targeting == "threat" else "生存与克制评分"

    def decision(self, actor, message):
        side = "蓝" if actor.side == 0 else "红"
        self.decisions.append(f"{self.index:03} {side}·{actor.name}  {message}")

    def target_decision(self, actor, picked, rule):
        if self.decisions is not None:
            self.decision(actor, f"{rule} → {picked.name}")
        return picked

    def rank_targets(self, actor, choices, ignore, prefer_bomb):
        def score(target):
            matchup = affinity(actor.hero.affinity, target.hero.affinity)
            if self.scenario.targeting == "threat":
                return target.stat("spd") / 160 + target.stat("atk") / 3000 + matchup * .55 + (1 - target.fraction) * .55
            target_health = (target.hp + target.power("shield")) * (1.05 + target.stat("def") / 1000)
            if ignore:
                target_health = target.hp + target.power("shield")
            if self.scenario.targeting == "affinity_first":
                return matchup, prefer_bomb and "bomb" in target.status, -target_health
            return -target_health / 45000 + matchup * .42

        return max(choices, key=score)

    def add_status(self, source, target, name, turns, power=0):
        if not target.live:
            return
        if "exile" in target.status and name != "exile":
            return
        if (name in DEBUFFS and name not in CONTROL and name != "dot"
                and source.flags.get("dark_moon_turn") == source.turns and source.side != target.side):
            turns += 1
        expiry = target.turns + max(1, turns)
        previous = target.status.get(name)
        if previous:
            expiry = max(expiry, previous.expires)
            if name == "dot":
                power = min(10, power + previous.power)
            elif name == "wither":
                power += previous.power
            elif name in ("last_words", "dreamweave", "flower"):
                power = min({"last_words": 4, "dreamweave": 3, "flower": 5}[name], power + previous.power)
        target.status[name] = Status(expiry, power, source)
        if name in DEBUFFS:
            fiamelia = self.support(target, "斐莫莉安") if source.side != target.side else None
        if name in DEBUFFS and name not in UNDISPELLABLE:
            if target.power("dreamweave"):
                target.status.pop(name)
                self.spend_status(target, "dreamweave")
                return
            freya = self.support(source, "芙蕾雅")
            if source.side != target.side and freya and self.random.random() < .70:
                self.dream_meter(freya, target, -.03, "debuff")
        if name in DEBUFFS and fiamelia and target.flags.get("claim_debuff") != self.index:
            target.flags["claim_debuff"] = self.index
            self.claim(fiamelia, 1)
        if name in DEBUFFS and source.side != target.side and source.gear.matrix.get("Virulent Toxin", 0) >= 8:
            key = ("virulent_toxin", target)
            turn, triggers = source.flags.get(key, (-1, 0))
            triggers = triggers if turn == self.index else 0
            if triggers < 3:
                source.flags[key] = (self.index, triggers + 1)
                self.lose_hp(source, target, target.hp * .025, remove=True)
        # Include debuffs inflicted directly by passives and special skill branches.
        if name in DEBUFFS and source.side != target.side and target.live and name in target.status:
            self.mark_quill(source, target)

    def buff(self, source, target, name, turns, power=0, mirror=True):
        if not target.live or name in BUFFS and "block" in target.status:
            return
        self.add_status(source, target, name, turns, power)
        if name in BUFFS and name in target.status:
            freya = self.support(target, "芙蕾雅")
            if freya:
                self.dream_meter(freya, target, .04, "buff")
        if target.name == "夏妲" and name in BUFFS and self.can_trigger(target):
            target.stacks["flame_input"] += 1
            if target.stacks["flame_input"] % 3 == 0 and target.stacks["flame"] < 3:
                target.stacks["flame"] += 1
                target.cd[2] = max(0, target.cd[2] - 1)
        if mirror and name in BUFFS and "casket" in target.status:
            caster = target.status["casket"].source
            for ally in self.team(caster):
                self.buff(caster, ally, name, turns, power, mirror=False)

    def meter(self, unit, value, mirror=True):
        if not unit.live or "exile" in unit.status:
            return 0
        if value > 0 and "torpor" in unit.status:
            return 0
        if value > 0 and "freeze" in unit.status:
            value *= .50
        if value < 0 and unit.name in ("莉拉姆", "闪萝") and "forgetfulness" not in unit.status:
            return 0
        if value < 0 and self.support(unit, "光狩谛听"):
            value *= .20
        old = unit.meter
        unit.meter = max(0, unit.meter + value)
        if mirror and value > 0 and "casket" in unit.status:
            for ally in self.team(unit.status["casket"].source):
                self.meter(ally, value * .60, mirror=False)
        return abs(unit.meter - old)

    def effect_gate(self, source, target, unavoidable, dispelling):
        if target.name == "莉拉姆" or target.flags.get("jolt_spirit"):
            return 'passive'
        if unavoidable:
            return 'guaranteed'
        if target.flags.get("essence_block") == self.chain:
            return 'essence'
        if {"iced", "exile"} & target.status.keys():
            return 'untargetable'
        if not dispelling and ({"immune", "helkid_shield"} & target.status.keys()
                               or target.flags.get("swift_volt") == self.chain):
            return 'immune'
        if source is not target and "exaltation" in source.status and source.status["exaltation"].source is target:
            return 'exaltation'
        return None

    def accuracy_stats(self, source, target):
        acc = self.effect_accuracy(source)
        acc -= .40 * ("acc_down" in source.status)
        if affinity(source.hero.affinity, target.hero.affinity) < 0:
            acc -= .50
        res = (target.gear.res + .40 * target.stacks["flame"] + .50 * ("res_up" in target.status)
               - .40 * ("res_down" in target.status)
               + target.power("alicorn_res") + ("threat" in target.status))
        return acc, res

    def hit_probability(self, source, target, chance, proc_cap):
        acc, res = self.accuracy_stats(source, target)
        return effect_probability(chance, acc, res, proc_cap, self.scenario.resistance)

    def effect_result(self, source, target, chance, dispelling, reason, probability=None, roll=None,
                      cap=None, void_roll=None, oryes_roll=None):
        if self.decisions is not None and self.effect_context:
            effect, phase = self.effect_context
            names = {"freeze":"冰冻", "stun":"眩晕", "taunt":"嘲讽", "silence":"沉默",
                     "res_down":"降抵抗", "def_down":"降防", "meter_down":"退条",
                     "steal_meter":"偷条", "casket_steal":"镜棺偷条", "dispel":"驱散",
                     "skill_cd":"加冷却", "forgetfulness":"遗忘", "spd_down":"减速"}
            reasons = {"success":"通过", "guaranteed":"必定通过", "immune":"免疫", "resist":"抵抗",
                       "void":"虚无", "oryes":"欧里亚斯拦截", "passive":"被动拦截",
                       "essence":"精华拦截", "untargetable":"不可选", "exaltation":"状态拦截"}
            odds = ""
            if roll is not None:
                acc, res = self.accuracy_stats(source, target)
                limit = "（达上限）" if probability == cap else ""
                odds = (f"  基础 {chance:.1%}，有效命中 {acc:.1%}，抵抗 {res:.1%}"
                        f" → 判定 {probability:.1%}{limit}，抽值 {roll:.2%}")
                if void_roll is not None:
                    odds += f"；虚无拦截 80%，抽值 {void_roll:.2%}"
                if oryes_roll is not None:
                    odds += f"；欧里亚斯拦截 60%，抽值 {oryes_roll:.2%}"
            self.decision(source, f"{phase} {names.get(effect, effect)} → {target.name}{odds} · {reasons.get(reason,reason)}")
        return reason not in ("success", "guaranteed")

    def resist(self, source, target, chance=1, unavoidable=False, *, dispelling=False, proc_cap=.90):
        gate = self.effect_gate(source, target, unavoidable, dispelling)
        if gate:
            return self.effect_result(source, target, chance, dispelling, gate)
        proc = self.hit_probability(source, target, chance, proc_cap)
        roll = self.random.random()
        reason = "resist" if roll >= proc else "success"
        void_roll = oryes_roll = None
        if reason == "success" and "void" in target.status:
            void_roll = self.random.random()
            if void_roll < .80:
                reason = "void"
        if reason == "success" and self.support(target, "欧里亚斯"):
            oryes_roll = self.random.random()
            if oryes_roll < .60:
                reason = "oryes"
                if target.flags.get("oryes") != self.index:
                    target.flags["oryes"] = self.index
                    self.meter(target, .12)
        if reason != "success":
            if target.gear.shell == "死神脚步" and target.flags.get("reaper") != self.index:
                target.flags["reaper"] = self.index
                self.meter(target, .40 if self.scenario.awakened else .30)
        return self.effect_result(source, target, chance, dispelling, reason, proc, roll,
                                  proc_cap, void_roll, oryes_roll)

    def running_bolt(self, unit):
        return .007 * max(0, unit.stat("spd") - 200) if unit.name == "纳伽兰" and "forgetfulness" not in unit.status else 0

    def effect_accuracy(self, unit):
        dark_moon = (1 if self.scenario.awakened else .80) if unit.flags.get("dark_moon_turn") == unit.turns else 0
        return (unit.gear.acc + unit.stacks["lion"] * (.15 if self.scenario.awakened else .12)
                + self.running_bolt(unit) + dark_moon)

    def cleanse(self, target, limit):
        if "chorus" in target.status:
            target.status.pop("chorus")
            return 0
        removed = [key for key in target.debuffs() if key not in UNDISPELLABLE]
        removed.sort(key=lambda key: (key not in CONTROL, key != "wound"))
        for key in removed[:int(limit)]:
            if key == "last_words":
                self.spend_status(target, key)
            else:
                target.status.pop(key)
        return min(int(limit), len(removed))

    def dispel(self, source, target, limit, steal=False):
        removed = target.buffs()
        removed.sort(key=lambda k: k not in ("immune", "invincible", "soul_ward", "shield"))
        for key in removed[:int(limit)]:
            status = target.status.pop(key)
            if steal and key != "flower":
                self.buff(source, source, key, max(1, status.expires - target.turns), status.power)

    def heal(self, source, target, amount, critical=False, mirror=True, store=True):
        if not target.live or "exile" in target.status:
            return 0, False
        # Rock Star resolves before checking whether healing is still blocked.
        if source.name == "凌罗" and self.can_trigger(source) and self.random.random() < .85:
            if not target.debuffs():
                self.buff(source, target, "whale", 2, min(5, target.power("whale") + 1))
            else:
                self.cleanse(target, 1)
        if "wound" in target.status:
            return 0, False
        if source.gear.matrix.get("治愈", 0) >= 8:
            amount *= 1.25
        supernova = source.power("supernova_healing")
        amount *= 1 + supernova
        if "exaltation" in target.status:
            amount *= .20
        amount *= max(0, 1 - .20 * self.close_combat_stacks)
        amount *= 1 + .03 * target.stacks["bloodshed"]
        crit = critical and self.random.random() < clamp(source.gear.crit)
        if crit:
            amount *= source.gear.crit_damage
            if "corolla" not in target.status:
                target.stacks["seed"] += 1
                if target.stacks["seed"] >= 3:
                    target.stacks["seed"] = 0
                    self.buff(source, target, "corolla", 3)
        if "wither" in target.status:
            wither = target.status["wither"]
            absorbed = min(wither.power, amount)
            amount -= absorbed
            wither.power -= absorbed
        before = target.hp
        target.hp = min(target.max_hp, target.hp + amount)
        if supernova and target.hp > before and target.fraction < (.75 if self.scenario.awakened else .60):
            self.buff(source, target, "hot", 1, .15)
        if store and source.gear.shell == "最强音":
            actual = target.hp - before
            multiplier = .35 if self.scenario.awakened else .30
            source.stacks["fortissimo"] += multiplier * (actual + 2 * (amount - actual))
        self.bloodshed(target, target.hp - before)
        if mirror and "casket" in target.status:
            caster = target.status["casket"].source
            for ally in self.team(caster):
                self.heal(caster, ally, amount * .60, mirror=False, store=store)
        return target.hp - before, crit

    def shield(self, source, target, amount, turns):
        if "exaltation" in target.status:
            amount *= .20
        if source.gear.matrix.get("治愈", 0) >= 8:
            amount *= 1.25
        amount *= self.shield_received(target)
        self.buff(source, target, "shield", turns, max(amount, target.power("shield")))

    def shield_received(self, target):
        points = target.gear.matrix.get("金刚", 0)
        matrix = 1.50 if points >= 12 else 1.20 if points >= 8 else 1
        return matrix * max(0, 1 - .20 * self.close_combat_stacks)

    def guard(self, source, target, turns):
        for ally in self.team(source):
            ally.status.pop("guard", None)
        self.buff(source, target, "guard", turns)

    def lower_cd(self, unit, amount, include_shell=True):
        for i, skill in enumerate(unit.hero.skills):
            if skill.cd:
                if unit.name == "梨梨" and i == 2 and amount < 0:
                    continue
                current = unit.cd[i]
                # A newly delayed ready skill must survive the natural tick at the next turn start.
                unit.cd[i] = max(0, current + amount + (amount > 0 and current == 0))
        shell_can_change = unit.gear.shell != "琥珀" and (amount >= 0 or unit.gear.shell != "万魔法典")
        if include_shell and shell_can_change and (unit.shell_cd or amount > 0):
            unit.shell_cd = max(0, unit.shell_cd + amount + (amount > 0 and unit.shell_cd == 0))

    def mark_quill(self, actor, target):
        plume = self.support(actor, "逆翎")
        if plume and (plume is actor or target.flags.get("quill_mark") != (self.chain, actor)):
            target.flags["quill_mark"] = (self.chain, actor)
            # 逆羽是逆翎额外施加的 100% 概率减益，独立于原减益判定。
            if not self.resist(plume, target):
                target.stacks["quill"] = min(10, target.stacks["quill"] + 1)

    def reduce_damage(self, target, amount):
        wellspring = target.gear.matrix.get("涌泉", 0)
        return (amount * self.scenario.pvp_damage * (1 + .20 * self.close_combat_stacks)
                * (.75 if wellspring >= 12 else .90 if wellspring >= 8 else 1))

    def bloodbath_damage(self, target, amount):
        if target.gear.matrix.get("浴血之躯", 0) < 12:
            return amount
        if target.flags.get("bloodbath") != self.index:
            target.flags.update(bloodbath=self.index, bloodbath_raw=0)
        remaining = max(0, target.max_hp * .20 - target.flags["bloodbath_raw"])
        target.flags["bloodbath_raw"] += amount
        return min(amount, remaining) + max(0, amount - remaining) * .45

    def lose_hp(self, source, target, amount, *, remove=False, force=False, ignore_passives=False,
                reduced=False, bypass_shield=False, audit=None):
        if audit is not None:
            audit.update(hp_before=target.hp, shield=0, helkid_shield=0, prevented=True,
                         bypass=bypass_shield, overflow=0)
        if not target.live or target.flags.get("jolt_spirit") or "exile" in target.status or (not force and
                ("invincible" in target.status or "iced" in target.status)):
            return 0
        if force and target.name == "闪萝" and not ignore_passives:
            return 0
        if audit is not None:
            audit["prevented"] = False
        if not remove and not reduced:
            amount = self.reduce_damage(target, amount)
        if not remove and not bypass_shield:
            for key in ("helkid_shield", "shield"):
                shield = target.status.get(key)
                if shield:
                    absorbed = min(amount, shield.power)
                    if audit is not None:
                        audit[key] = absorbed
                    shield.power -= absorbed
                    amount -= absorbed
                    if shield.power <= 0:
                        target.status.pop(key)
                        if key == "helkid_shield":
                            self.meter(target, .20)
                        else:
                            target.status.pop("rime_damage", None)
        before = target.hp
        if audit is not None:
            audit["overflow"] = max(0, amount - before)
        target.hp = max(0, target.hp - amount)
        lost = before - target.hp
        if lost <= 0 and not force:
            return 0
        self.bloodshed(target, lost)
        if (target.live and target.name == "斐莫莉安" and not ignore_passives
                and "forgetfulness" not in target.status):
            cumulative = target.stacks["claim_hp"] + lost / target.max_hp
            count = int((cumulative + 1e-12) / .08)
            target.stacks["claim_hp"] = cumulative - count * .08
            self.claim(target, count)
        # 净生花幕拉动损失生命的角色（含艾莉尔自身），护盾吸收不计。
        for friend in self.team(target):
            if friend.name == "艾莉尔" and "shroud" in friend.status:
                self.meter(target, lost / target.max_hp * .50)
            if friend is target:
                continue
            if (friend.name == "玄骐" and "forgetfulness" not in friend.status
                    and target.flags.get("levin") != self.index):
                target.flags["levin"] = self.index
                self.meter(friend, .12)
        for judge in (x for x in self.units if x.live and x.name == "瑞玛丽" and
                      (x is not source or not x.flags.get("torment_cast"))):
            judge.stacks["torment_damage"] += lost
            count, judge.stacks["torment_damage"] = divmod(judge.stacks["torment_damage"], 1500)
            self.torment(judge, count)
        if not target.live:
            self.on_lethal(source, target, force, ignore_passives)
        if (target.live and target.gear.shell == "灯塔" and not target.shell_cd
                and "warded_light" not in target.status):
            if target.flags.get("damage_round") != self.index:
                target.flags.update(damage_round=self.index, damage_hp=0)
            target.flags["damage_hp"] += lost
            if target.flags["damage_hp"] > target.max_hp * .20:
                target.shell_cd = 1
                target.flags["damage_hp"] = 0
                self.heal(target, target, target.max_hp * (.30 if self.scenario.awakened else .25))
                self.meter(target, .35 if self.scenario.awakened else .25)
        return lost

    def finish_unending(self):
        pending, self.unending_window = self.unending_window, None
        for unit in pending or ():
            if not unit.live:
                continue
            drained = 0
            for ally in self.team(unit, others=True):
                take = min(max(0, ally.hp - 1), ally.max_hp * .05)
                ally.hp -= take
                drained += take
            healed, _ = self.heal(unit, unit, drained * 3)
            progress = self.meter(unit, .20)
            cleared = self.cleanse(unit, 99)
            self.log(f"奥萨尔 不熄结算 · 回复 {healed:.0f} · 拉条 {progress:.0%} · 净化 {cleared} 个减益")

    def on_lethal(self, killer, unit, force=False, ignore_passives=False):
        ignore_passives = ignore_passives or "forgetfulness" in unit.status
        if unit.name == "渺渺" and not ignore_passives and unit.flags.get("chill_breath") != self.index:
            unit.flags["chill_breath"] = self.index
            for opponent in self.team(unit, enemy=True):
                self.apply_effect(unit, opponent, E("freeze", turns=1), opponent)
        if not force:
            if self.unending_window and unit in self.unending_window:
                unit.hp = 1
                return
            if "soul_ward" in unit.status:
                unit.hp = 1
                return
            if unit.name == "闪萝" and not ignore_passives and self.team(unit, others=True):
                unit.hp = 1
                unit.status.clear()
                unit.flags["jolt_spirit"] = True
                self.meter(unit, 1)
                self.buff(unit, unit, "atk_up", 2)
                self.buff(unit, unit, "spd_up", 2)
                self.log("闪萝 进入雷灵状态")
                return
            if unit.gear.shell == "琥珀" and unit.shell_cd == 0:
                unit.hp = unit.max_hp * (.60 if self.scenario.awakened else .50)
                unit.meter *= .50
                unit.status.clear()
                self.buff(unit, unit, "iced", 1)
                unit.shell_cd = 6
                return
            if not ignore_passives and unit.name == "赫妍" and unit.cd[1] == 0:
                unit.hp = 1
                unit.cd[1] = 4
                self.cleanse(unit, 99)
                self.buff(unit, unit, "soul_ward", 1)
                self.pending.append((unit, 2, killer))
                return
            if not ignore_passives and unit.name == "奥萨尔" and unit.stacks["unending"] and self.team(unit, others=True):
                unit.stacks["unending"] -= 1
                unit.hp = 1
                self.log(f"奥萨尔 触发不熄 · 剩余 {unit.stacks['unending']} 层")
                if self.unending_window is None:
                    self.unending_window = [unit]
                    self.finish_unending()
                else:
                    self.unending_window.append(unit)
                return
        self.log(f"{unit.name} 倒下")
        unit.flags["revive_ban"] = force or (killer.name == "赫妍" and self.can_trigger(killer)) or (
            killer.name == "柯洛罗" and killer.flags.get("doom_hit") is unit)
        if killer is not unit and killer.side != unit.side:
            if killer.gear.shell == "缄默法则":
                killer.shell_cd = 0
            if killer.name == "莉露摩卡" and self.can_trigger(killer):
                self.lower_cd(killer, -1, include_shell=False)
            if killer.name == "魁洛" and "forgetfulness" not in killer.status:
                killer.cd = [0, 0, 0]
        if unit.name == "艾罗安":
            for ally in self.team(unit):
                guard = ally.status.get("guard")
                if guard and guard.source is unit:
                    ally.status.pop("guard")
        for opponent in self.team(unit, enemy=True):
            if opponent.name == "赫妍" and "forgetfulness" not in opponent.status:
                opponent.cd[1] = max(0, opponent.cd[1] - 1)
        doom = unit.status.pop("doom_toll", None)
        if doom and doom.source.live and self.team(doom.source, enemy=True):
            target = max(self.team(doom.source, enemy=True), key=lambda foe: foe.stat("atk"))
            self.add_status(doom.source, target, "doom_toll", 999)
        survivors = self.team(unit)
        if len(survivors) == 1:
            survivors[0].status.pop("exile", None)
            spirit = survivors[0]
            if spirit.flags.pop("jolt_spirit", False):
                spirit.hp = 0
                self.log("闪萝 雷灵消散")
        if unit.name == "罗魍":
            for foe in self.team(unit, enemy=True):
                mark = foe.status.get("exaltation")
                if mark and mark.source is unit:
                    foe.status.pop("exaltation")
        if unit.name == "梨梨":
            unit.flags.pop("twin", None)
        if killer.name == "赫妍" and killer.live and self.can_trigger(killer):
            for friend in (x for x in self.units if x.side == killer.side and not x.live and not x.flags.get("revive_ban")):
                friend.hp = min(friend.max_hp, unit.max_hp)
                friend.meter = 0
                friend.status.clear()
                self.log(f"{killer.name} 复活 {friend.name}")
            killer.stacks["glance"] = min(3, killer.stacks["glance"] + 1)
        if (killer.name == "弥瑟亚" and killer.live and self.can_trigger(killer)
                and killer.side != unit.side and killer.flags.get("judgment") != self.index):
            killer.flags["judgment"] = self.index
            self.buff(killer, killer, "invincible", 2)
            self.buff(killer, killer, "immune", 2)
        for other in (x for x in self.units if x.live):
            if other.gear.shell == "冠军巨鳄" and not other.shell_cd and other.flags.get("gator") != self.chain:
                other.flags["gator"] = self.chain
                other.shell_cd = 1
                self.cleanse(other, 99 if self.scenario.awakened else 3)
                self.heal(other, other, other.max_hp * .50)
                self.meter(other, .30)
            if other.name == "水生绫" and self.can_trigger(other):
                if other.cd[2] == 0:
                    self.meter(other, .80)
                else:
                    other.cd[2] = max(0, other.cd[2] - 2)
            if other.name == "瑞玛丽" and "forgetfulness" not in other.status and other.cd[1] == 0:
                other.cd[1] = 2
                self.torment(other, 100)
            if "exaltation" in unit.status and unit.status["exaltation"].source is other:
                other.cd[2] = 0

    def torment(self, judge, amount):
        if "forgetfulness" in judge.status:
            return
        judge.stacks["torment"] += amount
        if judge.stacks["torment"] >= 100 and judge.flags.get("torment") != self.index:
            judge.stacks["torment"] -= 100
            judge.flags["torment"] = self.index
            self.pending.append((judge, 2, None))

    def mia_reduction(self, target):
        if target.name != "米娅" or not self.can_trigger(target):
            return 0
        return .10 * min(5, sum(len(x.buffs()) for x in self.team(target)))

    def sanctilin_block(self, target, amount):
        ward = target.status.get("sanctilin")
        if not ward:
            return amount, 0
        blocked = min(amount * .80, ward.source.stat("def") * ward.power)
        return amount - blocked, blocked

    def mitigate_hit(self, target, amount):
        """Shared direct/Revelation pipeline, before redirection and shields."""
        scaled = self.reduce_damage(target, amount)
        ward = target.status.get("sanctilin")
        remaining, blocked = self.sanctilin_block(target, scaled)
        return self.bloodbath_damage(target, remaining), ward, blocked, scaled

    def recover_sanctilin(self, target, ward, blocked):
        if blocked and target.live:
            return self.heal(ward.source, target, blocked * .50)[0]
        return 0

    def record_damage(self, source, target, kind, critical, scaled, blocked, mitigated, incoming, lost, healed):
        def who(unit):
            return ("蓝·" if unit.side == 0 else "红·") + unit.name
        self.damage_events.append(dict(turn=self.index, source=who(source), target=who(target),
                                       kind=kind, critical=critical, scaled=round(scaled, 2),
                                       blocked=round(blocked, 2), after_bloodbath=round(mitigated, 2),
                                       incoming=round(incoming, 2), lost=round(lost, 2), healed=round(healed, 2)))

    def revelation_hit(self, source, target):
        bonus = min(target.max_hp * (.12 if self.scenario.awakened else .10),
                    source.stat("atk") * (1.80 if self.scenario.awakened else 1.50))
        amount, ward, blocked, scaled = self.mitigate_hit(target, bonus)
        audit = dict(raw=bonus) if self.audit_hits else None
        lost = self.lose_hp(source, target, amount, reduced=True, audit=audit)
        healed = self.recover_sanctilin(target, ward, blocked)
        if self.damage_events is not None:
            self.record_damage(source, target, "启示录", False, scaled, blocked, amount, amount, lost, healed)
            if audit is not None:
                self.damage_events[-1].update(audit)

    def damage_hit(self, source, target, skill, coefficient, hit_index=0, primary=False, slot=-1, flat=0):
        if not target.live or target.flags.get("jolt_spirit") or "exile" in target.status:
            return False, 0
        if skill.basis == "remove_hp":
            return False, self.lose_hp(source, target, source.max_hp * coefficient, remove=True)
        if (target.name == "纳伽兰" and not skill.ignore_passives and "forgetfulness" not in target.status
                and target.flags.get("swift_checked") != self.chain):
            target.flags["swift_checked"] = self.chain
            if self.random.random() < .20 + .005 * max(0, target.stat("spd") - source.stat("spd")):
                target.flags["swift_volt"] = self.chain
                self.meter(target, .15)
        if source.name == "吉安克" and slot == 2 and primary:
            amount = min(target.hp * .65, source.hp)
            lost = self.lose_hp(source, target, amount, remove=True)
            self.lose_hp(source, source, min(lost, max(0, source.hp - 1)), remove=True)
            return False, lost
        match = affinity(source.hero.affinity, target.hero.affinity)
        crit_rate = source.gear.crit + .30 * ("crit_up" in source.status) - .30 * ("crit_down" in source.status)
        crit_rate += .15 * (match > 0) - .30 * (match < 0)
        if "exaltation" in source.status and source.status["exaltation"].source is target:
            crit_rate -= .80
        crit_rate += .07 * target.power("last_words") - target.power("grace")
        critical = self.random.random() < clamp(crit_rate)
        helkid = target.name == "赫尔基德" and ("helkid_shield" in target.status or "scorn" in target.status)
        if (source.name in ("吉安克", "博尔涅") or source.name == "奈薇忒" and "forgetfulness" not in source.status
                or helkid and source.stat("atk") < target.stat("atk")
                or target.flags.get("swift_volt") == self.chain):
            critical = False
        crit_damage = source.gear.crit_damage + .50 * ("crit_damage_up" in source.status) + .15 * source.stacks["flame"]
        crit_damage += self.running_bolt(source)
        crit_damage += source.stacks["santik_crit"] * .05 + source.stacks["white"] * (.10 if self.scenario.awakened else .08)
        crit_damage += target.power("last_words") * (.37 if source.name == "海因里希" and slot == 2 else .07)
        matrices = source.gear.matrix
        ignore_def = skill.ignore_def
        if source.name == "弥瑟亚" and slot >= 0 and "forgetfulness" not in source.status:
            ignore_def = .75
        mod = (1 + .15 * match) * self.random.uniform(.95, 1.05)
        controlled = bool(CONTROL & target.status.keys())
        if controlled and source.power("seven_swords"):
            mod *= 1 + source.power("seven_swords")
        if source.name == "奈薇忒" and slot >= 0:
            if "forgetfulness" not in source.status:
                ignore_def = min(1, max(0, self.effect_accuracy(source) - .40 * ("acc_down" in source.status))
                                 * (.45 if controlled else .25))
            if slot == 1 and not target.buffs():
                mod *= 1.60
        mod *= 1.30 if "vulnerable" in target.status else 1
        mod *= .75 if "weakness" in source.status else 1
        mod *= 1 + .06 * target.stacks["quill"]
        mod *= 1.35 if "hacked" in target.status else 1 + .05 * target.power("hacking")
        mod *= .55 if "hacked" in source.status else 1 - .10 * source.power("hacking")
        mod *= 1 + (.10 if self.scenario.awakened else .08) * source.stacks["ouro"]
        mod *= 1 + (.08 if self.scenario.awakened else .06) * source.stacks["lion"]
        execution = source.stacks["execution_mode"] if self.can_trigger(source) else 0
        mod *= 1 + .035 * source.stacks["data_stream"] + .09 * execution
        mod *= 1.25 if "rime_damage" in source.status and source.power("shield") else 1
        mod *= 1.12 if matrices.get("狂怒", 0) >= 8 and critical else 1
        mod *= 1.40 if matrices.get("亵渎", 0) >= 8 and target.power("shield") else 1
        if matrices.get("洞悉穿刺", 0) >= 12 and skill.name not in SHELLS:
            # 保持群攻各目标独立计算，同一回合的追击不重置前三段。
            if source.flags.get("pierce_turn") != self.index:
                source.flags.update(pierce_turn=self.index, pierce_hits=Counter())
            hits = source.flags["pierce_hits"]
            if hits[target] < 3:
                mod *= (1.25, 1.15, 1.05)[hits[target]]
                hits[target] += 1
        if matrices.get("沸腾打击", 0) >= 12 and slot >= 0:
            if source.flags.get("ebullition_turn") != self.index:
                source.flags["ebullition_turn"] = self.index
                source.flags["ebullition_hits"] = Counter()
            # 同一行动内分目标累计，群攻首段不会因站位靠后而吃满增伤。
            hits = source.flags["ebullition_hits"]
            mod *= 1 + .40 * min(2, hits[target])
            hits[target] += 1
        if matrices.get("乘势追击", 0) >= 12:
            mod *= 1 + .06 * min(6, len(target.debuffs()))
        if matrices.get("收割", 0) >= 8 and target.fraction > .50:
            ignore_def = 1 - (1 - ignore_def) * .60
        if source.name == "千羽" and slot in (0, 2):
            mod *= 1 + (.008 if slot == 2 else .006) * max(0, source.stat("spd") - target.stat("spd"))
        if source.name == "贝兹比" and slot >= 0 and self.can_trigger(source):
            mod *= 1 + (.40 if primary and match > 0 else .25) * min(6, len(target.debuffs()))
        if source.name == "罗魍" and slot >= 0 and "exaltation" in target.status:
            mod *= 1.40 if slot == 0 else 1.60
        if source.name == "玄骊" and "jade" in source.status and critical and slot in (0, 1):
            mod *= 1.40 if slot == 0 else 1.50
        if source.name == "赫妍" and slot == 2:
            missing = int(max(0, 1 - source.fraction) * 10)
            mod *= 1 + missing * .10
            ignore_def = min(.95, ignore_def + missing * .08)
        if source.name == "奥萨尔" and slot >= 0 and self.can_trigger(source):
            mod *= 1 + source.stacks["menace"] * .075
        if source.name == "炼" and slot >= 0 and self.can_trigger(source):
            mod *= 1 + .12 * min(5, len(source.buffs()))
        if source.name == "闪萝" and slot == 1:
            mod *= 1 + .70 * max(0, 1 - target.fraction)
        if source.name == "玄骐" and slot >= 0 and source.stat("def") > target.stat("def"):
            if "forgetfulness" not in source.status:
                ignore_def = 1 - (1 - ignore_def) * .40
            if slot == 0:
                mod *= 1.40
        if source.flags.get("torment_cast"):
            mod *= 1.20
        if source.name == "莉露摩卡" and slot == 1:
            mod *= 2 - target.fraction
        if source.name == "莉拉姆":
            if slot == 1:
                mod *= 1 + 1.20 * (1 - target.fraction)
            if slot == 2 and target.fraction > .60:
                mod *= 1.50
        if source.name == "魁洛" and slot >= 0:
            mod *= 1 + .40 * target.stacks["fracture"]
            if "forgetfulness" not in source.status:
                mod *= 1 + clamp(.0003 * (source.stat("atk") - target.stat("atk")), 0, .90)
            if slot == 1:
                mod *= 2 - target.fraction
            if slot == 2 and primary:
                mod *= 1.75
        if source.name == "吉安克" and self.reaction and self.can_trigger(source):
            mod *= 1 + min(.40, .06 * source.flags["gianc_steps"])
        if source.name == "柯洛罗" and slot == 2:
            mod *= 1 + .35 * source.stacks["doom_casts"]
        if "chainlock" in target.status and target.status["chainlock"].source is source:
            mod *= 1.30
        if "chainlock" in source.status and source.status["chainlock"].source is target:
            mod *= .70
        mod *= (1 - .05 * target.power("flower")) * (1 + source.power("grace"))
        mod *= .85 if "threat" in target.status else 1
        mod *= .30 if "void" in target.status and (skill.scope == "all" or skill.scope == "split" and hit_index == 2) else 1
        mod *= 1.15 if "nightmare" in target.status else 1
        if slot == 0 and "blade" in target.status:
            mod *= 1.20
        if "fortify" in target.status and match < 0:
            mod *= .80
        if not skill.ignore_passives:
            mod *= 1 - self.mia_reduction(target)
        if self.can_trigger(target, skill.ignore_passives):
            mod *= max(0, 1 - .07 * target.stacks["execution_mode"])
        if target.stacks["jade_sigil"] and slot >= 0:
            if target.flags.get("sigil") != self.chain:
                target.flags["sigil"] = self.chain
                target.stacks["jade_sigil"] -= 1
            mod *= .60
        elif target.flags.get("sigil") == self.chain:
            mod *= .60
        mod *= max(.1, 1 - .18 * target.stacks["flame"])
        if target.gear.matrix.get("不屈之誓", 0) >= 12:
            mod *= .60 if target.fraction < .55 else .80
        # 12-13 回放中墨月两段均触发牧夜行。其他智壳尚无同等证据。
        if source.name == "博尔涅" and (slot >= 0 or skill.name == "墨月") and "forgetfulness" not in source.status:
            flat += .60 * source.max_hp
        raw = direct_damage(source.stat(skill.basis) + flat / coefficient, coefficient,
                            target.stat("def") * (1 - ignore_def),
                            crit_damage if critical else 1, mod, self.scenario.defense_constant)
        audit = None
        if self.audit_hits:
            audit = dict(raw=raw, slot=slot, segment=hit_index+1, reactive=bool(self.reaction),
                         basis=skill.basis, stat=source.stat(skill.basis), coefficient=coefficient,
                         flat=flat, defense=target.stat("def"), ignore=ignore_def,
                         constant=self.scenario.defense_constant, crit_multiplier=crit_damage if critical else 1,
                         modifiers=mod, mia=0 if skill.ignore_passives else self.mia_reduction(target),
                         attacker_status=sorted(source.status), defender_status=sorted(target.status),
                         quill=target.stacks["quill"])
        raw, sanctilin, blocked, scaled = self.mitigate_hit(target, raw)
        mitigated = raw
        guard = target.status.get("guard")
        if guard and guard.source.live and guard.source is not target:
            raw *= .60
            self.lose_hp(source, guard.source, raw * .50, ignore_passives=skill.ignore_passives, reduced=True)
            raw *= .50
        tiamat = self.support(target, "缇亚马特")
        if tiamat and tiamat is not target and not skill.ignore_passives:
            self.lose_hp(source, tiamat, raw * .25, reduced=True)
            raw *= .75
        liliam_seal = source.name == "莉拉姆" and slot == 2
        screen = target.status.get("rain_screen")
        if screen and source.side != target.side and not {"invincible", "iced"} & target.status.keys():
            absorbed = min(raw * .50, screen.power)
            raw -= absorbed
            screen.power -= absorbed
            if screen.power <= 0:
                target.status.pop("rain_screen")
            self.lose_hp(target, source, absorbed, reduced=True)
            self.apply_effect(screen.source, source, E(self.random.choice(("dot", "silence", "forgetfulness")),
                                                     amount=1, turns=1), source)
        if self.events is not None and skill.name == "墨月":
            self.log(f"{source.name} 墨月第{hit_index + 1}段 → {target.name}（结算前伤害 {raw:,.0f}）")
        lost = self.lose_hp(source, target, raw, ignore_passives=skill.ignore_passives, reduced=True,
                            bypass_shield=liliam_seal, audit=audit)
        healed = self.recover_sanctilin(target, sanctilin, blocked)
        if self.damage_events is not None:
            self.record_damage(source, target, f"{skill.name} 第{hit_index+1}段", critical,
                               scaled, blocked, mitigated, raw, lost, healed)
            if audit is not None:
                self.damage_events[-1].update(audit)
        if liliam_seal:
            target.stacks["hp_seal"] += lost
            target.hp = min(target.hp, target.max_hp)
        if slot == 0 and source.name in ("炼", "莉拉姆"):
            self.heal(source, source, lost * (.50 if source.name == "炼" else .60))
        if source.name == "博尔涅" and slot == 0:
            self.heal(source, source, lost * 1.10)
        if source.name == "闪萝" and slot == 2:
            target.stacks["hp_seal"] += lost * .45
            target.hp = min(target.hp, target.max_hp)
        if source.name == "缇亚马特" and slot == 0:
            transformed = skill is TIAMAT_FORM
            bonus = source.hp * (.16 if transformed else .08)
            if not transformed:
                self.lose_hp(source, source, bonus, remove=True)
            lost += self.lose_hp(source, target, bonus)
            if transformed:
                self.heal(source, source, lost * .30)
        if source.name == "赫尔基德" and slot == 1 and "helkid_shield" in source.status:
            added = min(.50 * lost, max(0, 1.50 * source.stat("atk") - source.stacks["helkid_refill"]))
            source.status["helkid_shield"].power += added
            source.stacks["helkid_refill"] += added
        if source.name == "海因里希" and slot >= 0 and target.live and "forgetfulness" not in source.status:
            if target.buffs():
                self.apply_effect(source, target, E("dispel", amount=1, chance=.60), target)
            else:
                self.apply_effect(source, target, E("last_words", amount=1, turns=3, chance=.80), target)
        # The passive can inflict DoT when a skill hit is absorbed or nullified.
        if source.name == "孽女善雅" and (lost or slot >= 0) and "forgetfulness" not in source.status:
            self.apply_effect(source, target, E("dot", amount=1, turns=2), target)
        if "nightmare" in target.status:
            self.heal(source, source, lost * .15)
        if lost:
            fuqiu = self.support(target, "拂秋")
            if fuqiu and "moonlit" in fuqiu.status:
                self.moonlit(fuqiu, target)
            mark = target.status.get("doom_toll")
            if target.live and mark and mark.source.live:
                mark.power += 1
                if mark.power >= 10:
                    target.status.pop("doom_toll")
                    self.pending.append((mark.source, 2, target))
        if target.gear.matrix.get("不屈之誓", 0) >= 12:
            target.stacks["oath_heal"] += lost * .50
        if (target.live and target.name == "维罗妮卡" and not skill.ignore_passives and "forgetfulness" not in target.status
                and target.flags.get("thorn_break_turn") != target.turns):
            target.flags["thorn_break_turn"] = target.turns
            self.meter(target, .60)
        # 一次多段攻击只计一次奋进，同回合的独立追击重新计数。
        if (target.live and target.gear.matrix.get("奋进", 0) >= 8
                and target.flags.get("strive_chain") != (self.index, self.chain)):
            target.flags["strive_chain"] = (self.index, self.chain)
            self.meter(target, .10)
        if target.live and target.flags.get("hit_window") != self.index:
            target.flags["hit_window"] = self.index
            counter = max(target.power("counter"), .25 * (target.gear.matrix.get("荆棘", 0) >= 8))
            counter += .15 if self.support(target, "佩希思") else 0
            if self.can_trigger(target, skill.ignore_passives):
                counter += .12 * target.stacks["execution_mode"]
            if not self.reaction and self.random.random() < counter:
                self.pending.append((target, 0, source))
        if critical:
            if (source.name == "柯卡尔迪" and slot >= 0 and target.live
                    and (not self.reaction or slot == 1)):
                stacks = source.stacks["calamity"]
                bonus = stacks * min(.03 * target.max_hp, .45 * source.stat("atk"))
                if bonus:
                    # Calamity Flame bypasses the PvP damage scaler but counts toward Bloodbath.
                    bonus = self.bloodbath_damage(target, bonus)
                    lost += self.lose_hp(source, target, bonus, reduced=True)
            if source.flags.get("revelation") == self.index:
                self.revelation_hit(source, target)
            if source.name == "荼蘼" and "forgetfulness" not in source.status and "blade" not in target.status:
                self.add_status(source, target, "blade", 1)
            santik = self.support(source, "桑提克")
            if santik:
                self.heal(santik, source, lost * .20)
                if santik.flags.get("santik_hit") != self.index:
                    santik.flags["santik_hit"] = self.index
                    for ally in self.team(source):
                        ally.stacks["santik_crit"] = min(20, ally.stacks["santik_crit"] + 1)
        if source.power("leech") or source.power("shell_leech"):
            self.heal(source, source, lost * (source.power("leech") + source.power("shell_leech")))
        if source.stacks["calamity"] and lost:
            self.heal(source, source, lost * .025 * source.stacks["calamity"])
        if (onslaught := matrices.get("攻势", 0)) >= 8 and lost:
            self.heal(source, source, lost * (.30 if onslaught >= 12 else .12))
        return critical, lost

    def dot_tick(self, target, consume=False):
        dot = target.status.get("dot")
        if not dot:
            return
        sharon = next((x for x in self.team(target, enemy=True) if x.name == "莎朗" and self.can_trigger(x)), None)
        amount = .04 * target.max_hp * dot.power
        if sharon:
            sharon_hp = sharon.flags.get("sharon_start_hp", sharon.gear.hp)
            amount *= 1 + .20 * min(10, int(sharon_hp / 10000))
        loss = self.lose_hp(dot.source, target, amount)
        if sharon and target.live:
            target.stacks["hp_seal"] += .60 * loss
            target.hp = min(target.hp, target.max_hp)
        if consume:
            target.status.pop("dot", None)

    def bomb_pop(self, target):
        bomb = target.status.pop("bomb", None)
        if bomb:
            caster = bomb.source
            base = .30 * caster.max_hp + min(.25 * target.max_hp, .30 * caster.max_hp)
            # The skill describes indirect damage, without a true-damage property.
            amount = direct_damage(base, 1, target.stat("def"), defense_constant=self.scenario.defense_constant)
            self.lose_hp(caster, target, amount)
            if target.live:
                self.add_status(caster, target, "def_down", 1)
                self.add_status(caster, target, "stun", 1)
            self.meter(caster, .25)
            return True
        return False

    def effect_targets(self, actor, effect, primary, hit, targets):
        allies = self.team(actor)
        if effect.target == "hit":
            return [hit] if hit is not None else targets
        if effect.target == "primary":
            return [primary] if primary is not None else []
        if effect.target == "allies":
            return allies
        if effect.target == "other_allies":
            return [ally for ally in allies if ally is not actor]
        if effect.target == "threatened":
            return [ally for ally in allies if "threat" in ally.status]
        if effect.target in ("random_ally", "random_two"):
            return self.random.sample(allies, min(len(allies), 1 if effect.target == "random_ally" else 2))
        if effect.target == "lowest_meter":
            return [min(allies, key=lambda ally: ally.meter)] if allies else []
        if effect.target == "longest_cd":
            return [max(allies, key=lambda ally: max(ally.cd))] if allies else []
        if effect.target == "highest_def":
            return [max(allies, key=lambda ally: ally.stat("def"))] if allies else []
        if effect.target in ("highest_atk", "highest_other_atk"):
            choices = [ally for ally in allies if ally is not actor and not ally.flags.get("jolt_spirit")]
            if effect.target == "highest_atk" and not actor.flags.get("jolt_spirit"):
                choices.append(actor)
            return [max(choices, key=lambda ally: ally.stat("atk"))] if choices else []
        if effect.target == "self":
            return [actor]
        if effect.target == "guarded":
            return [x for x in allies if "guard" in x.status and x.status["guard"].source is actor]
        if effect.target == "most_debuffs":
            return [max(allies, key=lambda x: (len(x.debuffs()), -x.fraction))] if allies else []
        if effect.target == "fragile":
            others = [x for x in allies if x is not actor]
            return [min(others, key=lambda x: x.max_hp)] if others else []
        if effect.target in ("lowest", "lowest_two"):
            return sorted(allies, key=lambda x: x.fraction)[:1 if effect.target == "lowest" else 2]
        raise ValueError(f"Unknown target selector: {effect.target}")

    def apply_effect(self, actor, target, effect, primary):
        if not target.live or "exile" in target.status:
            return
        kind, amount, turns = effect.kind, effect.amount, effect.turns
        if target.flags.get("jolt_spirit") and actor.side != target.side:
            return
        if kind in BUFFS:
            self.buff(actor, target, kind, turns, amount)
            return
        if kind in DEBUFFS:
            absolute = kind in ("bomb", "exaltation", "exile", "casket")
            if kind == "exile" and len(self.team(target)) <= 1:
                return
            if kind in CONTROL and (target.stacks["jade_sigil"] or target.flags.get("sigil") == self.chain):
                return
            bypass = absolute or (actor.name == "罗魍" and "exaltation" in target.status
                                  and kind in ("atk_down", "spd_down"))
            chance = effect.chance
            if actor.name == "玄骐" and actor.stat("def") > target.stat("def"):
                chance *= 2
            if not self.resist(actor, target, chance, bypass):
                if kind in ("exaltation", "casket", "exile"):
                    for enemy in self.team(actor, enemy=True):
                        old = enemy.status.get(kind)
                        if old and old.source is actor:
                            enemy.status.pop(kind)
                value = actor.max_hp * .18 if kind == "wither" else amount
                self.add_status(actor, target, kind, turns, value)
                if kind == "exile":
                    self.add_status(actor, actor, "spd_steal", turns, target.gear.spd * .20)
            return
        if kind in ("meter_down", "steal_meter", "steal_meter_group", "hack_steal", "casket_steal", "lowan_taunt"):
            chance = effect.chance
            if kind == "casket_steal" and "casket" in target.status:
                chance, amount = 1, amount * 2
            if kind == "hack_steal":
                amount = .40 if "hacked" in target.status else .10 * target.power("hacking")
            if kind == "lowan_taunt":
                marked = "exaltation" in target.status
                chance *= 2 if marked else 1
                if marked:
                    self.meter(actor, .40)
            cap = self.scenario.danvery_steal_cap if actor.name == "丹弗里" and kind == "steal_meter_group" else .90
            if not self.resist(actor, target, chance, proc_cap=cap):
                if kind == "lowan_taunt":
                    self.add_status(actor, target, "taunt", turns)
                else:
                    stolen = self.meter(target, -amount)
                    if kind in ("steal_meter_group", "hack_steal"):
                        allies = self.team(actor)
                        for ally in allies:
                            self.meter(ally, stolen / len(allies))
                    elif kind != "meter_down":
                        self.meter(actor, stolen)
            return
        if kind == "hack":
            if "hacked" not in target.status and not self.resist(actor, target):
                self.add_status(actor, target, "hacking", 999, min(3, target.power("hacking") + int(amount)))
            return
        if kind in ("dispel", "casket_dispel", "steal_buff", "xiada_steal"):
            chance = effect.chance
            if actor.name == "玄骐" and actor.stat("def") > target.stat("def"):
                chance *= 2
            if kind == "xiada_steal":
                chance = .80 if actor.stacks["flame"] == 3 else .40
                amount = 1
            if kind == "casket_dispel" and "casket" in target.status:
                amount = 99
            if not self.resist(actor, target, chance, dispelling=True):
                self.dispel(actor, target, amount, kind in ("steal_buff", "xiada_steal"))
            return
        if kind in ("cooldown", "skill_cd", "maximize_cd") and actor.side != target.side:
            jade = any("jade" in ally.status for ally in self.team(target))
            if not jade and not self.resist(actor, target, effect.chance):
                if kind == "maximize_cd":
                    for i, skill in enumerate(target.hero.skills):
                        if skill.cd:
                            base_cd = skill.cd
                            if target.name == "夏妲" and i == 2:
                                base_cd = max(1, base_cd - target.stacks["flame"])
                            target.cd[i] = max(target.cd[i], base_cd + 1)
                else:
                    self.lower_cd(target, int(amount), include_shell=kind == "cooldown")
            return
        if kind == "kethos_cd":
            if not self.resist(actor, target, 1 if actor.max_hp > target.max_hp else .50):
                self.lower_cd(target, 1)
            return
        if kind == "transfer_debuffs":
            if not self.resist(actor, target, effect.chance):
                for key in [name for name in actor.debuffs() if name not in UNDISPELLABLE][:int(amount)]:
                    state = actor.status.pop(key)
                    self.add_status(actor, target, key, state.expires - actor.turns, state.power)
            return
        if kind == "mio_meter":
            if not self.resist(actor, target, effect.chance):
                if target is primary:
                    self.meter(actor, self.meter(target, -.50))
                else:
                    allies = self.team(actor)
                    stolen = self.meter(target, -.25)
                    for ally in allies:
                        self.meter(ally, stolen / len(allies))
            return
        if kind == "helkid_stun":
            if not self.resist(actor, target, 1 if "helkid_shield" in actor.status else effect.chance):
                self.add_status(actor, target, "stun", turns)
            return
        if effect.chance < 1 and not (kind == "extend_debuff" and actor.side != target.side) and self.random.random() >= effect.chance:
            return
        if kind == "meter":
            self.meter(target, amount)
        elif kind == "extra":
            target.flags["extra"] = True
        elif kind in ("data_advance", "data_cooldown"):
            others = [ally for ally in self.team(actor, others=True) if not ally.flags.get("jolt_spirit")]
            for _ in range(int(amount)) if others else ():
                if kind == "data_advance":
                    ally = min(others, key=lambda unit: unit.meter)
                    self.meter(ally, .12)
                else:
                    ally = max(others, key=lambda unit: sum(unit.cd))
                    self.lower_cd(ally, -1, include_shell=False)
                ally.stacks["data_stream"] = min(12, ally.stacks["data_stream"] + 1)
            if kind == "data_advance":
                actor.stacks["backup"] = min(6, actor.stacks["backup"] + 5)
        elif kind == "lily_basic":
            allies = self.team(actor, others=True)
            self.meter(actor, .20)
            if allies:
                self.meter(min(allies, key=lambda unit: unit.meter), .20)
        elif kind == "twin_trick":
            marked = actor.flags.get("twin")
            if marked is target:
                self.buff(actor, target, "crit_damage_up", 3)
                actor.flags["extra_ally"] = target
            else:
                actor.flags["twin"] = target
            for ally in self.team(actor):
                self.buff(actor, ally, "spd_up", 2)
        elif kind == "twin_reset":
            if (ally := actor.flags.get("twin")) and ally.live:
                for i in range(1, 3):
                    if ally.name != "梨梨" or i != 2:
                        ally.cd[i] = 0
                if ally.gear.shell != "琥珀":
                    ally.shell_cd = 0
        elif kind == "claim_advance":
            if not any(key not in UNDISPELLABLE for key in target.debuffs()):
                self.meter(target, amount)
        elif kind == "claim_knell":
            allies = self.team(actor)
            cleansed = set()
            for ally in allies:
                before = set(ally.debuffs()) - UNDISPELLABLE
                self.cleanse(ally, 99)
                cleansed.update(before.difference(ally.debuffs()))
            health = actor.max_hp * (.16 + .03 * len(cleansed))
            for enemy in self.team(actor, enemy=True):
                self.lose_hp(actor, enemy, health, remove=True)
                self.apply_effect(actor, enemy, E("meter_down", amount=.10 + .03 * len(cleansed)), primary)
            for ally in allies:
                self.heal(actor, ally, health)
        elif kind == "cleanse":
            self.cleanse(target, amount)
        elif kind == "oryes_cleanse":
            count = self.cleanse(target, 3)
            if count:
                self.buff(actor, target, "hot", 2, .08 * count)
        elif kind in ("heal", "heal_caster", "whale_heal", "areal_advance", "areal_ward"):
            base = actor.max_hp if kind == "heal_caster" else target.max_hp
            value = base * amount
            if kind == "whale_heal":
                value *= 1 + .20 * min(3, len(target.buffs()))
            missing = target.max_hp - target.hp
            _, crit = self.heal(actor, target, value, critical=actor.name == "艾莉尔")
            if kind == "areal_ward" and crit:
                ward_target = min(self.team(actor), key=lambda unit: unit.fraction)
                self.buff(actor, target, "soul_ward", 2 if target is ward_target else 1)
            if kind == "areal_advance":
                self.meter(target, .25 if value > missing else .15)
        elif kind in ("shield_hp", "shield_caster", "shield_def"):
            base = {"shield_hp": target.max_hp, "shield_caster": actor.max_hp, "shield_def": actor.stat("def")}[kind]
            self.shield(actor, target, amount * base, turns)
        elif kind == "nin_shield":
            length = turns + (target is min(self.team(actor), key=lambda x: x.fraction))
            self.buff(actor, target, "atk_up" if target.gear.atk > target.gear.defense else "def_up", length)
            self.buff(actor, target, "immune", length - 1)
            self.shield(actor, target, actor.max_hp * amount, length)
            self.buff(actor, target, "rime_damage", length)
        elif kind == "equalize":
            if target is actor:
                allies = self.team(actor)
                average = sum(x.fraction for x in allies) / len(allies)
                for ally in allies:
                    ally.hp = ally.max_hp * average
        elif kind in ("cooldown", "skill_cd"):
            self.lower_cd(target, int(amount), include_shell=kind == "cooldown")
        elif kind.startswith("extend_"):
            matching = target.buffs() if kind == "extend_buff" else target.debuffs()
            if actor.side != target.side and self.resist(actor, target, effect.chance):
                return
            for key in matching:
                if key not in CONTROL and key not in UNDISPELLABLE and key not in ("soul_ward", "invincible"):
                    status = target.status[key]
                    status.expires += int(amount)
                    if status.expires <= target.turns:
                        target.status.pop(key)
        elif kind == "guard":
            self.guard(actor, target, turns)
        elif kind in ("guard_transfer", "guard_steal"):
            guarded = next((x for x in self.team(actor) if "guard" in x.status and x.status["guard"].source is actor), None)
            if guarded:
                if kind == "guard_transfer":
                    for status in guarded.debuffs():
                        if status not in UNDISPELLABLE:
                            moved = guarded.status.pop(status)
                            self.add_status(actor, target, status, moved.expires - guarded.turns, moved.power)
                else:
                    for buff in target.buffs():
                        if buff == "flower":
                            continue
                        moved = target.status.pop(buff)
                        self.buff(actor, guarded, buff, moved.expires - target.turns, moved.power)
                    if not self.resist(actor, target):
                        self.meter(guarded, self.meter(target, -amount))
        elif kind == "hp_cost":
            cost = target.hp * amount
            target.hp = max(1, target.hp - cost)
            self.bloodshed(target, cost)
        elif kind == "heal_missing":
            self.heal(actor, target, (target.max_hp - target.hp) * amount)
        elif kind == "rain_debuffs":
            if not self.resist(actor, target, effect.chance):
                for debuff in self.random.sample(("dot", "silence", "forgetfulness"), 2):
                    self.add_status(actor, target, debuff, turns, 1 if debuff == "dot" else 0)
        elif kind == "fortune":
            for ally in self.team(actor):
                for key in self.random.sample(("immune", "invincible", "hot"), 2):
                    self.buff(actor, ally, key, 1, .15 if key == "hot" else 0)
        elif kind == "tiamat_shield":
            self.buff(actor, target, "hot", turns, .15)
            self.shield(actor, target, actor.flags["tiamat_shield"], turns)
        elif kind == "beyontin_turn":
            self.beyontin_turn(actor)
        elif kind == "sylvia_reset":
            for unit in self.units:
                if unit.live:
                    for key in unit.status.keys() & RESETTABLE_EFFECTS:
                        unit.status.pop(key)
                    unit.meter = .20 if unit.side == actor.side else 0
        elif kind == "extend_dot":
            if target.power("dot"):
                target.status["dot"].expires += int(amount)
        elif kind == "settle_dots":
            dot = target.status.get("dot")
            if dot:
                for _ in range(max(1, dot.expires - target.turns)):
                    self.dot_tick(target)
                target.status.pop("dot", None)
        elif kind == "threat":
            for ally in self.team(actor):
                ally.status.pop("threat", None)
            self.add_status(actor, target, kind, 999, turns)
        elif kind == "moonlit_trigger":
            self.moonlit(actor, target, forced=True)
        elif kind == "wrath":
            self.gain_wrath(target, int(amount))
        elif kind == "helkid_shield":
            if "block" not in target.status:
                shield = actor.stat("atk") * amount * self.shield_received(target)
                self.add_status(actor, target, kind, turns, shield)
                actor.stacks["helkid_refill"] = 0
                if actor is target:
                    self.add_status(actor, target, "scorn", turns)
        elif kind == "trigger_dots":
            self.dot_tick(target)
        elif kind == "lilith_bonus":
            bonus = min(target.max_hp * .25, actor.max_hp * .30)
            matchup = affinity(actor.hero.affinity, target.hero.affinity)
            damage = direct_damage(bonus, 1, target.stat("def"), modifiers=1 + .15 * matchup,
                                   defense_constant=self.scenario.defense_constant)
            self.lose_hp(actor, target, damage)
        elif kind == "bomb_pop":
            self.bomb_pop(target)
            if not self.resist(actor, target):
                self.meter(target, -1)
        elif kind == "missing_hp_hit":
            bonus = min(target.max_hp - target.hp, actor.stat("atk") * amount)
            self.lose_hp(actor, target, bonus / (1.05 + target.stat("def") / 1000))
        elif kind == "follow":
            self.pending.append((actor, 0, target))
        elif kind == "spread":
            if target is not actor:
                for key in actor.buffs():
                    status = actor.status[key]
                    self.buff(actor, target, key, status.expires - actor.turns, status.power)
        elif kind == "torment":
            self.torment(target, int(amount))
        elif kind == "execute":
            if target.fraction < amount:
                self.lose_hp(actor, target, target.hp, remove=True, force=True)
        elif kind == "fester":
            if not self.resist(actor, target, unavoidable=actor.name == "伯诺瓦"):
                target.stacks["fester"] = min(30, target.stacks["fester"] + int(amount))
        elif kind == "fracture":
            target.stacks["fracture"] = min(3, target.stacks["fracture"] + 1)
        elif kind in ("presence", "menace"):
            before = target.max_hp
            target.stacks[kind] = min(20, target.stacks[kind] + int(amount))
            target.hp = min(target.max_hp, target.hp * target.max_hp / before)
        elif kind == "quill":
            if not self.resist(actor, target):
                target.stacks["quill"] = min(10, target.stacks["quill"] + int(amount))
        elif kind in ("jade", "shroud", "hacked", "moonlit"):
            self.add_status(actor, target, kind, turns)
        else:
            raise ValueError(f"Unhandled skill effect: {kind}")

    def secondary_pool(self, foes):
        eligible = [enemy for enemy in foes if not enemy.flags.get("jolt_spirit")]
        return [enemy for enemy in eligible if "void" not in enemy.status] or eligible

    def cast_skill(self, actor, slot):
        if actor.name == "缇亚马特" and actor.flags.get("tiamat_form"):
            return TIAMAT_FORM
        return actor.hero.skills[slot]

    def cast(self, actor, slot, primary=None, reactive=False):
        if not actor.live or not self.team(actor, enemy=True):
            return
        self.chain += 1
        self.reaction = reactive
        skill = self.cast_skill(actor, slot)
        if skill is TIAMAT_FORM and not reactive:
            actor.flags["purge_cast"] = True
        detonating = actor.name == "莉莉斯" and slot == 1 and not reactive
        if not primary or not primary.live or primary.flags.get("jolt_spirit"):
            primary = self.choose_target(actor, ignore=skill.ignore_def >= .60, prefer_bomb=detonating)
        if primary is None and skill.hits:
            return
        targets = ([enemy for enemy in self.team(actor, enemy=True) if "exile" not in enemy.status]
                   if skill.hits and skill.scope == "all" else ([primary] if skill.hits else []))
        if actor.name == "吉安克" and slot == 2 and primary in targets:
            targets.remove(primary)
            targets.insert(0, primary)
        if detonating and self.scenario.targeting != "affinity_first" and "bomb" not in primary.status:
            bomb_targets = [enemy for enemy in self.team(actor, enemy=True) if "bomb" in enemy.status]
            if bomb_targets:
                primary = min(bomb_targets, key=lambda enemy: enemy.fraction)
        self.skill_counts[actor.name, slot + 1, reactive] += 1
        actor.flags["torment_cast"] = actor.name == "瑞玛丽" and slot == 2 and reactive
        self.log(f"{actor.name} {'触发' if reactive else '施放'} S{slot + 1} {skill.name}"
                 + (f" → {primary.name}" if skill.hits and primary else ""))
        hits = skill.hits + ((1,) * actor.stacks["flame"] if actor.name == "夏妲" and slot == 2 else ())
        if actor.name == "博尔涅" and slot == 2:
            hits += (2.5,) * max(0, 4 - len(targets))
        per_target_crit = {}
        total_lost = 0
        repeat_hits = Counter()
        if actor.name == "炼" and slot == 1:
            hits += (1.8,) * min(3, len(actor.buffs()))
        if actor.name == "缇亚马特" and slot == 1:
            cost = actor.hp * .25
            actor.flags["tiamat_shield"] = cost * (1.20 + .05 * actor.stacks["bloodshed"])
            self.lose_hp(actor, actor, cost, remove=True)
        if actor.name == "柯洛罗" and slot == 2:
            actor.flags["doom_hit"] = primary
            for enemy in self.team(actor, enemy=True):
                old = enemy.status.get("doom_toll")
                if old and old.source is actor and primary is not enemy:
                    enemy.status.pop("doom_toll")

        def run_effect(effect, target=None, critical=False, phase="施法后"):
            if effect.condition == "crit" and not critical:
                return
            if effect.condition == "no_buffs" and target and target.buffs():
                return
            if effect.condition == "crit_doubles" and critical:
                effect = E(effect.kind, effect.target, effect.amount, effect.turns, min(1, effect.chance * 2))
            for item in self.effect_targets(actor, effect, primary, target, targets):
                applied = effect
                if actor.name == "席琳丝" and slot == 2 and item is primary:
                    applied = E(effect.kind, effect.target, effect.amount, 3, effect.chance)
                if self.decisions is None:
                    self.apply_effect(actor, item, applied, primary)
                    continue
                previous = self.effect_context
                self.effect_context = (effect.kind, phase)
                try:
                    self.apply_effect(actor, item, applied, primary)
                finally:
                    self.effect_context = previous

        before, steps, after = effect_schedule(skill.effects, len(hits))
        self.unending_window = []
        for effect in before:
            run_effect(effect, phase="施法前")
        for hit_index, coefficient in enumerate(hits):
            hit_targets = targets
            if skill.scope in ("random", "split"):
                foes = [enemy for enemy in self.team(actor, enemy=True) if "exile" not in enemy.status]
                if not foes:
                    break
                selectable = self.secondary_pool(foes)
                if not selectable and (skill.scope == "random" or hit_index == 1):
                    continue
                if skill.scope == "random":
                    hit_targets = [self.random.choice(selectable)]
                elif hit_index == 0:
                    hit_targets = [primary]
                elif hit_index == 1:
                    hit_targets = [self.random.choice(selectable)]
                else:
                    hit_targets = foes
            for target in hit_targets:
                if not target.live:
                    continue
                if target.stacks["essence"] and target.flags.get("essence_block") != self.chain:
                    target.stacks["essence"] -= 1
                    target.flags["essence_block"] = self.chain
                scale = 1 - .15 * min(3, repeat_hits[target]) if skill.scope == "random" else 1
                repeat_hits[target] += 1
                crit, lost = self.damage_hit(actor, target, skill, coefficient * scale, hit_index, target is primary, slot)
                total_lost += lost
                per_target_crit[target] = per_target_crit.get(target, False) or crit
                for effect in steps[hit_index]:
                    per_target = effect.target not in ("self", "most_debuffs") or actor.name == "贝兹比"
                    if per_target or target is primary:
                        run_effect(effect, target, crit, f"第{hit_index+1}段" if self.decisions is not None else "")
        if actor.name == "伯诺瓦" and slot != 0:
            for target in targets:
                if target.live and target.stacks["fester"]:
                    coefficient = .40 * target.stacks["fester"]
                    if affinity(actor.hero.affinity, target.hero.affinity) > 0:
                        coefficient *= 1.30
                    self.lose_hp(actor, target, actor.stat("atk") * coefficient)
        for effect in after:
            run_effect(effect, critical=any(per_target_crit.values()))
        if actor.name == "纳伽兰" and slot == 1 and primary:
            if primary.live and primary.fraction < .15:
                self.lose_hp(actor, primary, primary.hp, remove=True, force=True)
            for ally in ([actor] if primary.live else self.team(actor)):
                self.heal(actor, ally, actor.max_hp * .50)
        if actor.name == "柯卡尔迪" and (not reactive or slot == 1):
            actor.stacks["calamity"] = min(16, actor.stacks["calamity"] + (1, 2, 3)[slot])
        if actor.name == "多琪" and slot == 0 and not reactive:
            actor.stacks["backup"] = min(6, actor.stacks["backup"] + 1)
        if actor.name == "梨梨" and slot == 0 and not reactive and primary and primary.live:
            twin = actor.flags.get("twin")
            if twin and twin.live:
                self.pending.append((twin, 0, primary))
        if actor.name == "柯洛罗" and slot == 2:
            actor.stacks["doom_casts"] = min(3, actor.stacks["doom_casts"] + 1)
            actor.flags.pop("doom_hit", None)
        if actor.name == "莉露摩卡" and slot == 2 and primary:
            for foe in self.team(actor, enemy=True):
                self.lose_hp(actor, foe, total_lost * (.33 if primary.live else 1))
        if actor.name == "闪萝" and slot == 1:
            for ally in self.team(actor):
                self.shield(actor, ally, total_lost * .40, 1)
        if actor.name == "莉拉姆" and not reactive and primary and primary.fraction < .30:
            if "forgetfulness" not in actor.status:
                self.meter(actor, .60)
                self.buff(actor, actor, "crit_damage_up", 1)
        if actor.name == "魁洛" and slot == 1 and primary and not primary.live:
            self.meter(actor, .60)
        if actor.name == "莉拉姆" and slot == 1 and primary:
            if primary.fraction < .25:
                for foe in self.team(actor, enemy=True):
                    self.apply_effect(actor, foe, E("stun", turns=1), primary)
            elif primary.fraction < .70:
                self.apply_effect(actor, primary, E("stun", turns=1), primary)
        self.finish_unending()
        if reactive and actor.gear.shell == "厄鸦" and primary and primary.live and skill.hits:
            self.damage_hit(actor, primary, Skill("厄鸦", basis="def"), 2.1 if self.scenario.awakened else 2)
        if reactive and actor.name == "赫妍" and slot == 2:
            actor.stacks["glance"] = min(3, actor.stacks["glance"] + 1)
        actor.flags["torment_cast"] = False
        palin = self.support(actor, "佩希思")
        if palin and skill.hits and actor.live:
            self.meter(actor, .10)
            if reactive and actor.flags.get("palin_heal") != self.index:
                actor.flags["palin_heal"] = self.index
                self.heal(palin, actor, actor.max_hp * .15)
        if not reactive and skill.hits:
            for ally in self.team(actor):
                # 12-14 美梦对踯躅街，荼蘼自己的主动攻击也能触发刃心花。
                if (ally.name == "荼蘼" and primary.live and per_target_crit.get(primary) and "blade" in primary.status
                        and "forgetfulness" not in ally.status and ally.flags.get("rosa_follow_turn") != self.index):
                    ally.flags["rosa_follow_turn"] = self.index
                    self.pending.append((ally, 0, primary))
                if ally is actor:
                    continue
                if ally.name == "玄骊" and "jade" in ally.status and primary.live:
                    self.pending.append((ally, 0, primary))
                if (ally.name == "罗喉" and primary.live and self.can_trigger(ally)
                        and ally.stacks["wrath"] and self.random.random() < .60):
                    wrath = ally.stacks["wrath"]
                    ally.stacks["wrath"] -= 2 if wrath >= 6 else 1
                    keys = [key for key in actor.debuffs() if key not in UNDISPELLABLE]
                    for key in keys[:2 if wrath >= 6 else 1 if wrath >= 4 else 0]:
                        status = actor.status.pop(key)
                        if not self.resist(ally, primary):
                            self.add_status(ally, primary, key, status.expires - actor.turns, status.power)
                    self.pending.append((ally, 0, primary))
                if (ally.name == "吉安克" and primary.live and "forgetfulness" not in ally.status
                        and self.random.random() < .15 * ally.flags["gianc_steps"]):
                    self.pending.append((ally, 0, primary))
                if ally.flags.get("jolt_spirit") and primary.live and self.random.random() < .75:
                    self.pending.append((ally, 0, primary))
            if actor.name == "夜离" and self.can_trigger(actor) and any(per_target_crit.values()):
                chance = 1.0
                while primary.live and actor.live and self.random.random() < chance:
                    self.skill_counts[actor.name, 2, True] += 1
                    self.cast(actor, 0, primary, reactive=True)
                    chance *= .70
        return primary

    def select_skill(self, actor):
        slot = self.skill_priority(actor)
        if self.decisions is not None:
            ready = "、".join(f"S{i+1}" for i, skill in enumerate(actor.hero.skills)
                             if not skill.passive and not actor.cd[i])
            reason = {"s2":"S2 优先","tactical":"条件策略"}.get(self.scenario.policy,"S3 优先")
            if actor.flags.get("jolt_spirit"):
                reason = "闪灵"
            elif {"taunt","hacked","silence"} & actor.status.keys() or actor.flags.get("tiamat_form"):
                reason = "强制普攻"
            elif actor.name in HEALERS:
                reason = f"全队最低血量 {min(u.fraction for u in self.team(actor)):.1%}"
            elif actor.name in ("梨梨","孽女善雅","艾罗安"):
                reason = "角色优先级"
            self.decision(actor, f"可用 {ready} · {reason} → S{slot+1}")
        return slot

    def skill_priority(self, actor):
        if actor.flags.get("jolt_spirit"):
            return self.random.choice((1, 2))
        ready = [i for i, skill in enumerate(actor.hero.skills) if actor.cd[i] == 0 and not skill.passive]
        if {"taunt", "hacked", "silence"} & actor.status.keys() or actor.flags.get("tiamat_form"):
            return 0
        health_floor = self.scenario.healer_hp_floor
        if (health_floor is not None and actor.name in HEALERS
                and all(ally.fraction >= health_floor for ally in self.team(actor))):
            # 米娅保留群疗 S3，优先用 S2 群体驱散、退条。
            if actor.name == "米娅" and 1 in ready:
                return 1
            return 0
        if actor.name == "梨梨" and 1 in ready:
            twin = actor.flags.get("twin")
            if not twin or not twin.live:
                return 1
        if actor.name == "孽女善雅" and self.scenario.sania_s2_priority and 1 in ready:
            return 1
        if actor.name == "艾罗安" and (self.scenario.policy == "tactical" or self.scenario.airon_guard_priority):
            guarded = next((x for x in self.team(actor) if "guard" in x.status), None)
            if 1 in ready and (not guarded or guarded.status["guard"].expires <= guarded.turns + 1
                               or guarded.fraction < .65):
                return 1
            return 2 if 2 in ready else 0
        default = (1, 2, 0) if self.scenario.policy == "s2" else (2, 1, 0)
        if self.scenario.policy != "tactical":
            return next(i for i in default if i in ready)

        allies = self.team(actor)
        enemies = self.team(actor, enemy=True)
        fraction = sum(x.fraction for x in allies) / len(allies)
        low = min(x.fraction for x in allies)
        debuffs = sum(len(x.debuffs()) for x in allies)
        wounded = sum(x.fraction < .78 for x in allies)
        hostile_buffs = sum(len(x.buffs()) for x in enemies)
        if actor.name == "欧里亚斯" and 2 in ready and debuffs < 2 and fraction > .85 and len(allies) > 1:
            return 1 if 1 in ready else (2 if actor.turns == 1 else 0)
        if actor.name == "凌罗":
            if 2 in ready and (actor.turns == 1 or debuffs >= 2 or wounded >= 2):
                return 2
            if 1 in ready and (fraction < .88 or low < .65):
                return 1
            return 2 if 2 in ready and low < .8 else 0
        if actor.name == "米娅":
            allies_on_cd = sum(any(x.cd) for x in allies if x is not actor)
            if 2 in ready and (fraction < .90 or debuffs >= 2 or allies_on_cd >= 2):
                return 2
            return 1 if 1 in ready else 0
        if actor.name == "宁芙涅" and 1 in ready and (debuffs >= 2 or low < .60):
            return 1
        if actor.name == "宁芙涅":
            return 2 if 2 in ready else (1 if 1 in ready and fraction < .9 else 0)
        if actor.name == "艾莉尔":
            if 2 in ready and (actor.turns == 1 or fraction < .90 or "shroud" not in actor.status):
                return 2
            if 1 in ready and (low < .68 or wounded >= 2):
                return 1
            return 0
        if actor.name == "维罗妮卡" and 1 in ready and (hostile_buffs == 0 or low < .42):
            return 1
        if actor.name == "莉莉斯" and 1 in ready and any("bomb" in x.status for x in enemies):
            return 1
        if actor.name == "克洛斯" and 1 in ready and any(x.power("hacking") >= 2 or "hacked" in x.status for x in enemies):
            return 1
        if actor.name == "弥瑟亚" and 1 in ready and len(enemies) == 1 and enemies[0].fraction < .45:
            return 1
        if actor.name == "奥萨尔" and 1 in ready and (hostile_buffs >= 3 or len(enemies) >= 3):
            return 1
        return next(i for i in default if i in ready)

    def before_turn(self, actor):
        if actor.name == "席琳丝":
            for ally in self.team(actor):
                curtain = ally.status.get("rain_screen")
                if curtain and curtain.source is actor:
                    ally.status.pop("rain_screen")
        if "exile" in actor.status:
            return
        if "iced" in actor.status:
            actor.status.pop("iced")
            self.heal(actor, actor, actor.max_hp * .50)
        self.dot_tick(actor)
        if not actor.live:
            return
        if actor.stacks["oath_heal"]:
            self.heal(actor, actor, actor.stacks.pop("oath_heal"))
        if actor.power("hot"):
            self.heal(actor.status["hot"].source, actor, actor.max_hp * actor.power("hot"))
        if actor.power("whale"):
            self.heal(actor, actor, actor.max_hp * .05 * actor.power("whale"))
        allies = self.team(actor)
        doki = self.support(actor, "多琪")
        if (doki and doki is not actor and doki.stacks["backup"]
                and any(key not in UNDISPELLABLE for key in actor.debuffs())):
            doki.stacks["backup"] -= 1
            self.cleanse(actor, 99)
            actor.stacks["data_stream"] = min(12, actor.stacks["data_stream"] + 1)
        for ally in allies:
            if ally.name == "艾莉尔" and "shroud" in ally.status:
                self.cleanse(actor, 2)
                self.heal(ally, actor, actor.max_hp * .10, critical=True)
        if actor.name == "水生绫" and "forgetfulness" not in actor.status:
            for ally in allies:
                if self.cleanse(ally, 2):
                    self.heal(actor, ally, ally.max_hp * .15)
                    self.meter(ally, .10)
        if actor.gear.matrix.get("时光驾驭", 0) >= 12:
            if self.random.random() < .35:
                self.lower_cd(actor, -1, include_shell=False)
        elif any("jade" in x.status for x in allies) and self.random.random() < .35:
            self.lower_cd(actor, -1)
        if actor.gear.shell == "噬身之蛇" and actor.fraction > .50 and "warded_light" not in actor.status:
            actor.stacks["ouro"] = min(7 if self.scenario.awakened else 6, actor.stacks["ouro"] + 1)
            actor.stacks["ouro_spd"] = actor.stacks["ouro"] * (12 if self.scenario.awakened else 9)
        if actor.shell_cd or "warded_light" in actor.status:
            return
        shell = actor.gear.shell
        if shell == "最强音" and actor.stacks["fortissimo"]:
            wounded = [ally for ally in allies if ally.fraction < .60]
            if wounded:
                total = actor.stacks.pop("fortissimo")
                for ally in wounded:
                    self.heal(actor, ally, total / len(wounded), store=False)
                actor.shell_cd = 2
        if shell == "天角兽" and actor.debuffs():
            count = self.cleanse(actor, 99 if self.scenario.awakened else 2)
            self.buff(actor, actor, "alicorn_res", 2, count * (.25 if self.scenario.awakened else .20))
            actor.shell_cd = 4
        elif shell == "超新星":
            self.add_status(actor, actor, "supernova_healing", 2, .35 if self.scenario.awakened else .30)
            actor.shell_cd = 4
        elif shell == "月魄灵兔":
            actor.stacks["essence"] = min(5, actor.stacks["essence"] + (3 if self.scenario.awakened else 2))
            actor.shell_cd = 3
        elif shell == "宝剑七":
            self.add_status(actor, actor, "seven_swords", 2, .50 if self.scenario.awakened else .40)
            actor.shell_cd = 3
        elif shell == "墨月":
            # 按攻击力锁定，能命中虚无中的目标。角色主动技能仍走 choose_target。
            foes = [enemy for enemy in self.team(actor, enemy=True)
                    if not enemy.flags.get("jolt_spirit") and not {"exile", "iced"} & enemy.status.keys()]
            if foes:
                target = max(foes, key=lambda enemy: enemy.stat("atk"))
                self.unending_window = []
                for hit_index in range(2):
                    if not target.live:
                        break
                    self.damage_hit(actor, target, Skill(shell), 1 if self.scenario.awakened else .80,
                                    hit_index, flat=2500 if self.scenario.awakened else 2000)
                self.finish_unending()
                actor.flags["dark_moon_turn"] = actor.turns
                actor.shell_cd = 3
        elif shell == "匠":
            self.buff(actor, actor, "artisan_def", 2, 700)
            shield = actor.stat("def") * (4.0 if self.scenario.awakened else 3.5)
            for ally in {actor, min(allies, key=lambda x: x.fraction)}:
                self.shield(actor, ally, shield, 2)
            actor.shell_cd = 3
        elif shell == "伯爵":
            attack = 1200 + .10 * actor.stat("atk") if self.scenario.awakened else 1000
            self.buff(actor, actor, "count_atk", 2, attack)
            self.buff(actor, actor, "shell_leech", 2, .10)
            actor.shell_cd = 4

    def prepare_cast(self, actor, slot):
        sleight = actor.status.get("psi_sleight")
        if sleight:
            if slot == 0:
                self.lose_hp(sleight.source, actor, min(actor.max_hp * .25, max(0, actor.hp - 1)), remove=True)
            else:
                for ally in self.team(actor):
                    if ally.name != "莉拉姆":
                        self.lower_cd(ally, 2, include_shell=False)
            for ally in self.team(actor):
                ally.status.pop("psi_sleight", None)
        if actor.flags.get("jolt_spirit"):
            return
        base_cd = actor.hero.skills[slot].cd
        if actor.name == "夏妲" and slot == 2:
            base_cd = max(1, base_cd - actor.stacks["flame"])
        if base_cd:
            if actor.gear.shell == "万魔法典" and actor.shell_cd == 0 and "warded_light" not in actor.status:
                actor.flags[f"codex{slot}"] = True
                actor.shell_cd = 8
                if self.scenario.awakened:
                    self.buff(actor, actor, "codex_spd", 2, actor.gear.spd * .10)
            else:
                actor.cd[slot] = base_cd + int(actor.flags.get(f"codex{slot}", False))
        if (actor.gear.shell == "启示录" and actor.shell_cd == 0 and "warded_light" not in actor.status
                and actor.hero.skills[slot].hits):
            actor.flags["revelation"] = self.index
            actor.shell_cd = 3
        if actor.name == "奥萨尔" and self.can_trigger(actor):
            actor.stacks["unending"] = min(3, actor.stacks["unending"] + 1)
            self.log(f"奥萨尔 主动施法 · 不熄 {actor.stacks['unending']} 层")
        if actor.name == "玄骊" and slot == 2 and "jade" in actor.status:
            self.end_jade(actor)

    def end_jade(self, actor):
        shield = actor.stat("def") * .70 * actor.stacks.pop("jade_sigil", 0)
        if shield:
            for ally in self.team(actor):
                self.shield(actor, ally, shield, 2)

    def after_turn(self, actor, primary, slot):
        if actor.name == "席琳丝" and slot is not None and "forgetfulness" not in actor.status:
            for ally in self.team(actor):
                self.buff(actor, ally, "rain_screen", 99, actor.max_hp * .16)
        if actor.name == "玄骐" and actor.live and slot is not None and "forgetfulness" not in actor.status:
            for ally in self.team(actor):
                self.meter(ally, .15)
        if actor.name == "闪萝" and actor.live and slot is not None and "forgetfulness" not in actor.status:
            self.meter(actor, .30)
        sylvia = self.support(actor, "西尔维娅")
        if sylvia and actor.live and slot is not None:
            self.heal(sylvia, actor, actor.max_hp * (.24 if actor.fraction < .30 else .12))
            self.buff(sylvia, actor, "spd_up", 1)
        fuqiu = self.support(actor, "拂秋")
        if fuqiu and "moonlit" in fuqiu.status:
            self.moonlit(fuqiu, actor)
        if actor.name == "彼安汀" and actor.live and slot is not None:
            for ally in self.fallen_allies(actor):
                if not actor.power("flower"):
                    break
                self.spend_status(actor, "flower")
                self.revive(ally, .40, .50)
        if actor.name == "缇亚马特" and actor.flags.get("tiamat_form") and actor.flags.get("purge_cast"):
            actor.flags.pop("purge_cast")
            actor.stacks["tiamat_form_turns"] += 1
            drain = 2 ** min(4, actor.stacks["tiamat_form_turns"])
            actor.stacks["bloodshed"] = max(0, actor.stacks["bloodshed"] - drain)
            if not actor.stacks["bloodshed"]:
                actor.flags.pop("tiamat_form")
        if actor.name == "千羽" and actor.live and self.can_trigger(actor):
            actor.stacks["lightwing"] = min(12, actor.stacks["lightwing"] + 1)
            for ally in self.team(actor):
                self.buff(actor, ally, "immune", 1)
                if slot is not None:
                    ally.stacks["lightwing"] = min(12, ally.stacks["lightwing"] + 1)
            self.skill_counts[actor.name, 2, True] += 1
        if actor.name == "莎朗" and actor.live and slot is not None and self.can_trigger(actor):
            self.skill_counts[actor.name, 2, True] += 1
            self.chain += 1
            self.reaction = True
            self.unending_window = []
            for target in self.team(actor, enemy=True):
                self.damage_hit(actor, target, Skill("赞魂曲", scope="all"), 2.7)
                if not target.live or self.resist(actor, target, .75, unavoidable=actor.max_hp > target.max_hp):
                    continue
                had_buff = bool(target.buffs())
                if had_buff:
                    self.dispel(actor, target, 1)
                self.add_status(actor, target, "dot", 2, 1 if had_buff else 2)
            self.finish_unending()
        if actor.name == "克洛斯" and actor.live:
            for target in self.team(actor, enemy=True):
                if target.power("hacking") >= 3:
                    target.status.pop("hacking")
                    self.add_status(actor, target, "hacked", 2)
        if actor.live and slot is not None:
            guard = actor.status.get("guard")
            if guard and guard.source.live:
                self.meter(guard.source, .40)
            self.shell_after_cast(actor, primary, slot)
            if actor.name == "柯卡尔迪" and self.can_trigger(actor):
                actor.stacks["calamity_actions"] += 1
                if actor.stacks["calamity"] >= 12 or actor.stacks["calamity_actions"] % 2 == 0:
                    self.pending.append((actor, 1, None))
            if actor.name == "梨梨" and (twin := actor.flags.get("twin")):
                self.meter(twin, .35)
            if actor.gear.matrix.get("逐光", 0) >= 8 and not actor.hero.skills[slot].hits:
                self.meter(actor, .30)
            if actor.gear.matrix.get("战意", 0) >= 8 and actor.hero.skills[slot].hits and primary and primary.live and self.random.random() < .30:
                self.pending.append((actor, 0, primary))
            rahu = self.support(actor, "罗喉")
            if rahu and rahu is not actor:
                rahu.stacks["wrath_actions"] += 1
                if rahu.stacks["wrath_actions"] % 4 == 0:
                    self.gain_wrath(rahu)
                if not actor.hero.skills[slot].hits and self.random.random() < .80:
                    self.gain_wrath(rahu)
        for opponent in self.team(actor, enemy=True):
            if (opponent.name == "克索司" and slot is not None and "forgetfulness" not in opponent.status
                    and opponent.flags.get("congel_until", 0) <= opponent.turns):
                opponent.stacks["congel"] = min(3, opponent.stacks["congel"] + 1)
            if opponent.name == "拂秋" and slot is not None:
                self.meter(opponent, -.08 if "moonlit" in opponent.status else .08)
            if (threat := opponent.status.get("threat")) and threat.power > 0:
                self.spend_status(opponent, "threat")
            if opponent.gear.shell == "千兆字节" and slot is not None:
                opponent.stacks["giga"] += 1
                if opponent.stacks["giga"] % 3 == 0:
                    self.meter(opponent, .35 if self.scenario.awakened else .30)
            if opponent.name == "逆翎" and slot is not None and "forgetfulness" not in opponent.status:
                self.skill_counts[opponent.name, 2, True] += 1
                for ally in self.team(opponent):
                    self.meter(ally, .09)
            if opponent.name == "罗魍" and "exaltation" in actor.status and slot is not None and actor.live:
                self.pending.append((opponent, 0, actor))
        if slot in (1, 2):
            for friend in self.team(actor, others=True):
                if "jade" in friend.status:
                    friend.stacks["jade_sigil"] = min(5, friend.stacks["jade_sigil"] + 1)
        for name, state in tuple(actor.status.items()):
            if state.expires <= actor.turns:
                if name == "bomb":
                    self.bomb_pop(actor)
                else:
                    actor.status.pop(name, None)
                    if actor.live and name == "wither" and state.power > 0:
                        self.lose_hp(state.source, actor, state.power * 1.50)
                    elif actor.live and name == "jade":
                        self.end_jade(actor)
                    elif actor.live and name == "helkid_shield":
                        self.meter(actor, .20)

    def shell_after_cast(self, actor, primary, slot):
        if "warded_light" in actor.status:
            return
        shell = actor.gear.shell
        if shell == "金狮子" and slot == 0:
            actor.stacks["lion_actions"] += 1
            actor.stacks["lion"] = min(5, actor.stacks["lion_actions"] // 2)
        if actor.shell_cd:
            return
        if shell == "缄默法则":
            self.buff(actor, actor, "void", 2)
            self.add_status(actor, actor, "silence_atk", 2, .30 if self.scenario.awakened else .20)
            actor.shell_cd = 3
        if shell == "万圣节":
            on_cd = [i for i, value in enumerate(actor.cd) if value and (actor.name != "梨梨" or i != 2)]
            if on_cd and self.random.random() < (1 if self.scenario.awakened else .90):
                actor.cd[self.random.choice(on_cd)] -= 1
                actor.shell_cd = 3
        if primary and primary.live and actor.hero.skills[slot].hits:
            self.unending_window = []
            if shell == "天才球手":
                power = (2 + 2.5 * actor.stacks["batter"] if self.scenario.awakened
                         else 1.6 + 1.6 * actor.stacks["batter"])
                actor.stacks["batter"] = min(5, actor.stacks["batter"] + 1)
                actor.shell_cd = 2
                self.damage_hit(actor, primary, Skill(shell), power)
            elif shell == "胡狼卫士":
                self.damage_hit(actor, primary, Skill(shell), 2.4 if self.scenario.awakened else 2,
                                flat=4200 if self.scenario.awakened else 3500)
                self.buff(actor, actor, "spd_up", 3 if self.scenario.awakened else 2)
                self.meter(actor, .25)
                actor.shell_cd = 3
            elif shell == "白獠武者":
                for i in range(2):
                    crit, _ = self.damage_hit(actor, primary, Skill(shell), 1.1 if self.scenario.awakened else .9, i)
                    if crit:
                        actor.stacks["white"] = min(8, actor.stacks["white"] + 1)
                actor.shell_cd = 3
            self.finish_unending()

    def phase_reactions(self):
        processed = 0
        while self.pending and processed < 64:
            actor, slot, target = self.pending.pop(0)
            if actor.live and (target is None or target.live):
                self.cast(actor, slot, target, reactive=True)
            processed += 1
        if self.pending:
            raise RuntimeError("Unexpected unbounded reaction chain")

    def next_ready(self, alive):
        delay = min(max(0, 1 - unit.meter) / unit.stat("spd") for unit in alive)
        for unit in alive:
            unit.meter += unit.stat("spd") * delay
        ready = [unit for unit in alive if unit.meter > 1 - 1e-9]
        actor = max(ready, key=lambda unit: (round(unit.meter, 9), unit.stat("spd"), self.random.random()))
        return actor

    def intercept_turn(self, actor):
        kethos = next((unit for unit in self.team(actor, enemy=True)
                       if unit.stacks["congel"] >= 3 and self.can_trigger(unit)), None)
        if kethos:
            kethos.stacks["congel"] = 0
            kethos.flags["congel_until"] = kethos.turns + 4
            self.log(f"{kethos.name} 夺取 {actor.name} 的回合")
            return kethos
        return actor

    def next_actor(self, alive, extra):
        if extra and extra.live:
            actor = extra
        else:
            actor = self.next_ready(alive)
            actor.meter = 0
        return self.intercept_turn(actor)

    def grant_extra(self, actor, extra_ally):
        extra = None
        if actor.flags.pop("extra", False):
            extra = actor
        elif extra_ally and extra_ally.live:
            extra_ally.meter = 0
            extra = extra_ally
        else:
            granted = next((unit for unit in self.units if unit.live and unit.flags.get("extra")), None)
            if granted:
                granted.flags.pop("extra")
                granted.meter = 0
                extra = granted
        return extra

    def run(self, max_turns=160):
        extra = None
        for self.index in range(1, max_turns + 1):
            alive = [unit for unit in self.units if unit.live]
            if len({unit.side for unit in alive}) < 2:
                return (alive[0].side if alive else None), self.index - 1
            actor = self.next_actor(alive, extra)
            actor.turns += 1
            self.reaction = False
            self.chain += 1
            if "petrify" not in actor.status:
                actor.cd = [max(0, value - 1) for value in actor.cd]
                if "warded_light" not in actor.status:
                    actor.shell_cd = max(0, actor.shell_cd - 1)
            self.before_turn(actor)
            self.phase_reactions()
            slot = primary = extra = extra_ally = None
            if actor.live and self.team(actor, enemy=True):
                if any(effect in actor.status for effect in ("stun", "freeze", "exile", "petrify")):
                    if self.decisions is not None:
                        stopped = {"stun":"眩晕", "freeze":"冰冻", "exile":"放逐", "petrify":"石化"}
                        self.decision(actor, "、".join(v for k,v in stopped.items() if k in actor.status) + " · 跳过行动")
                    self.log(f"{actor.name} 因控制跳过行动")
                else:
                    slot = self.select_skill(actor)
                    self.prepare_cast(actor, slot)
                    primary = self.cast(actor, slot)
                self.after_turn(actor, primary, slot)
                extra_ally = actor.flags.pop("extra_ally", None)
                if actor.flags.pop("temporary_revival", False) and actor.live:
                    actor.hp = 0
            self.phase_reactions()
            if self.scenario.close_combat and slot is not None:
                self.active_actions += 1
                if self.active_actions >= 20 and (self.active_actions - 20) % 15 == 0:
                    self.close_combat_stacks += 1
                    self.log(f"短兵相接 生效 {self.close_combat_stacks} 层")
            extra = self.grant_extra(actor, extra_ally)
        sides = {unit.side for unit in self.units if unit.live}
        return (next(iter(sides)) if len(sides) == 1 else None), max_turns


def evaluate(teams, scenario, runs, seed, max_turns, *, known_winners=None,
             progress=None, cancelled=None, include_samples=False, include_tiebreak=True,
             battle_class=None):
    battle_class = battle_class or Battle
    cache = {}
    known_winners = known_winners or {}
    order = tuple(teams)
    first_round = tuple(zip(order[::2], order[1::2]))

    def match(first, second, *, baseline):
        key = first, second
        if key in cache:
            return cache[key]
        wins = Counter()
        turns = []
        trace = []
        action_counts = Counter()
        overtime_survivors = []
        overtime_leads = Counter()
        winning_seeds = defaultdict(list)
        collect_samples = baseline and include_samples
        for i in range(runs):
            if cancelled and cancelled():
                raise InterruptedError("模拟已停止")
            trace_first = baseline and i == 0
            sim = battle_class(teams[first], teams[second], seed + i, scenario, trace=trace_first)
            winner, actions = sim.run(max_turns)
            wins[winner] += 1
            turns.append(actions)
            action_counts.update(sim.skill_counts)
            if winner is None:
                surviving = [[unit for unit in sim.units if unit.live and unit.side == side] for side in (0, 1)]
                overtime_survivors.append(tuple(len(side) for side in surviving))
                scores = [(len(side), round(sum(unit.fraction for unit in side), 6)) for side in surviving]
                overtime_leads[None if scores[0] == scores[1] else int(scores[1] > scores[0])] += 1
            if trace_first:
                trace = sim.events
            if collect_samples:
                winning_seeds[winner].append((actions, seed + i))
        result = {
            "first": first, "second": second, "first_wins": wins[0], "second_wins": wins[1],
            "unresolved": wins[None], "actions_mean": round(mean(turns), 1),
            "sample_trace": trace,
            "skill_actions": [[name, slot, triggered, count]
                              for (name, slot, triggered), count in sorted(action_counts.items())],
            "overtime_leads": [overtime_leads[0], overtime_leads[1], overtime_leads[None]],
            "unresolved_mean_survivors": ([round(mean(counts), 2) for counts in zip(*overtime_survivors)]
                                          if overtime_survivors else None),
        }
        if collect_samples and wins[0] != wins[1]:
            side = int(wins[1] > wins[0])
            candidates = sorted(winning_seeds[side])
            actions, sample_seed = candidates[len(candidates) // 2]
            representative = battle_class(teams[first], teams[second], sample_seed, scenario, trace=True)
            if hasattr(representative, "damage_events"):
                representative.damage_events = []
                representative.decisions = []
            representative.run(max_turns)
            result["representative"] = {"winner": (first, second)[side], "seed": sample_seed,
                                        "actions": actions, "trace": representative.events}
            if getattr(representative, "damage_events", None):
                result["representative"]["damage"] = representative.damage_events
            if getattr(representative, "decisions", None):
                result["representative"]["decisions"] = representative.decisions
        cache[key] = result
        if progress:
            progress(len(cache), first, second)
        return result

    def merge(first_group, second_group, use_tiebreak, matchups=None):
        probabilities = defaultdict(float)
        for first, first_prob in first_group.items():
            for second, second_prob in second_group.items():
                meeting = first_prob * second_prob
                decided = known_winners.get((first, second))
                if not meeting:
                    # Keep zero-valued standings without simulating the pairing.
                    for team in (decided,) if decided else (first, second):
                        probabilities.setdefault(team, 0.0)
                    continue
                result = match(first, second, baseline=not use_tiebreak)
                if matchups is not None:
                    counts = ("first", "second", "first_wins", "second_wins", "unresolved")
                    matchups.append({**{key: result[key] for key in counts},
                                     "meeting_probability": meeting})
                    if include_samples and "representative" in result:
                        matchups[-1]["representative"] = result["representative"]
                if decided:
                    probabilities[decided] += meeting
                    continue
                first_wins, second_wins = result["first_wins"], result["second_wins"]
                if use_tiebreak:
                    first_leads, second_leads, equal = result["overtime_leads"]
                    first_wins += first_leads + equal / 2
                    second_wins += second_leads + equal / 2
                weight = meeting / runs
                probabilities[first] += first_wins * weight
                probabilities[second] += second_wins * weight
        return dict(probabilities)

    def bracket(use_tiebreak, rounds=None):
        quarterfinals = [merge({first: 1.0}, {second: 1.0}, use_tiebreak)
                         for first, second in first_round]
        semifinals = []
        for i, half in ((0, "left"), (2, "right")):
            semifinal = merge(quarterfinals[i], quarterfinals[i + 1], use_tiebreak,
                              rounds[half] if rounds is not None else None)
            semifinals.append(semifinal)
        champions = merge(*semifinals, use_tiebreak, rounds["final"] if rounds is not None else None)
        return champions, semifinals

    rounds = {"left": [], "right": [], "final": []}
    champions, finalists = bracket(False, rounds)
    first_round_results = [cache[first, second] for first, second in first_round]
    result = {"scenario": scenario.name, "parameters": asdict(scenario), "runs_per_pair": runs,
              "first_round": first_round_results,
              "semifinal_matchups": {"left": rounds["left"], "right": rounds["right"]},
              "final_matchups": rounds["final"], "finalist_probabilities": {**finalists[0], **finalists[1]},
              "champions": champions, "unresolved_bracket": max(0.0, 1 - sum(champions.values()))}
    if include_tiebreak:
        result["champions_with_hypothetical_tiebreak"], _ = bracket(True)
    result["pairings_simulated"] = len(cache)
    return result


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=150, help="Repetitions per pairing per scenario")
    parser.add_argument("--seed", type=int, default=20261119)
    parser.add_argument("--max-turns", type=int, default=160)
    strategy = parser.add_mutually_exclusive_group()
    strategy.add_argument("--scenario", type=int, choices=range(1, len(SCENARIOS) + 1))
    strategy.add_argument("--observed-ai", action="store_true", help="Use the observed healer and affinity rules")
    parser.add_argument("--compare-close-combat", action="store_true",
                        help="Also run the observed AI with Arena's escalating Close Combat effect")
    parser.add_argument("--out", type=Path, help="Optional JSON results with sample action traces")
    parser.add_argument("--roster", type=Path, default=ROOT / "fixtures/roster-2026-11-19.md",
                        help="Recorded roster in bracket order")
    args = parser.parse_args()
    if args.runs < 1 or args.max_turns < 8:
        parser.error("runs must be positive and max-turns must be at least 8")
    if args.out:
        inputs = (ROOT / "battle_data.py", Path(__file__), args.roster)
        input_hashes = {path.name: sha256(path.read_bytes()).hexdigest() for path in inputs}
    teams = load_roster(args.roster)
    scenarios = (SCENARIOS[args.scenario - 1] if args.scenario else OBSERVED_AI,)
    if args.compare_close_combat:
        if not args.observed_ai:
            parser.error("--compare-close-combat requires --observed-ai")
        scenarios += (replace(OBSERVED_AI, name=OBSERVED_AI.name + "・短兵相接", close_combat=True),)
    if len(scenarios) == 1:
        results = [evaluate(teams, scenarios[0], args.runs, args.seed, args.max_turns)]
    else:
        with ProcessPoolExecutor(max_workers=len(scenarios)) as pool:
            jobs = [pool.submit(evaluate, teams, scenario, args.runs, args.seed, args.max_turns)
                    for scenario in scenarios]
            results = [job.result() for job in jobs]
    for result in results:
        scenario = result["scenario"]
        print(f"\n{scenario} · {args.runs} runs per pairing", flush=True)
        for match in result["first_round"]:
            a, b = match["first_wins"] / args.runs, match["second_wins"] / args.runs
            print(f"  {match['first']} {a:.1%} / {b:.1%} {match['second']} "
                  f"(unresolved {match['unresolved'] / args.runs:.1%})")
        for label, matchups in (
            ("左半决赛", result["semifinal_matchups"]["left"]),
            ("右半决赛", result["semifinal_matchups"]["right"]),
            ("决赛", result["final_matchups"]),
        ):
            if matchups:
                likely = max(matchups, key=lambda match: match["meeting_probability"])
                meeting = likely["meeting_probability"]
                print(f"  {label}: {likely['first']} {likely['first_wins'] / args.runs:.1%} / "
                      f"{likely['second_wins'] / args.runs:.1%} {likely['second']} (碰面 {meeting:.1%})")
        ranked = sorted(result["champions"].items(), key=lambda pair: -pair[1])
        unresolved = result["unresolved_bracket"]
        print("  Champion:", ", ".join(f"{name} {pct:.1%}" for name, pct in ranked)
              + f"; unresolved {unresolved:.1%}", flush=True)
    if args.out:
        payload = {"seed": args.seed, "max_turns": args.max_turns, "input_sha256": input_hashes,
                   "results": results}
        args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
