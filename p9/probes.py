"""One executable contract per roster entry. A probe covers only the named behavior."""
from math import isclose
from battle_sim import Battle, Loadout, OBSERVED_AI, affinity

CHECKS = {}


def case(name, label):
    def register(fn):
        if name in CHECKS:
            raise ValueError(name)
        CHECKS[name] = (label, fn)
        return fn
    return register


def setup(name):
    # No shell, no matrix, deterministic low rolls. Counters stay queued.
    def unit(hero):
        return Loadout(hero, 50000, 2500, 2000, 250, 1.5, 2, 0, 0, {}, "", 40)
    b = Battle([unit(name),unit("拿鹤") if name!="拿鹤" else unit("炼")],
               [unit("月夜见") if name!="月夜见" else unit("拿鹤"),unit("丹弗里") if name!="丹弗里" else unit("炼")],
               42, OBSERVED_AI)
    b.random.random = lambda: .05
    b.random.uniform = lambda a,z: 1.
    b.index = b.chain = 1
    b.damage_events = []
    b.audit_hits = True
    return b


def run(name):
    b=setup(name)
    if not CHECKS[name][1](b,*b.units[:3]):
        raise AssertionError(name+" "+CHECKS[name][0])


def hit(b,a,t):
    return b.damage_hit(a,t,a.hero.skills[0],1,slot=0)[1]


@case("艾罗安","开场护卫队友，队友主动行动后自身拉条 40%")
def guard(b,a,f,t):
    b.after_turn(f,t,0)
    return f.status["guard"].source is a and isclose(a.meter,.40)


@case("欧里亚斯","同一回合两次额外抵抗只拉条一次")
def resist(b,a,f,t):
    return b.resist(t,f) and b.resist(t,f) and isclose(f.meter,.12)


@case("赫妍","致命保命，排入反击并进入四回合冷却")
def lethal(b,a,f,t):
    b.lose_hp(t,a,100000)
    return a.hp==1 and a.cd[1]==4 and (a,2,t) in b.pending


@case("水生绫","行动开始净化、治疗和拉条")
def aya(b,a,f,t):
    f.hp=20000
    b.add_status(t,f,"wound",2)
    b.before_turn(a)
    return not f.debuffs() and f.hp==27500 and isclose(f.meter,.1)


@case("莎朗","持续伤害破坏对应生命上限")
def sharon(b,a,f,t):
    b.add_status(a,t,"dot",2,1)
    b.dot_tick(t)
    return isclose(t.stacks["hp_seal"],.6*(50000-t.hp)) and t.hp<50000


@case("莉莉斯","炸弹引爆追加降防与眩晕")
def bomb(b,a,f,t):
    b.add_status(a,t,"bomb",1)
    b.bomb_pop(t)
    return {"def_down","stun"}<=t.status.keys()


@case("凌罗","治疗先净化禁疗")
def heal(b,a,f,t):
    f.hp=30000
    b.add_status(t,f,"wound",2)
    b.heal(a,f,100)
    return "wound" not in f.status and f.hp==30100


@case("弥瑟亚","击杀获得免疫与无敌")
def judge(b,a,f,t):
    b.lose_hp(a,t,100000)
    return {"immune","invincible"}<=a.status.keys()


@case("千羽","开场两层，无法行动仍自叠并给全队免疫")
def wing(b,a,f,t):
    b.after_turn(a,None,None)
    return a.stacks["lightwing"]==3 and "immune" in f.status and not f.stacks["lightwing"]


@case("罗魍","施法者阵亡移除诛恶且不重置冷却")
def mark(b,a,f,t):
    b.add_status(a,t,"exaltation",999)
    a.cd[2]=3
    b.lose_hp(t,a,100000)
    return "exaltation" not in t.status and a.cd[2]==3


@case("夏妲","三次增益使心火进化，三技能减冷却")
def flame(b,a,f,t):
    a.cd[2]=3
    for k in ("atk_up","def_up","spd_up"):
        b.buff(f,a,k,2)
    return a.stacks["flame"]==2 and a.cd[2]==2


@case("玄骊","开场两枚玉符，结界中队友主动攻击触发助战")
def jade(b,a,f,t):
    b.add_status(a,a,"jade",2)
    b.cast(f,0,t)
    return a.stacks["jade_sigil"]==2 and (a,0,t) in b.pending


@case("瑞玛丽","累计损血跨两个 1500 阈值")
def torment(b,a,f,t):
    b.lose_hp(t,f,3100,reduced=True)
    return a.stacks["torment"]==2


@case("贝兹比","目标拥有减益时增伤")
def batsby(b,a,f,t):
    first=hit(b,a,t)
    b.add_status(a,t,"silence",1)
    return hit(b,a,t)>first


@case("荼蘼","主动暴击给主目标挂花并排入普攻追击")
def rosa(b,a,f,t):
    b.cast(a,2,t)
    return "blade" in t.status and (a,0,t) in b.pending


@case("克洛斯","三层入侵行动后转化")
def hack(b,a,f,t):
    b.add_status(a,t,"hacking",999,3)
    b.after_turn(a,t,0)
    return "hacked" in t.status and "hacking" not in t.status


@case("维罗妮卡","同一攻击两段只拉条一次")
def thorn(b,a,f,t):
    hit(b,t,a)
    hit(b,t,a)
    return isclose(a.meter,.6)


@case("络薇","枯萎优先吸收治疗")
def wither(b,a,f,t):
    t.hp=30000
    b.add_status(a,t,"wither",2,500)
    b.heal(t,t,1000)
    return t.hp==30500


@case("米娅","现基准按全队增益数给米娅减伤，封顶 50%")
def mia(b,a,f,t):
    for key in ("atk_up","def_up","spd_up","crit_up","immune","shield"):
        b.buff(f,f,key,2)
    return b.mia_reduction(a)==.5 and not b.mia_reduction(f)


@case("丹弗里","镜棺复制目标拉条的 60% 给全队")
def casket(b,a,f,t):
    b.add_status(a,t,"casket",3)
    b.meter(t,.50)
    return isclose(f.meter,.3) and isclose(a.meter,.3)


@case("宁芙涅","三技能按初始攻防授予增益及护盾")
def nin(b,a,f,t):
    b.cast(a,2,t)
    return "atk_up" in f.status and f.power("shield")>0


@case("桑提克","同一回合两名友方暴击只叠一层爆伤")
def santik(b,a,f,t):
    hit(b,a,t)
    hit(b,f,t)
    return a.stacks["santik_crit"]==f.stacks["santik_crit"]==1


@case("伯诺瓦","普攻叠两层溃烂并拉条")
def bornova(b,a,f,t):
    b.cast(a,0,t)
    return t.stacks["fester"]==2 and isclose(a.meter,.3)


@case("奥萨尔","开场两层，致命消耗一层并净化")
def asal(b,a,f,t):
    b.add_status(t,a,"stun",1)
    b.lose_hp(t,a,100000)
    return a.stacks["unending"]==1 and not a.debuffs() and a.hp>1


@case("逆翎","队友两种减益同技能限一层，敌方行动后拉条 9%")
def plume(b,a,f,t):
    b.add_status(f,t,"stun",1)
    b.add_status(f,t,"def_down",1)
    b.after_turn(t,f,0)
    return t.stacks["quill"]==1 and isclose(a.meter,.09)


@case("夜离","主动暴击追加普攻")
def yeli(b,a,f,t):
    b.cast(a,0,t)
    return b.skill_counts[a.name,1,True]>0


@case("艾莉尔","开场花幕使队友损血拉条")
def areal(b,a,f,t):
    b.lose_hp(t,f,5000,reduced=True)
    return isclose(f.meter,.05)


@case("缇亚马特","分担队友所受直伤的四分之一")
def tiamat(b,a,f,t):
    lost=hit(b,t,f)
    return isclose(50000-a.hp,lost/3)


@case("渺渺","致命时全体冻结")
def mio(b,a,f,t):
    b.lose_hp(t,a,100000)
    return all("freeze" in u.status for u in b.team(a,enemy=True))


@case("吉安克","开场生命档数不随封血下降，追击不能暴击")
def gianc(b,a,f,t):
    a.stacks["hp_seal"]=30000
    b.reaction=True
    hit(b,a,t)
    return a.flags["gianc_steps"]==5 and not b.damage_events[0]["critical"]

@case("海因里希","四层遗言降速，单次净化只移除一层")
def words(b,a,f,t):
    b.add_status(a,t,"last_words",2,4)
    speed=t.stat("spd")
    b.cleanse(t,99)
    return speed<t.stat("spd") and t.power("last_words")==3


@case("孽女善雅","攻击附加持续伤害")
def sania(b,a,f,t):
    hit(b,a,t)
    return t.power("dot")==1


@case("彼安汀","行动后消耗黄泉之花复活队友")
def flower(b,a,f,t):
    b.buff(a,a,"flower",3,1)
    f.hp=0
    b.after_turn(a,t,0)
    return f.fraction==.40 and f.meter==.50 and not a.power("flower")


@case("西尔维娅","队友行动后低血治疗 24% 并加速")
def sylvia(b,a,f,t):
    f.hp=10000
    b.after_turn(f,t,0)
    return f.hp==22000 and "spd_up" in f.status


@case("炼","每类增益提升 12% 直伤")
def lian(b,a,f,t):
    raw=hit(b,a,t)
    b.buff(a,a,"immune",1)
    return isclose(hit(b,a,t),raw*1.12)


@case("莉露摩卡","击杀减少角色技能冷却")
def sweet(b,a,f,t):
    a.cd[2]=3
    b.lose_hp(a,t,100000)
    return a.cd[2]==2


@case("佩希思","友方额外攻击拉条并治疗")
def palin(b,a,f,t):
    f.hp=25000
    b.cast(f,0,t,reactive=True)
    return isclose(f.meter,.10) and f.hp==32500


@case("芙蕾雅","开场梦寐抵挡一次普通减益")
def dream(b,a,f,t):
    b.add_status(t,f,"stun",1)
    return "stun" not in f.status and not f.power("dreamweave") and a.power("dreamweave")==1


@case("柯洛罗","丧钟受击计数达到阈值追击")
def doom(b,a,f,t):
    b.add_status(a,t,"doom_toll",999,9)
    hit(b,f,t)
    return (a,2,t) in b.pending


@case("拂秋","月迷津同回合只回复与拉条一次")
def moon(b,a,f,t):
    b.add_status(a,a,"moonlit",2)
    f.hp=10000
    b.moonlit(a,f)
    b.moonlit(a,f)
    return f.hp==14500 and isclose(f.meter,.10)


@case("罗喉","开场四层忿火，队友攻击后消耗一层助战")
def rahu(b,a,f,t):
    b.cast(f,0,t)
    return a.stacks["wrath"]==3 and (a,0,t) in b.pending


@case("莉拉姆","免疫退条与减益")
def flash(b,a,f,t):
    a.meter=.5
    return b.meter(a,-.3)==0 and b.resist(t,a)


@case("赫尔基德","帷幕破裂提升 20% 行动条")
def veil(b,a,f,t):
    b.cast(a,2,t)
    amount=f.power("helkid_shield")
    b.lose_hp(t,f,amount,reduced=True)
    return amount>0 and isclose(f.meter,.2)


@case("博尔涅","开场八倍攻击转生命，攻击不暴击且触发附伤")
def borgne(b,a,f,t):
    hit(b,a,t)
    e=b.damage_events[-1]
    return a.max_hp==70000 and not e["critical"] and e["flat"]==42000


@case("克索司","敌方三次主动行动后夺取下一回合")
def kethos(b,a,f,t):
    for _ in range(3):
        b.after_turn(t,a,0)
    return b.intercept_turn(t) is a and not a.stacks["congel"]


@case("光狩谛听","开局麟佑，退条减少 80%")
def ward(b,a,f,t):
    f.meter=.8
    b.meter(f,-.5)
    return isclose(f.meter,.7) and b.sanctilin_block(f,1000)==(200,800)


@case("皮耶娜","三技能施加技能延迟并获得额外行动")
def piayera(b,a,f,t):
    b.cast(a,2,t)
    return "psi_sleight" in t.status and a.flags.get("extra")


@case("月夜见","三技能拉队友满条，自拉 50%")
def moonbee(b,a,f,t):
    b.cast(a,2,t)
    return f.meter==1 and a.meter==.5


@case("闪萝","致命进入雷灵，满条、加攻、加速并免伤")
def jolt(b,a,f,t):
    b.lose_hp(t,a,100000)
    return (a.flags.get("jolt_spirit") and a.meter==1 and {"atk_up","spd_up"}<=a.status.keys()
            and not b.lose_hp(t,a,100))


@case("玄骐","队友同回合损血两次拉条一次")
def levin(b,a,f,t):
    for _ in range(2):
        b.lose_hp(t,f,500)
    return isclose(a.meter,.12)


@case("柯卡尔迪","有队友时不可主选，十二层每次行动触发追加")
def calamity(b,a,f,t):
    a.stacks["calamity"]=12
    b.after_turn(a,t,0)
    return b.choose_target(t) is f and (a,1,None) in b.pending


@case("多琪","队友行动前消耗备份净化，获得数据流")
def backup(b,a,f,t):
    a.stacks["backup"]=1
    b.add_status(t,f,"stun",1)
    b.before_turn(f)
    return not f.debuffs() and f.stacks["data_stream"]==1 and not a.stacks["backup"]


@case("赫同","开场防御四档，受击减伤 28% 并反击")
def holden(b,a,f,t):
    hit(b,t,a)
    matchup=1+.15*affinity(t.hero.affinity,a.hero.affinity)
    return (a.stacks["execution_mode"]==4 and isclose(b.damage_events[0]["modifiers"],.72*matchup)
            and (a,0,t) in b.pending)


@case("梨梨","双生拉条，阵亡解除绑定")
def twin(b,a,f,t):
    a.flags["twin"]=f
    b.after_turn(a,t,0)
    b.lose_hp(t,a,100000)
    return f.meter==.35 and not a.flags.get("twin")


@case("拿鹤","三技能两段群攻可附加冰冻、降防和降抵抗")
def nahor(b,a,f,t):
    b.cast(a,2,t)
    return {"freeze","def_down","res_down"}<=t.status.keys() and len(b.damage_events)==4


@case("斐莫莉安","队友单回合多种减益只计一次，自身每损血 8% 再叠层")
def claim(b,a,f,t):
    for key in ("def_down","spd_down"):
        b.add_status(t,f,key,2)
    b.lose_hp(t,a,8100,reduced=True)
    return a.stacks["claim"]==3


@case("奈薇忒","不能暴击且命中转忽防")
def nevette(b,a,f,t):
    a.stacks["lion"]=2
    hit(b,a,t)
    e=b.damage_events[-1]
    return not e["critical"] and e["ignore"]>0


@case("纳伽兰","速度超 200 的部分转化命中与爆伤")
def bolt(b,a,f,t):
    return isclose(b.effect_accuracy(a),.35) and isclose(b.running_bolt(a),.35)


@case("席琳丝","开场护盾，行动后雨幕，下次行动前移除")
def rain(b,a,f,t):
    b.after_turn(a,t,0)
    value=f.power("rain_screen")
    b.before_turn(a)
    return f.power("shield")==20000 and value==8000 and not f.power("rain_screen")


@case("魁洛","击杀刷新全部角色技能冷却")
def qano(b,a,f,t):
    a.cd=[0,2,3]
    b.lose_hp(a,t,100000)
    return not any(a.cd)
