"""v0.4.0 新技能、BOSS 解锁条件与用户数据格式测试。"""

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.errors import ApiError, DataFileError
from app.games.liushui_zhishang import STAGES, defeated_boss_ids, mark_stage_cleared
from app.games.liushui_zhishang_battle import (
    BOSS_SKILL_KE_KE_NO_SILK,
    LiuShuiZhiShangBattle,
)
from app.games.market_engine import MarketEngine
from app.pets import make_pet
from app.skills import (
    DEFAULT_LEARNED_SKILLS,
    SKILL_BY_ID,
    SKILL_ORDER,
    UNLOCK_COST,
    effective_learned_skills,
    public_skill_states,
    skill_prerequisite,
    skill_required_boss,
    skill_unlocked_for_user,
)
from app.storage import AdminStore

NEW_SKILL_IDS = [
    "jin_yan",
    "bai_si_xian_jing",
    "jue_ming_shuang_si",
    "fa_qi_yue_fan",
    "pen_er_si_jiu_shi_guang",
    "zhou_chang_zhang_shi_shui",
    "duan_le_lian_xi",
    "ma_le_ba_zi",
]

OLD_PREFIX = list(SKILL_ORDER[:15])  # 到 gen_ni_mei_wan（含）为止的旧技能链
OLD_PREFIX_XIAO_NIU = list(SKILL_ORDER[:11])  # 到 xiao_niu（含）为止的旧技能链


class FakeRng:
    def __init__(self, value=0.99):
        self.value = value
        self.values = None

    def random(self):
        if self.values is not None:
            value = self.values.pop(0) if self.values else self.value
            return value
        return self.value


class SkillCatalogNewSkillTests(unittest.TestCase):
    def test_catalog_has_all_24_skills_and_new_metadata(self):
        self.assertEqual(len(SKILL_ORDER), 24)
        self.assertEqual(SKILL_ORDER[-8:], tuple(NEW_SKILL_IDS))
        expected = {
            "jin_yan": ("禁言", "status", None, 5, 0),
            "bai_si_xian_jing": ("白丝仙境", "status", None, 5, UNLOCK_COST),
            "jue_ming_shuang_si": ("绝命双丝", "status", None, 1, UNLOCK_COST),
            "fa_qi_yue_fan": ("发起约饭", "special", 2.0, 10, UNLOCK_COST),
            "pen_er_si_jiu_shi_guang": ("喷二四救世光", "special", 3.0, 5, UNLOCK_COST),
            "zhou_chang_zhang_shi_shui": ("周厂长是谁", "physical", 3.0, 10, 0),
            "duan_le_lian_xi": ("断了联系", "status", None, 10, UNLOCK_COST),
            "ma_le_ba_zi": ("马勒八字", "status", None, 5, UNLOCK_COST),
        }
        for skill_id, (name, kind, power, pp, cost) in expected.items():
            item = SKILL_BY_ID[skill_id]
            self.assertEqual((item["name"], item["type"], item["power"], item["pp"], item["cost"]),
                             (name, kind, power, pp, cost), skill_id)
        self.assertEqual(SKILL_BY_ID["ma_le_ba_zi"]["short"],
                         "属性 · 消除自身所有属性负等级")
        self.assertEqual(SKILL_BY_ID["ma_le_ba_zi"]["description"],
                         "消除自身所有属性负等级（不消除异常状态）。")
        self.assertEqual(SKILL_BY_ID["fa_qi_yue_fan"]["priority"], 1)
        self.assertEqual(skill_required_boss("jin_yan"), "xian_bei_guard")
        self.assertEqual(skill_required_boss("zhou_chang_zhang_shi_shui"), "zhou_chang_zhang")
        self.assertIsNone(skill_required_boss("bai_si_xian_jing"))

    def test_prerequisite_graph_branches_from_old_skill_chain(self):
        self.assertEqual(skill_prerequisite("tu_ran_hao_qi"), "bu_shui_la")
        self.assertEqual(skill_prerequisite("bai_si_xian_jing"), "gen_ni_mei_wan")
        self.assertEqual(skill_prerequisite("duan_le_lian_xi"), "gen_ni_mei_wan")
        self.assertEqual(skill_prerequisite("jue_ming_shuang_si"), "guai_dan_ke_ke_qiu")
        self.assertEqual(skill_prerequisite("fa_qi_yue_fan"), "xiao_niu")
        self.assertEqual(skill_prerequisite("ma_le_ba_zi"), "xiao_niu")
        self.assertEqual(skill_prerequisite("pen_er_si_jiu_shi_guang"), "jue_ming_shuang_si")
        self.assertIsNone(skill_prerequisite("jin_yan"))
        self.assertIsNone(skill_prerequisite("zhou_chang_zhang_shi_shui"))

    def test_effective_learned_skills_supports_branches(self):
        # 解锁「跟你没完」分支后，可同时学习白丝仙境与断了联系；
        # 未学习怪诞可可球时，绝命双丝及其后续喷二四救世光会被忽略。
        pet = make_pet(
            "pet_branch_a", "water",
            learned=OLD_PREFIX + ["bai_si_xian_jing", "duan_le_lian_xi",
                                  "jue_ming_shuang_si", "pen_er_si_jiu_shi_guang"],
        )
        learned = effective_learned_skills(pet)
        self.assertIn("bai_si_xian_jing", learned)
        self.assertIn("duan_le_lian_xi", learned)
        self.assertNotIn("jue_ming_shuang_si", learned)
        self.assertNotIn("pen_er_si_jiu_shi_guang", learned)

        # 解锁小牛分支后，可同时学习发起约饭与马勒八字。
        pet_xiao_niu = make_pet(
            "pet_branch_b", "fire",
            learned=OLD_PREFIX_XIAO_NIU + ["fa_qi_yue_fan", "ma_le_ba_zi", "bai_si_xian_jing"],
        )
        learned_xiao_niu = effective_learned_skills(pet_xiao_niu)
        self.assertIn("fa_qi_yue_fan", learned_xiao_niu)
        self.assertIn("ma_le_ba_zi", learned_xiao_niu)
        self.assertNotIn("bai_si_xian_jing", learned_xiao_niu)

        # 老数据缺少前置技能仍被清理，默认前 4 个始终保留。
        legacy = make_pet("pet_legacy", "grass", learned=list(DEFAULT_LEARNED_SKILLS) + ["yao_yan"])
        self.assertEqual(effective_learned_skills(legacy), list(DEFAULT_LEARNED_SKILLS))

    def test_boss_unlock_rules_and_public_states(self):
        fresh = {"username": "u", "totalPoints": 0, "liushuiClearedStages": []}
        self.assertFalse(skill_unlocked_for_user("jin_yan", fresh))
        self.assertFalse(skill_unlocked_for_user("zhou_chang_zhang_shi_shui", fresh))
        self.assertFalse(skill_unlocked_for_user("jin_yan", None))
        self.assertTrue(skill_unlocked_for_user("bai_si_xian_jing", fresh))

        cleared_stage_02 = {"liushuiClearedStages": ["stage_02"]}
        self.assertTrue(skill_unlocked_for_user("zhou_chang_zhang_shi_shui", cleared_stage_02))
        self.assertFalse(skill_unlocked_for_user("jin_yan", cleared_stage_02))

        defeated = {"liushuiDefeatedBosses": ["xian_bei_guard"]}
        self.assertTrue(skill_unlocked_for_user("jin_yan", defeated))

        states = {item["id"]: item for item in public_skill_states(
            DEFAULT_LEARNED_SKILLS, DEFAULT_LEARNED_SKILLS, user=fresh
        )}
        self.assertFalse(states["jin_yan"]["unlockable"])
        self.assertEqual(states["jin_yan"]["requiredBoss"], "xian_bei_guard")
        self.assertEqual(states["jin_yan"]["unlockHint"], "击败大专军士长解锁")
        self.assertEqual(states["jin_yan"]["cost"], 0)
        self.assertFalse(states["bai_si_xian_jing"]["unlockable"])
        self.assertEqual(states["bai_si_xian_jing"]["prerequisiteId"], "gen_ni_mei_wan")
        # 没有 user 上下文时不会误把 BOSS 技能判为可解锁
        unknown_states = {item["id"]: item for item in public_skill_states(
            DEFAULT_LEARNED_SKILLS, DEFAULT_LEARNED_SKILLS
        )}
        self.assertFalse(unknown_states["jin_yan"]["unlockable"])


class UserDataFormatTests(unittest.TestCase):
    def test_defeated_bosses_field_roundtrip_and_validation(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "admin.json")
            data = {"users": [{
                "username": "keeper", "password": "pass1234", "totalPoints": 0,
                "items": {},
                "liushuiClearedStages": ["stage_01", "stage_02"],
                "liushuiDefeatedBosses": ["leshan_ge", "zeng_yong", "zhou_chang_zhang"],
            }]}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            store = AdminStore(path)
            loaded = store.load()
            self.assertEqual(loaded["users"][0]["liushuiDefeatedBosses"],
                             ["leshan_ge", "zeng_yong", "zhou_chang_zhang"])
            store.save(loaded)
            self.assertEqual(store.load(), loaded)

            for bad in ("not-a-list", [1], [""], ["zeng_yong", "zeng_yong"]):
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({"users": [{
                        "username": "bad", "password": "pass1234", "totalPoints": 0,
                        "liushuiDefeatedBosses": bad,
                    }]}, f, ensure_ascii=False)
                with self.assertRaises(DataFileError):
                    AdminStore(path).load()

    def test_mark_stage_cleared_records_bosses_and_legacy_fallback(self):
        user = {"liushuiClearedStages": ["stage_01"]}
        self.assertEqual(defeated_boss_ids(user), ["leshan_ge"])
        mark_stage_cleared(user, "stage_02")
        self.assertEqual(user["liushuiClearedStages"], ["stage_01", "stage_02"])
        self.assertEqual(user["liushuiDefeatedBosses"],
                         ["leshan_ge", "zeng_yong", "zhou_chang_zhang"])
        mark_stage_cleared(user, "stage_extra_01")
        self.assertEqual(user["liushuiDefeatedBosses"],
                         ["leshan_ge", "zeng_yong", "zhou_chang_zhang", "ke_ke_ying_zi"])


class MarketNewSkillTests(unittest.TestCase):
    def start_battle(self, alice_skills=None, bob_skills=None, rng=None):
        alice = alice_skills or ["ai_dui_le"]
        bob = bob_skills or ["ai_dui_le"]
        engine = MarketEngine(
            rng=rng or FakeRng(),
            skills_for=lambda name: alice if name == "Alice" else bob,
        )
        engine.enter("Alice", 1000.0)
        engine.enter("Bob", 1000.0)
        engine.set_ready("Alice", True, 1000.0)
        snap = engine.set_ready("Bob", True, 1000.0)
        self.assertEqual(snap["market"]["phase"], "battle")
        return engine

    @staticmethod
    def match_of(snap):
        return snap["market"]["match"]

    def test_jin_yan_bai_si_ma_le_ba_zi(self):
        engine = self.start_battle(["jin_yan", "bai_si_xian_jing", "ma_le_ba_zi"])
        engine._match["stats"]["Bob"]["stages"]["atk"] = 2
        snap = engine.act("Alice", "jin_yan", 1001.0)
        bob = self.match_of(snap)["stats"]["Bob"]
        self.assertTrue(all(value == 0 for value in bob["stages"].values()))
        engine.act("Bob", "ai_dui_le", 1002.0)
        snap = engine.act("Alice", "bai_si_xian_jing", 1003.0)
        alice = self.match_of(snap)["stats"]["Alice"]
        self.assertEqual(alice["stages"], {"atk": 1, "def": 1, "spa": 1, "spd": 1, "spe": 1})
        self.assertEqual((alice["atk"], alice["def"], alice["spa"], alice["spd"], alice["spe"]),
                         (96, 96, 120, 108, 120))
        # 马勒八字：只消除自身负等级，保留正等级、对方能力等级与异常状态
        engine.act("Bob", "ai_dui_le", 1004.0)
        alice_stages = self.match_of(engine.state("Alice", 1004.0))["stats"]["Alice"]["stages"]
        self.assertEqual(alice_stages["def"], 1)
        engine._match["stats"]["Alice"]["stages"] = {
            "atk": -2, "def": 1, "spa": -1, "spd": 0, "spe": 2,
        }
        engine._match["stats"]["Alice"]["effects"]["physicalHalfTurns"] = 2
        engine._match["stats"]["Bob"]["stages"] = {
            "atk": 2, "def": 1, "spa": 0, "spd": -1, "spe": 3,
        }
        snap = engine.act("Alice", "ma_le_ba_zi", 1005.0)
        m = self.match_of(snap)
        alice = m["stats"]["Alice"]
        self.assertEqual(alice["stages"], {"atk": 0, "def": 1, "spa": 0, "spd": 0, "spe": 2})
        self.assertEqual(alice["effects"]["physicalHalfTurns"], 2)
        self.assertEqual(m["stats"]["Bob"]["stages"],
                         {"atk": 2, "def": 1, "spa": 0, "spd": -1, "spe": 3})
        self.assertIn("消除了自身所有属性负等级", m["log"][-1]["text"])
        # Bob 速度等级 +3，下一回合仍由 Bob 先手
        engine.act("Bob", "ai_dui_le", 1006.0)
        engine.act("Bob", "ai_dui_le", 1007.0)
        snap = engine.act("Alice", "ma_le_ba_zi", 1008.0)
        self.assertIn("自身没有属性负等级", self.match_of(snap)["log"][-1]["text"])

    def test_jue_ming_shuang_si_instant_kill_boundary(self):
        engine = self.start_battle(["jue_ming_shuang_si"], rng=FakeRng(0.005))
        snap = engine.act("Alice", "jue_ming_shuang_si", 1001.0)
        m = self.match_of(snap)
        self.assertEqual(m["phase"], "finished")
        self.assertEqual(m["winner"], "Alice")
        self.assertEqual(m["stats"]["Bob"]["hp"], 0)

        engine = self.start_battle(["jue_ming_shuang_si"], rng=FakeRng(0.01))
        snap = engine.act("Alice", "jue_ming_shuang_si", 1001.0)
        m = self.match_of(snap)
        self.assertEqual(m["phase"], "battle")
        self.assertEqual(m["stats"]["Bob"]["hp"], 500)

    def test_zhou_recoil_duan_heal_and_pen_block(self):
        engine = self.start_battle(
            ["zhou_chang_zhang_shi_shui", "duan_le_lian_xi", "pen_er_si_jiu_shi_guang",
             "bu_shui_la"],
            ["ai_dui_le", "bu_shui_la"],
        )
        snap = engine.act("Alice", "zhou_chang_zhang_shi_shui", 1001.0)
        m = self.match_of(snap)
        # 3.0 * 80 - 80 = 160；反伤 160 // 4 = 40
        self.assertEqual(m["stats"]["Bob"]["hp"], 500 - 160)
        self.assertEqual(m["stats"]["Alice"]["hp"], 500 - 40)
        engine.act("Bob", "ai_dui_le", 1002.0)
        snap = engine.act("Alice", "duan_le_lian_xi", 1003.0)
        # Alice 460 - 48 = 412，已损失 88，回复 88 // 3 = 29
        self.assertEqual(self.match_of(snap)["stats"]["Alice"]["hp"], 441)
        engine.act("Bob", "ai_dui_le", 1004.0)
        snap = engine.act("Alice", "pen_er_si_jiu_shi_guang", 1005.0)
        m = self.match_of(snap)
        # 3.0 * 100 - 90 = 210；Bob 剩余 130；封锁 3 回合
        self.assertEqual(m["stats"]["Bob"]["hp"], 130)
        self.assertEqual(m["stats"]["Bob"]["effects"]["buffBlockTurns"], 3)
        snap = engine.act("Bob", "bu_shui_la", 1006.0)
        bob = self.match_of(snap)["stats"]["Bob"]
        self.assertEqual(bob["stages"]["def"], 0)
        self.assertEqual(bob["stages"]["spd"], 0)
        self.assertIn("无法进一步提升能力等级", self.match_of(snap)["log"][-1]["text"])
        # 第 6 回合封锁到期，Bob 可以再次强化
        engine.act("Alice", "bu_shui_la", 1007.0)
        engine.act("Bob", "bu_shui_la", 1008.0)
        engine.act("Alice", "bu_shui_la", 1009.0)
        engine.act("Bob", "bu_shui_la", 1010.0)
        engine.act("Alice", "bu_shui_la", 1011.0)
        snap = engine.act("Bob", "bu_shui_la", 1012.0)
        bob = self.match_of(snap)["stats"]["Bob"]
        self.assertEqual(bob["stages"]["def"], 1)
        self.assertEqual(bob["stages"]["spd"], 1)

    def test_fa_qi_yue_fan_damage_and_priority_metadata(self):
        self.assertEqual(SKILL_BY_ID["fa_qi_yue_fan"]["priority"], 1)
        engine = self.start_battle(["fa_qi_yue_fan"])
        snap = engine.act("Alice", "fa_qi_yue_fan", 1001.0)
        # 2.0 * 100 - 90 = 110
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 500 - 110)

    def test_zhou_recoil_self_ko_does_not_give_substitute_extra_turn(self):
        def pets_for(name):
            if name == "Alice":
                return [
                    {"id": "a1", "name": "A1", "element": "water", "level": 4,
                     "skills": ["zhou_chang_zhang_shi_shui"], "assembled": True},
                    {"id": "a2", "name": "A2", "element": "water", "level": 4,
                     "skills": ["ai_dui_le"], "assembled": False},
                ]
            return [{"id": "b1", "name": "B1", "element": "water", "level": 4,
                     "skills": ["ai_dui_le"], "assembled": True}]

        engine = MarketEngine(rng=FakeRng(0.99), pets_for=pets_for)
        engine.enter("Alice", 1000.0)
        engine.enter("Bob", 1000.0)
        engine.set_ready("Alice", True, 1000.0)
        snap = engine.set_ready("Bob", True, 1000.0)
        match = self.match_of(snap)
        self.assertEqual(match["turn"], "Alice")
        engine._match["stats"]["Alice"]["hp"] = 30
        engine._match["stats"]["Bob"]["hp"] = 500
        snap = engine.act("Alice", "zhou_chang_zhang_shi_shui", 1001.0)
        match = self.match_of(snap)
        self.assertEqual(match["phase"], "battle")
        self.assertEqual(match["stats"]["Alice"]["hp"], 0)
        self.assertEqual(match["awaitingSwitch"], ["Alice"])
        # Alice 行动权已消耗，替补登场后应由尚未行动的 Bob 出手。
        snap = engine.switch_pet("Alice", "a2", 1002.0)
        match = self.match_of(snap)
        self.assertEqual(match["activePet"]["Alice"], "a2")
        self.assertEqual(match["turn"], "Bob")
        self.assertEqual(match["round"], 1)


class LiuShuiBattleNewSkillTests(unittest.TestCase):
    def make_team(self, skills, count=1, level=4, element="water"):
        return [{
            "id": "pet_{:04d}".format(index),
            "name": "{}囧哥".format(element),
            "element": element,
            "level": level,
            "skills": list(skills),
        } for index in range(1, count + 1)]

    def test_priority_skill_acts_before_faster_boss(self):
        boss = STAGES[0]["bosses"][0]
        battle = LiuShuiZhiShangBattle(
            boss, self.make_team(["fa_qi_yue_fan"]),
            rng=FakeRng(0.99), crit_enabled=False,
        )
        battle.boss_state["stats"]["spe"] = 10000
        snap = battle.player_use_skill("fa_qi_yue_fan")
        actors = [frame["actor"] for frame in snap["timeline"] if frame["action"] in ("skill", "mimic")]
        self.assertEqual(actors[0], "player")
        self.assertEqual(snap["boss"]["hp"], 1800 - 110)

    def test_new_status_and_attack_effects(self):
        boss = STAGES[-1]["bosses"][0]
        battle = LiuShuiZhiShangBattle(
            boss,
            self.make_team(["jin_yan", "bai_si_xian_jing", "jue_ming_shuang_si",
                            "pen_er_si_jiu_shi_guang", "zhou_chang_zhang_shi_shui",
                            "duan_le_lian_xi", "ma_le_ba_zi"]),
            rng=FakeRng(0.99), crit_enabled=False,
        )
        pet = battle.active_pet
        battle.boss_state["stages"] = {key: 2 for key in ("atk", "def", "spa", "spd", "spe")}
        battle._apply_player_action(pet, "jin_yan")
        self.assertTrue(all(value == 0 for value in battle.boss_state["stages"].values()))

        battle._apply_player_action(pet, "bai_si_xian_jing")
        self.assertEqual(pet["stages"], {"atk": 1, "def": 1, "spa": 1, "spd": 1, "spe": 1})

        battle._apply_player_action(pet, "pen_er_si_jiu_shi_guang")
        self.assertEqual(battle.snapshot()["bossEffects"]["buffBlockTurns"], 3)
        before = dict(battle.boss_state["stages"])
        battle._apply_boss_skill(BOSS_SKILL_KE_KE_NO_SILK, pet)
        self.assertEqual(battle.boss_state["stages"], before)
        self.assertTrue(any("无法提升能力等级" in item["text"] for item in battle.log))
        battle.round += 3
        battle._apply_boss_skill(BOSS_SKILL_KE_KE_NO_SILK, pet)
        self.assertEqual(battle.boss_state["stages"]["atk"], before["atk"] + 1)
        self.assertEqual(battle.snapshot()["bossEffects"]["buffBlockTurns"], 0)

        # 周厂长是谁：清空临时能力等级后，3.0*80 - 95 = 145，反伤 145//4 = 36
        pet["stages"] = {key: 0 for key in ("atk", "def", "spa", "spd", "spe")}
        battle.boss_state["stages"] = {key: 0 for key in ("atk", "def", "spa", "spd", "spe")}
        pet["hp"] = 500
        boss_hp = battle.boss_state["hp"]
        battle._apply_player_action(pet, "zhou_chang_zhang_shi_shui")
        self.assertEqual(battle.boss_state["hp"], boss_hp - 145)
        self.assertEqual(pet["hp"], 500 - 36)

        # 断了联系：损失 464 的 1/3 -> 回复 154
        pet["hp"] = 36
        battle._apply_player_action(pet, "duan_le_lian_xi")
        self.assertEqual(pet["hp"], 36 + (500 - 36) // 3)

        # 马勒八字：消除自身属性负等级，保留正等级与持续效果，不改变 BOSS 能力等级
        plain_boss = STAGES[0]["bosses"][0]
        plain = LiuShuiZhiShangBattle(
            plain_boss, self.make_team(["ma_le_ba_zi"]),
            rng=FakeRng(0.99), crit_enabled=False,
        )
        plain_pet = plain.active_pet
        plain_pet["stages"] = {"atk": -2, "def": 1, "spa": -1, "spd": 0, "spe": 2}
        plain_pet["effects"]["physicalHalfTurns"] = 3
        plain.boss_state["stages"] = {"atk": 2, "def": -1, "spa": 0, "spd": 1, "spe": -2}
        plain._apply_player_action(plain_pet, "ma_le_ba_zi")
        self.assertEqual(plain_pet["stages"],
                         {"atk": 0, "def": 1, "spa": 0, "spd": 0, "spe": 2})
        self.assertEqual(plain_pet["effects"]["physicalHalfTurns"], 3)
        self.assertEqual(plain.boss_state["stages"],
                         {"atk": 2, "def": -1, "spa": 0, "spd": 1, "spe": -2})
        self.assertTrue(any("消除了自身所有属性负等级" in item["text"] for item in plain.log))
        plain.log.clear()
        plain._apply_player_action(plain_pet, "ma_le_ba_zi")
        self.assertTrue(any("自身没有属性负等级" in item["text"] for item in plain.log))

        # 绝命双丝 1% 秒杀边界
        killer = LiuShuiZhiShangBattle(
            boss, self.make_team(["jue_ming_shuang_si"]),
            rng=FakeRng(0.005), crit_enabled=False,
        )
        killer._apply_player_action(killer.active_pet, "jue_ming_shuang_si")
        self.assertEqual(killer.boss_state["hp"], 0)
        miss = LiuShuiZhiShangBattle(
            boss, self.make_team(["jue_ming_shuang_si"]),
            rng=FakeRng(0.01), crit_enabled=False,
        )
        miss._apply_player_action(miss.active_pet, "jue_ming_shuang_si")
        self.assertEqual(miss.boss_state["hp"], 3000)

    def test_boss_mimic_covers_new_skills(self):
        boss = STAGES[2]["bosses"][0]  # 老师傅我爱我家（有【有！】）
        battle = LiuShuiZhiShangBattle(
            boss,
            self.make_team(["bai_si_xian_jing", "jin_yan", "jue_ming_shuang_si",
                            "duan_le_lian_xi", "ma_le_ba_zi"]),
            rng=FakeRng(0.99), crit_enabled=False,
        )
        pet = battle.active_pet
        pet["stages"] = {key: 2 for key in ("atk", "def", "spa", "spd", "spe")}
        battle.boss_state["stages"] = {"atk": 0, "def": 0, "spa": 0, "spd": 0, "spe": 0}
        battle._apply_boss_mimic("jin_yan", pet)
        self.assertTrue(all(value == 0 for value in pet["stages"].values()))
        battle._apply_boss_mimic("bai_si_xian_jing", pet)
        self.assertTrue(all(value == 1 for value in battle.boss_state["stages"].values()))
        pet["stages"] = {"atk": -1, "def": 0, "spa": 1, "spd": 0, "spe": 0}
        battle.boss_state["stages"] = {"atk": -2, "def": 1, "spa": -1, "spd": 0, "spe": 2}
        battle._apply_boss_mimic("ma_le_ba_zi", pet)
        self.assertEqual(battle.boss_state["stages"],
                         {"atk": 0, "def": 1, "spa": 0, "spd": 0, "spe": 2})
        self.assertEqual(pet["stages"], {"atk": -1, "def": 0, "spa": 1, "spd": 0, "spe": 0})
        battle.boss_state["hp"] = 1000
        battle._apply_boss_mimic("duan_le_lian_xi", pet)
        self.assertGreater(battle.boss_state["hp"], 1000)
        pet["hp"] = 500
        battle.rng = FakeRng(0.005)
        battle._apply_boss_mimic("jue_ming_shuang_si", pet)
        self.assertEqual(pet["hp"], 0)

        # 【有！】模仿【喷二四救世光】：除伤害外也封锁玩家接下来 3 回合的强化。
        pen_battle = LiuShuiZhiShangBattle(
            boss, self.make_team(["bu_shui_la", "pen_er_si_jiu_shi_guang"]),
            rng=FakeRng(0.99), crit_enabled=False,
        )
        pen_pet = pen_battle.active_pet
        pen_battle._apply_boss_mimic("pen_er_si_jiu_shi_guang", pen_pet)
        self.assertLess(pen_pet["hp"], 500)
        pen_battle.round += 1
        pen_battle._apply_player_action(pen_pet, "bu_shui_la")
        self.assertEqual(pen_pet["stages"],
                         {"atk": 0, "def": 0, "spa": 0, "spd": 0, "spe": 0})
        self.assertTrue(any("无法提升属性等级" in item["text"] for item in pen_battle.log))
        pen_battle.round += 2
        pen_battle._apply_player_action(pen_pet, "bu_shui_la")
        self.assertEqual(pen_pet["stages"]["def"], 0)
        pen_battle.round += 1
        pen_battle._apply_player_action(pen_pet, "bu_shui_la")
        self.assertEqual(pen_pet["stages"]["def"], 1)
        self.assertEqual(pen_pet["stages"]["spd"], 1)


if __name__ == "__main__":
    unittest.main()
