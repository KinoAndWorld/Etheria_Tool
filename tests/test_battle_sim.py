import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from battle_data import E
from battle_sim import Battle, Loadout, OBSERVED_AI, load_roster


class OpeningReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.teams = load_roster()

    def test_pierce_does_not_restart_on_rosa_followup(self):
        teams = load_roster(Path(__file__).resolve().parents[1] / "fixtures/roster-2026-12-14.md")
        battle = Battle(teams["海德拉银行"], teams["美梦俱乐部"], 1, OBSERVED_AI)
        target, rosa = battle.units[2], battle.units[6]
        battle.random.uniform = Mock(return_value=1.0)
        battle.random.random = Mock(return_value=0)
        battle.index = 4
        battle.cast(rosa, 2, target)
        with unittest.mock.patch.object(battle, "lose_hp", wraps=battle.lose_hp) as loss:
            battle.phase_reactions()
            hits = [call.args[2] for call in loss.call_args_list if call.args[1] is target]
        self.assertEqual(len(hits), 3)
        self.assertAlmostEqual(hits[0], hits[1])
        self.assertAlmostEqual(hits[1], hits[2])
        battle.index += 1
        with unittest.mock.patch.object(battle, "lose_hp", wraps=battle.lose_hp) as loss:
            battle.cast(rosa, 0, target)
        self.assertAlmostEqual(loss.call_args_list[0].args[2], hits[0] * 1.25)

    def test_rosa_followup_strive_and_sanctilin(self):
        teams = load_roster(Path(__file__).resolve().parents[1] / "fixtures/roster-2026-12-14.md")
        battle = Battle(teams["美梦俱乐部"], teams["R.C.S"], 2026121402, OBSERVED_AI)
        rosa, nahor, mia = battle.units[2], battle.units[4], battle.units[7]
        battle.index = 2
        battle.random.random = Mock(return_value=0)
        battle.buff(rosa, rosa, "atk_up", 2)
        battle.prepare_cast(rosa, 2)
        start = mia.meter
        other = nahor.meter
        battle.cast(rosa, 2, mia)
        self.assertAlmostEqual(mia.meter - start, .10)
        battle.phase_reactions()
        # S1 末段退条 8%，光狩谛听使其只生效 20%。
        self.assertAlmostEqual(mia.meter - start, .20 - .08 * .20)
        self.assertAlmostEqual(nahor.meter - other, .10)
        self.assertGreater(mia.fraction, .90)
        self.assertEqual(battle.select_skill(mia), 1)
        self.assertAlmostEqual(battle.sanctilin_block(mia, 10000)[1], 3513 * 1.1)

    def test_rosa_self_followup_once_on_primary(self):
        teams = load_roster(Path(__file__).resolve().parents[1] / "fixtures/roster-2026-12-14.md")
        for slot in (0, 2):
            with self.subTest(slot=slot):
                battle = Battle(teams["踯躅街"], teams["美梦俱乐部"], 1, OBSERVED_AI)
                target, rosa = battle.units[1], battle.units[6]
                battle.random.random = Mock(return_value=0)
                battle.index = 1
                battle.cast(rosa, slot, target)
                self.assertEqual(battle.pending, [(rosa, 0, target)])
                battle.phase_reactions()
                battle.cast(rosa, 0, target)
                self.assertFalse(battle.pending)
                self.assertEqual(battle.skill_counts["荼蘼", 1, True], 1)

    def test_immunity_blocks_debuff_but_can_be_dispelled(self):
        battle = Battle(self.teams["海德拉银行"], self.teams["踯躅街"], 20261119, OBSERVED_AI)
        actor, target = battle.units[0], battle.units[4]
        battle.random.random = Mock(return_value=0)
        battle.buff(target, target, "immune", 1)

        battle.apply_effect(actor, target, E("freeze", turns=1), target)
        self.assertNotIn("freeze", target.status)
        battle.apply_effect(actor, target, E("dispel", amount=1), target)
        self.assertNotIn("immune", target.status)

    def test_freeze_halves_meter_gained(self):
        battle = Battle(self.teams["海德拉银行"], self.teams["踯躅街"], 20261119, OBSERVED_AI)
        actor, target = battle.units[0], battle.units[4]
        battle.add_status(actor, target, "freeze", 1)

        self.assertAlmostEqual(battle.meter(target, .40), .20)
        self.assertAlmostEqual(battle.meter(target, -.10), .10)

    def test_rimebloom_increases_damage_without_changing_attack(self):
        roster = Path(__file__).resolve().parents[1] / "fixtures/roster-2026-11-24.md"
        teams = load_roster(roster)
        damage = []
        for rimebloom in (False, True):
            battle = Battle(teams["DOKI娱乐"], teams["海德拉银行"], 20261124, OBSERVED_AI)
            ninfoniel, target = battle.units[0], battle.units[4]
            battle.random.uniform = Mock(return_value=1.0)
            battle.random.random = Mock(return_value=.99)
            base_attack = ninfoniel.stat("atk")
            battle.apply_effect(ninfoniel, ninfoniel, E("nin_shield", "allies", .25, 2), target)
            if not rimebloom:
                ninfoniel.status.pop("rime_damage")
            self.assertAlmostEqual(ninfoniel.stat("atk"), base_attack * 1.40)
            skill = ninfoniel.hero.skills[0]
            _, lost = battle.damage_hit(ninfoniel, target, skill, skill.hits[0], slot=0)
            damage.append(lost)
        self.assertAlmostEqual(damage[1], damage[0] * 1.25)

    def test_skill_cooldown_reduction_leaves_codex_cooldown_in_place(self):
        roster = Path(__file__).resolve().parents[1] / "fixtures/roster-2026-11-24.md"
        teams = load_roster(roster)
        battle = Battle(teams["十三区高校"], teams["R.C.S"], 20261124, OBSERVED_AI)
        nathenn = battle.units[3]
        nathenn.shell_cd = 8
        nathenn.cd[2] = 3

        battle.lower_cd(nathenn, -1)

        self.assertEqual(nathenn.shell_cd, 8)
        self.assertEqual(nathenn.cd[2], 2)

    def test_danvery_steal_cap_changes_only_the_alternative_scenario(self):
        teams = load_roster(Path(__file__).resolve().parents[1] / "fixtures/roster-2026-12-10.md")
        for cap, expected in ((.90, .25), (.675, 0)):
            scenario = replace(OBSERVED_AI, danvery_steal_cap=cap)
            battle = Battle(teams["R.C.S"], teams["协会"], 20261210, scenario)
            danvery = next(unit for unit in battle.units if unit.name == "丹弗里")
            qano = next(unit for unit in battle.units if unit.name == "魁洛")
            effect = danvery.hero.skills[2].effects[0]
            qano.meter = .80
            battle.random.random = Mock(return_value=.80)

            battle.apply_effect(danvery, qano, effect, qano)

            self.assertAlmostEqual(qano.meter, .80 - expected)
            for ally in battle.team(danvery):
                self.assertAlmostEqual(ally.meter, expected / 4)

    def test_qano_ultimate_marks_each_survivor_once(self):
        teams = load_roster(Path(__file__).resolve().parents[1] / "fixtures/roster-2026-12-10.md")
        battle = Battle(teams["协会"], teams["R.C.S"], 20261210, OBSERVED_AI)
        qano = next(unit for unit in battle.units if unit.name == "魁洛")
        targets = battle.team(qano, enemy=True)
        for target in targets:
            target.gear = replace(target.gear, hp=1000000)
            target.hp = target.max_hp
        battle.random.random = Mock(return_value=.99)
        battle.random.uniform = Mock(return_value=1)

        battle.cast(qano, 2, targets[0])

        self.assertIn("void", qano.status)
        self.assertEqual([target.stacks["fracture"] for target in targets], [1] * 4)
        self.assertTrue(all(target.hp < target.max_hp for target in targets))

    def test_mia_uses_s2_while_healthy_and_saves_s3_for_injuries(self):
        teams = load_roster(Path(__file__).resolve().parents[1] / "fixtures/roster-2026-11-21.md")
        battle = Battle(teams["协会"], teams["海德拉银行"], 20261121, OBSERVED_AI)
        ally, mia = battle.units[:2]
        self.assertEqual(mia.name, "米娅")
        self.assertEqual(battle.select_skill(mia), 1)
        ally.hp = ally.max_hp * .90
        self.assertEqual(battle.select_skill(mia), 1)
        mia.cd[1] = 2
        self.assertEqual(battle.select_skill(mia), 0)
        mia.cd[1] = 0
        ally.hp -= 1
        self.assertEqual(battle.select_skill(mia), 2)
        ally.hp = ally.max_hp
        battle.add_status(battle.units[4], mia, "silence", 1)
        self.assertEqual(battle.select_skill(mia), 0)

    def test_areal_prioritizes_s3_then_s2_at_full_hp(self):
        roster = Path(__file__).resolve().parents[1] / "fixtures/roster-2026-11-20.md"
        teams = load_roster(roster)
        battle = Battle(teams["踯躅街"], teams["十三区高校"], 20261120, OBSERVED_AI, trace=True)
        areal = next(unit for unit in battle.units if unit.name == "艾莉尔")

        self.assertTrue(all(ally.fraction == 1 for ally in battle.team(areal)))
        self.assertEqual(battle.select_skill(areal), 2)
        battle.prepare_cast(areal, 2)
        self.assertEqual(battle.select_skill(areal), 1)
        battle.prepare_cast(areal, 1)
        self.assertEqual(battle.select_skill(areal), 0)

        opening = Battle(teams["踯躅街"], teams["十三区高校"], 20261120, OBSERVED_AI, trace=True)
        # 花幕拉动受伤者后，艾莉尔的第二次主动出手落在全场第 9 手。
        opening.run(max_turns=9)
        casts = [event for event in opening.events if "艾莉尔 施放" in event]
        self.assertGreaterEqual(len(casts), 2)
        self.assertIn("艾莉尔 施放 S3", casts[0])
        self.assertIn("艾莉尔 施放 S2", casts[1])

    def test_santik_cooldown_increase_blocks_veronikas_next_cast(self):
        roster = Path(__file__).resolve().parents[1] / "fixtures/roster-2026-11-21.md"
        teams = load_roster(roster)
        battle = Battle(teams["DOKI娱乐"], teams["踯躅街"], 20261121, OBSERVED_AI, trace=True)
        # This replay predates the SS7 opening Dreamweave stacks.
        for unit in battle.units:
            if unit.status.pop("dreamweave", None):
                unit.meter -= .08 if unit.name == "芙蕾雅" else .04
        veronika = next(unit for unit in battle.units if unit.name == "维罗妮卡")
        self.assertEqual(veronika.cd, [0, 0, 0])

        battle.run(max_turns=4)

        self.assertIn("003 桑提克 施放 S2", battle.events[2])
        self.assertIn("004 维罗妮卡 施放 S1", battle.events[3])
        self.assertEqual(veronika.cd, [0, 1, 1])

    def test_airon_opens_with_guard_and_his_steal_can_be_resisted(self):
        battle = Battle(self.teams["海德拉银行"], self.teams["踯躅街"], 20261119, OBSERVED_AI)
        airon = next(unit for unit in battle.units if unit.name == "艾罗安")
        hoyan = next(unit for unit in battle.units if unit.name == "赫妍")
        lilith = next(unit for unit in battle.units if unit.name == "莉莉斯")
        hoyan.meter = .94
        lilith.meter = 1.12
        self.assertEqual(battle.select_skill(airon), 1)
        battle.prepare_cast(airon, 1)
        battle.cast(airon, 1)
        self.assertTrue(airon.flags.pop("extra"))
        self.assertEqual(battle.select_skill(airon), 2)

        battle.random = Mock()
        battle.random.uniform.return_value = 1.0
        battle.random.random.return_value = .99
        battle.cast(airon, 2, lilith)
        self.assertAlmostEqual(hoyan.meter, .94)
        self.assertAlmostEqual(lilith.meter, 1.12)

        battle.random.random.return_value = .50
        battle.cast(airon, 2, lilith)
        self.assertAlmostEqual(hoyan.meter, 1.44)
        self.assertAlmostEqual(lilith.meter, .62)

    def test_hoyan_crit_applies_pvp_reduction_before_bloodbath(self):
        battle = Battle(self.teams["海德拉银行"], self.teams["踯躅街"], 20261119, OBSERVED_AI)
        hoyan = next(unit for unit in battle.units if unit.name == "赫妍")
        lingluo = next(unit for unit in battle.units if unit.name == "凌罗")
        battle.random = Mock()
        battle.random.random.return_value = 0.0
        battle.random.uniform.return_value = 1.0
        battle.index = 4
        battle.before_turn(hoyan)
        battle.cast(hoyan, 2, lingluo)

        self.assertAlmostEqual(hoyan.power("count_atk"), 1515.4)
        self.assertAlmostEqual(lingluo.hp, 8069, delta=1)

    def test_hoyan_death_prevention_earns_glance_after_execution(self):
        battle = Battle(self.teams["海德拉银行"], self.teams["踯躅街"], 20261119, OBSERVED_AI)
        hoyan = next(unit for unit in battle.units if unit.name == "赫妍")
        sharon = next(unit for unit in battle.units if unit.name == "莎朗")
        battle.index = 8
        hoyan.hp = 0
        battle.on_lethal(sharon, hoyan)

        self.assertEqual(hoyan.stacks["glance"], 0)
        self.assertEqual(battle.pending, [(hoyan, 2, sharon)])
        battle.random = Mock()
        battle.random.random.return_value = .99
        battle.random.uniform.return_value = 1.0
        battle.phase_reactions()

        self.assertEqual(hoyan.stacks["glance"], 1)

    def test_massiah_can_act_before_batsby_death_triggers_raymerry(self):
        battle = Battle(self.teams["踯躅街"], self.teams["协会"], 20261120, OBSERVED_AI, trace=True)
        battle.run(max_turns=5)

        opening = [event.split(" → ")[0] for event in battle.events]
        expected_opening = [
            "001 凌罗 施放 S1 Whirlpool",
            "002 莎朗 施放 S3 Voluptuous Canticle",
            "003 莉莉斯 施放 S3 Tea Time",
            "004 莉莉斯 施放 S2 Graceful Finale",
            "005 弥瑟亚 施放 S3 Divine Descent",
            "005 贝兹比 倒下",
            "005 瑞玛丽 触发 S3 Gravewatch",
        ]
        self.assertEqual(opening[:len(expected_opening)], expected_opening)

    def test_bornova_s3_damage_against_doki_matches_replay(self):
        roster = Path(__file__).resolve().parents[1] / "fixtures/roster-2026-11-22.md"
        teams = load_roster(roster)
        battle = Battle(teams["莱伯茨生命"], teams["DOKI娱乐"], 20261122, OBSERVED_AI)
        bornova = next(unit for unit in battle.units if unit.name == "伯诺瓦")
        piayera = next(unit for unit in battle.units if unit.name == "皮耶娜")
        doki = next(unit for unit in battle.units if unit.name == "多琪")
        battle.buff(piayera, bornova, "grace", 2, .30)
        doki.shell_cd = 1
        battle.random.random = Mock(return_value=0.0)
        battle.random.uniform = Mock(return_value=1.0)

        battle.cast(bornova, 2, doki)

        self.assertEqual(round(doki.max_hp - doki.hp), 25559)
        self.assertEqual(doki.stacks["fester"], 4)


class CollegeAssociationReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        roster = Path(__file__).resolve().parents[1] / "fixtures/roster-2026-11-22.md"
        cls.teams = load_roster(roster)

    def setUp(self):
        self.battle = Battle(self.teams["十三区高校"], self.teams["协会"], 20261156, OBSERVED_AI)
        self.units = {unit.name: unit for unit in self.battle.units}

    def test_piayera_fortune_can_give_different_buffs_to_allies(self):
        self.battle.run(max_turns=1)
        piayera = self.units["皮耶娜"]
        draws = [("invincible", "hot")] + [("invincible", "immune")] * 3
        self.battle.random.sample = Mock(side_effect=draws)

        self.battle.cast(piayera, 1)

        self.assertEqual({"grace", "invincible", "hot", "spd_up"}, set(piayera.buffs()))
        for ally in self.battle.team(piayera, others=True):
            self.assertTrue({"grace", "invincible", "immune"} <= set(ally.buffs()))
            self.assertNotIn("hot", ally.status)

    def test_piayera_s1_cooldown_increase_checks_resistance_and_immunity(self):
        piayera = self.units["皮耶娜"]
        veronika = self.units["维罗妮卡"]
        self.battle.buff(veronika, veronika, "invincible", 1)
        self.battle.random.random = Mock(return_value=.99)
        self.battle.cast(piayera, 0, veronika)
        self.assertEqual(veronika.cd[1:], [0, 0])

        self.battle.random.random.return_value = 0
        self.battle.buff(veronika, veronika, "immune", 1)
        self.battle.cast(piayera, 0, veronika)
        self.assertEqual(veronika.cd[1:], [0, 0])

        veronika.status.pop("immune")
        self.battle.cast(piayera, 0, veronika)
        self.assertEqual(veronika.cd[1:], [2, 2])

    def test_piayera_sleight_leaves_jolt_with_two_turns_of_skill_cooldown(self):
        piayera = self.units["皮耶娜"]
        veronika = self.units["维罗妮卡"]
        jolt = self.units["闪萝"]
        for enemy in (veronika, jolt):
            self.battle.add_status(piayera, enemy, "psi_sleight", 2)

        self.battle.prepare_cast(veronika, 2)
        self.assertEqual(veronika.cd[2], 4)
        self.assertFalse(any("psi_sleight" in ally.status for ally in self.battle.team(veronika)))
        self.assertEqual(jolt.shell_cd, 0)

        jolt.meter = 1
        self.battle.run(max_turns=1)
        self.assertEqual(jolt.cd[1:], [2, 2])
        self.assertEqual(self.battle.skill_counts[("闪萝", 1, False)], 1)

    def test_sania_uses_s2_and_can_apply_dot_through_invincibility(self):
        sania = self.units["孽女善雅"]
        nahor = self.units["拿鹤"]
        self.battle.random.random = Mock(return_value=.50)
        enemies = self.battle.team(sania, enemy=True)
        for enemy in enemies:
            self.battle.buff(enemy, enemy, "invincible", 1)

        self.assertEqual(self.battle.select_skill(sania), 1)
        self.battle.prepare_cast(sania, 1)
        self.battle.cast(sania, 1)

        self.assertEqual(self.battle.select_skill(sania), 2)
        self.assertNotIn("dot", nahor.status)
        for enemy in enemies:
            self.assertEqual(enemy.hp, enemy.max_hp)
            if enemy is not nahor:
                self.assertEqual(enemy.status["dot"].expires - enemy.turns, 3)

    def test_calamity_flame_ignores_pvp_reduction_but_counts_toward_bloodbath(self):
        kokardi = self.units["柯卡尔迪"]
        moon = self.units["月夜见"]
        self.battle.buff(moon, kokardi, "atk_up", 2)
        self.battle.random.random = Mock(return_value=0.0)
        self.battle.random.uniform = Mock(return_value=1.0)
        for name, expected in (("拿鹤", 4522), ("斐莫莉安", 2985)):
            with self.subTest(target=name):
                target = self.units[name]
                target.status.clear()
                damage = []
                for stacks in (0, 4):
                    self.battle.index += 1
                    target.hp = target.max_hp
                    kokardi.stacks["calamity"] = stacks
                    _, lost = self.battle.damage_hit(kokardi, target, kokardi.hero.skills[1], 8, slot=1)
                    damage.append(lost)
                self.assertEqual(round(damage[1] - damage[0]), expected)

    def test_revelation_counts_toward_bloodbath_after_pvp_reduction(self):
        jolt = self.units["闪萝"]
        moon = self.units["月夜见"]
        moon.shell_cd = 1
        self.battle.random.random = Mock(return_value=0.0)
        self.battle.random.uniform = Mock(return_value=1.0)
        damage = []
        for revelation in (False, True):
            self.battle.index += 1
            moon.hp = moon.max_hp
            if revelation:
                jolt.flags["revelation"] = self.battle.index
            self.battle.damage_hit(jolt, moon, jolt.hero.skills[0], 8, slot=0)
            damage.append(moon.max_hp - moon.hp)
        self.assertEqual(round(damage[1] - damage[0]), 1314)

    def test_veronika_gains_meter_on_first_hit_between_her_turns(self):
        veronika = self.units["维罗妮卡"]
        self.battle.buff(veronika, veronika, "invincible", 1)
        for index, name in enumerate(("柯卡尔迪", "孽女善雅"), start=1):
            self.battle.index = index
            actor = self.units[name]
            self.battle.damage_hit(actor, veronika, actor.hero.skills[0], 1, slot=0)
            self.assertAlmostEqual(veronika.meter, .60)

        veronika.turns += 1
        self.battle.index += 1
        self.battle.damage_hit(actor, veronika, actor.hero.skills[0], 1, slot=0)
        self.assertAlmostEqual(veronika.meter, 1.20)

    def test_lighthouse_triggers_before_the_next_actor_with_one_turn_cooldown(self):
        moon = self.units["月夜见"]
        jolt = self.units["闪萝"]
        self.battle.lose_hp(jolt, moon, moon.max_hp * .20, reduced=True)
        self.assertEqual(moon.meter, 0)
        self.battle.lose_hp(jolt, moon, moon.max_hp * .05, reduced=True)
        self.assertEqual(moon.shell_cd, 1)
        self.assertEqual(moon.hp, moon.max_hp)
        self.assertAlmostEqual(moon.meter, .35)

        self.battle.index += 1
        self.battle.lose_hp(jolt, moon, moon.max_hp * .25, reduced=True)
        self.assertAlmostEqual(moon.meter, .35)


class SchoolReplayTests(unittest.TestCase):
    # 冻结 12-13 两队，允许桌面端覆盖或删除当天历史。
    entertainment = (
        Loadout("艾莉尔", 51126, 1917, 1675, 330, .7, 1.5, 0, .18, {"疾驰": 8, "涌泉": 12}, "万圣节", 40),
        Loadout("莉拉姆", 21079, 3698, 1412, 200, .9, 4.04, 0, 0, {"战意": 8, "洞悉穿刺": 12}, "伯爵", 40),
        Loadout("魁洛", 19295, 3990, 1330, 239, .99, 3, 0, 0, {"狂怒": 8, "沸腾打击": 12}, "启示录", 40),
        Loadout("赫同", 27562, 1571, 3496, 200, .3, 1.5, .44, 1.38, {"荆棘": 8, "浴血之躯": 12}, "天角兽", 40),
    )
    school = (
        Loadout("柯洛罗", 19780, 2997, 1348, 201, .9, 3.64, 0, .84, {"战意": 8, "洞悉穿刺": 12}, "缄默法则", 40),
        Loadout("逆翎", 43435, 1978, 1763, 368, .1, 1.5, 1.06, .26, {"疾驰": 12, "奋进": 8}, "万魔法典", 40),
        Loadout("拂秋", 47207, 1477, 1858, 293, .1, 1.5, 0, 1.24, {"奋进": 8, "浴血之躯": 12}, "匠", 40),
        Loadout("博尔涅", 22292, 5369, 1424, 260, .1, 1.68, .18, .5, {"攻势": 8, "洞悉穿刺": 12}, "墨月", 40),
    )

    def setUp(self):
        self.b = Battle(self.entertainment, self.school, 2026121412, OBSERVED_AI, trace=True)
        self.areal, _, self.qano, _, _, self.plume, _, self.borgne = self.b.units

    def test_dark_moon_hits_void_twice_before_starcaller(self):
        b, q, caster = self.b, self.qano, self.borgne
        b.buff(q, q, "void", 1)
        self.assertIsNot(b.choose_target(caster), q)
        # 受控测试，两段皆吃牧夜行，洞悉穿刺留给角色技能。
        b.random.uniform = Mock(return_value=1)
        q.stacks["quill"] = 3
        q.stacks["seed"] = 2
        b.before_turn(caster)
        hits = [event for event in b.events if "墨月第" in event]
        self.assertEqual(len(hits), 2)
        self.assertTrue(all("→ 魁洛" in event for event in hits))
        self.assertFalse(q.live)
        self.assertEqual(caster.shell_cd, 3)
        self.assertEqual(b.units[1].fraction, 1)

    def test_dark_moon_passive_damage_and_forgetfulness(self):
        b, q, caster = self.b, self.qano, self.borgne
        b.random.uniform = Mock(return_value=1)
        q.gear = replace(q.gear, hp=100000)
        for forgotten in (False, True):
            caster.shell_cd = 0
            q.hp = q.max_hp
            if forgotten:
                b.add_status(q, caster, "forgetfulness", 1)
            b.before_turn(caster)
            flat = 0 if forgotten else .60 * (22292 + 8 * 5369)
            self.assertAlmostEqual(q.max_hp - q.hp, 2 * (5369 + 2500 + flat) * .70 / 2.38)

    def test_shroud_meter_goes_to_hp_loser_only(self):
        b, q, a = self.b, self.qano, self.areal
        b.shield(a, q, 1000, 1)
        b.lose_hp(self.plume, q, 1000 + q.max_hp * .20, reduced=True)
        self.assertAlmostEqual(q.meter, .10)
        self.assertEqual(a.meter, 0)
        b.lose_hp(self.plume, a, a.max_hp * .10, reduced=True)
        self.assertAlmostEqual(a.meter, .05)
        a.status.pop("shroud")
        b.lose_hp(self.plume, q, q.max_hp * .20, reduced=True)
        self.assertAlmostEqual(q.meter, .10)

    def test_quill_has_its_own_resistance_check(self):
        self.b.random.random = Mock(side_effect=[.1, .99, .1, .1])
        for expected in (0, 1):
            self.b.apply_effect(self.plume, self.qano, E("weakness", turns=2), self.qano)
            self.assertIn("weakness", self.qano.status)
            self.assertEqual(self.qano.stacks["quill"], expected)

    def test_ebullition_counts_each_target_separately_and_resets(self):
        b, q = self.b, self.qano
        b.random.random = Mock(return_value=.999)
        b.random.uniform = Mock(return_value=1)
        def hit(target):
            return b.damage_hit(q, target, q.hero.skills[2], .1, slot=2)[1]
        first = hit(self.plume)
        other = hit(self.borgne)
        self.assertAlmostEqual(hit(self.plume), first * 1.4)
        self.assertAlmostEqual(hit(self.borgne), other * 1.4)
        self.assertAlmostEqual(hit(self.plume), first * 1.8)
        self.assertAlmostEqual(hit(self.plume), first * 1.8)
        b.index += 1
        self.assertAlmostEqual(hit(self.plume), first)
        self.assertAlmostEqual(hit(self.borgne), other)

    def test_replay_branch_is_reachable_from_the_captured_lineup(self):
        self.b.run(7)
        events = self.b.events
        self.assertEqual([e.split()[1] for e in events if "施放" in e],
                         ["逆翎", "艾莉尔", "拂秋", "魁洛", "博尔涅", "柯洛罗", "艾莉尔"])
        self.assertEqual([e.split()[1] for e in events if "倒下" in e],
                         ["逆翎", "魁洛", "莉拉姆", "赫同"])
        self.assertLess(events.index("005 魁洛 倒下"),
                        next(i for i, e in enumerate(events) if "博尔涅 施放 S3" in e))


if __name__ == "__main__":
    unittest.main()
