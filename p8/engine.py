"""Detailed replay-only accounting. Production predictions keep the compact trace."""
from battle_sim import direct_damage
from p7.engine import Opening, prefix, PROFILES


class Ledger(Opening):
    audit_hits = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.damage_events = []

    def record_damage(self, *args, **kwargs):
        super().record_damage(*args, **kwargs)
        self.damage_events[-1]["hp_after"] = args[1].hp


def verify(e):
    if "slot" in e:
        raw = direct_damage(e["stat"] + e["flat"]/e["coefficient"], e["coefficient"],
                            e["defense"]*(1-e["ignore"]), e["crit_multiplier"],
                            e["modifiers"], e["constant"])
        if abs(raw-e["raw"]) > 1e-6:
            raise ValueError("直伤分解不一致")
    paid = e["shield"] + e["helkid_shield"] + e["lost"] + e["overflow"]
    if abs(paid - (0 if e["prevented"] else e["incoming"])) > .02:
        raise ValueError("盾、扣血与溢出合计不一致")


def describe(e):
    verify(e)
    line = f"{e['turn']:03} {e['source']} → {e['target']}  {e['kind']}"
    if "slot" in e:
        line += (" 追击/反应" if e["reactive"] else "") + (" 暴击" if e["critical"] else "")
        line += (f"\n    {e['basis']} {e['stat']:.1f} × {e['coefficient']:.3f} + {e['flat']:.1f}"
                 f"  防御 {e['defense']:.0f} 忽防 {e['ignore']:.1%}  暴击倍率 {e['crit_multiplier']:.2f}"
                 f"  综合修正 {e['modifiers']:.3f}（含米娅减伤 {e['mia']:.0%}）")
        tags = [title for flag,title in (("def_down","降防"),("def_up","加防"),("soul_ward","灵魂守护"),
                                         ("blade","刃心花"),("sanctilin","麟佑"))
                if flag in e["defender_status"]]
        if e["quill"]:
            tags.append(f"逆羽 {e['quill']} 层")
        if "atk_up" in e["attacker_status"]:
            tags.append("攻击方加攻")
        if tags:
            line += "\n    "+" · ".join(tags)
    line += (f"\n    原值 {e['raw']:.0f} → 环境后 {e['scaled']:.0f}  麟佑挡 {e['blocked']:.0f}"
             f" → 浴血后 {e['after_bloodbath']:.0f} → 入盾前 {e['incoming']:.0f}")
    if e["prevented"]:
        return line + "  未扣血（目标已倒下或伤害被阻止）"
    return line + (f"\n    盾吸收 {e['shield']+e['helkid_shield']:.0f}  扣血 {e['lost']:.0f}"
                   f"  溢出 {e['overflow']:.0f}  麟佑回复 {e['healed']:.0f}"
                   f"  生命 {e['hp_before']:.0f} → {e['hp_after']:.0f}")


def sample(pair, order, known, rows):
    # Choose by observed actions and targets, never by the damage numbers.
    options = [("基准","基准"), ("指定目标＋基准","基准"),
               ("指定目标＋分步并清条","分步并清条")]
    options.extend((name,name) for name in rows if name in PROFILES and name!="基准")
    best, result = 0, []
    for name,profile in options:
        if name not in rows:
            continue
        seed = rows[name]["ledger_seed"]
        pins = {j:(order[j],t) for j,t in known.items()} if name.startswith("指定目标") else {}
        sim = Ledger(*pair,seed,PROFILES[profile],pins,record=True)
        sim.run(len(order)+4)
        length = prefix(sim.actions,order)
        length = min([length]+[i for i,t in known.items() if i<length and sim.observed[i]!=t])
        if length<=best:
            continue
        best = length
        turn = sim.queues[length-1]["turn"]
        result = [f"逐段伤害 · {name} · 种子 {seed} · 连续匹配 {best}/{len(order)} 手",
                  "仅列匹配至该回合的模拟直伤和启示录，含智壳与反应攻击。录像跳字须另核归属。",
                  "扣血按保命及回复触发前计算，生命变化含截至本段记录时的被动。"]
        result.extend(describe(e) for e in sim.damage_events if e["turn"]<=turn)
        if best==len(order):
            break
    return result or ["本次样本未对齐第一手及已标目标，省略模拟伤害。"]
