"""Level-five skill parameters for the recorded tournament lineups."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Effect:
    kind: str
    target: str = "hit"
    amount: float = 0
    turns: int = 0
    chance: float = 1
    when: str = "post"
    condition: str = ""


@dataclass(frozen=True)
class Skill:
    name: str
    cd: int = 0
    hits: tuple = ()
    scope: str = "one"
    basis: str = "atk"
    effects: tuple = ()
    passive: str = ""
    ignore_def: float = 0
    ignore_passives: bool = False
    note: str = ""


@dataclass(frozen=True)
class Hero:
    slug: str
    affinity: str
    skills: tuple


def skill(name, cd=0, hits=(), *effects, scope="one", basis="atk",
          ignore_def=0, ignore_passives=False, note="", passive_trigger=""):
    return Skill(name, cd, hits, scope, basis, effects, passive_trigger, ignore_def, ignore_passives, note)


def passive(name, trigger, note):
    return Skill(name, passive=trigger, note=note)


E = Effect

TIAMAT_FORM = skill("Purge Day", hits=(.15,), scope="all", basis="hp")


HEROES = {
    "艾罗安": Hero("airon", "R", (
        skill("狮心", 0, (1.2, 1.2), E("def_down", turns=1, chance=.6, when="last"),
              E("guard_transfer", when="first"), E("meter", "guarded", .5)),
        skill("狮吼", 3, (), E("guard", "fragile", turns=3),
              E("shield_hp", "guarded", .40, 2), E("extra", "self"),
              note="开场护卫最低生命上限友方，40%额外减伤，分摊50%，护卫对象主动施法时艾罗安拉条40%。"),
        skill("狂狮之怒", 3, (4.2,), E("guard_transfer", "primary"),
              E("guard_steal", "primary", .50)),
    )),
    "欧里亚斯": Hero("oryes", "H", (
        skill("Predatory Reave", 0, (2.2,), E("extend_debuff", amount=1, chance=.4),
              note="暮夜降临使全队拥有额外效果抵抗，首次触发拉条12%。"),
        skill("Sunken Gloaming", 3, (2.6,), E("acc_down", turns=2, chance=.7),
              E("spd_down", turns=2, chance=.7), scope="all"),
        skill("Fatal Night Orison", 4, (), E("oryes_cleanse", "allies"),
              E("counter", "allies", .30, 2), E("leech", "allies", .20, 2)),
    )),
    "赫妍": Hero("hoyan", "H", (
        skill("Relentless Hunt", 0, (1.3, 1.3), E("wound", turns=2, chance=.25, when="each")),
        passive("Disillusion", "lethal / kill", "致命时净化并保命，反击施放三技能。敌方死亡减此技能1回合冷却。击杀后可复活队友并禁复活目标。"),
        skill("Execution Rite", 3, (5.2,), E("hp_cost", "self", .50, when="pre"),
              note="每损失10%最大生命，伤害额外增加10%，再无视8%防御。"),
    )),
    "水生绫": Hero("mizusumi-aya", "H", (
        skill("Echoing Currents", 0, (2.4,), E("skill_cd", "self", -1, chance=.25)),
        passive("Whirling Vortex", "start turn", "净化两项减益，成功后治疗目标15%最大生命并拉条10%。"),
        skill("Sound Guide", 4, (), E("meter", "allies", .40), E("cooldown", "allies", -1),
              note="单位死亡时减自身 S3 两回合，已就绪时自身拉条80%。"),
    )),
    "莎朗": Hero("sharon", "D", (
        skill("靡魂曲", 0, (2.6,), E("trigger_dots"), E("meter", "self", .35)),
        passive("赞魂曲", "after own action", "270%群伤，转化增益或叠持续伤害。按莎朗生命提升持续伤害，敌方触发持续伤害时封锁部分生命上限。"),
        skill("Voluptuous Canticle", 3, (1, 1, 1), E("chorus", turns=2, chance=.75, when="each"),
              E("dot", amount=1, turns=1, when="each"), E("steal_meter_group", amount=.30, when="last"),
              scope="all"),
    )),
    "莉莉斯": Hero("lilith", "H", (
        skill("Courteous Gesture", 0, (.20,), E("extra", "self", chance=.20), basis="hp"),
        skill("Graceful Finale", 4, (.24,), E("spd_down", turns=2),
              E("lilith_bonus", "primary"), E("bomb_pop", "primary"), basis="hp", scope="all"),
        skill("Tea Time", 4, (.25,), E("bomb", turns=2), E("extra", "self"), basis="hp", scope="all",
              note="25%生命倍率采用官方SS6公告，英文图鉴正文为15%。"),
    )),
    "凌罗": Hero("lingluo", "O", (
        skill("Whirlpool", 0, (2.4,), E("heal", "lowest_two", .15),
              note="每段治疗前有85%概率净化一项，若无减益则有概率给予鲸祷。"),
        skill("Echo Symphony", 3, (), E("heal", "allies", .20), E("heal", "allies", .20),
              E("extend_buff", "allies", 1)),
        skill("Perfect Soundwave", 4, (), E("immune", "allies", turns=2),
              E("whale_heal", "allies", .16), E("whale_heal", "allies", .16)),
    )),
    "弥瑟亚": Hero("massiah", "C", (
        skill("Defiance Cross", 0, (1.3, 1.3), E("vulnerable", turns=2, chance=.25),
              note="审判使攻击无视75%防御。击杀后获得2回合无敌和免疫。"),
        skill("Dual Judgement", 3, (1, 1, 1), E("missing_hp_hit", amount=3.5, when="last")),
        skill("Divine Descent", 3, (2, 2), E("invincible", "self", turns=1),
              E("immune", "self", turns=1), scope="all", ignore_passives=True),
    )),
    "千羽": Hero("senyu", "R", (
        skill("Auric Feather", 0, (1.2, 1.2), E("meter", "self", .15, when="last", condition="crit"),
              note="对较慢对手按速度差增加伤害。"),
        passive("Sentinel Wings", "battle start / after action", "开场自身2层光翼。行动结束自身1层、全队免疫，能行动时全体再加1层。每层加5速度，最多12层。"),
        skill("Sacred Rite", 3, (.8, .8, .8, .8), E("spd_up", "allies", turns=2, when="pre"),
              E("dispel", amount=1, chance=.30, when="each"), scope="all"),
    )),
    "罗魍": Hero("lowan", "D", (
        skill("Bone Kiss", 0, (4.5,), E("lowan_taunt", turns=1, chance=.40), basis="def"),
        skill("Silk Snare", 3, (4,), E("atk_down", turns=2, chance=.75),
              E("spd_down", turns=2, chance=.75), scope="all", basis="def"),
        skill("Heart Leash", 3, (1.8, 1.8, 1.8, 1.8),
              E("dispel", amount=1, chance=.85, when="not_last"), E("taunt", turns=2, when="last"),
              E("exaltation", "primary", turns=999), basis="def",
              note="诛恶目标每次行动触发罗魍 S1，治疗护盾降低80%。"),
    )),
    "夏妲": Hero("xiada", "O", (
        skill("Spectral Surge", 0, (.9, .9, .9), E("xiada_steal", when="each")),
        passive("Soul Essence", "on receiving buffs", "每累计三个增益进化一层，增加攻击、爆伤、抵抗和减伤，并降低三技能冷却。"),
        skill("Wavering Soul", 4, (2.2,), E("def_down", turns=2, chance=.8), scope="all",
              note="每层进化追加一段100%伤害，初始已有一层。"),
    )),
    "玄骊": Hero("xuan-li", "D", (
        skill("Jade Breath", 0, (2.6,), E("vulnerable", turns=2, chance=.65), basis="def"),
        skill("Frost Humming", 3, (3,), E("def_down", turns=2), E("follow", "primary"),
              scope="all", basis="def"),
        skill("Lucidity Echo", 4, (), E("jade", "self", turns=3), E("def_up", "allies", turns=2),
              E("spd_up", "allies", turns=2), E("shield_def", "allies", 3, 2),
              note="结界下队友攻击时用 S1 助战。玉符和结界刷新条件只做近似。"),
    )),
    "瑞玛丽": Hero("raymerry", "C", (
        skill("Sacred Light", 0, (.30,), E("stun", turns=1, chance=.30),
              E("execute", amount=.15), E("torment", "self", 10), basis="hp"),
        passive("Holy Execution", "damage / death", "全场每承受1500伤害积累苦痛，满层免费施放 S3。死亡事件可直接触发，死亡触发冷却2。"),
        skill("Gravewatch", 3, (.44,), E("vulnerable", turns=2),
              E("steal_meter", amount=.15, when="last", condition="crit"), scope="all", basis="hp"),
    )),
    "贝兹比": Hero("batsby", "O", (
        skill("Torrent", 0, (2.2,), E("wound", turns=2, chance=.40),
              note="随目标减益数量提升伤害，克制主目标时系数更高。"),
        skill("Wavebreaker", 3, (3.3,), E("extend_debuff", amount=1, when="last", condition="crit"),
              scope="all"),
        skill("Valiant Tide", 3, (3.9,), E("vulnerable", turns=2),
              E("meter", "self", .25, when="last", condition="crit"), scope="all"),
    )),
    "荼蘼": Hero("rosa", "O", (
        skill("Insane Crash", 0, (.8, .8, .8),
              E("meter_down", amount=.08, chance=.5, when="last", condition="crit")),
        passive("The Stalker", "on crit", "暴击附加刃心花，自身或队友暴击标记主目标时触发 S1 追击，每回合限一次。"),
        skill("Grand Hunt", 3, (1.2, 1.2, 1.2), E("crit_up", "allies", turns=2, when="pre"),
              E("spd_down", turns=2, chance=.60, when="each", condition="crit"), scope="all"),
    )),
    "克洛斯": Hero("kloss", "H", (
        skill("Data Merge", 0, (1.2, 1.2), E("hack", amount=1, when="last")),
        skill("Tech Upgrade", 4, (2.2,), E("hack", amount=1),
              E("hack_steal", chance=.80), scope="all"),
        skill("Formatting", 4, (2.6,), E("def_down", turns=2), E("spd_down", turns=2),
              E("hack", amount=1), E("hack", "primary", 1), scope="all"),
    )),
    "维罗妮卡": Hero("veronika", "R", (
        skill("Shadow Thorn", 0, (2.4,), E("atk_down", turns=2, chance=.40),
              note="两次自身回合之间首次被攻击时拉条60%。"),
        skill("Soul Bloom", 3, (.13,), E("shield_caster", "allies", .24, 2), basis="remove_hp", scope="all"),
        skill("Spirit Circle", 4, (4.2,), E("steal_buff", amount=99), E("spread", "allies"),
              E("soul_ward", "allies", turns=1)),
    )),
    "络薇": Hero("luvia", "O", (
        skill("Hex Petal", 0, (2.4,), E("wither", amount=1, turns=2)),
        skill("Veiled Thorn", 3, (1.5, 1.5), E("dispel", amount=1, chance=.75, when="each"),
              E("wither", amount=1, turns=2, when="each"), scope="all"),
        skill("Deathcycle", 4, (3.6,), E("spd_up", "allies", turns=2, when="pre"),
              E("exile", "primary", turns=2), E("spd_down", turns=2), scope="all"),
    )),
    "米娅": Hero("mia", "R", (
        skill("Hydro Assistant", 0, (2.4,), E("shield_caster", "lowest", .10, 2),
              note="友方身上增益数提供自身减伤，最高50%。"),
        skill("Cascade", 4, (1.4, 1.4), E("dispel", amount=1, chance=.5, when="each"),
              E("meter_down", amount=.15, chance=.75, when="each"), scope="all"),
        skill("Sunny Sky", 4, (), E("heal_caster", "allies", .30),
              E("cooldown", "allies", -1), E("extend_buff", "allies", 1),
              E("extend_debuff", "allies", -2)),
    )),
    "丹弗里": Hero("danvery", "O", (
        skill("Umbral Swift", 0, (2.4,), E("casket_steal", amount=.25, chance=.30)),
        skill("Prestidigitation", 3, (2.6,), E("casket_dispel", amount=1), E("spd_down", turns=2), scope="all"),
        skill("Miracle Finale", 4, (3,), E("steal_meter_group", amount=.25, chance=.75),
              E("casket", "primary", turns=3), E("fortify", "allies", turns=2), scope="all",
              note="镜棺目标获得的增益及部分治疗、拉条可复制至丹弗里队。"),
    )),
    "宁芙涅": Hero("ninfoniel", "O", (
        skill("Crystalline Frost", 0, (2.4,), E("res_up", "self", turns=2, chance=.50)),
        skill("Glacial Overflow", 3, (), E("cleanse", "allies", 3), E("equalize", "allies"),
              E("heal", "allies", .25)),
        skill("Frigid Blizzard", 4, (), E("nin_shield", "allies", .25, 2)),
    )),
    "桑提克": Hero("santik", "R", (
        skill("Noisewraith", 0, (2.4,), E("cleanse", "most_debuffs", 1),
              E("cleanse", "most_debuffs", 1, when="last", condition="crit"),
              note="全队暴击吸血，每行动首次暴击给全队累加5%爆伤，最多20层。"),
        skill("Pulsehowl", 3, (2.4,), E("cooldown", amount=1, chance=.45),
              E("crit_down", turns=2, chance=.65), E("acc_down", turns=2, chance=.65), scope="all"),
        skill("Blastaemon", 4, (), E("cleanse", "allies", 3), E("crit_up", "allies", turns=2),
              E("crit_damage_up", "allies", turns=2), E("extra", "self")),
    )),
    "伯诺瓦": Hero("bornova", "H", (
        skill("Cyclone Slash", 0, (2.4,), E("fester", amount=2), E("meter", "self", .30)),
        skill("Swing Strike", 3, (2.2,), E("vulnerable", turns=2), E("fester", amount=2),
              E("fester", "primary", 2), scope="all"),
        skill("Falconry Stance", 3, (3.6,), E("atk_up", "self", turns=3, when="pre"),
              E("fester", amount=4), scope="all", note="攻击额外结算目标既有的溃烂层数。"),
    )),
    "奥萨尔": Hero("asal", "H", (
        skill("Hunt Chase", 0, (1.2, 1.2), E("steal_buff", amount=1, chance=.40, when="each"),
              E("presence", amount=1, when="each"), E("menace", "self", 1, when="each"),
              note="不熄开场2层，主动施法得1层，上限3层。有队友时抵挡致命伤，攻击技能结束后抽取队友生命、回血、拉条20%并净化。"),
        skill("Hellfire", 3, (3.6,), E("dispel", amount=1), E("presence", amount=3), E("menace", "self", 3),
              scope="all"),
        skill("Reverence", 3, (2.4, 2.4), E("presence", amount=3, when="each"),
              E("menace", "self", 3, when="each")),
    )),
    "逆翎": Hero("plume", "D", (
        skill("Feather Fire", 0, (2,), E("quill", amount=1), scope="all"),
        passive("The Quill", "on debuff / enemy action", "队友施加减益时积累逆羽，敌方行动结束全队拉条9%。逆羽降低速度并提高受到伤害。"),
        skill("Flame Dance", 3, (1.1, 1.1, 1.1), E("dispel", amount=1, chance=.45, when="each"),
              E("def_down", turns=2, chance=.45, when="each"),
              E("weakness", turns=2, chance=.45, when="each"), scope="all"),
    )),
    "夜离": Hero("yeli", "C", (
        skill("Arrow Spark", 0, (2.6,), E("steal_buff", amount=1, chance=.50)),
        passive("Fluttering Flora", "after active crit", "暴击后追加 S1，连续触发概率乘70%。"),
        skill("Nightfire", 3, (1.2, 1.2, 1.2), E("cleanse", "self", 99, when="pre"),
              E("crit_up", "self", turns=2, when="pre"),
              E("def_down", turns=2, chance=.75, when="each"), scope="all"),
    )),
    "艾莉尔": Hero("areal", "D", (
        skill("Floral Offering", 0, (2.4,), E("heal", "lowest_two", .10),
              note="技能治疗可暴击，暴击叠芽并逐步提升攻防速。"),
        skill("Living Litany", 3, (), E("areal_ward", "allies", .20), E("crit_damage_up", "allies", turns=2),
              note="图鉴冷却栏为空，模拟以3回合为假设。"),
        skill("Divine Benediction", 4, (), E("areal_advance", "allies", .25), E("shroud", "self", turns=2),
              note="开场自带净幕，队友行动时治疗并净化。图鉴冷却栏为空，模拟以4回合为假设。"),
    )),
    "缇亚马特": Hero("tiamat", "O", (
        skill("Thunder Spear", hits=(.10, .10), basis="hp",
              note="每击消耗8%当前生命并追加等额真伤；分担队友25%伤害，累计损失或回复13%最大生命得1层嗜血，8层变身。"),
        skill("Seal of Life", 3, (), E("tiamat_shield", "allies", turns=2)),
        skill("Eternity", 4, (.10, .10), E("hp_cost", "self", .30, when="pre"),
              E("taunt", turns=1, chance=.50), scope="all", basis="hp"),
    )),
    "渺渺": Hero("mio", "C", (
        skill("Mist Fairy", 0, (2.4,), E("freeze", turns=1, chance=.25),
              note="即将阵亡时有100%基础概率冰冻全体敌人。"),
        skill("Ice Cage", 3, (2.6,), E("wound", turns=2, chance=.65),
              E("freeze", turns=1, chance=.60), scope="all"),
        skill("Misty Day", 4, (3,), E("mio_meter", chance=.65),
              E("spd_up", "allies", turns=2), scope="all"),
    )),
    "吉安克": Hero("gianc", "O", (
        skill("Tide Hunt", 0, (.39,), E("heal_missing", "self", .35), basis="hp"),
        skill("Siren's Bite", 3, (.50,), E("wound", turns=2), E("def_down", turns=2),
              scope="all", basis="hp"),
        skill("Cannon Rainfall", 3, (.60,), E("weakness", turns=2), scope="all", basis="hp",
              note="主目标移除65%当前生命，自身扣同量，上限为自身当前生命。"),
    )),
    "海因里希": Hero("heinrich", "D", (
        skill("Farewell Shot", 0, (2.4,), E("block", turns=1, chance=.45)),
        skill("Fatal Split Bullet", 3, (1.8, 1.8, 1.8), E("silence", turns=1, chance=.65, when="each", condition="no_buffs"),
              E("wound", turns=2, chance=.65, when="each", condition="no_buffs"), scope="split"),
        skill("Inevitable Fate", 4, (1, 1, 1), E("block", turns=2, when="last"), scope="all",
              note="遗言满层降速20%，每次净化只移除一层。"),
    )),
    "孽女善雅": Hero("sania-withered-shadow", "D", (
        skill("Vineburst", 0, (2.3,), E("dot", amount=1, turns=2, chance=.50)),
        skill("Illusion Thornscape", 3, (2.4,), E("extend_dot", amount=1), scope="all"),
        skill("Bramble Burial", 3, (2.4,), E("settle_dots"), scope="all"),
    )),
    "彼安汀": Hero("beyontin", "R", (
        skill("Bloom Sonata", 0, (2.4,), E("meter", "lowest_meter", .25)),
        skill("Soul Whirl", 4, (), E("beyontin_turn", "self")),
        skill("Karma Abyss", 4, (), E("atk_up", "allies", turns=2),
              E("crit_damage_up", "allies", turns=2), E("flower", "self", 2, 999)),
    )),
    "西尔维娅": Hero("sylvia", "R", (
        skill("Chroma Blaze", 0, (2.4,), E("skill_cd", "longest_cd", -1, chance=.40)),
        skill("Healing Glaze", 3, (), E("heal", "allies", .24), E("immune", "allies", turns=1),
              E("immune", "lowest", turns=2)),
        skill("Phantasm Phase", 4, (3,), E("sylvia_reset", "self"), scope="all",
              note="SS6队友拉条20%；图鉴未列冷却，暂用4行动回合。"),
    )),
    "炼": Hero("lian", "R", (
        skill("Inferno Blade", hits=(.90, .90, .90)),
        skill("Blazing Wings", 3, (1.8,) * 5, scope="random"),
        skill("Empyreal Scorch", 4, (4.2,), E("steal_meter", amount=.30, chance=.80), scope="all"),
    )),
    "莉露摩卡": Hero("rilmocha", "H", (
        skill("Handle Gently", 0, (2.6,), E("spd_down", turns=2, chance=.40)),
        skill("Dessert Time", 3, (2.8,), E("heal_missing", "self", .70), scope="all"),
        skill("Candy Attack", 3, (2, 2, 2), E("stun", turns=1, when="first")),
    )),
    "佩希思": Hero("palin", "O", (
        skill("Soul Dirge", 0, (2.4,), E("immune", "self", turns=1), E("immune", "threatened", turns=1)),
        skill("Spirit Conflux", 3, (1.2, 1.2), E("dispel", amount=1, chance=.60, when="each"),
              E("def_down", turns=2, when="each"), scope="all", note="SS4改为降防，覆盖图鉴旧升级描述。"),
        skill("Soulburst Genesis", 3, (), E("def_up", "allies", turns=2),
              E("counter", "allies", .30, 2), E("threat", "highest_def", turns=10)),
    )),
    "芙蕾雅": Hero("freya", "H", (
        skill("Dream Lure", 0, (1.3, 1.3), E("dreamweave", "random_ally", 1, 2, .60, "first"),
              E("nightmare", turns=2, chance=.30, when="last")),
        skill("Dreambinder", 3, (), E("def_up", "allies", turns=2), E("dreamweave", "allies", 1, 2),
              E("dreamweave", "allies", 1, 2, .80)),
        skill("Dream of Chaos", 4, (.65,) * 4, E("atk_up", "allies", turns=2, when="pre"),
              E("nightmare", turns=2, chance=.30, when="each"), scope="all",
              note="梦引开场为全体友方附加1层梦寐。"),
    )),
    "柯洛罗": Hero("khloros", "R", (
        skill("Reaping Blade", 0, (1.3, 1.3), E("cooldown", "self", -1, chance=.50)),
        skill("Fatal Chains", 4, (1, 1, 1), E("chainlock", turns=3)),
        skill("Doom's Resurge", 4, (4.8,), E("doom_toll", turns=999)),
    )),
    "拂秋": Hero("fuqiu", "H", (
        skill("Silken Petals", 0, (2.4,), E("meter", "random_two", .10)),
        skill("Prismatic", 3, (.10, .10, .10), E("moonlit_trigger", "lowest", when="each"), basis="hp"),
        skill("Moonlit Tides", 4, (), E("shield_caster", "allies", .24, 2),
              E("moonlit", "self", turns=2), E("spd_up", "other_allies", turns=2)),
    )),
    "罗喉": Hero("rahu", "H", (
        skill("Flame Stream", 0, (3.8,), E("def_down", turns=1, chance=.80), basis="def"),
        passive("Wrathful Form", "ally action", "开场4层忿火，每层5%防御；队友行动和非攻击可叠加，队友施放攻击时消耗层数助战。"),
        skill("Flame Authority", 4, (4,), E("def_up", "allies", turns=2, when="pre"),
              E("wrath", "self", 3, when="pre"), scope="all", basis="def"),
    )),
    "莉拉姆": Hero("liliam", "D", (
        skill("Thunderclap", hits=(2.6,), note="恢复伤害量60%的生命。免疫减益、冷却增加和退条，主动攻击后主目标低于30%时自拉60%并获得暴伤上升。"),
        skill("Resounding Thunder", 3, (2, 2)),
        skill("Flash Lightning", 3, (5.5,), E("atk_up", "self", turns=2, when="pre"),
              E("spd_up", "self", turns=2, when="pre"), note="无视护盾，封锁伤害等量的最大生命。"),
    )),
    "赫尔基德": Hero("helkid", "R", (
        skill("Shadow Briar", 0, (2.4,), E("helkid_stun", turns=1, chance=.50)),
        skill("Crystal Strike", 3, (3,), E("atk_down", turns=2), scope="all"),
        skill("Shroud Barrier", 4, (1.4, 1.4, 1.4), E("helkid_shield", "allies", 3.3, 3), scope="all",
              note="满级每段140%；11月24日活动回放可见护幕初始持续3回合。"),
    )),
    "博尔涅": Hero("borgne", "O", (
        skill("Darkness Devoured", hits=(3.3,), note="恢复造成伤害的110%。"),
        passive("Nightbane", "battle start", "生命上限增加800%开场攻击，攻击额外附加60%最大生命的伤害，无法暴击。"),
        skill("Starcaller", 3, (6,), E("dispel", amount=2, when="first"), scope="all",
              ignore_passives=True, note="四人制以600%为首段，每少一名存活敌人增加一段250%。"),
    )),
    "克索司": Hero("kethos", "R", (
        skill("Bled Stall", 0, (.28,), E("transfer_debuffs", amount=2, chance=.40), basis="hp"),
        skill("Warmaul Blood", 4, (.33,), E("kethos_cd"), E("cooldown", "self", -1), scope="all", basis="hp"),
        skill("Necrotic Nightfall", 4, (.20,) * 3, E("dispel", amount=99, when="first"),
              E("def_down", turns=3, when="middle"), E("steal_meter", amount=.50, when="last"), basis="hp"),
    )),
    "光狩谛听": Hero("the-lumiwarden-diting", "R", (
        skill("Gleamwaker", 0, (3.6,), E("skill_cd", amount=1, chance=.25), basis="def"),
        skill("Voltaic Shear", 4, (1.6,) * 3, E("meter_down", amount=.35, chance=.30, when="each"),
              E("taunt", turns=2, chance=.30, when="each"), basis="def"),
        skill("Retribution", 4, (1.7, 1.7), E("spd_down", turns=2, chance=.50, when="each"),
              E("torpor", turns=2, chance=.50, when="each"), E("sanctilin", "allies", 1.10, 3), scope="all", basis="def"),
    )),
    "皮耶娜": Hero("piayera", "C", (
        skill("Calamity Round", 0, (2.4,), E("skill_cd", amount=1, chance=.45)),
        skill("Fortune Gambit", 3, (), E("grace", "allies", .30, 2), E("fortune", "self")),
        skill("Rogue Phantasm", 4, (1.4, 1.4), E("meter_down", amount=.20, chance=.70, when="each"),
              E("def_down", turns=2, chance=.70, when="each"), E("psi_sleight", turns=2, chance=.70, when="each"),
              E("extra", "self"), scope="all"),
    )),
    "月夜见": Hero("tsukiyo-mi", "O", (
        skill("Stinger", 0, (3.2,), E("meter", "highest_atk", .25), basis="def"),
        skill("Bees Swarm", 4, (3.2,), E("silence", turns=1, chance=.75),
              E("cooldown", "allies", -1), scope="all", basis="def"),
        skill("Golden Hour", 4, (), E("meter", "highest_other_atk", 1), E("meter", "self", .50),
              E("atk_up", "allies", turns=2), E("spd_up", "allies", turns=2)),
    )),
    "闪萝": Hero("jolt", "O", (
        skill("Voltza Trickster", 0, (2.8,), E("spd_down", turns=1)),
        skill("Hyper Thunder", 3, (1.6, 1.6), E("cleanse", "allies", 2, when="pre"), scope="all"),
        skill("Planetary Surge", 3, (1.2,) * 3, E("def_down", turns=2, when="each"), scope="all"),
    )),
    "玄骐": Hero("xuan-chi", "C", (
        skill("Thunder Bite", 0, (3.9,), E("block", turns=2, chance=.40, when="each"), basis="def"),
        passive("Levin Flight", "ally damaged / own action", "队友受伤自身拉条12%，行动后全队拉条15%，对低防目标无视60%防御。"),
        skill("Azure Might", 3, (1.4,) * 3, E("dispel", amount=1, chance=.40, when="each"),
              E("warded_light", turns=1, chance=.40, when="each"), E("vulnerable", turns=2, chance=.40, when="each"),
              scope="all", basis="def"),
    )),
    "柯卡尔迪": Hero("kokardi", "R", (
        skill("Flowing Scorch", hits=(2.4,)),
        skill("Flame Strike", 0, (3,), E("meter", "allies", .20),
              E("crit_up", "allies", turns=2), scope="all", passive_trigger="every two actions, or every action at 12 stacks"),
        skill("Emberweave", 4, (3.6,), E("crit_up", "self", turns=2, when="pre"),
              E("meter", "self", .35), scope="all"),
    )),
    "多琪": Hero("dokidoki", "C", (
        skill("Pseudocode", hits=(2.6,), note="获得1层备份。"),
        skill("Full Overwrite", 5, (), E("data_cooldown", "self", 5)),
        skill("Temporal Leap", 4, (), E("data_advance", "self", 8)),
    )),
    "赫同": Hero("holden", "R", (
        skill("Punishment", 0, (1.4,) * 3, E("def_down", turns=1, chance=.25, when="each"), basis="def"),
        skill("Strikethrough", 4, (4.8,), E("meter_down", amount=1), E("maximize_cd"), basis="def"),
        skill("Steadfast Conviction", 4, (1.8, 1.8), E("dispel", amount=1, chance=.50, when="each", condition="crit_doubles"),
              E("atk_down", turns=2, chance=.50, when="each", condition="crit_doubles"),
              E("res_down", turns=2, chance=.50, when="each", condition="crit_doubles"),
              E("taunt", "primary", turns=1), scope="all", basis="def"),
    )),
    "梨梨": Hero("lily", "D", (
        skill("Bunny Strike", 0, (2.4,), E("lily_basic", "self", chance=.50)),
        skill("Shadow Trick", 3, (), E("twin_trick", "highest_other_atk")),
        skill("Dream Trick", 5, (2.6,), E("cooldown", amount=1, chance=.75),
              E("twin_reset", "self"), scope="all"),
    )),
    "拿鹤": Hero("nahor", "O", (
        skill("Justice", 0, (2.4,), E("def_down", chance=.40, turns=2)),
        skill("Discipline", 3, (2.8,), E("dispel", amount=99, chance=.70),
              E("block", chance=.70, turns=2), E("freeze", chance=.70, turns=1)),
        skill("Verdict", 4, (1.5, 1.5), E("def_down", chance=.60, turns=2, when="each"),
              E("res_down", chance=.60, turns=2, when="each"),
              E("freeze", chance=.45, turns=1, when="each"), scope="all"),
    )),
    "斐莫莉安": Hero("fiamelia", "C", (
        skill("Settles", 0, (2.4,), E("claim_advance", "allies", .15)),
        passive("Endless Night", "ally debuffed / own HP lost", "累计8层追索立刻行动并治疗友方。"),
        skill("Knell", 3, (), E("claim_knell", "self")),
    )),
    "奈薇忒": Hero("nevette", "H", (
        skill("Soul Purifying", 0, (1.5, 1.5), E("petrify", turns=1, chance=.15, when="each")),
        skill("Samsara", 3, (2, 2, 2), E("steal_buff", amount=1, chance=.65, when="each")),
        skill("Frostcrow", 4, (2.1,) * 3, E("block", turns=2, chance=.50, when="each"),
              E("petrify", turns=1, chance=.35, when="each"), scope="all"),
    )),
    "纳伽兰": Hero("nathenn", "H", (
        skill("Maiming Rend", 0, (.15, .15), E("spd_down", turns=2, chance=.35, when="each"), basis="hp"),
        skill("Guillotine End", 3, (.42,), basis="hp"),
        skill("Breaching Jolt", 3, (.15,) * 3, E("spd_down", turns=2, when="each"),
              E("forgetfulness", turns=2, when="each"), scope="all", basis="hp"),
    )),
    "席琳丝": Hero("celince", "H", (
        skill("Toxic Drizzle", 0, (2.4,), E("rain_debuffs", turns=1, chance=.40)),
        passive("Healing Mist", "battle start / turn end", "开局全队护盾，行动结束时施加雨幕。"),
        skill("Grim Deluge", 3, (.75,) * 4, E("crit_down", turns=2, chance=.30, when="each"),
              E("forgetfulness", turns=2, chance=.30, when="each"), scope="all"),
    )),
    "魁洛": Hero("qano", "O", (
        skill("玉切", 0, (2.4,), E("atk_down", turns=2, chance=.40),
              note="残心按正攻击差每点增伤0.03%，最高90%。造成击杀时重置自身角色技能冷却。"),
        skill("狩杀", 3, (3.9,), note="目标每损失1%生命额外增伤1%，击杀后自身拉条60%。"),
        skill("迅影照破", 4, (1.1,) * 3, E("fracture", when="last"), E("void", "self", turns=1),
              scope="all", note="对主目标额外增伤75%。照破不可净化，最多3层，每层使魁洛对其增伤40%。"),
    )),
}
