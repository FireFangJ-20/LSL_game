"""v0.3.3 流水之殇测试：关卡顺序、剧情、双 BOSS 与第三关老师傅我爱我家战斗。"""

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import create_application, config
from app.errors import ApiError, DataFileError
from app.games.liushui_zhishang import (
    BOSS_STAT_KEYS,
    STAGE_CLEAR_POINTS,
    STAGE_TITLE_REWARDS,
    STAGES,
    LiuShuiZhiShangGame,
    background_lines,
    public_battle_dialogues,
    public_bosses,
    public_stage_choices,
    public_stage_detail,
    public_stage_summary,
)
from app.games.liushui_zhishang_battle import (
    BATTLE_STATUS_RESERVED,
    BOSS_SKILL_ATTACK,
    BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU,
    BOSS_SKILL_KE_KE_NO_SILK,
    BOSS_SKILL_KE_KE_ONLY_LOOK,
    BOSS_SKILL_KE_KE_PLUCK,
    BOSS_SKILL_KE_KE_PRIVACY,
    BOSS_SKILL_CHANG_ZHANG_XI_SHUI,
    BOSS_SKILL_CHANG_GUI_WEI_YAN,
    BOSS_SKILL_DUN_RU_JING_GUAN_LOU,
    BOSS_SKILL_LISTEN,
    BOSS_SKILL_LIU_SHUI_XIAN_HUN_LUAN,
    BOSS_SKILL_LONG_CHANG_ZHI_XIN,
    BOSS_SKILL_QIAO_DONG_GANG_GAN,
    BOSS_SKILL_QIANG_ZHI_JIA_BAN,
    BOSS_SKILL_SHANG_KE_SHUA_QI,
    BOSS_SKILL_VACATION,
    BOSS_SKILL_XIANG_MU_BU_QI_XI,
    BOSS_SKILL_XIE_REN,
    BOSS_SKILL_YOU,
    LiuShuiZhiShangBattle,
    build_battle_reservation,
    choose_boss_skill,
)
from app.skills import DEFAULT_EQUIPPED_SKILLS, SKILL_ORDER
from app.http_server import create_http_server
from app.pets import default_pets, make_pet
from app.storage import AdminStore
from app.titles import (
    TITLE_CE_JING_CHE_SI_JI,
    TITLE_CHONG_PO_MENG_JING,
    TITLE_LONG_CHANG_DA_SHU,
    TITLE_UMEU_QUN_ZHU,
    TITLE_ZOU_CHU_CHU_ZU_WU,
)

EXPECTED_STAGE_NAMES = [
    "突破出租屋",
    "新厂房之战",
    "测井之道",
    "仙贝的试炼",
    "再战水流音",
    "科大双雄",
    "冷战之剑",
    "哈工谜团",
    "囧哥的幻境",
]


class FixedRng:
    def __init__(self, value=0.99):
        self.value = value

    def random(self):
        return self.value


class SeqRng:
    def __init__(self, values):
        self.values = list(values)
        self.index = 0

    def random(self):
        value = self.values[min(self.index, len(self.values) - 1)]
        self.index += 1
        return value


class LiuShuiZhiShangStageDataTests(unittest.TestCase):
    def test_stages_are_ordered_and_named_as_required(self):
        self.assertEqual([stage["name"] for stage in STAGES], EXPECTED_STAGE_NAMES)
        self.assertEqual([stage["order"] for stage in STAGES], list(range(1, 10)))
        self.assertEqual(len({stage["id"] for stage in STAGES}), 9)
        for stage in STAGES:
            self.assertTrue(stage["id"])
            self.assertTrue(stage["subtitle"])
            self.assertTrue(stage["description"])
            self.assertGreaterEqual(len(stage["dialogues"]), 1)
            for line in stage["dialogues"]:
                self.assertIn(line["role"], ("narrator", "ally", "boss"))
                self.assertTrue(line["speaker"])
                self.assertTrue(line["text"])

    def test_public_stage_summary_and_detail(self):
        summary = public_stage_summary(STAGES[0])
        self.assertNotIn("dialogues", summary)
        self.assertEqual(summary["name"], "突破出租屋")
        self.assertEqual(
            summary["dialogueCount"],
            len(background_lines(STAGES[0])) + len(STAGES[0]["dialogues"]),
        )
        self.assertFalse(summary["battleReserved"])
        self.assertTrue(summary["implemented"])
        self.assertEqual(summary["status"], "available")
        second = public_stage_summary(STAGES[1])
        self.assertFalse(second["battleReserved"])
        self.assertTrue(second["implemented"])
        self.assertEqual(second["status"], "available")
        self.assertEqual(second["bossCount"], 2)
        self.assertEqual(second["bossNames"], ["曾勇", "周厂长"])
        third = public_stage_summary(STAGES[2])
        self.assertFalse(third["battleReserved"])
        self.assertTrue(third["implemented"])
        self.assertEqual(third["status"], "available")
        self.assertEqual(third["bossCount"], 1)
        self.assertEqual(third["bossNames"], ["老师傅我爱我家"])
        fourth = public_stage_summary(STAGES[3])
        self.assertFalse(fourth["battleReserved"])
        self.assertTrue(fourth["implemented"])
        self.assertEqual(fourth["status"], "available")
        detail = public_stage_detail(STAGES[4])
        self.assertEqual(detail["name"], "再战水流音")
        self.assertEqual(len(detail["dialogues"]), len(STAGES[4]["dialogues"]))
        self.assertEqual(detail["background"], "")
        self.assertEqual(detail["choices"]["enter"]["next"], "battle")
        self.assertEqual(detail["choices"]["enter"]["dialogues"], [])
        self.assertEqual(detail["choices"]["decline"]["next"], "return")
        self.assertEqual(detail["battleDialogues"], {"win": [], "lose": []})
        self.assertNotIn("dialogues", public_stage_summary(STAGES[4]))

    def test_stage_one_script_matches_provided_story(self):
        stage = STAGES[0]
        self.assertEqual(stage["name"], "突破出租屋")
        self.assertEqual(
            background_lines(stage),
            [
                "火锅集已经多年没回消息了。囧哥从最初的只看着，到疯狂刷新聊天界面，最后盯着那个头像，做了一个决定：去找他。",
                "然而，出租屋的大门，被合租室友乐山哥堵得严严实实。",
            ],
        )
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in stage["dialogues"]],
            [
                ("乐山哥", "站住。去哪儿？"),
                ("囧哥", "……让开，乐山哥。火锅集失联了，我得去找他。"),
                ("乐山哥", "失联？我失联三年都没人找我。多大点事。"),
                ("囧哥", "他连消息都不回了。这不是他。"),
                ("乐山哥", "（沉默两秒）……那确实不太对。"),
                ("乐山哥", "但你出去也没用。外面现在乱得很，你这身板，出门就是送经验。"),
                ("囧哥", "你到底让不让？"),
                ("乐山哥", "不让。"),
            ],
        )

        choices = public_stage_choices(stage)
        self.assertEqual(choices["enter"]["label"], "A. 「那对不起了。」（进入战斗）")
        self.assertEqual(choices["enter"]["next"], "battle")
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in choices["enter"]["dialogues"]],
            [
                ("囧哥", "那对不起了。"),
                ("乐山哥", "哟？想动手？我住了这么多年，还怕你个……等等，你真上啊？！"),
            ],
        )
        self.assertEqual(choices["decline"]["label"], "B. 「行，我听你的，不走了。」（不进入战斗）")
        self.assertEqual(choices["decline"]["next"], "return")
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in choices["decline"]["dialogues"]],
            [
                ("囧哥", "……行，我听你的，不走了。"),
                ("乐山哥", "（愣了一下）这就对了嘛。"),
            ],
        )

        battle_dialogues = public_battle_dialogues(stage)
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in battle_dialogues["win"]],
            [
                ("乐山哥", "囧哥...好厉害..."),
                ("囧哥", "少废话，让开！"),
            ],
        )
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in battle_dialogues["lose"]],
            [
                ("乐山哥", "垃圾，你只能看着！"),
            ],
        )

    def test_stage_one_boss_and_skills(self):
        bosses = public_bosses(STAGES[0])
        self.assertEqual(len(bosses), 1)
        boss = bosses[0]
        self.assertEqual(boss["id"], "leshan_ge")
        self.assertEqual(boss["name"], "乐山哥")
        self.assertEqual(boss["emoji"], "🛡️")
        self.assertEqual(boss["element"], "water")
        self.assertEqual(boss["elementLabel"], "水系")
        self.assertEqual(set(boss["stats"]), set(BOSS_STAT_KEYS))
        self.assertEqual(
            boss["stats"],
            {"hp": 1800, "atk": 90, "def": 90, "spa": 90, "spd": 90, "spe": 90},
        )
        self.assertEqual(
            [skill["name"] for skill in boss["skills"]],
            ["侦听吉他音", "调整流水线", "休假"],
        )
        self.assertEqual(
            [skill["id"] for skill in boss["skills"]],
            ["zhen_ting_ji_ta_yin", "tiao_zheng_liu_shui_xian", "xiu_jia"],
        )
        for skill in boss["skills"]:
            self.assertIsNone(skill["pp"])
            self.assertTrue(skill["ppInfinite"])
            self.assertTrue(skill["description"])
        self.assertIsNone(boss["skills"][0]["power"])
        self.assertEqual(boss["skills"][1]["power"], 1.6)
        self.assertIsNone(boss["skills"][2]["power"])

        detect, pipeline, vacation = boss["skills"]
        self.assertEqual(detect["typeLabel"], "属性")
        self.assertEqual(detect["description"], "减少对方防御等级 -1")
        self.assertEqual(detect["effect"], {
            "kind": "stat_stage_change",
            "target": "opponent",
            "stat": "def",
            "delta": -1,
        })
        self.assertEqual(pipeline["type"], "physical")
        self.assertEqual(pipeline["typeLabel"], "普通攻击")
        self.assertEqual(pipeline["description"], "普通攻击")
        self.assertEqual(pipeline["effect"], {"kind": "attack"})
        self.assertEqual(vacation["typeLabel"], "属性")
        self.assertEqual(vacation["description"], "使对方攻击技能伤害减半")
        self.assertEqual(vacation["effect"], {
            "kind": "damage_halved",
            "target": "opponent",
            "scope": "attack_skills",
            "multiplier": 0.5,
            "turns": 2,
        })

        # 第一关为单 BOSS；第二关配置双 BOSS；第三关配置老师傅我爱我家；第四关配置大专军士长
        summary = public_stage_summary(STAGES[0])
        self.assertEqual(summary["bossCount"], 1)
        self.assertEqual(summary["bossNames"], ["乐山哥"])
        self.assertEqual(public_bosses(STAGES[3])[0]["name"], "大专军士长")
        self.assertEqual(public_stage_summary(STAGES[3])["bossCount"], 1)

    def test_battle_reservation_is_reserved_stub(self):
        stage = STAGES[0]
        self.assertTrue(build_battle_reservation(stage))
        battle = build_battle_reservation(stage)
        self.assertEqual(battle["status"], BATTLE_STATUS_RESERVED)
        self.assertFalse(battle["ready"])
        self.assertIsNone(battle["battleId"])
        self.assertEqual(battle["stageId"], stage["id"])
        self.assertIn(stage["name"], battle["message"])
        self.assertEqual(battle["bossCount"], 1)
        self.assertEqual(battle["bossNames"], ["乐山哥"])
        other = build_battle_reservation(STAGES[7])
        self.assertEqual(other["bossCount"], 0)
        self.assertEqual(other["bossNames"], [])

    def test_extra_stage_script_boss_and_rewards(self):
        stage = STAGES[-1]
        self.assertEqual(stage["id"], "stage_extra_01")
        self.assertEqual(stage["order"], 9)
        self.assertEqual(stage["name"], "囧哥的幻境")
        self.assertEqual(stage["extraLabel"], "外传一")
        self.assertTrue(stage["extra"])
        self.assertTrue(stage["implemented"])
        self.assertEqual(STAGE_TITLE_REWARDS["stage_extra_01"], TITLE_CHONG_PO_MENG_JING)
        self.assertEqual(STAGE_CLEAR_POINTS["stage_extra_01"], 925655)

        self.assertEqual(
            background_lines(stage),
            [
                "流水线的轰鸣停了。",
                "囧哥是被自己的手抖醒的——手里还攥着那个塑料袋，袋口打了三个结，结打得比出厂标准还紧。",
                "车间隔间。灯管在头顶嗡嗡响，像一只不肯死的蚊子。",
                "他在床沿坐了大概有十分钟，什么也没干。然后他从口袋里摸出手机，屏幕亮起来，刺得他眯了一下眼。",
                "QQ 的对话框还停在那里。",
                "头像没变，还是辣个。",
            ],
        )
        dialogues = stage["dialogues"]
        self.assertGreaterEqual(len(dialogues), 30)
        self.assertEqual(dialogues[0]["text"], "他的拇指在键盘上敲了四个字。")
        self.assertEqual(dialogues[1]["speaker"], "囧哥")
        self.assertEqual(dialogues[1]["text"], "（自言自语）诶对，突然好奇。")
        self.assertIn("他的拇指停在发送键上", " ".join(
            line["text"] for line in public_battle_dialogues(stage)["win"]
        ))

        choices = public_stage_choices(stage)
        self.assertEqual(choices["enter"]["label"], "选项一：「你是可可吗？」（进入战斗）")
        self.assertEqual(choices["enter"]["next"], "battle")
        self.assertEqual(choices["enter"]["dialogues"][0]["text"],
                         "影子偏了偏头，像是在认真思考这个问题。")
        self.assertEqual(choices["enter"]["dialogues"][1]["text"], "我是可可。")
        self.assertEqual(choices["enter"]["dialogues"][-1]["text"], "我让你看个够。")
        self.assertEqual(choices["decline"]["label"],
                         "选项二：「那条消息，我发不出去了。」（不进入战斗）")
        self.assertEqual(choices["decline"]["next"], "return")
        self.assertEqual(choices["decline"]["dialogues"][0]["text"],
                         "影子点点头，像是早就知道。")
        self.assertEqual(choices["decline"]["dialogues"][-1]["text"],
                         "不然你半夜爬起来，打什么字呢？")
        battle_dialogues = public_battle_dialogues(stage)
        self.assertEqual(len(battle_dialogues["win"]), 9)
        self.assertEqual(battle_dialogues["win"][0]["text"], "白的地方开始掉色。")
        self.assertEqual(battle_dialogues["win"][-1]["text"],
                         "他的拇指停在发送键上，停了很久。")
        self.assertEqual(len(battle_dialogues["lose"]), 7)
        self.assertEqual(battle_dialogues["lose"][0]["text"], "囧哥是被自己的流水声吵醒的。")
        self.assertEqual(battle_dialogues["lose"][-1]["text"],
                         "像有人在很远的地方，用指甲敲着玻璃。")

        summary = public_stage_summary(stage)
        self.assertTrue(summary["extra"])
        self.assertEqual(summary["extraLabel"], "外传一")
        self.assertEqual(summary["status"], "available")
        self.assertFalse(summary["battleReserved"])
        self.assertEqual(summary["bossNames"], ["可可的影子"])
        self.assertNotIn("dialogues", summary)

        detail = public_stage_detail(stage)
        self.assertEqual(detail["name"], "囧哥的幻境")
        self.assertTrue(detail["extra"])
        self.assertEqual(detail["choices"]["enter"]["next"], "battle")
        self.assertEqual(detail["choices"]["decline"]["next"], "return")

        bosses = public_bosses(stage)
        self.assertEqual(len(bosses), 1)
        boss = bosses[0]
        self.assertEqual(boss["id"], "ke_ke_ying_zi")
        self.assertEqual(boss["name"], "可可的影子")
        self.assertEqual(boss["element"], "coco")
        self.assertEqual(boss["elementLabel"], "可可系")
        self.assertEqual(boss["stats"], {
            "hp": 3000, "atk": 100, "def": 95, "spa": 105, "spd": 90, "spe": 90,
        })
        self.assertEqual(boss["passive"]["id"], "stage_floor_zero")
        self.assertEqual(boss["passive"]["name"], "属性等级无法被减少到0以下")
        self.assertEqual(
            [skill["name"] for skill in boss["skills"]],
            ["你只能看着", "无丝足之乱耳", "一毛不拔", "个人隐私"],
        )
        self.assertEqual(
            [skill["id"] for skill in boss["skills"]],
            [BOSS_SKILL_KE_KE_ONLY_LOOK, BOSS_SKILL_KE_KE_NO_SILK,
             BOSS_SKILL_KE_KE_PLUCK, BOSS_SKILL_KE_KE_PRIVACY],
        )
        self.assertEqual([skill["type"] for skill in boss["skills"]],
                         ["status", "status", "status", "special"])
        self.assertEqual(boss["skills"][3]["power"], 1.6)
        self.assertEqual(boss["skills"][2]["effect"]["turns"], 5)
        self.assertEqual(boss["skills"][3]["effect"]["turns"], 3)


class BossBattleLogicTests(unittest.TestCase):
    def make_team(self, count, element="water", level=1, skills=None):
        skills = list(skills) if skills is not None else list(DEFAULT_EQUIPPED_SKILLS)
        return [{
            "id": "pet_{:04d}".format(index),
            "name": "{}囧哥".format(element),
            "element": element,
            "level": level,
            "skills": list(skills),
        } for index in range(1, count + 1)]

    def switch_after_faint(self, battle):
        """囧哥倒下后由玩家自己选择下一只存活囧哥登场。"""
        if not battle.awaiting_switch:
            return False
        for pet in battle.pets:
            if pet["hp"] > 0 and pet["id"] != battle.active_pet["id"]:
                battle.player_switch(pet["id"])
                return True
        self.fail("awaiting_switch 为真但没有存活替补囧哥")

    def guardian(self):
        return LiuShuiZhiShangBattle(STAGES[3]["bosses"][0], self.make_team(3),
                                     rng=FixedRng(), crit_enabled=False)

    def test_audit_refunds_once_and_keeps_status_skill(self):
        battle = self.guardian()
        pet, boss = battle.active_pet, battle.boss_state
        battle.player_use_skill("pao_bu")
        self.assertEqual(pet["hp"], 70)
        battle.player_use_skill("pao_bu")
        before = boss["hp"]
        # 单独验证查假结算，避免随后 BOSS 的行动影响体力断言。
        battle._apply_player_action(pet, "po_jie")
        self.assertEqual(pet["hp"], 150)
        self.assertEqual(boss["hp"], before - 80)
        self.assertEqual(boss["stages"]["def"], -1)
        self.assertFalse(boss["disguised"])
        self.assertEqual(boss["debt"], 0)
        battle._apply_player_action(pet, "po_jie")
        self.assertEqual(boss["hp"], before - 80)

    def test_guardian_timeline_keeps_debt_until_audit_after_switch(self):
        battle = self.guardian()
        battle.active_pet["hp"] = 40
        start = battle.player_use_skill("pao_bu")
        self.assertTrue(start["awaitingSwitch"])
        self.assertEqual(start["timeline"][-1]["state"]["boss"]["debt"], 40)
        switched = battle.player_switch("pet_0002")
        self.assertFalse(switched["awaitingSwitch"])
        self.assertEqual(switched["round"], start["round"])
        self.assertEqual(switched["boss"]["debt"], 40)
        reveal = battle.player_use_skill("pao_bu")["timeline"]
        self.assertEqual(reveal[-1]["skillName"], "隐瞒学历")
        self.assertFalse(reveal[0]["state"]["boss"]["disguised"])
        self.assertTrue(reveal[-1]["state"]["boss"]["disguised"])
        audit = battle.player_use_skill("po_jie")["timeline"][0]["state"]["boss"]
        self.assertFalse(audit["disguised"])
        self.assertEqual(audit["debt"], 0)
        self.assertEqual(audit["hp"], reveal[-1]["state"]["boss"]["hp"] - 40)

    def test_disguise_caps_attack_and_tears_note(self):
        battle = self.guardian()
        boss = battle.boss_state
        battle.player_use_skill("pao_bu")
        start = boss["hp"]
        battle.player_use_skill("pao_bu")
        full = start - boss["hp"]
        start = boss["hp"]
        battle._apply_player_action(battle.active_pet, "pao_bu")
        self.assertGreater(full, 1)
        self.assertEqual(start - boss["hp"], 1)
        self.assertFalse(boss["disguised"])
        self.assertEqual(boss["debt"], 0)
        self.assertEqual(battle.active_pet["hp"], 70)
        battle._apply_player_action(battle.active_pet, "pao_bu")
        self.assertEqual(start - boss["hp"], full + 1)

    def test_disguise_preserves_zero_damage(self):
        battle = self.guardian()
        boss = battle.boss_state
        boss.update(disguised=True, debt=80)
        boss["stats"]["spd"] = 999
        battle._apply_player_action(battle.active_pet, "pao_bu")
        self.assertEqual(boss["hp"], boss["maxHp"])
        self.assertFalse(boss["disguised"])

    def test_guardian_rage_three_commands_on_either_shield_break(self):
        for skill in ("po_jie", "pao_bu"):
            with self.subTest(skill=skill):
                battle = self.guardian()
                boss = battle.boss_state
                boss.update(disguised=True, debt=80)
                # 原计划夺权，破盾时取消本回合行动，保留全部三次攻击。
                battle.active_pet["stages"]["def"] = 1
                battle.rng = FixedRng(0.6)
                self.assertEqual(battle.choose_boss_skill(), "duo_quan")
                first = battle.player_use_skill(skill)
                self.assertEqual(first["timeline"][1]["action"], "skip")
                self.assertEqual(first["timeline"][1]["reason"], "眩晕")
                self.assertEqual(first["boss"]["rageTurns"], 3)
                self.assertEqual(first["team"][0]["stages"]["def"], 1)
                self.assertEqual(first["team"][0]["hp"], 150)
                for count in (2, 1, 0):
                    self.switch_after_faint(battle)
                    self.assertEqual(boss["rageTurns"], count + 1)
                    snap = battle.player_use_skill("po_jie")
                    self.assertEqual(snap["boss"]["lastSkill"], "xian_bei_wei_yan")
                    self.assertEqual(snap["boss"]["rageTurns"], count)
                    self.assertEqual(snap["timeline"][1]["skillName"], "仙贝的威严")
                self.assertEqual(snap["round"], 4)
                self.assertTrue(snap["boss"]["stunned"])
                self.assertIsNone(battle.choose_boss_skill())

    def test_guardian_rage_damage_bonus_only_for_three_hits(self):
        battle = self.guardian()
        pet = battle.active_pet
        pet["hp"] = pet["maxHp"] = 1500
        def hit():
            before = pet["hp"]
            battle._apply_boss_skill("xian_bei_wei_yan", pet)
            return before - pet["hp"]
        self.assertEqual(hit(), 150)
        battle.boss_state["rageTurns"] = 3
        self.assertEqual([hit() for _ in range(3)], [165, 165, 165])
        self.assertEqual(battle.boss_state["rageTurns"], 0)
        battle._skip_stunned_turn()
        self.assertEqual(hit(), 150)
        pet["effects"]["physicalHalfTurns"] = 1
        battle.boss_state["rageTurns"] = 3
        self.assertEqual(hit(), 83)

    def test_guardian_exhaustion_survives_replacement_and_skips_once(self):
        for switch in (False, True):
            with self.subTest(switch=switch):
                battle = self.guardian()
                battle.boss_state.update(rageTurns=1)
                battle.active_pet["hp"] = 1
                last = battle.player_use_skill("pao_bu")
                self.assertTrue(last["awaitingSwitch"])
                self.assertTrue(last["boss"]["stunned"])
                replacement = battle.player_switch("pet_0002")
                self.assertTrue(replacement["boss"]["stunned"])
                self.assertEqual(replacement["round"], last["round"])
                skipped = battle.player_switch("pet_0003") if switch else battle.player_use_skill("pao_bu")
                self.assertEqual(skipped["round"], last["round"] + 1)
                self.assertFalse(skipped["boss"]["stunned"])
                self.assertEqual(skipped["timeline"][-1]["action"], "skip")
                self.assertEqual(skipped["timeline"][-1]["reason"], "眩晕")
                self.assertEqual(battle.active_pet["hp"], 150)
                resumed = battle.player_use_skill("pao_bu")
                self.assertEqual(resumed["timeline"][-1]["actor"], "boss")
                self.assertEqual(resumed["timeline"][-1]["action"], "skill")

    def test_guardian_stunned_even_with_higher_speed(self):
        battle = self.guardian()
        boss = battle.boss_state
        boss.update(disguised=True, debt=80)
        boss["stages"]["spe"] = 2
        snap = battle.player_use_skill("pao_bu")
        self.assertEqual([f["action"] for f in snap["timeline"]], ["skill", "skip"])
        self.assertEqual(battle.active_pet["hp"], 150)
        self.assertEqual(snap["boss"]["rageTurns"], 3)
        self.assertEqual(battle.choose_boss_skill(), "xian_bei_wei_yan")

    def test_fatal_refund_does_not_start_rage(self):
        battle = self.guardian()
        battle.boss_state.update(disguised=True, debt=80, hp=30)
        snap = battle.player_use_skill("po_jie")
        self.assertEqual(snap["winner"], "player")
        self.assertEqual(snap["boss"]["rageTurns"], 0)

    def test_guardian_reacts_to_buffs_health_and_debt(self):
        battle = self.guardian()
        boss = battle.boss_state
        battle.rng = FixedRng(0.4)
        self.assertEqual(battle.choose_boss_skill(), "xian_bei_wei_yan")
        boss["hp"] = boss["maxHp"] // 2
        self.assertEqual(battle.choose_boss_skill(), "jie_qian_bu_huan")
        battle.active_pet["stages"]["def"] = 1
        self.assertEqual(battle.choose_boss_skill(), "duo_quan")
        boss.update(debt=80, lastSkill="jie_qian_bu_huan")
        self.assertEqual(battle.choose_boss_skill(), "duo_quan")
        boss["lastSkill"] = "duo_quan"
        self.assertEqual(battle.choose_boss_skill(), "yin_man_xue_li")
        boss["disguised"] = True
        self.assertEqual(battle.choose_boss_skill(), "xian_bei_wei_yan")

    def test_fast_guardian_allows_a_turn_to_inspect_certificate(self):
        battle = self.guardian()
        battle.boss_state["stages"]["spe"] = 2
        battle.player_use_skill("pao_bu")
        self.assertTrue(battle.player_use_skill("pao_bu")["boss"]["disguised"])

    def test_seize_transfers_only_buffs_and_command_uses_crit(self):
        battle = self.guardian()
        boss, pet = battle.boss_state, battle.active_pet
        pet["stages"].update(atk=1, spe=2, spa=-1)
        pet["effects"].update(physicalHalfTurns=3, specialHalfTurns=2, regenTurns=3,
                              dotTurns=2, critFromRound=1, critUntilRound=2)
        battle.round = 1
        battle._apply_boss_skill("duo_quan", pet)
        self.assertEqual(pet["stages"]["spa"], -1)
        self.assertEqual(pet["stages"]["atk"], 0)
        self.assertEqual(pet["effects"]["dotTurns"], 2)
        self.assertEqual(boss["stages"]["spe"], 2)
        self.assertEqual(boss["effects"]["physicalHalfTurns"], 3)
        self.assertEqual(boss["effects"]["specialHalfTurns"], 2)
        self.assertIsNone(pet["effects"]["critFromRound"])
        boss["hp"] -= 100
        battle._end_round()
        self.assertEqual(boss["hp"], boss["maxHp"] - 120)
        self.assertEqual(boss["effects"]["regenTurns"], 2)
        battle._apply_boss_skill("xian_bei_wei_yan", pet)
        self.assertIn("致命一击", battle.log[-1]["text"])

    def test_drain_capped_and_fainted_pet_cannot_attack(self):
        battle = self.guardian()
        boss = battle.boss_state
        boss["stages"]["spe"] = 2
        boss["hp"] -= 100
        battle.active_pet["hp"] = 12
        battle.player_use_skill("pao_bu")
        self.assertEqual(boss["debt"], 12)
        self.assertEqual(boss["hp"], boss["maxHp"] - 88)
        self.assertTrue(battle.awaiting_switch)
        battle.player_switch("pet_0002")
        self.assertEqual(battle.active_pet["id"], "pet_0002")
        self.assertEqual(boss["debt"], 12)
        self.assertEqual(battle.round, 1)

    def test_boss_ai_priority(self):
        # 没有减伤且休假冷却结束 -> 优先休假
        self.assertEqual(choose_boss_skill(0, 0, 0, ""), BOSS_SKILL_VACATION)
        self.assertEqual(choose_boss_skill(-2, 0, 0, BOSS_SKILL_ATTACK), BOSS_SKILL_VACATION)
        # 已有减伤（休假效果）时不能连续休假；防御等级 > -2 时先侦听吉他音
        self.assertEqual(choose_boss_skill(0, 2, 2, BOSS_SKILL_VACATION), BOSS_SKILL_LISTEN)
        self.assertEqual(choose_boss_skill(-1, 1, 1, BOSS_SKILL_VACATION), BOSS_SKILL_LISTEN)
        # 休假冷却中也不能休假
        self.assertEqual(choose_boss_skill(0, 0, 2, BOSS_SKILL_VACATION), BOSS_SKILL_LISTEN)
        # 上一次刚用过侦听吉他音时不连续使用，改为调整流水线
        self.assertEqual(choose_boss_skill(0, 2, 2, BOSS_SKILL_LISTEN), BOSS_SKILL_ATTACK)
        # 防御已经降到 -2 及以下时不再使用侦听吉他音
        self.assertEqual(choose_boss_skill(-2, 1, 0, BOSS_SKILL_LISTEN), BOSS_SKILL_ATTACK)

    def test_boss_skills_pp_are_infinite_and_vacation_halves_two_attacks(self):
        boss = STAGES[0]["bosses"][0]
        self.assertTrue(all(skill.get("ppInfinite") for skill in boss["skills"]))
        battle = LiuShuiZhiShangBattle(
            boss, self.make_team(4), rng=FixedRng(0.99), crit_enabled=False
        )
        # 第一回合：玩家先手使用破解触发 BOSS 休假
        battle.player_use_skill("po_jie")
        self.assertEqual(battle.boss_state["lastSkill"], BOSS_SKILL_VACATION)
        attack_texts = []
        for _ in range(3):
            snap = battle.player_use_skill("pao_bu")
            last_player_log = [item for item in snap["log"] if item["actor"] == "player"][-1]
            attack_texts.append(last_player_log["text"])
        self.assertIn("休假减半", attack_texts[0])
        self.assertIn("休假减半", attack_texts[1])
        self.assertNotIn("休假减半", attack_texts[2])
        # BOSS 连续战斗 20+ 回合使用技能也不会耗尽 PP（技能数据 pp 无限）
        while not battle.finished and battle.round < 80:
            if self.switch_after_faint(battle):
                continue
            pet = battle.active_pet
            if pet["pp"].get("pao_bu", 0) > 0:
                battle.player_use_skill("pao_bu")
            else:
                break
        self.assertGreater(battle.round, 4)

    def test_four_level1_water_pets_just_clear_three_cannot(self):
        boss = STAGES[0]["bosses"][0]
        self.assertEqual(boss["element"], "water")

        def run(team_count):
            battle = LiuShuiZhiShangBattle(boss, self.make_team(team_count), crit_enabled=False)
            while not battle.finished and battle.round < 100:
                if self.switch_after_faint(battle):
                    continue
                pet = battle.active_pet
                # 策略：首只囧哥用 5 次【破解】把 BOSS 防御/特防降到 -5，之后用【跑步】输出
                if (battle.boss_state["stages"]["def"] > -5 and pet is battle.pets[0]
                        and pet["pp"].get("po_jie", 0) > 0):
                    action = "po_jie"
                elif pet["pp"].get("pao_bu", 0) > 0:
                    action = "pao_bu"
                elif pet["pp"].get("ai_dui_le", 0) > 0:
                    action = "ai_dui_le"
                else:
                    break
                battle.player_use_skill(action)
            return battle

        four = run(4)
        self.assertEqual(four.winner, "player")
        self.assertEqual(four.boss_state["hp"], 0)
        # 前三只全部倒下，最后一只剩余少量体力：刚好过关
        alive = [pet for pet in four.pets if pet["hp"] > 0]
        self.assertEqual(len(alive), 1)
        self.assertGreater(alive[0]["hp"], 0)
        self.assertLessEqual(alive[0]["hp"], 150)
        self.assertEqual([pet["hp"] for pet in four.pets[:3]], [0, 0, 0])

        three = run(3)
        self.assertEqual(three.winner, "boss")
        self.assertGreater(three.boss_state["hp"], 0)
        self.assertEqual(sum(pet["hp"] for pet in three.pets), 0)

    def test_battle_uses_pet_level_hp_and_water_element(self):
        boss = STAGES[0]["bosses"][0]
        team = self.make_team(2)
        team[1]["level"] = 2
        team[1]["skills"] = list(DEFAULT_EQUIPPED_SKILLS)
        battle = LiuShuiZhiShangBattle(boss, team, crit_enabled=False)
        snap = battle.snapshot()
        self.assertEqual([(p["level"], p["hp"], p["maxHp"]) for p in snap["team"]],
                         [(1, 150, 150), (2, 200, 200)])
        self.assertEqual(snap["boss"]["element"], "water")
        self.assertEqual(snap["boss"]["maxHp"], 1800)


    def test_action_timeline_records_ordered_actor_frames(self):
        boss = STAGES[0]["bosses"][0]
        battle = LiuShuiZhiShangBattle(
            boss, self.make_team(2), rng=FixedRng(0.99), crit_enabled=False
        )
        snap = battle.player_use_skill("pao_bu")
        timeline = snap["timeline"]
        self.assertEqual([frame["actor"] for frame in timeline], ["player", "boss"])
        self.assertEqual(timeline[0]["skillName"], "跑步")
        self.assertLess(timeline[0]["state"]["boss"]["hp"], 1800)
        self.assertEqual(timeline[1]["skillName"], "休假")
        self.assertTrue(all(frame["logs"] for frame in timeline))
        self.assertTrue(all(frame["seq"] == index + 1 for index, frame in enumerate(timeline)))
        # 后续回合 BOSS 使用攻击技能时，后手帧记录玩家扣血后的状态
        battle.player_use_skill("pao_bu")
        snap = battle.player_use_skill("pao_bu")
        self.assertEqual([frame["actor"] for frame in snap["timeline"]], ["player", "boss"])
        self.assertEqual(snap["timeline"][1]["skillName"], "调整流水线")
        self.assertLess(snap["timeline"][1]["state"]["team"][0]["hp"], 150)
        # 主动切换同样记录玩家切换帧与随后 BOSS 行动帧
        snap = battle.player_switch("pet_0002")
        self.assertEqual([frame["action"] for frame in snap["timeline"]], ["switch", "skill"])
        self.assertEqual(snap["timeline"][0]["state"]["activePetId"], "pet_0002")

    def test_fainted_pet_requires_manual_switch_before_next_action(self):
        """囧哥倒下后不自动换宠，必须由玩家选择替补，且选择替补不消耗额外回合。"""
        boss = STAGES[0]["bosses"][0]
        battle = LiuShuiZhiShangBattle(
            boss, self.make_team(2), rng=FixedRng(0.99), crit_enabled=False
        )
        for index in range(30):
            if battle.awaiting_switch or battle.finished:
                break
            battle.player_use_skill("po_jie" if index == 0 else "pao_bu")
        self.assertTrue(battle.awaiting_switch)
        self.assertFalse(battle.finished)
        fainted_id = battle.active_pet["id"]
        self.assertEqual(battle.active_pet["hp"], 0)
        alive_ids = [pet["id"] for pet in battle.pets if pet["hp"] > 0]
        self.assertEqual(len(alive_ids), 1)
        self.assertNotEqual(alive_ids[0], fainted_id)
        snap = battle.snapshot()
        self.assertTrue(snap["awaitingSwitch"])
        self.assertEqual(snap["activePetId"], fainted_id)
        self.assertTrue(any("请选择下一只囧哥登场" in item["text"] for item in snap["log"]))
        self.assertFalse(any("自动切换" in item["text"] for item in snap["log"]))

        with self.assertRaises(ApiError) as ctx:
            battle.player_use_skill("pao_bu")
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(ctx.exception.code, "SWITCH_REQUIRED")

        round_before = battle.round
        boss_hp_before = battle.boss_state["hp"]
        boss_skill_before = battle.boss_state["lastSkill"]
        replacement_id = alive_ids[0]
        snap = battle.player_switch(replacement_id)
        self.assertFalse(snap["awaitingSwitch"])
        self.assertEqual(snap["activePetId"], replacement_id)
        self.assertEqual(snap["round"], round_before)
        self.assertEqual(snap["boss"]["hp"], boss_hp_before)
        self.assertEqual(snap["boss"]["lastSkill"], boss_skill_before)
        self.assertEqual(snap["timeline"][-1]["action"], "switch")
        self.assertTrue(snap["timeline"][-1].get("afterFaint"))
        self.assertEqual(snap["timeline"][-1]["state"]["activePetId"], replacement_id)
        self.assertTrue(any("登场" in item["text"] for item in snap["log"][-2:]))

        snap = battle.player_use_skill("pao_bu")
        self.assertEqual(snap["round"], round_before + 1)
        self.assertEqual(snap["activePetId"], replacement_id)

    def test_shang_forced_switch_requires_new_skill_choice_in_separate_action(self):
        """【商可耍起】换宠后不沿用旧技能；玩家必须为登场囧哥重新选择行动。"""
        boss = STAGES[2]["bosses"][0]
        battle = LiuShuiZhiShangBattle(
            boss, self.make_team(6, level=2), rng=FixedRng(0.99), crit_enabled=False
        )
        initial_boss_hp = battle.boss_state["hp"]
        snap = battle.player_use_skill("ai_dui_le")
        self.assertTrue(snap["pendingAction"])
        self.assertEqual(snap["boss"]["lastSkill"], BOSS_SKILL_SHANG_KE_SHUA_QI)
        timeline = snap["timeline"]
        self.assertEqual([frame["actor"] for frame in timeline], ["boss"])
        boss_frame = timeline[0]
        self.assertEqual(boss_frame["skillName"], "商可耍起")
        self.assertEqual(boss_frame["state"]["boss"]["hp"], initial_boss_hp)
        self.assertEqual(len(boss_frame["logs"]), 1)
        self.assertIn("商可耍起", boss_frame["logs"][0]["text"])
        self.assertNotIn("诶对了", boss_frame["logs"][0]["text"])
        self.assertNotEqual(boss_frame["state"]["activePetId"], "pet_0001")
        self.assertEqual(boss_frame["state"]["activePetId"], snap["activePetId"])
        active_index = int(snap["activePetId"].split("_")[1]) - 1
        # 原囧哥的技能没有消耗，新囧哥尚未行动
        self.assertEqual(snap["team"][0]["pp"]["ai_dui_le"], 40)
        self.assertEqual(snap["team"][active_index]["pp"]["ai_dui_le"], 40)
        self.assertEqual(snap["boss"]["hp"], initial_boss_hp)

        # 玩家再次选择技能，由新登场囧哥执行，BOSS 本回合不会再次行动
        snap = battle.player_use_skill("ai_dui_le")
        self.assertFalse(snap["pendingAction"])
        self.assertEqual(snap["round"], 1)
        self.assertEqual([frame["actor"] for frame in snap["timeline"]], ["player"])
        player_frame = snap["timeline"][0]
        self.assertEqual(player_frame["skillName"], "诶对了")
        self.assertLess(player_frame["state"]["boss"]["hp"], initial_boss_hp)
        self.assertEqual(player_frame["state"]["activePetId"], boss_frame["state"]["activePetId"])
        self.assertEqual(len(player_frame["logs"]), 1)
        self.assertIn("诶对了", player_frame["logs"][0]["text"])
        self.assertNotIn("商可耍起", player_frame["logs"][0]["text"])
        self.assertEqual(snap["team"][active_index]["pp"]["ai_dui_le"], 39)

    def test_player_first_timeline_keeps_each_action_state_separate(self):
        """先手玩家攻击帧与后手 BOSS 攻击帧各自只反映本帧的 HP 变化。"""
        boss = STAGES[0]["bosses"][0]
        battle = LiuShuiZhiShangBattle(
            boss, self.make_team(4), rng=FixedRng(0.99), crit_enabled=False
        )
        # 第 1 回合让 BOSS 休假，第 2 回合让 BOSS 侦听，第 3 回合 BOSS 才会造成伤害
        battle.player_use_skill("po_jie")
        battle.player_use_skill("pao_bu")
        before_team_hp = [pet["hp"] for pet in battle.pets]
        before_boss_hp = battle.boss_state["hp"]
        snap = battle.player_use_skill("pao_bu")
        timeline = snap["timeline"]
        self.assertEqual([frame["actor"] for frame in timeline[:2]], ["player", "boss"])
        player_frame, boss_frame = timeline[0], timeline[1]
        self.assertLess(player_frame["state"]["boss"]["hp"], before_boss_hp)
        self.assertEqual([pet["hp"] for pet in player_frame["state"]["team"]], before_team_hp)
        self.assertEqual(boss_frame["state"]["boss"]["hp"], player_frame["state"]["boss"]["hp"])
        self.assertLess(boss_frame["state"]["team"][0]["hp"], before_team_hp[0])

    def test_stage_two_script_matches_provided_story(self):
        stage = STAGES[1]
        self.assertEqual(stage["name"], "新厂房之战")
        self.assertEqual(
            background_lines(stage),
            [
                "囧哥走出出租屋。楼下街道的尽头，是一个老县城。可偏偏有一处不太一样——新厂房，铁门崭新，灯火通明，门口还挂着“闲人免进”的牌子。",
                "而厂房的窗户里，囧哥瞥见一个熟悉的侧影。",
            ],
        )
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in stage["dialogues"]],
            [
                ("旁白", "囧哥刚走到门卫室，一双手就从后面搭上了他的肩膀。"),
                ("周厂长", "小囧啊，这是去哪儿？还没到下班时间呢。"),
                ("囧哥", "……厂长，我不干了。工资我不要了，让我走就行。"),
                ("曾勇", "想走？可以。先看看厂规第三十七条——员工离职，须提前三十天书面申请，并由厂长、副厂长双人签字批准。"),
                ("囧哥", "我写了。三天前就写了，压在你桌上了。"),
                ("曾勇", "（一顿）……我没看见。"),
                ("周厂长", "小囧，你听我说。厂里现在正是用人之际，你这一走，产线谁来盯？"),
                ("囧哥", "我入职两个月，一直在搬货。产线我连门都没进过。"),
                ("周厂长", "那更说明你重要——搬货都搬得这么好，以后肯定能盯产线。"),
                ("囧哥", "……"),
                ("旁白", "囧哥深吸一口气，往前迈了一步。曾勇立刻抄起一根棍子横在身前，周厂长慢条斯理地摘下眼镜，擦了擦。"),
                ("周厂长", "最后问一句——你是自己回工位，还是我们送你回工位？"),
            ],
        )
        choices = public_stage_choices(stage)
        self.assertEqual(choices["enter"]["label"], "A. 「我自己走——走出这个门。」（进入战斗）")
        self.assertEqual(choices["enter"]["next"], "battle")
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in choices["enter"]["dialogues"]],
            [
                ("囧哥", "我自己走——走出这个门。"),
                ("周厂长", "（把眼镜重新戴上，叹了口气）现在的年轻人，怎么都听不懂人话呢。"),
                ("曾勇", "厂长，我来！这种人就得按厂规办！让他知道什么叫规章制度！"),
                ("周厂长", "曾勇，退后。……上吧，一起上。"),
            ],
        )
        self.assertEqual(choices["decline"]["label"], "B. 「……行，我回去。」（不进入战斗）")
        self.assertEqual(choices["decline"]["next"], "return")
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in choices["decline"]["dialogues"]],
            [
                ("囧哥", "……行，我回去。"),
                ("曾勇", "（愣住）啊？这就回去了？你真胆小！"),
                ("周厂长", "（眯起眼，笑了）识相。"),
            ],
        )
        battle_dialogues = public_battle_dialogues(stage)
        self.assertEqual(len(battle_dialogues["win"]), 19)
        self.assertEqual(
            battle_dialogues["win"][0],
            {"speaker": "旁白", "emoji": "🏭", "role": "narrator",
             "text": "曾勇瘫坐在地上。周厂长揉着手腕，靠在门卫室的墙上，喘着粗气，忽然笑了。"},
        )
        self.assertEqual(battle_dialogues["win"][-1]["text"],
                         "电话挂断。周厂长把听筒放回去，抬头看向窗外——囧哥的背影已经消失在街道尽头。")
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in battle_dialogues["lose"]],
            [
                ("曾勇", "（叉腰狂笑）就这？就这？？厂长你看到了吗，我还以为多能打呢！"),
                ("周厂长", "（蹲下来，拍了拍囧哥的脸）小囧啊，不是我说你。你还是税费交的太少了啊！"),
                ("旁白", "囧哥被架起来，抬回了车间隔间。"),
            ],
        )

    def test_stage_two_bosses_and_skills(self):
        bosses = public_bosses(STAGES[1])
        self.assertEqual([boss["name"] for boss in bosses], ["曾勇", "周厂长"])
        zeng, zhou = bosses
        self.assertEqual(zeng["id"], "zeng_yong")
        self.assertEqual(zeng["element"], "water")
        self.assertEqual(zeng["elementLabel"], "水系")
        self.assertEqual(zeng["stats"], {
            "hp": 1600, "atk": 90, "def": 90, "spa": 90, "spd": 90, "spe": 90,
        })
        self.assertEqual([skill["name"] for skill in zeng["skills"]],
                         ["遁入经管楼", "卸任", "撬动杠杆", "流水线混乱"])
        self.assertEqual([skill["id"] for skill in zeng["skills"]], [
            BOSS_SKILL_DUN_RU_JING_GUAN_LOU,
            BOSS_SKILL_XIE_REN,
            BOSS_SKILL_QIAO_DONG_GANG_GAN,
            BOSS_SKILL_LIU_SHUI_XIAN_HUN_LUAN,
        ])
        self.assertEqual([skill["power"] for skill in zeng["skills"]], [None, None, None, 1.6])
        self.assertEqual(zeng["skills"][0]["effect"]["kind"], "self_heal")
        self.assertEqual(zeng["skills"][0]["effect"]["fraction"], 0.2)
        self.assertEqual(zeng["skills"][1]["effect"]["kind"], "resign")
        self.assertEqual(zeng["skills"][1]["effect"]["buffNext"], {"def": 2, "spd": 2})
        self.assertEqual(zeng["skills"][2]["effect"]["kind"], "damage_reflect")
        self.assertEqual(zeng["skills"][2]["effect"]["multiplier"], 2.0)
        self.assertTrue(zeng["skills"][2]["effect"]["priority"])

        self.assertEqual(zhou["id"], "zhou_chang_zhang")
        self.assertEqual(zhou["element"], "grass")
        self.assertEqual(zhou["elementLabel"], "草系")
        self.assertEqual(zhou["stats"], {
            "hp": 1800, "atk": 90, "def": 90, "spa": 90, "spd": 90, "spe": 90,
        })
        self.assertEqual([skill["name"] for skill in zhou["skills"]],
                         ["隆昌之心", "厂规威严", "强制加班", "厂长吸水"])
        self.assertEqual([skill["id"] for skill in zhou["skills"]], [
            BOSS_SKILL_LONG_CHANG_ZHI_XIN,
            BOSS_SKILL_CHANG_GUI_WEI_YAN,
            BOSS_SKILL_QIANG_ZHI_JIA_BAN,
            BOSS_SKILL_CHANG_ZHANG_XI_SHUI,
        ])
        self.assertEqual([skill["power"] for skill in zhou["skills"]], [None, 1.2, None, 1.6])
        self.assertEqual(zhou["skills"][0]["effect"]["kind"], "pp_drain")
        self.assertEqual(zhou["skills"][0]["effect"]["fraction"], 0.2)
        self.assertEqual(zhou["skills"][1]["effect"]["kind"], "aoe_special")
        self.assertEqual(zhou["skills"][2]["effect"]["kind"], "clear_stat_stages")
        for boss in bosses:
            self.assertTrue(all(skill["ppInfinite"] for skill in boss["skills"]))
            self.assertEqual(set(boss["stats"]), set(BOSS_STAT_KEYS))


    def make_stage_two_team(self, count, element="water", level=2):
        return [{
            "id": "pet_{:04d}".format(index),
            "name": "{}囧哥{}".format(element, index),
            "element": element,
            "level": level,
            "skills": list(DEFAULT_EQUIPPED_SKILLS),
        } for index in range(1, count + 1)]

    def run_stage_two_policy(self, boss, team):
        battle = LiuShuiZhiShangBattle(boss, team, rng=FixedRng(0.99), crit_enabled=False)
        while not battle.finished and battle.round < 120:
            if self.switch_after_faint(battle):
                continue
            pet = battle.active_pet
            upcoming = battle.choose_boss_skill()
            reflect_turn = (battle.boss_index == 0 and upcoming == BOSS_SKILL_QIAO_DONG_GANG_GAN)
            if battle.boss_state["stages"]["def"] > -5 and pet["pp"].get("po_jie", 0) > 0:
                action = "po_jie"
            elif reflect_turn and pet["pp"].get("bu_shui_la", 0) > 0:
                action = "bu_shui_la"
            elif pet["pp"].get("pao_bu", 0) > 0:
                action = "pao_bu"
            elif pet["pp"].get("ai_dui_le", 0) > 0:
                action = "ai_dui_le"
            else:
                break
            battle.player_use_skill(action)
        return battle

    def test_stage_two_boss_ai_transition_and_reflect(self):
        bosses = list(STAGES[1]["bosses"])
        battle = LiuShuiZhiShangBattle(
            bosses, self.make_stage_two_team(2), crit_enabled=False
        )
        # 第一回合曾勇必定先手【撬动杠杆】，玩家攻击会被反弹 2 倍
        snap = battle.player_use_skill("ai_dui_le")
        self.assertEqual(snap["boss"]["lastSkill"], BOSS_SKILL_QIAO_DONG_GANG_GAN)
        self.assertEqual(snap["boss"]["hp"], 1600 - 38)
        self.assertEqual(snap["team"][0]["hp"], 200 - 76)
        self.assertTrue(snap["boss"]["reflectActive"])

        # 体力 ≤ 55% 时使用一次【遁入经管楼】回复 20% 最大体力
        battle.boss_state["hp"] = 800
        battle.boss_state["skillCooldowns"] = {}
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_DUN_RU_JING_GUAN_LOU)
        snap = battle.player_use_skill("po_jie")
        self.assertEqual(snap["boss"]["hp"], 800 + 320)
        self.assertTrue(battle.boss_state["healUsed"])
        self.assertNotEqual(battle.choose_boss_skill(), BOSS_SKILL_DUN_RU_JING_GUAN_LOU)

        # 体力 ≤ 25% 时使用【卸任】，周厂长登场并获得防御、特防 +2
        battle.boss_state["hp"] = 400
        snap = battle.player_use_skill("po_jie")
        self.assertEqual(snap["bossIndex"], 1)
        self.assertEqual(snap["bossCount"], 2)
        self.assertEqual(snap["boss"]["id"], "zhou_chang_zhang")
        self.assertEqual(snap["boss"]["hp"], 1800)
        self.assertEqual(snap["boss"]["stages"]["def"], 2)
        self.assertEqual(snap["boss"]["stages"]["spd"], 2)
        self.assertEqual([item["name"] for item in snap["bosses"]], ["曾勇", "周厂长"])
        self.assertTrue(snap["bosses"][0]["defeated"])
        self.assertFalse(snap["finished"])

    def test_stage_two_zhou_factory_skills(self):
        zhou = list(STAGES[1]["bosses"])[1]
        battle = LiuShuiZhiShangBattle(
            [zhou], self.make_stage_two_team(2), crit_enabled=False
        )
        # 第一回合【隆昌之心】减少当前出战囧哥各技能 PP 的 1/5
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_LONG_CHANG_ZHI_XIN)
        snap = battle.player_use_skill("po_jie")
        self.assertEqual(snap["team"][0]["pp"], {
            "ai_dui_le": 32, "po_jie": 11, "pao_bu": 24, "bu_shui_la": 16,
        })
        # 第二回合【厂规威严】对场上与场下囧哥都造成特殊伤害（水系 ×1.4 -> 25）
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_CHANG_GUI_WEI_YAN)
        snap = battle.player_use_skill("po_jie")
        self.assertEqual([pet["hp"] for pet in snap["team"]], [175, 175])

        # 存在能力等级变化时优先【强制加班】清零所有玩家囧哥的能力等级
        battle.pets[0]["stages"]["def"] = 2
        battle.pets[1]["stages"]["spd"] = 1
        battle.boss_state["skillCooldowns"] = {}
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_QIANG_ZHI_JIA_BAN)
        snap = battle.player_use_skill("po_jie")
        for pet in snap["team"]:
            self.assertTrue(all(value == 0 for value in pet["stages"].values()))
        # 其余回合使用【厂长吸水】物理攻击
        battle.boss_state["skillCooldowns"] = {
            BOSS_SKILL_QIANG_ZHI_JIA_BAN: 2,
            BOSS_SKILL_LONG_CHANG_ZHI_XIN: 2,
            BOSS_SKILL_CHANG_GUI_WEI_YAN: 2,
        }
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_CHANG_ZHANG_XI_SHUI)

    def test_six_level2_water_pets_clear_stage_two_five_cannot(self):
        bosses = list(STAGES[1]["bosses"])
        six = self.run_stage_two_policy(bosses, self.make_stage_two_team(6))
        self.assertTrue(six.finished)
        self.assertEqual(six.winner, "player")
        self.assertEqual(six.boss_index, 1)
        self.assertEqual(six.boss_state["hp"], 0)
        alive = [pet for pet in six.pets if pet["hp"] > 0]
        self.assertEqual(len(alive), 1)
        self.assertGreater(alive[0]["hp"], 0)
        self.assertLessEqual(alive[0]["hp"], 200)

        five = self.run_stage_two_policy(bosses, self.make_stage_two_team(5))
        self.assertTrue(five.finished)
        self.assertEqual(five.winner, "boss")
        self.assertEqual(five.boss_index, 1)
        self.assertGreater(five.boss_state["hp"], 0)
        self.assertEqual(sum(pet["hp"] for pet in five.pets), 0)

    def test_stage_three_script_and_title_gate(self):
        stage = STAGES[2]
        self.assertEqual(stage["name"], "测井之道")
        self.assertEqual(
            background_lines(stage),
            [
                "铁门在身后合上。",
                "囧哥走出新厂房，站在老县城的街道上。天还没黑透，路边的小卖部亮着灯，老板正在收摊。",
                "他刚走出十几步，身后忽然传来一个声音——不大，但穿透力极强，像是喊惯了工地的人。",
                "「有隆昌大叔吗？」",
            ],
        )
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in stage["dialogues"]],
            [
                ("旁白", "囧哥停下脚步。声音是从街对面传来的——一个穿着旧工装的中老，正站在路灯下，手里捏着一张皱巴巴的纸条。"),
                ("老师傅", "（又喊了一遍）有隆昌大叔吗？"),
                ("旁白", "他喊得很认真，像是点名，又像是接头。"),
                ("旁白", "囧哥站在原地，没有动。"),
            ],
        )
        gate = stage["titleGate"]
        self.assertEqual(gate["titleId"], TITLE_LONG_CHANG_DA_SHU)
        self.assertEqual(gate["titleName"], "隆昌大叔")
        self.assertEqual(len(gate["pass"]), 22)
        self.assertEqual(gate["fail"], (
            {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
             "text": "老师傅的目光扫过整条街，在囧哥身上停了半秒，又移开了。"},
            {"speaker": "老师傅", "emoji": "👴", "role": "boss",
             "text": "（把纸条折好，塞回口袋，嘟囔）……不是啊。"},
            {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
             "text": "他转过身，慢悠悠地往街尾走，工具包在腰上一晃一晃的。走出去十几米，忽然又停下来，回头补了一句——"},
            {"speaker": "老师傅", "emoji": "👴", "role": "boss",
             "text": "小伙子，你要是哪天成了隆昌大叔，记得回来一趟。我就在这儿等着。"},
            {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
             "text": "路灯“滋”地闪了一下。人已经不见了。"},
        ))
        pass_lines = gate["pass"]
        self.assertEqual(
            (pass_lines[0]["speaker"], pass_lines[0]["text"]),
            ("旁白", "囧哥张了张嘴，声音不大，但很清楚。"),
        )
        self.assertEqual((pass_lines[1]["speaker"], pass_lines[1]["text"]), ("囧哥", "有"))
        self.assertEqual(pass_lines[8]["text"], "也叫我爱我家。")
        self.assertEqual(
            pass_lines[10]["text"],
            "干我们这行的，讲究一个包工包料、终身售后。你住的房子，从头到脚，哪一样不是我给弄的？我爱我家，不爱不行啊。",
        )
        self.assertEqual(pass_lines[-1]["text"], "你这身本事，毛坯都算不上，得从头改。")

        # 未装配「隆昌大叔」：进入检测未通过分支，不能进入战斗
        user = {"username": "u", "password": "p", "totalPoints": 0,
                "unlockedTitles": [], "equippedTitle": ""}
        detail = public_stage_detail(stage, user)
        self.assertFalse(detail["titleGate"]["passed"])
        self.assertFalse(detail["titleGate"]["titleOwned"])
        self.assertFalse(detail["battleAvailable"])
        self.assertEqual(len(detail["dialogues"]), 4 + 5)
        self.assertIn("老师傅的目光扫过整条街", detail["dialogues"][4]["text"])
        self.assertNotIn("哎哟，真有啊。", [line["text"] for line in detail["dialogues"]])
        self.assertEqual(detail["choices"]["enter"]["label"], "⚔️ 进入战斗")
        self.assertEqual(detail["choices"]["enter"]["next"], "battle")
        self.assertEqual(detail["choices"]["decline"]["label"], "暂不挑战，返回关卡选择")
        self.assertEqual(detail["choices"]["decline"]["next"], "return")

        # 已装配「隆昌大叔」：进入完整主剧情
        user["unlockedTitles"] = [TITLE_LONG_CHANG_DA_SHU]
        user["equippedTitle"] = TITLE_LONG_CHANG_DA_SHU
        detail = public_stage_detail(stage, user)
        self.assertTrue(detail["titleGate"]["passed"])
        self.assertTrue(detail["titleGate"]["titleOwned"])
        self.assertTrue(detail["battleAvailable"])
        self.assertEqual(len(detail["dialogues"]), 4 + 22)
        self.assertEqual(detail["dialogues"][4]["text"], "囧哥张了张嘴，声音不大，但很清楚。")
        self.assertEqual(detail["dialogues"][-1]["text"], "你这身本事，毛坯都算不上，得从头改。")
        self.assertEqual(public_stage_summary(stage)["dialogueCount"], 4 + 4 + 22)

        dialogues = public_battle_dialogues(stage)
        self.assertEqual(len(dialogues["win"]), 12)
        self.assertEqual(
            dialogues["win"][0],
            {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
             "text": "老师傅一屁股坐在马路牙子上，倒在一边，就那么坐着，喘了半天。"},
        )
        self.assertEqual(dialogues["win"][-1]["text"], "路灯又“滋”地闪了一下。人不见了。")
        self.assertEqual(len(dialogues["lose"]), 6)
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in dialogues["lose"]],
            [
                ("旁白", "囧哥醒来的时候，闻到一股熟悉的食堂剩饭味。"),
                ("旁白", "车间隔间。床头放着他的塑料袋，摆得整整齐齐。"),
                ("老师傅（画外音）", "醒了？醒了就搬货吧。"),
                ("老师傅（画外音）", "放心，包工包料，送回原厂，这一单我给你免了运费。"),
                ("周厂长（画外音）", "……师傅，您这话说得，我心里怪不落忍的。"),
                ("老师傅（画外音）", "你少来。下回他自己能走出来，你别再打电话了。"),
            ],
        )

    def test_stage_three_boss_and_skills(self):
        bosses = public_bosses(STAGES[2])
        self.assertEqual(len(bosses), 1)
        boss = bosses[0]
        self.assertEqual(boss["id"], "lao_shi_fu_wo_ai_wo_jia")
        self.assertEqual(boss["name"], "老师傅我爱我家")
        self.assertEqual(boss["element"], "fire")
        self.assertEqual(boss["elementLabel"], "火系")
        self.assertEqual(boss["stats"], {
            "hp": 2640, "atk": 90, "def": 90, "spa": 90, "spd": 90, "spe": 90,
        })
        self.assertEqual(
            [skill["name"] for skill in boss["skills"]],
            ["有！", "测井车出击输", "商可耍起", "项目部栖息"],
        )
        self.assertEqual(
            [skill["id"] for skill in boss["skills"]],
            [
                BOSS_SKILL_YOU,
                BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU,
                BOSS_SKILL_SHANG_KE_SHUA_QI,
                BOSS_SKILL_XIANG_MU_BU_QI_XI,
            ],
        )
        for skill in boss["skills"]:
            self.assertIsNone(skill["power"])
            self.assertIsNone(skill["pp"])
            self.assertTrue(skill["ppInfinite"])
            self.assertTrue(skill["description"])
        you, truck, shang, xiang = boss["skills"]
        self.assertEqual(you["effect"]["kind"], "mimic_player_skill")
        self.assertEqual(you["effect"]["priority"], -1)
        self.assertEqual(truck["effect"]["kind"], "bench_kill")
        self.assertEqual(truck["effect"]["chance"], 0.5)
        self.assertEqual(shang["effect"]["kind"], "force_random_switch")
        self.assertEqual(shang["effect"]["priority"], 1)
        self.assertTrue(shang["effect"]["allowAttack"])
        self.assertEqual(xiang["effect"]["kind"], "stat_stage_change")
        self.assertEqual(xiang["effect"]["target"], "self")
        self.assertEqual(xiang["effect"]["stats"], {"def": 1, "spd": 1})

    def test_stage_three_ai_skill_order(self):
        boss = STAGES[2]["bosses"][0]
        battle = LiuShuiZhiShangBattle(
            boss, self.make_team(3), rng=FixedRng(0.99), crit_enabled=False
        )
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_SHANG_KE_SHUA_QI)
        battle.boss_state["skillCooldowns"][BOSS_SKILL_SHANG_KE_SHUA_QI] = 5
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU)
        battle.boss_state["skillCooldowns"][BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU] = 5
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_XIANG_MU_BU_QI_XI)
        battle.boss_state["stages"]["def"] = 3
        battle.boss_state["stages"]["spd"] = 3
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_YOU)

    def test_stage_three_you_goes_last_and_mimics_player_skill(self):
        boss = STAGES[2]["bosses"][0]
        team = self.make_team(1, level=2, skills=["yao_yan", "po_jie", "bu_shui_la", "chuan_xi"])
        battle = LiuShuiZhiShangBattle(boss, team, rng=FixedRng(0.99), crit_enabled=False)
        battle.boss_state["skillCooldowns"] = {
            BOSS_SKILL_SHANG_KE_SHUA_QI: 99,
            BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU: 99,
            BOSS_SKILL_XIANG_MU_BU_QI_XI: 99,
        }
        # 把玩家速度降到远低于 BOSS，验证【有！】仍然必定后手
        battle.pets[0]["stages"]["spe"] = -6
        snap = battle.player_use_skill("yao_yan")
        # 玩家先手造成 1.9×100−90=100，水系克制火系 ×1.4 -> 140
        self.assertEqual(snap["boss"]["hp"], 2640 - 140)
        self.assertEqual(snap["boss"]["lastSkill"], BOSS_SKILL_YOU)
        # BOSS 模仿谣言：1.9×90−90=81，火系对水系不克制
        self.assertEqual(snap["team"][0]["hp"], 200 - 81)
        texts = [item["text"] for item in snap["log"]]
        player_attack_index = next(i for i, t in enumerate(texts) if "使用【谣言】" in t and "造成 140" in t)
        mimic_index = next(i for i, t in enumerate(texts) if "模仿了【谣言】" in t)
        self.assertLess(player_attack_index, mimic_index)

        # 模仿属性技能：破解 -> 玩家防御/特防 -1；补水啦 -> BOSS 防御/特防 +1
        battle.boss_state["skillCooldowns"] = {
            BOSS_SKILL_SHANG_KE_SHUA_QI: 99,
            BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU: 99,
            BOSS_SKILL_XIANG_MU_BU_QI_XI: 99,
        }
        battle.boss_state["lastSkill"] = ""
        snap = battle.player_use_skill("po_jie")
        self.assertEqual(snap["team"][0]["stages"]["def"], -1)
        self.assertEqual(snap["team"][0]["stages"]["spd"], -1)
        battle.boss_state["skillCooldowns"] = {
            BOSS_SKILL_SHANG_KE_SHUA_QI: 99,
            BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU: 99,
            BOSS_SKILL_XIANG_MU_BU_QI_XI: 99,
        }
        battle.boss_state["stages"]["def"] = 0
        battle.boss_state["stages"]["spd"] = 0
        snap = battle.player_use_skill("bu_shui_la")
        self.assertEqual(snap["boss"]["stages"]["def"], 1)
        self.assertEqual(snap["boss"]["stages"]["spd"], 1)

    def test_stage_three_bench_kill_is_fifty_percent_and_hits_bench_only(self):
        boss = STAGES[2]["bosses"][0]
        battle = LiuShuiZhiShangBattle(
            boss, self.make_team(3, level=2), rng=FixedRng(0.5), crit_enabled=False
        )
        battle.boss_state["skillCooldowns"] = {
            BOSS_SKILL_SHANG_KE_SHUA_QI: 99,
            BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU: 0,
            BOSS_SKILL_XIANG_MU_BU_QI_XI: 99,
        }
        snap = battle.player_use_skill("po_jie")
        self.assertEqual(snap["boss"]["lastSkill"], BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU)
        self.assertEqual([pet["hp"] for pet in snap["team"]], [200, 200, 200])

        battle = LiuShuiZhiShangBattle(
            boss, self.make_team(3, level=2), rng=SeqRng([0.49, 0.9]), crit_enabled=False
        )
        battle.boss_state["skillCooldowns"] = {
            BOSS_SKILL_SHANG_KE_SHUA_QI: 99,
            BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU: 0,
            BOSS_SKILL_XIANG_MU_BU_QI_XI: 99,
        }
        snap = battle.player_use_skill("po_jie")
        self.assertEqual(snap["boss"]["lastSkill"], BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU)
        self.assertEqual(snap["team"][0]["hp"], 200)
        self.assertEqual(snap["team"][1]["hp"], 200)
        self.assertEqual(snap["team"][2]["hp"], 0)
        self.assertTrue(any("随机击杀了场下的" in item["text"] for item in snap["log"]))

    def test_stage_three_shang_ke_shua_qi_switches_and_new_pet_can_attack(self):
        boss = STAGES[2]["bosses"][0]
        team = self.make_team(3, level=2, skills=["yao_yan", "po_jie", "bu_shui_la", "chuan_xi"])
        # 让强制换上场的囧哥不携带【破解】，验证本回合会进入待行动状态
        team[2]["skills"] = ["yao_yan", "ai_dui_le", "pao_bu", "bu_shui_la"]
        battle = LiuShuiZhiShangBattle(
            boss, team, rng=SeqRng([0.9]), crit_enabled=False
        )
        battle.boss_state["skillCooldowns"] = {
            BOSS_SKILL_SHANG_KE_SHUA_QI: 0,
            BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU: 99,
            BOSS_SKILL_XIANG_MU_BU_QI_XI: 99,
        }
        snap = battle.player_use_skill("po_jie")
        self.assertEqual(snap["boss"]["lastSkill"], BOSS_SKILL_SHANG_KE_SHUA_QI)
        self.assertTrue(snap["pendingAction"])
        self.assertEqual(snap["activePetId"], "pet_0003")
        self.assertEqual(snap["round"], 1)
        # 被强制切换前原囧哥的技能没有消耗
        self.assertEqual(snap["team"][0]["pp"]["po_jie"], 15)
        self.assertEqual(snap["team"][2]["hp"], 200)
        # 本回合尚未结束：新登场囧哥直接攻击，BOSS 不会再次行动
        snap = battle.player_use_skill("yao_yan")
        self.assertFalse(snap["pendingAction"])
        self.assertEqual(snap["round"], 1)
        self.assertEqual(snap["boss"]["hp"], 2640 - 140)
        self.assertEqual(snap["team"][2]["hp"], 200)
        self.assertEqual(snap["team"][2]["pp"]["yao_yan"], 9)
        self.assertEqual(snap["boss"]["lastSkill"], BOSS_SKILL_SHANG_KE_SHUA_QI)

    def test_stage_three_shang_ke_shua_qi_does_not_inherit_matching_skill(self):
        boss = STAGES[2]["bosses"][0]
        team = self.make_team(3, level=2, skills=["yao_yan", "po_jie", "bu_shui_la", "chuan_xi"])
        battle = LiuShuiZhiShangBattle(
            boss, team, rng=SeqRng([0.9]), crit_enabled=False
        )
        battle.boss_state["skillCooldowns"] = {
            BOSS_SKILL_SHANG_KE_SHUA_QI: 0,
            BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU: 99,
            BOSS_SKILL_XIANG_MU_BU_QI_XI: 99,
        }
        snap = battle.player_use_skill("yao_yan")
        self.assertEqual(snap["boss"]["lastSkill"], BOSS_SKILL_SHANG_KE_SHUA_QI)
        self.assertTrue(snap["pendingAction"])
        self.assertEqual(snap["round"], 1)
        self.assertEqual(snap["activePetId"], "pet_0003")
        self.assertEqual(snap["boss"]["hp"], 2640)
        self.assertEqual(snap["team"][2]["pp"]["yao_yan"], 10)
        self.assertEqual(snap["team"][0]["pp"]["yao_yan"], 10)
        self.assertEqual(snap["team"][2]["hp"], 200)

        # 重新选择技能后由新登场囧哥行动，BOSS 不再重复行动
        snap = battle.player_use_skill("yao_yan")
        self.assertFalse(snap["pendingAction"])
        self.assertEqual(snap["round"], 1)
        self.assertEqual(snap["activePetId"], "pet_0003")
        self.assertEqual(snap["boss"]["hp"], 2640 - 140)
        self.assertEqual(snap["team"][2]["pp"]["yao_yan"], 9)
        self.assertEqual(snap["team"][0]["pp"]["yao_yan"], 10)
        self.assertEqual(snap["team"][2]["hp"], 200)

    def test_stage_three_xiang_mu_bu_qi_xi_buffs_defense_and_spdefense(self):
        boss = STAGES[2]["bosses"][0]
        battle = LiuShuiZhiShangBattle(
            boss, self.make_team(1, skills=["yao_yan", "po_jie", "bu_shui_la", "chuan_xi"]),
            rng=FixedRng(0.99), crit_enabled=False,
        )
        battle.boss_state["skillCooldowns"] = {
            BOSS_SKILL_SHANG_KE_SHUA_QI: 99,
            BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU: 99,
            BOSS_SKILL_XIANG_MU_BU_QI_XI: 0,
        }
        snap = battle.player_use_skill("bu_shui_la")
        self.assertEqual(snap["boss"]["lastSkill"], BOSS_SKILL_XIANG_MU_BU_QI_XI)
        self.assertEqual(snap["boss"]["stages"]["def"], 1)
        self.assertEqual(snap["boss"]["stages"]["spd"], 1)

    def test_six_level2_water_pets_with_power_skills_clear_stage_three(self):
        boss = STAGES[2]["bosses"][0]
        power_skills = ["tu_ran_hao_qi", "yao_yan", "chuan_xi", "po_jie"]

        def run(team):
            battle = LiuShuiZhiShangBattle(boss, team, rng=FixedRng(0.99), crit_enabled=False)
            while not battle.finished and battle.round < 120:
                if self.switch_after_faint(battle):
                    continue
                pet = battle.active_pet
                action = None
                for sid in ("yao_yan", "chuan_xi", "tu_ran_hao_qi", "pao_bu", "ai_dui_le"):
                    if sid in pet["skills"] and pet["pp"].get(sid, 0) > 0:
                        action = sid
                        break
                if action is None:
                    break
                battle.player_use_skill(action)
            return battle

        six = run(self.make_team(6, level=2, skills=power_skills))
        self.assertTrue(six.finished)
        self.assertEqual(six.winner, "player")
        self.assertEqual(six.boss_state["hp"], 0)
        alive = [pet for pet in six.pets if pet["hp"] > 0]
        self.assertEqual(len(alive), 1)
        self.assertGreater(alive[0]["hp"], 0)
        self.assertLessEqual(alive[0]["hp"], 200)

        five = run(self.make_team(5, level=2, skills=power_skills))
        self.assertTrue(five.finished)
        self.assertEqual(five.winner, "boss")
        self.assertGreater(five.boss_state["hp"], 0)
        self.assertEqual(sum(pet["hp"] for pet in five.pets), 0)

        # 仅携带初始 1.6 威力技能时，6 只 2 级水系囧哥也无法通关
        default_six = run(self.make_team(6, level=2))
        self.assertTrue(default_six.finished)
        self.assertEqual(default_six.winner, "boss")
        self.assertGreater(default_six.boss_state["hp"], 0)
        self.assertEqual(sum(pet["hp"] for pet in default_six.pets), 0)

    def test_extra_stage_boss_ai_order_and_skill_effects(self):
        boss = STAGES[-1]["bosses"][0]
        skills = ["tu_ran_hao_qi", "bu_shui_la", "po_jie", "yao_yan"]
        battle = LiuShuiZhiShangBattle(
            boss, self.make_team(2, level=4, skills=skills),
            rng=FixedRng(0.99), crit_enabled=False,
        )
        initial = battle.snapshot()
        self.assertEqual(initial["boss"]["passive"]["id"], "stage_floor_zero")
        self.assertEqual(initial["boss"]["passive"]["name"], "属性等级无法被减少到0以下")
        self.assertEqual(initial["playerEffects"], {
            "statusBlockTurns": 0, "damageHalfTurns": 0,
        })

        # 第一回合：无丝足之乱耳，全能力 +1
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_KE_KE_NO_SILK)
        snap = battle.player_use_skill("tu_ran_hao_qi")
        self.assertEqual(snap["boss"]["lastSkill"], BOSS_SKILL_KE_KE_NO_SILK)
        self.assertEqual(snap["boss"]["stages"], {
            "atk": 1, "def": 1, "spa": 1, "spd": 1, "spe": 1,
        })
        self.assertEqual(snap["boss"]["hp"], 2959)
        self.assertEqual(snap["playerEffects"], {
            "statusBlockTurns": 0, "damageHalfTurns": 0,
        })

        # 第二回合：一毛不拔，属性技能当回合起 5 回合内无效
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_KE_KE_PLUCK)
        snap = battle.player_use_skill("bu_shui_la")
        self.assertEqual(snap["boss"]["lastSkill"], BOSS_SKILL_KE_KE_PLUCK)
        self.assertEqual(snap["boss"]["stages"]["def"], 1)
        self.assertEqual(snap["boss"]["stages"]["spd"], 1)
        self.assertEqual(snap["playerEffects"], {
            "statusBlockTurns": 5, "damageHalfTurns": 0,
        })
        self.assertTrue(all(value == 0 for value in snap["team"][0]["stages"].values()))
        self.assertTrue(any(
            "一毛不拔" in item["text"] and "没有产生效果" in item["text"]
            for item in snap["log"]
        ))

        # 第三回合：个人隐私，特攻伤害并使接下来 3 回合伤害减半
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_KE_KE_PRIVACY)
        snap = battle.player_use_skill("tu_ran_hao_qi")
        self.assertEqual(snap["boss"]["lastSkill"], BOSS_SKILL_KE_KE_PRIVACY)
        self.assertEqual(snap["boss"]["hp"], 2948)
        self.assertEqual(snap["team"][0]["hp"], 343)
        self.assertEqual(snap["playerEffects"], {
            "statusBlockTurns": 4, "damageHalfTurns": 3,
        })
        self.assertTrue(any("个人隐私减半" in item["text"] for item in snap["log"]))

        # 玩家存在强化等级时：你只能看着，清除全部囧哥强化等级
        battle.pets[0]["stages"]["atk"] = 2
        battle.pets[1]["stages"]["def"] = 1
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_KE_KE_ONLY_LOOK)
        snap = battle.player_use_skill("tu_ran_hao_qi")
        self.assertEqual(snap["boss"]["lastSkill"], BOSS_SKILL_KE_KE_ONLY_LOOK)
        self.assertEqual(snap["boss"]["hp"], 2937)
        self.assertEqual(snap["playerEffects"], {
            "statusBlockTurns": 3, "damageHalfTurns": 2,
        })
        for pet in snap["team"]:
            self.assertTrue(all(value == 0 for value in pet["stages"].values()))
        self.assertTrue(any("强化等级" in item["text"] for item in snap["log"]))

        # 一毛不拔持续 5 回合，第 7 回合到期；期间个人隐私持续刷新伤害减半
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_KE_KE_PRIVACY)
        snap = battle.player_use_skill("tu_ran_hao_qi")
        self.assertEqual(snap["boss"]["hp"], 2926)
        self.assertEqual(snap["team"][0]["hp"], 186)
        self.assertEqual(snap["playerEffects"], {
            "statusBlockTurns": 2, "damageHalfTurns": 3,
        })
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_KE_KE_PRIVACY)
        snap = battle.player_use_skill("tu_ran_hao_qi")
        self.assertEqual(snap["boss"]["hp"], 2915)
        self.assertEqual(snap["team"][0]["hp"], 29)
        self.assertEqual(snap["playerEffects"], {
            "statusBlockTurns": 1, "damageHalfTurns": 3,
        })

        # 第 7 回合旧的一毛不拔已结束：用你只能看着消耗 BOSS 行动后，属性技能恢复可用
        battle.pets[0]["stages"]["atk"] = 1
        self.assertEqual(battle.choose_boss_skill(), BOSS_SKILL_KE_KE_ONLY_LOOK)
        snap = battle.player_use_skill("bu_shui_la")
        self.assertEqual(snap["boss"]["lastSkill"], BOSS_SKILL_KE_KE_ONLY_LOOK)
        self.assertEqual(snap["playerEffects"]["statusBlockTurns"], 0)
        self.assertEqual(snap["team"][0]["stages"]["def"], 1)
        self.assertEqual(snap["team"][0]["stages"]["spd"], 1)
        self.assertEqual(snap["boss"]["hp"], 2915)
        self.assertEqual(snap["team"][0]["hp"], 29)

    def test_extra_stage_boss_passive_stops_stage_reduction_at_zero(self):
        boss = STAGES[-1]["bosses"][0]
        battle = LiuShuiZhiShangBattle(
            boss,
            self.make_team(1, level=4, skills=["po_jie", "tu_ran_hao_qi", "bu_shui_la", "yao_yan"]),
            rng=FixedRng(0.99), crit_enabled=False,
        )
        battle.boss_state["stages"]["def"] = 1
        battle.boss_state["stages"]["spd"] = 2
        battle._apply_player_action(battle.active_pet, "po_jie")
        self.assertEqual(battle.boss_state["stages"]["def"], 0)
        self.assertEqual(battle.boss_state["stages"]["spd"], 1)
        self.assertFalse(any(
            "无法被减少到 0 以下" in item["text"] for item in battle.log
        ))
        battle._apply_player_action(battle.active_pet, "po_jie")
        self.assertEqual(battle.boss_state["stages"]["def"], 0)
        self.assertEqual(battle.boss_state["stages"]["spd"], 0)
        # 已经为 0 时不会降到负数，并给出被动提示
        battle.log.clear()
        battle._apply_player_action(battle.active_pet, "po_jie")
        self.assertEqual(battle.boss_state["stages"]["def"], 0)
        self.assertEqual(battle.boss_state["stages"]["spd"], 0)
        self.assertTrue(any(
            "无法被减少到 0 以下" in item["text"] for item in battle.log
        ))

    def test_extra_stage_three_thousand_hp_reference_team_cannot_clear(self):
        boss = STAGES[-1]["bosses"][0]
        self.assertEqual(boss["stats"]["hp"], 3000)
        power_skills = ["yao_yan", "chuan_xi", "tu_ran_hao_qi", "po_jie"]

        def run(team):
            battle = LiuShuiZhiShangBattle(
                boss, team, rng=FixedRng(0.99), crit_enabled=False
            )
            while not battle.finished and battle.round < 160:
                if self.switch_after_faint(battle):
                    continue
                pet = battle.active_pet
                action = None
                for sid in ("yao_yan", "chuan_xi", "tu_ran_hao_qi", "po_jie"):
                    if sid in pet["skills"] and pet["pp"].get(sid, 0) > 0:
                        action = sid
                        break
                if action is None:
                    break
                battle.player_use_skill(action)
            return battle

        six = run(self.make_team(6, level=4, skills=power_skills))
        self.assertTrue(six.finished)
        self.assertEqual(six.winner, "boss")
        self.assertGreater(six.boss_state["hp"], 1000)
        self.assertEqual(sum(pet["hp"] for pet in six.pets), 0)

        five = run(self.make_team(5, level=4, skills=power_skills))
        self.assertTrue(five.finished)
        self.assertEqual(five.winner, "boss")
        self.assertGreater(five.boss_state["hp"], 0)
        self.assertEqual(sum(pet["hp"] for pet in five.pets), 0)

        weak = run(self.make_team(
            6, level=4, skills=["tu_ran_hao_qi", "ai_dui_le", "pao_bu", "po_jie"]
        ))
        self.assertTrue(weak.finished)
        self.assertEqual(weak.winner, "boss")
        self.assertGreater(weak.boss_state["hp"], 0)

        low = run(self.make_team(6, level=3, skills=power_skills))
        self.assertTrue(low.finished)
        self.assertEqual(low.winner, "boss")
        self.assertGreater(low.boss_state["hp"], 0)


class LiuShuiProgressStorageTests(unittest.TestCase):
    def test_cleared_stages_storage_roundtrip_and_validation(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "admin.json")
            data = {"users": [{
                "username": "keeper", "password": "pass1234", "totalPoints": 0,
                "liushuiClearedStages": ["stage_01"],
            }]}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            store = AdminStore(path)
            loaded = store.load()
            self.assertEqual(loaded["users"][0]["liushuiClearedStages"], ["stage_01"])
            store.save(loaded)
            self.assertEqual(store.load(), loaded)

            for bad in ("not-a-list", [1], [""], ["stage_01", "stage_01"]):
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({"users": [{
                        "username": "bad", "password": "pass1234", "totalPoints": 0,
                        "liushuiClearedStages": bad,
                    }]}, f, ensure_ascii=False)
                with self.assertRaises(DataFileError):
                    AdminStore(path).load()


class LiuShuiZhiShangApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.admin_file = os.path.join(cls.tmpdir.name, "admin.json")
        cls.application = create_application(
            admin_file=cls.admin_file, client_dir=os.path.join(ROOT, "client")
        )
        cls.application.initialize()
        cls.httpd = create_http_server("127.0.0.1", 0, cls.application)
        cls.port = cls.httpd.server_address[1]
        cls.base = "http://127.0.0.1:{}".format(cls.port)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=3)
        cls.tmpdir.cleanup()

    def request(self, method, path, body=None, token=None, version=config.VERSION, code=config.VERSION_CODE):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if body is not None:
            req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        if version is not None:
            req.add_header("X-LSL-Version", version)
        if code is not None:
            req.add_header("X-LSL-Code", code)
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def register(self, username):
        status, data = self.request("POST", "/api/register", {
            "username": username, "password": "test1234", "confirmPassword": "test1234",
        })
        self.assertEqual(status, 201, data)
        return data["token"]

    def set_cleared(self, username, stages):
        with self.application.storage.lock:
            db = self.application.storage.load()
            user = self.application.storage.find_user(db, username)
            user["liushuiClearedStages"] = list(stages)
            self.application.storage.save(db)

    def set_team(self, username, pets):
        with self.application.storage.lock:
            db = self.application.storage.load()
            user = self.application.storage.find_user(db, username)
            user["pets"] = pets
            self.application.storage.save(db)

    def set_title(self, username, title_id):
        with self.application.storage.lock:
            db = self.application.storage.load()
            user = self.application.storage.find_user(db, username)
            user["unlockedTitles"] = [title_id]
            user["equippedTitle"] = title_id
            self.application.storage.save(db)

    def test_stages_endpoint_requires_login_and_returns_ordered_stages(self):
        status, data = self.request("GET", "/api/liushui_zhishang/stages")
        self.assertEqual(status, 401)
        self.assertEqual(data["code"], "UNAUTHORIZED")

        token = self.register("LiushuiA")
        status, data = self.request("GET", "/api/liushui_zhishang/stages", token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["gameId"], "liushui_zhishang")
        self.assertEqual(data["gameName"], "流水之殇")
        self.assertEqual(data["total"], 9)
        self.assertEqual(data["stageCount"], 9)
        self.assertEqual([stage["name"] for stage in data["stages"]], EXPECTED_STAGE_NAMES)
        self.assertEqual([stage["order"] for stage in data["stages"]], list(range(1, 10)))
        for stage in data["stages"]:
            self.assertNotIn("dialogues", stage)
            self.assertGreater(stage["dialogueCount"], 0)
        first = data["stages"][0]
        self.assertTrue(first["unlocked"])
        self.assertFalse(first["cleared"])
        self.assertEqual(first["status"], "available")
        self.assertFalse(first["battleReserved"])
        self.assertEqual(first["bossCount"], 1)
        self.assertEqual(first["bossNames"], ["乐山哥"])
        # 未通关第一关时，后续关卡全部锁定；第二关已开发但处于锁定状态
        second = data["stages"][1]
        self.assertFalse(second["unlocked"])
        self.assertFalse(second["cleared"])
        self.assertEqual(second["status"], "available")
        self.assertFalse(second["battleReserved"])
        self.assertEqual(second["bossCount"], 2)
        self.assertEqual(second["bossNames"], ["曾勇", "周厂长"])
        third = data["stages"][2]
        self.assertFalse(third["unlocked"])
        self.assertFalse(third["cleared"])
        self.assertEqual(third["status"], "available")
        self.assertFalse(third["battleReserved"])
        self.assertEqual(third["bossCount"], 1)
        self.assertEqual(third["bossNames"], ["老师傅我爱我家"])
        fourth = data["stages"][3]
        self.assertFalse(fourth["unlocked"])
        self.assertEqual(fourth["status"], "available")
        self.assertEqual(fourth["bossNames"], ["大专军士长"])
        for stage in data["stages"][4:8]:
            self.assertFalse(stage["unlocked"])
            self.assertFalse(stage["cleared"])
            self.assertEqual(stage["status"], "coming_soon")
            self.assertTrue(stage["battleReserved"])
        extra = data["stages"][8]
        self.assertEqual(extra["id"], "stage_extra_01")
        self.assertTrue(extra["extra"])
        self.assertEqual(extra["extraLabel"], "外传一")
        self.assertTrue(extra["unlocked"])
        self.assertFalse(extra["cleared"])
        self.assertEqual(extra["status"], "available")
        self.assertFalse(extra["battleReserved"])
        self.assertEqual(data["progress"], {
            "clearedStages": [],
            "unlockedStages": ["stage_01", "stage_extra_01"],
        })

    def test_stage_detail_locked_and_first_stage_script(self):
        token = self.register("LiushuiB")
        # 未通关第一关时不能查看后续关卡
        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=stage_05", token=token)
        self.assertEqual(status, 403, data)
        self.assertEqual(data["code"], "STAGE_LOCKED")
        self.assertIn("仙贝的试炼", data["message"])
        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=stage_02", token=token)
        self.assertEqual(status, 403, data)
        self.assertEqual(data["code"], "STAGE_LOCKED")
        self.assertIn("突破出租屋", data["message"])

        # 第一关详情返回完整脚本：关卡背景 + 对话 + A/B 分支对话 + 战后对话
        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=stage_01", token=token)
        self.assertEqual(status, 200, data)
        first = data["stage"]
        self.assertTrue(first["unlocked"])
        self.assertFalse(first["cleared"])
        self.assertEqual(first["status"], "available")
        self.assertTrue(first["implemented"])
        self.assertEqual(first["name"], "突破出租屋")
        self.assertIn("火锅集已经多年没回消息了", first["background"])
        self.assertEqual(len(first["dialogues"]), 8)
        self.assertEqual(first["choices"]["enter"]["label"], "A. 「那对不起了。」（进入战斗）")
        self.assertEqual(len(first["choices"]["enter"]["dialogues"]), 2)
        self.assertEqual(first["choices"]["decline"]["label"], "B. 「行，我听你的，不走了。」（不进入战斗）")
        self.assertEqual(len(first["choices"]["decline"]["dialogues"]), 2)
        self.assertEqual(first["battleDialogues"]["win"][0]["text"], "囧哥...好厉害...")
        self.assertEqual(first["battleDialogues"]["win"][1]["text"], "少废话，让开！")
        self.assertEqual(first["battleDialogues"]["lose"][0]["text"], "垃圾，你只能看着！")
        self.assertEqual(first["bossCount"], 1)
        self.assertEqual(first["bossNames"], ["乐山哥"])
        self.assertEqual(len(first["bosses"]), 1)
        boss = first["bosses"][0]
        self.assertEqual(boss["name"], "乐山哥")
        self.assertEqual([skill["name"] for skill in boss["skills"]],
                         ["侦听吉他音", "调整流水线", "休假"])
        self.assertEqual(boss["elementLabel"], "水系")
        self.assertEqual(boss["stats"], {
            "hp": 1800, "atk": 90, "def": 90, "spa": 90, "spd": 90, "spe": 90,
        })
        self.assertTrue(all(skill["ppInfinite"] for skill in boss["skills"]))

        status, data = self.request("GET", "/api/liushui_zhishang/stage", token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INVALID_STAGE")
        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=nope", token=token)
        self.assertEqual(status, 404)
        self.assertEqual(data["code"], "STAGE_NOT_FOUND")

    def test_locked_and_coming_soon_stage_guards(self):
        token = self.register("LiushuiC")
        # 初始只有第一关解锁，后续关卡锁定
        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_08",
        }, token=token)
        self.assertEqual(status, 403, data)
        self.assertEqual(data["code"], "STAGE_LOCKED")
        self.assertIn("冷战之剑", data["message"])

        # 模拟已通关前两关：第二关可查看详情，第三关解锁并已开放，第四关尚未解锁
        self.set_cleared("LiushuiC", ["stage_01", "stage_02"])
        status, data = self.request("GET", "/api/liushui_zhishang/stages", token=token)
        self.assertEqual(status, 200, data)
        stages = {item["id"]: item for item in data["stages"]}
        self.assertTrue(stages["stage_01"]["cleared"])
        self.assertTrue(stages["stage_02"]["cleared"])
        self.assertEqual(stages["stage_02"]["status"], "available")
        self.assertTrue(stages["stage_03"]["unlocked"])
        self.assertEqual(stages["stage_03"]["status"], "available")
        self.assertEqual(stages["stage_03"]["bossNames"], ["老师傅我爱我家"])
        self.assertFalse(stages["stage_04"]["unlocked"])
        self.assertEqual(data["progress"]["clearedStages"], ["stage_01", "stage_02"])
        self.assertEqual(data["progress"]["unlockedStages"], ["stage_01", "stage_02", "stage_03", "stage_extra_01"])

        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=stage_02", token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["stage"]["status"], "available")
        self.assertTrue(data["stage"]["implemented"])
        self.assertTrue(data["stage"]["unlocked"])
        self.assertEqual(data["stage"]["bossNames"], ["曾勇", "周厂长"])

        # 第三关详情可以查看，且为已开放关卡
        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=stage_03", token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["stage"]["name"], "测井之道")
        self.assertTrue(data["stage"]["implemented"])
        self.assertEqual(data["stage"]["bossNames"], ["老师傅我爱我家"])
        self.assertFalse(data["stage"]["titleGate"]["passed"])
        self.assertFalse(data["stage"]["battleAvailable"])
        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=stage_04", token=token)
        self.assertEqual(status, 403, data)
        self.assertEqual(data["code"], "STAGE_LOCKED")

        # 通关第四关后第五关解锁但仍未开发：进入战斗返回敬请期待
        self.set_cleared("LiushuiC", ["stage_01", "stage_02", "stage_03", "stage_04"])
        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_05",
        }, token=token)
        self.assertEqual(status, 409, data)
        self.assertEqual(data["code"], "STAGE_COMING_SOON")
        self.assertIn("敬请期待", data["message"])

        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {}, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INVALID_STAGE")
        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_99",
        }, token=token)
        self.assertEqual(status, 404)
        self.assertEqual(data["code"], "STAGE_NOT_FOUND")

    def test_guardian_skills_and_progress(self):
        name = "TrialFour"
        token = self.register(name)
        previous = ["stage_01", "stage_02", "stage_03"]
        self.set_team(name, [make_pet("pet_%04d" % i, "water", assembled=i == 1, level=4)
                             for i in range(1, 7)])
        self.application.games.get("liushui_zhishang")._rng = FixedRng()
        path = "/api/liushui_zhishang/battle/"
        self.set_cleared(name, previous[:2])
        status, data = self.request("POST", path + "start", {"stageId": "stage_04"}, token=token)
        self.assertEqual(data["code"], "STAGE_LOCKED")
        self.set_cleared(name, previous)
        status, data = self.request("POST", path + "start", {"stageId": "stage_04"}, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["battle"]["boss"]["maxHp"], 2600)
        self.assertEqual(data["battle"]["boss"]["hp"], 2600)
        skills = {skill["id"] for skill in STAGES[3]["bosses"][0]["skills"]}
        for turn in range(60):
            battle = data["battle"]
            if battle["finished"]:
                break
            self.assertNotIn("nextSkill", battle["boss"])
            if turn:
                self.assertIn(battle["boss"]["lastSkill"], skills)
            if battle["awaitingSwitch"]:
                replacement = next(pet for pet in battle["team"] if pet["hp"] > 0)
                body = {"action": "switch", "petId": replacement["id"]}
            elif turn == 2:
                self.assertTrue(battle["boss"]["disguised"])
                self.assertEqual(battle["boss"]["debt"], 80)
                body = {"action": "switch", "petId": "pet_0002"}
            else:
                body = {"skill": "po_jie" if turn < 2 else "pao_bu"}
            status, data = self.request("POST", path + "action", body, token=token)
            self.assertEqual(status, 200, data)
        self.assertEqual(data["battle"]["winner"], "player")
        self.assertTrue(data["stageCleared"])
        self.assertEqual([title["id"] for title in data["unlockedTitles"]],
                         [TITLE_UMEU_QUN_ZHU])
        self.assertEqual(data["unlockedTitles"][0]["name"], "UMEU群主")
        self.assertIn("UMEU群主", data["message"])
        self.assertEqual(data["pointsReward"], 150000)
        self.assertIn("150000 积分", data["message"])
        self.assertEqual(data["user"]["totalPoints"], 150000)
        _, data = self.request("GET", "/api/liushui_zhishang/stages", token=token)
        self.assertTrue(data["stages"][3]["cleared"])
        self.assertTrue(data["stages"][4]["unlocked"])

    def test_clear_stage_one_unlocks_next_stage_and_awards_title(self):
        token = self.register("LiushuiClear")
        # 使用 4 只 1 级水系初始技能囧哥作为基准队伍
        team = [
            make_pet("pet_0001", "water", location="backpack", assembled=True),
            make_pet("pet_0002", "water", location="backpack"),
            make_pet("pet_0003", "water", location="backpack"),
            make_pet("pet_0004", "water", location="backpack"),
        ]
        self.set_team("LiushuiClear", team)
        game = self.application.games.get("liushui_zhishang")
        game._rng = FixedRng(0.99)  # 不触发致命一击，保证推演结果可复现

        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_01",
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["stage"]["name"], "突破出租屋")
        self.assertIn("skillCatalog", data)
        self.assertEqual([pet["id"] for pet in data["battle"]["team"]],
                         ["pet_0001", "pet_0002", "pet_0003", "pet_0004"])
        self.assertEqual(data["battle"]["boss"]["hp"], 1800)
        self.assertFalse(data["battle"]["finished"])

        final = None
        for _ in range(120):
            snap = final["battle"] if final else data["battle"]
            if snap["finished"]:
                break
            active_id = snap["activePetId"]
            if snap.get("awaitingSwitch"):
                replacement = next(pet for pet in snap["team"] if pet["hp"] > 0 and pet["id"] != active_id)
                body = {"action": "switch", "petId": replacement["id"]}
            else:
                active = next(pet for pet in snap["team"] if pet["id"] == active_id)
                if snap["boss"]["stages"]["def"] > -5 and active_id == "pet_0001" and active["pp"].get("po_jie", 0) > 0:
                    body = {"skill": "po_jie"}
                elif active["pp"].get("pao_bu", 0) > 0:
                    body = {"skill": "pao_bu"}
                else:
                    body = {"skill": "ai_dui_le"}
            status, final = self.request("POST", "/api/liushui_zhishang/battle/action", body, token=token)
            self.assertEqual(status, 200, final)
        self.assertIsNotNone(final)
        self.assertTrue(final["battle"]["finished"])
        self.assertEqual(final["battle"]["winner"], "player")
        self.assertTrue(final["stageCleared"])
        self.assertEqual([title["id"] for title in final["unlockedTitles"]], [TITLE_ZOU_CHU_CHU_ZU_WU])
        self.assertEqual(final["unlockedTitles"][0]["name"], "走出出租屋")
        self.assertEqual(final["progress"], {
            "clearedStages": ["stage_01"],
            "unlockedStages": ["stage_01", "stage_02", "stage_extra_01"],
        })
        self.assertIn("走出出租屋", final["message"])
        self.assertEqual(final["pointsReward"], 10000)
        self.assertEqual(final["user"]["totalPoints"], 10000)
        self.assertIn("10000 积分", final["message"])

        # 战斗结束后同一会话不能继续行动
        status, data = self.request("POST", "/api/liushui_zhishang/battle/action", {
            "skill": "pao_bu",
        }, token=token)
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "NO_BATTLE")

        # 第二关已解锁且可挑战；第三关仍锁定
        status, data = self.request("GET", "/api/liushui_zhishang/stages", token=token)
        stages = {item["id"]: item for item in data["stages"]}
        self.assertTrue(stages["stage_01"]["cleared"])
        self.assertTrue(stages["stage_02"]["unlocked"])
        self.assertEqual(stages["stage_02"]["status"], "available")
        self.assertFalse(stages["stage_03"]["unlocked"])

        # 称号已写入用户数据，可在称号接口查看并装配
        status, data = self.request("GET", "/api/titles", token=token)
        self.assertEqual(status, 200, data)
        titles = {item["id"]: item for item in data["titles"]}
        self.assertTrue(titles[TITLE_ZOU_CHU_CHU_ZU_WU]["obtained"])
        self.assertEqual(titles[TITLE_ZOU_CHU_CHU_ZU_WU]["name"], "走出出租屋")
        status, data = self.request("POST", "/api/titles/equip", {
            "titleId": TITLE_ZOU_CHU_CHU_ZU_WU,
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["equippedTitle"], TITLE_ZOU_CHU_CHU_ZU_WU)

        with open(self.admin_file, "r", encoding="utf-8") as f:
            saved = json.load(f)
        user = next(u for u in saved["users"] if u["username"] == "LiushuiClear")
        self.assertEqual(user["liushuiClearedStages"], ["stage_01"])
        self.assertIn(TITLE_ZOU_CHU_CHU_ZU_WU, user["unlockedTitles"])
        self.assertEqual(user["totalPoints"], 10000)

        # 重复通关第一关不再重复发放称号
        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_01",
        }, token=token)
        self.assertEqual(status, 200, data)
        replay = data
        for _ in range(120):
            snap = replay["battle"]
            if snap["finished"]:
                break
            active_id = snap["activePetId"]
            if snap.get("awaitingSwitch"):
                replacement = next(pet for pet in snap["team"] if pet["hp"] > 0 and pet["id"] != active_id)
                body = {"action": "switch", "petId": replacement["id"]}
            else:
                active = next(pet for pet in snap["team"] if pet["id"] == active_id)
                if snap["boss"]["stages"]["def"] > -5 and active_id == "pet_0001" and active["pp"].get("po_jie", 0) > 0:
                    body = {"skill": "po_jie"}
                elif active["pp"].get("pao_bu", 0) > 0:
                    body = {"skill": "pao_bu"}
                else:
                    body = {"skill": "ai_dui_le"}
            status, replay = self.request("POST", "/api/liushui_zhishang/battle/action", body, token=token)
            self.assertEqual(status, 200, replay)
        self.assertTrue(replay["stageCleared"])
        self.assertEqual(replay["unlockedTitles"], [])
        self.assertEqual(replay["progress"]["clearedStages"], ["stage_01"])
        # 重复通关仍发放积分奖励，但不再重复发放称号
        self.assertEqual(replay["pointsReward"], 10000)
        self.assertEqual(replay["user"]["totalPoints"], 20000)

    def test_clear_stage_two_unlocks_next_stage_and_awards_title(self):
        token = self.register("LiushuiStage2")
        self.set_cleared("LiushuiStage2", ["stage_01"])
        team = [
            make_pet("pet_{:04d}".format(index), "water", location="backpack",
                     assembled=(index == 1), level=2)
            for index in range(1, 7)
        ]
        self.set_team("LiushuiStage2", team)
        game = self.application.games.get("liushui_zhishang")
        game._rng = FixedRng(0.99)

        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_02",
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["stage"]["name"], "新厂房之战")
        self.assertEqual(data["battle"]["bossIndex"], 0)
        self.assertEqual(data["battle"]["bossCount"], 2)
        self.assertEqual(data["battle"]["boss"]["id"], "zeng_yong")
        self.assertEqual(data["battle"]["boss"]["hp"], 1600)
        self.assertEqual([boss["name"] for boss in data["battle"]["bosses"]],
                         ["曾勇", "周厂长"])
        self.assertEqual(data["stage"]["bossNames"], ["曾勇", "周厂长"])

        final = None
        for _ in range(150):
            snap = final["battle"] if final else data["battle"]
            if snap["finished"]:
                break
            active_id = snap["activePetId"]
            if snap.get("awaitingSwitch"):
                replacement = next(pet for pet in snap["team"] if pet["hp"] > 0 and pet["id"] != active_id)
                body = {"action": "switch", "petId": replacement["id"]}
            else:
                active = next(pet for pet in snap["team"] if pet["id"] == active_id)
                session = game._battles.get("LiushuiStage2")
                battle = session["battle"] if session else None
                upcoming = battle.choose_boss_skill() if battle else ""
                if snap["boss"]["stages"]["def"] > -5 and active["pp"].get("po_jie", 0) > 0:
                    body = {"skill": "po_jie"}
                elif (battle and battle.boss_index == 0
                      and upcoming == BOSS_SKILL_QIAO_DONG_GANG_GAN
                      and active["pp"].get("bu_shui_la", 0) > 0):
                    body = {"skill": "bu_shui_la"}
                elif active["pp"].get("pao_bu", 0) > 0:
                    body = {"skill": "pao_bu"}
                else:
                    body = {"skill": "ai_dui_le"}
            status, final = self.request("POST", "/api/liushui_zhishang/battle/action",
                                         body, token=token)
            self.assertEqual(status, 200, final)
        self.assertIsNotNone(final)
        self.assertTrue(final["battle"]["finished"])
        self.assertEqual(final["battle"]["winner"], "player")
        self.assertEqual(final["battle"]["bossIndex"], 1)
        self.assertEqual(final["battle"]["boss"]["id"], "zhou_chang_zhang")
        self.assertEqual([boss["name"] for boss in final["battle"]["bosses"]],
                         ["曾勇", "周厂长"])
        self.assertTrue(final["stageCleared"])
        self.assertEqual([title["id"] for title in final["unlockedTitles"]],
                         [TITLE_LONG_CHANG_DA_SHU])
        self.assertEqual(final["unlockedTitles"][0]["name"], "隆昌大叔")
        self.assertIn("隆昌大叔", final["message"])
        self.assertEqual(final["pointsReward"], 40000)
        self.assertEqual(final["user"]["totalPoints"], 40000)
        self.assertIn("40000 积分", final["message"])
        self.assertEqual(final["progress"], {
            "clearedStages": ["stage_01", "stage_02"],
            "unlockedStages": ["stage_01", "stage_02", "stage_03", "stage_extra_01"],
        })
        status, data = self.request("GET", "/api/liushui_zhishang/stages", token=token)
        stages = {item["id"]: item for item in data["stages"]}
        self.assertTrue(stages["stage_02"]["cleared"])
        self.assertTrue(stages["stage_03"]["unlocked"])
        self.assertEqual(stages["stage_03"]["status"], "available")
        self.assertEqual(stages["stage_03"]["bossNames"], ["老师傅我爱我家"])
        status, data = self.request("GET", "/api/titles", token=token)
        titles = {item["id"]: item for item in data["titles"]}
        self.assertTrue(titles[TITLE_LONG_CHANG_DA_SHU]["obtained"])
        self.assertEqual(titles[TITLE_LONG_CHANG_DA_SHU]["name"], "隆昌大叔")

    def test_stage_three_requires_equipped_long_chang_da_shu_title(self):
        token = self.register("LiushuiTitleGate")
        self.set_cleared("LiushuiTitleGate", ["stage_01", "stage_02"])
        self.set_team("LiushuiTitleGate", [
            make_pet("pet_{:04d}".format(index), "water", location="backpack",
                     assembled=(index == 1), level=2)
            for index in range(1, 7)
        ])
        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=stage_03", token=token)
        self.assertEqual(status, 200, data)
        stage = data["stage"]
        self.assertFalse(stage["titleGate"]["passed"])
        self.assertEqual(stage["titleGate"]["requiredTitleId"], TITLE_LONG_CHANG_DA_SHU)
        self.assertFalse(stage["battleAvailable"])
        self.assertIn("老师傅的目光扫过整条街", stage["dialogues"][-5]["text"])
        self.assertNotIn("也叫我爱我家。", [line["text"] for line in stage["dialogues"]])

        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_03",
        }, token=token)
        self.assertEqual(status, 403, data)
        self.assertEqual(data["code"], "STAGE_TITLE_REQUIRED")
        self.assertIn("隆昌大叔", data["message"])

        self.set_title("LiushuiTitleGate", TITLE_LONG_CHANG_DA_SHU)
        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=stage_03", token=token)
        self.assertEqual(status, 200, data)
        stage = data["stage"]
        self.assertTrue(stage["titleGate"]["passed"])
        self.assertTrue(stage["battleAvailable"])
        self.assertIn("也叫我爱我家。", [line["text"] for line in stage["dialogues"]])
        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_03",
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["battle"]["boss"]["name"], "老师傅我爱我家")

    def test_clear_stage_three_with_six_power_skilled_pets_unlocks_stage_four(self):
        token = self.register("LiushuiStage3")
        self.set_cleared("LiushuiStage3", ["stage_01", "stage_02"])
        self.set_title("LiushuiStage3", TITLE_LONG_CHANG_DA_SHU)
        learned = list(SKILL_ORDER[:10])
        equipped = ["tu_ran_hao_qi", "yao_yan", "chuan_xi", "po_jie"]
        team = [
            make_pet(
                "pet_{:04d}".format(index), "water", location="backpack",
                assembled=(index == 1), level=2, learned=learned, equipped=equipped,
            )
            for index in range(1, 7)
        ]
        self.set_team("LiushuiStage3", team)
        game = self.application.games.get("liushui_zhishang")
        game._rng = FixedRng(0.99)

        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_03",
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["stage"]["name"], "测井之道")
        self.assertEqual(data["battle"]["boss"]["name"], "老师傅我爱我家")
        self.assertEqual(data["battle"]["boss"]["element"], "fire")
        self.assertEqual(data["battle"]["boss"]["hp"], 2640)
        self.assertEqual(len(data["stage"]["bosses"][0]["skills"]), 4)

        final = None
        for _ in range(180):
            snap = final["battle"] if final else data["battle"]
            if snap["finished"]:
                break
            if snap.get("awaitingSwitch"):
                replacement = next(
                    pet for pet in snap["team"]
                    if pet["hp"] > 0 and pet["id"] != snap["activePetId"]
                )
                body = {"action": "switch", "petId": replacement["id"]}
            else:
                active = next(pet for pet in snap["team"] if pet["id"] == snap["activePetId"])
                body = None
                for sid in ("yao_yan", "chuan_xi", "tu_ran_hao_qi", "pao_bu", "ai_dui_le"):
                    if active["pp"].get(sid, 0) > 0:
                        body = {"skill": sid}
                        break
                self.assertIsNotNone(body)
            status, final = self.request("POST", "/api/liushui_zhishang/battle/action",
                                         body, token=token)
            self.assertEqual(status, 200, final)
        self.assertIsNotNone(final)
        self.assertTrue(final["battle"]["finished"])
        self.assertEqual(final["battle"]["winner"], "player")
        self.assertEqual(final["battle"]["boss"]["hp"], 0)
        self.assertTrue(final["stageCleared"])
        self.assertEqual(final["pointsReward"], 100000)
        self.assertEqual([title["id"] for title in final["unlockedTitles"]],
                         [TITLE_CE_JING_CHE_SI_JI])
        self.assertEqual(final["unlockedTitles"][0]["name"], "测井车司机")
        self.assertIn("测井车司机", final["message"])
        self.assertIn("100000 积分", final["message"])
        self.assertEqual(final["user"]["totalPoints"], 100000)
        self.assertEqual(final["progress"], {
            "clearedStages": ["stage_01", "stage_02", "stage_03"],
            "unlockedStages": ["stage_01", "stage_02", "stage_03", "stage_04", "stage_extra_01"],
        })
        with open(self.admin_file, "r", encoding="utf-8") as f:
            saved = json.load(f)
        user = next(u for u in saved["users"] if u["username"] == "LiushuiStage3")
        self.assertEqual(
            user["liushuiClearedStages"], ["stage_01", "stage_02", "stage_03"]
        )
        self.assertIn(TITLE_CE_JING_CHE_SI_JI, user["unlockedTitles"])
        self.assertEqual(user["totalPoints"], 100000)

    def test_losing_stage_one_does_not_unlock_or_award_title(self):
        token = self.register("LiushuiLose")
        self.set_team("LiushuiLose", [make_pet("pet_0001", "water", assembled=True)])
        game = self.application.games.get("liushui_zhishang")
        game._rng = FixedRng(0.99)
        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_01",
        }, token=token)
        self.assertEqual(status, 200, data)
        final = None
        for _ in range(120):
            snap = final["battle"] if final else data["battle"]
            if snap["finished"]:
                break
            status, final = self.request("POST", "/api/liushui_zhishang/battle/action", {
                "skill": "pao_bu",
            }, token=token)
            self.assertEqual(status, 200, final)
        self.assertTrue(final["battle"]["finished"])
        self.assertEqual(final["battle"]["winner"], "boss")
        self.assertFalse(final["stageCleared"])
        self.assertEqual(final["unlockedTitles"], [])
        self.assertEqual(final["pointsReward"], 0)
        self.assertEqual(final["user"]["totalPoints"], 0)
        self.assertEqual(final["progress"]["clearedStages"], [])
        self.assertEqual(final["progress"]["unlockedStages"], ["stage_01", "stage_extra_01"])
        status, data = self.request("GET", "/api/liushui_zhishang/stages", token=token)
        stages = {item["id"]: item for item in data["stages"]}
        self.assertFalse(stages["stage_01"]["cleared"])
        self.assertFalse(stages["stage_02"]["unlocked"])
        status, data = self.request("GET", "/api/titles", token=token)
        self.assertEqual(data["obtainedCount"], 0)

    def test_extra_stage_always_unlocked_and_clear_awards_points_and_title(self):
        name = "LiushuiExtra"
        token = self.register(name)
        learned = list(SKILL_ORDER[:10])
        equipped = ["yao_yan", "chuan_xi", "tu_ran_hao_qi", "po_jie"]
        team = [
            make_pet(
                "pet_{:04d}".format(index), "water", location="backpack",
                assembled=(index == 1), level=4, learned=learned, equipped=equipped,
            )
            for index in range(1, 7)
        ]
        self.set_team(name, team)
        game = self.application.games.get("liushui_zhishang")
        game._rng = FixedRng(0.99)

        # 外传独立于主线进度，初始即解锁；主线第二关仍锁定
        status, data = self.request("GET", "/api/liushui_zhishang/stages", token=token)
        self.assertEqual(status, 200, data)
        stages = {item["id"]: item for item in data["stages"]}
        self.assertTrue(stages["stage_extra_01"]["extra"])
        self.assertEqual(stages["stage_extra_01"]["extraLabel"], "外传一")
        self.assertTrue(stages["stage_extra_01"]["unlocked"])
        self.assertEqual(stages["stage_extra_01"]["status"], "available")
        self.assertFalse(stages["stage_02"]["unlocked"])
        self.assertEqual(data["progress"], {
            "clearedStages": [],
            "unlockedStages": ["stage_01", "stage_extra_01"],
        })

        status, data = self.request(
            "GET", "/api/liushui_zhishang/stage?stageId=stage_extra_01", token=token
        )
        self.assertEqual(status, 200, data)
        detail = data["stage"]
        self.assertEqual(detail["name"], "囧哥的幻境")
        self.assertTrue(detail["extra"])
        self.assertEqual(detail["choices"]["enter"]["next"], "battle")
        self.assertEqual(detail["choices"]["decline"]["next"], "return")
        boss_detail = detail["bosses"][0]
        self.assertEqual(boss_detail["name"], "可可的影子")
        self.assertEqual(boss_detail["elementLabel"], "可可系")
        self.assertEqual(boss_detail["passive"]["id"], "stage_floor_zero")

        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_extra_01",
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["stage"]["name"], "囧哥的幻境")
        battle = data["battle"]
        self.assertEqual(battle["boss"]["name"], "可可的影子")
        self.assertEqual(battle["boss"]["element"], "coco")
        self.assertEqual(battle["boss"]["hp"], 3000)
        self.assertEqual(battle["boss"]["maxHp"], 3000)
        self.assertEqual(battle["boss"]["passive"]["name"], "属性等级无法被减少到0以下")
        self.assertEqual(battle["playerEffects"], {
            "statusBlockTurns": 0, "damageHalfTurns": 0,
        })
        self.assertEqual(len(battle["team"]), 6)
        # 3000 体力用于验证难度；此处直接压低战斗内 BOSS 体力以覆盖通关奖励流程
        session = game._battles.get(name)
        self.assertIsNotNone(session)
        session["battle"].boss_state["hp"] = 50

        final = None
        for _ in range(180):
            snap = final["battle"] if final else data["battle"]
            if snap["finished"]:
                break
            if snap.get("awaitingSwitch"):
                replacement = next(
                    pet for pet in snap["team"]
                    if pet["hp"] > 0 and pet["id"] != snap["activePetId"]
                )
                body = {"action": "switch", "petId": replacement["id"]}
            else:
                active = next(
                    pet for pet in snap["team"] if pet["id"] == snap["activePetId"]
                )
                body = None
                for sid in ("yao_yan", "chuan_xi", "tu_ran_hao_qi", "po_jie"):
                    if active["pp"].get(sid, 0) > 0:
                        body = {"skill": sid}
                        break
                self.assertIsNotNone(body)
            status, final = self.request(
                "POST", "/api/liushui_zhishang/battle/action", body, token=token
            )
            self.assertEqual(status, 200, final)

        self.assertIsNotNone(final)
        self.assertTrue(final["battle"]["finished"])
        self.assertEqual(final["battle"]["winner"], "player")
        self.assertEqual(final["battle"]["boss"]["hp"], 0)
        self.assertTrue(final["stageCleared"])
        self.assertEqual(final["pointsReward"], 925655)
        self.assertEqual([title["id"] for title in final["unlockedTitles"]],
                         [TITLE_CHONG_PO_MENG_JING])
        self.assertEqual(final["unlockedTitles"][0]["name"], "冲破梦境")
        self.assertIn("冲破梦境", final["message"])
        self.assertIn("925655 积分", final["message"])
        self.assertEqual(final["user"]["totalPoints"], 925655)
        # 通关外传不会解锁主线第二关
        self.assertEqual(final["progress"], {
            "clearedStages": ["stage_extra_01"],
            "unlockedStages": ["stage_01", "stage_extra_01"],
        })

        status, data = self.request("GET", "/api/liushui_zhishang/stages", token=token)
        stages = {item["id"]: item for item in data["stages"]}
        self.assertTrue(stages["stage_extra_01"]["cleared"])
        self.assertFalse(stages["stage_02"]["unlocked"])
        self.assertTrue(stages["stage_01"]["unlocked"])

        status, data = self.request("GET", "/api/titles", token=token)
        self.assertEqual(status, 200, data)
        self.assertGreaterEqual(data["obtainedCount"], 1)
        self.assertIn(TITLE_CHONG_PO_MENG_JING, data["unlockedTitles"])
        by_id = {item["id"]: item for item in data["titles"]}
        self.assertTrue(by_id[TITLE_CHONG_PO_MENG_JING]["obtained"])
        self.assertEqual(by_id[TITLE_CHONG_PO_MENG_JING]["name"], "冲破梦境")

        with open(self.admin_file, "r", encoding="utf-8") as f:
            saved = json.load(f)
        user = next(u for u in saved["users"] if u["username"] == name)
        self.assertEqual(user["liushuiClearedStages"], ["stage_extra_01"])
        self.assertIn(TITLE_CHONG_PO_MENG_JING, user["unlockedTitles"])
        self.assertEqual(user["totalPoints"], 925655)

    def test_liushui_routes_require_current_version_and_valid_json(self):
        token = self.register("LiushuiD")
        status, data = self.request(
            "GET", "/api/liushui_zhishang/stages", token=token,
            version="LSL_V0.2.5", code="V025K7M2QX9RT4BZ",
        )
        self.assertEqual(status, 426)
        self.assertEqual(data["code"], "VERSION_OUTDATED")
        self.assertEqual(data["requiredVersion"], config.VERSION)

        req = urllib.request.Request(
            self.base + "/api/liushui_zhishang/battle/start",
            data=b"not-json", method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + token,
                "X-LSL-Version": config.VERSION,
                "X-LSL-Code": config.VERSION_CODE,
            },
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=8)
        self.assertEqual(ctx.exception.code, 400)
        payload = json.loads(ctx.exception.read().decode("utf-8"))
        self.assertEqual(payload["code"], "BAD_JSON")


if __name__ == "__main__":
    unittest.main()
