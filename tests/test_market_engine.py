"""八圣农贸市场大战 —— 规则引擎单元测试（纯 Python，不启动 HTTP）。

v0.2.3：六项属性、能力等级、10% 致命一击（×1.8）、PP 次数与 24 个技能。
运行方式：
    cd /root/game
    python3 -m unittest discover -s tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.errors import ApiError
from app.games.market_engine import (
    MarketEngine,
    TURN_SECONDS,
    STALE_SECONDS,
    WIN_POINTS,
    BASE_HP,
    BASE_ATK,
    BASE_DEF,
    BASE_SPA,
    BASE_SPD,
    BASE_SPE,
    effective_stat,
)


class FakeRng:
    """可控随机源：random 按序列循环取值，choice 默认返回序列第一个。"""

    def __init__(self, random_values=None, choice_value=None):
        self.random_values = list(random_values) if random_values else [0.5]
        self.random_index = 0
        self.choice_value = choice_value

    def random(self):
        value = self.random_values[min(self.random_index, len(self.random_values) - 1)]
        self.random_index += 1
        return value

    def choice(self, seq):
        if self.choice_value is not None:
            return self.choice_value
        return seq[0]


class MarketEngineTests(unittest.TestCase):
    def make_engine(self, random_values=None, skills_for=None, choice_value=None):
        awards = []
        rng = FakeRng(random_values=random_values, choice_value=choice_value)
        engine = MarketEngine(award_points=lambda u, a: (awards.append((u, a)) or a),
                              rng=rng, skills_for=skills_for)
        return engine, awards

    def start_battle(self, random_values=None, skills_for=None, choice_value=None,
                     alice_skills=None, bob_skills=None):
        if skills_for is None and (alice_skills is not None or bob_skills is not None):
            alice = alice_skills or ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la"]
            bob = bob_skills or ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la"]
            skills_for = lambda name: alice if name == "Alice" else bob
        engine, awards = self.make_engine(random_values=random_values, skills_for=skills_for,
                                          choice_value=choice_value)
        engine.enter("Alice", 1000.0)
        engine.enter("Bob", 1000.0)
        engine.set_ready("Alice", True, 1000.0)
        snap = engine.set_ready("Bob", True, 1000.0)
        self.assertEqual(snap["market"]["phase"], "battle")
        return engine, awards, snap

    @staticmethod
    def match_of(snap):
        return snap["market"]["match"]

    # ---------- 基础数值 / 等级 ----------
    def test_effective_stat_stages_and_clamp(self):
        self.assertEqual(effective_stat("atk", 0), 80)
        self.assertEqual(effective_stat("atk", 1), 96)
        self.assertEqual(effective_stat("atk", 2), 112)
        self.assertEqual(effective_stat("atk", 3), 128)
        self.assertEqual(effective_stat("atk", 4), 144)
        self.assertEqual(effective_stat("atk", 5), 160)
        self.assertEqual(effective_stat("atk", 6), 176)
        self.assertEqual(effective_stat("atk", 7), 176)   # 最高 +6
        self.assertEqual(effective_stat("atk", -1), 64)
        self.assertEqual(effective_stat("spa", 1), 120)
        self.assertEqual(effective_stat("spd", 1), 108)
        self.assertEqual(effective_stat("spe", 2), 140)
        self.assertEqual(effective_stat("atk", -6), 1)    # 不低于 1

    def test_initial_six_stats_and_default_pp(self):
        _, _, snap = self.start_battle()
        m = self.match_of(snap)
        stat = m["stats"]["Alice"]
        self.assertEqual((stat["hp"], stat["maxHp"]), (BASE_HP, BASE_HP))
        self.assertEqual(
            (stat["atk"], stat["def"], stat["spa"], stat["spd"], stat["spe"]),
            (BASE_ATK, BASE_DEF, BASE_SPA, BASE_SPD, BASE_SPE),
        )
        self.assertEqual(stat["pp"], {"ai_dui_le": 40, "po_jie": 15, "pao_bu": 30, "bu_shui_la": 20})
        self.assertEqual(stat["stages"], {"atk": 0, "def": 0, "spa": 0, "spd": 0, "spe": 0})
        self.assertEqual(m["turn"], "Alice")

    def test_power_coefficients_damage_table(self):
        # 不强化时按当前技能表威力系数计算的伤害
        cases = [
            ("ai_dui_le", 48),
            ("pao_bu", 70),
            ("tu_ran_hao_qi", 56),
            ("mo_hei", 60),
            ("yao_yan", 100),
            ("chuan_xi", 100),
            ("jian_mao", 152),
            ("ni_feng_niao", 170),
            ("gen_ni_mei_wan", 200),
            ("guai_dan_ke_ke_qiu", 260),
        ]
        for skill_id, expected_damage in cases:
            engine, _, _ = self.start_battle(alice_skills=[skill_id])
            snap = engine.act("Alice", skill_id, 1001.0)
            self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 500 - expected_damage, skill_id)

    # ---------- 进入 / 满员 / 准备 ----------
    def test_capacity_and_full_message(self):
        engine, _ = self.make_engine()
        engine.enter("Alice", 1000.0)
        engine.enter("Bob", 1000.0)
        with self.assertRaises(ApiError) as ctx:
            engine.enter("Carol", 1000.0)
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(ctx.exception.code, "MARKET_FULL")
        self.assertEqual(ctx.exception.message, "人满了，你只能看着")
        spectator = engine.state("Carol", 1000.0)
        self.assertFalse(spectator["inMarket"])
        self.assertTrue(spectator["market"]["isFull"])

    def test_both_ready_required_to_start(self):
        engine, _ = self.make_engine()
        engine.enter("Alice", 1000.0)
        engine.enter("Bob", 1000.0)
        snap = engine.set_ready("Alice", True, 1000.0)
        self.assertEqual(snap["market"]["phase"], "waiting")
        snap = engine.set_ready("Bob", True, 1000.0)
        self.assertEqual(snap["market"]["phase"], "battle")
        self.assertIsNotNone(snap["market"]["match"])

    # ---------- 伤害公式与能力等级 ----------
    def test_physical_and_special_damage_formulas(self):
        engine, _, _ = self.start_battle(alice_skills=["tu_ran_hao_qi"])
        snap = engine.act("Alice", "tu_ran_hao_qi", 1001.0)
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 500 - 56)
        snap = engine.act("Bob", "ai_dui_le", 1002.0)
        # Bob 物攻 1.6 * 80 - 80 = 48
        self.assertEqual(self.match_of(snap)["stats"]["Alice"]["hp"], 500 - 48)
        engine, _, _ = self.start_battle(alice_skills=["yao_yan"])
        snap = engine.act("Alice", "yao_yan", 1001.0)
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 500 - 100)
        engine, _, _ = self.start_battle(alice_skills=["pao_bu"])
        snap = engine.act("Alice", "pao_bu", 1001.0)
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 500 - 70)

    def test_stage_buffs_and_debuffs_affect_stats(self):
        engine, _, _ = self.start_battle()
        snap = engine.act("Alice", "bu_shui_la", 1001.0)
        stat = self.match_of(snap)["stats"]["Alice"]
        self.assertEqual((stat["stages"]["def"], stat["stages"]["spd"]), (1, 1))
        self.assertEqual((stat["def"], stat["spd"]), (96, 108))
        snap = engine.act("Bob", "po_jie", 1002.0)
        stat = self.match_of(snap)["stats"]["Alice"]
        self.assertEqual((stat["stages"]["def"], stat["stages"]["spd"]), (0, 0))
        self.assertEqual((stat["def"], stat["spd"]), (80, 90))
        engine, _, _ = self.start_battle(alice_skills=["ji_ta_tan_chang"])
        snap = engine.act("Alice", "ji_ta_tan_chang", 1001.0)
        stat = self.match_of(snap)["stats"]["Alice"]
        self.assertEqual((stat["stages"]["def"], stat["stages"]["spd"], stat["stages"]["spe"]), (2, 2, 2))
        self.assertEqual((stat["def"], stat["spd"], stat["spe"]), (112, 126, 140))

    def test_damage_uses_modified_stats(self):
        engine, _, _ = self.start_battle(alice_skills=["po_jie", "pao_bu"])
        snap = engine.act("Alice", "po_jie", 1001.0)
        bob = self.match_of(snap)["stats"]["Bob"]
        self.assertEqual((bob["def"], bob["spd"]), (64, 72))
        snap = engine.act("Bob", "ai_dui_le", 1002.0)
        self.assertEqual(self.match_of(snap)["stats"]["Alice"]["hp"], 500 - 48)
        snap = engine.act("Alice", "pao_bu", 1003.0)
        # 1.6 * 100 - 72 = 88
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 500 - 88)

    # ---------- 速度 ----------
    def test_speed_decides_turn_order_each_round(self):
        engine, _, snap = self.start_battle(alice_skills=["ji_ta_tan_chang", "ai_dui_le"])
        self.assertEqual(self.match_of(snap)["turn"], "Alice")
        engine.act("Alice", "ji_ta_tan_chang", 1001.0)
        snap = engine.act("Bob", "ai_dui_le", 1002.0)
        m = self.match_of(snap)
        self.assertEqual(m["round"], 2)
        self.assertEqual(m["turn"], "Alice")
        engine._match["stats"]["Bob"]["stages"]["spe"] = 3
        engine._match["stats"]["Alice"]["stages"]["spe"] = 0
        self.assertEqual(engine._first_actor(engine._match), "Bob")

    # ---------- 致命一击 ----------
    def test_critical_chance_boundary_and_multiplier(self):
        engine, _, _ = self.start_battle(random_values=[0.10], alice_skills=["yao_yan"])
        snap = engine.act("Alice", "yao_yan", 1001.0)
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 500 - 100)
        self.assertNotIn("致命一击", self.match_of(snap)["log"][-1]["text"])
        engine, _, _ = self.start_battle(random_values=[0.0999], alice_skills=["yao_yan"])
        snap = engine.act("Alice", "yao_yan", 1001.0)
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 500 - 180)
        self.assertIn("致命一击", self.match_of(snap)["log"][-1]["text"])

    def test_guaranteed_crit_from_ca_han_lasts_two_rounds(self):
        engine, _, _ = self.start_battle(
            random_values=[0.99],
            alice_skills=["ca_han", "yao_yan"],
            bob_skills=["ca_han", "ai_dui_le"],
        )
        now = 1001.0
        engine.act("Alice", "ca_han", now); now += 1
        snap = engine.act("Bob", "ai_dui_le", now); now += 1
        self.assertEqual(self.match_of(snap)["round"], 2)
        snap = engine.act("Alice", "yao_yan", now); now += 1
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 500 - 180)
        self.assertIn("致命一击", self.match_of(snap)["log"][-1]["text"])
        snap = engine.act("Bob", "ai_dui_le", now); now += 1
        # 第 3 回合仍然必定暴击：100 * 1.8 = 180，Bob 剩 140
        snap = engine.act("Alice", "yao_yan", now); now += 1
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 140)
        self.assertIn("致命一击", self.match_of(snap)["log"][-1]["text"])
        snap = engine.act("Bob", "ai_dui_le", now); now += 1
        # 第 4 回合已过期，普通伤害 100，Bob 剩 40
        snap = engine.act("Alice", "yao_yan", now); now += 1
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 40)
        self.assertIn("100 点伤害", self.match_of(snap)["log"][-1]["text"])
        self.assertNotIn("致命一击", self.match_of(snap)["log"][-1]["text"])
        snap = engine.act("Bob", "ai_dui_le", now); now += 1
        snap = engine.act("Alice", "yao_yan", now); now += 1
        m = self.match_of(snap)
        self.assertEqual(m["phase"], "finished")
        self.assertEqual(m["winner"], "Alice")
        self.assertIn("100 点伤害", m["log"][-2]["text"])
        self.assertNotIn("致命一击", m["log"][-2]["text"])

    def test_guaranteed_crit_expires_after_two_rounds(self):
        engine, _, _ = self.start_battle(
            random_values=[0.99],
            alice_skills=["ca_han", "ai_dui_le"],
            bob_skills=["ai_dui_le"],
        )
        now = 1001.0
        engine.act("Alice", "ca_han", now); now += 1
        engine.act("Bob", "ai_dui_le", now); now += 1
        self.assertTrue(self.match_of(engine.state("Alice", now))["stats"]["Alice"]["effects"]["guaranteedCrit"])
        engine.act("Alice", "ai_dui_le", now); now += 1
        engine.act("Bob", "ai_dui_le", now); now += 1
        engine.act("Alice", "ai_dui_le", now); now += 1
        engine.act("Bob", "ai_dui_le", now); now += 1
        engine.act("Alice", "ai_dui_le", now); now += 1
        engine.act("Bob", "ai_dui_le", now); now += 1
        snap = engine.state("Alice", now)
        self.assertFalse(self.match_of(snap)["stats"]["Alice"]["effects"]["guaranteedCrit"])

    # ---------- 技能效果 ----------
    def test_heal_skills_mo_hei_and_cocoa(self):
        engine, _, _ = self.start_battle(alice_skills=["mo_hei"])
        engine._match["stats"]["Alice"]["hp"] = 300
        snap = engine.act("Alice", "mo_hei", 1001.0)
        # 特攻 1.5 * 100 - 90 = 60，回复一半 = 30
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 440)
        self.assertEqual(self.match_of(snap)["stats"]["Alice"]["hp"], 330)
        engine, _, _ = self.start_battle(alice_skills=["guai_dan_ke_ke_qiu"])
        engine._match["stats"]["Alice"]["hp"] = 200
        snap = engine.act("Alice", "guai_dan_ke_ke_qiu", 1001.0)
        # 特攻 3.5 * 100 - 90 = 260，回复 1/8 = 32
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 240)
        self.assertEqual(self.match_of(snap)["stats"]["Alice"]["hp"], 232)

    def test_pao_bu_and_jian_mao_chance_effects(self):
        engine, _, _ = self.start_battle(random_values=[0.5, 0.1499], alice_skills=["pao_bu"])
        snap = engine.act("Alice", "pao_bu", 1001.0)
        bob = self.match_of(snap)["stats"]["Bob"]
        self.assertEqual(bob["stages"]["spa"], -1)
        self.assertEqual(bob["spa"], 80)
        engine, _, _ = self.start_battle(random_values=[0.5, 0.15], alice_skills=["pao_bu"])
        snap = engine.act("Alice", "pao_bu", 1001.0)
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["stages"]["spa"], 0)
        engine, _, _ = self.start_battle(random_values=[0.5, 0.0999], alice_skills=["jian_mao"])
        snap = engine.act("Alice", "jian_mao", 1001.0)
        bob = self.match_of(snap)["stats"]["Bob"]
        self.assertEqual(bob["stages"]["def"], -1)
        self.assertEqual(bob["def"], 64)
        self.assertEqual(bob["hp"], 500 - 152)
        engine, _, _ = self.start_battle(random_values=[0.5, 0.10], alice_skills=["jian_mao"])
        snap = engine.act("Alice", "jian_mao", 1001.0)
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["stages"]["def"], 0)

    def test_xiao_niu_halves_physical_not_special_damage(self):
        engine, _, _ = self.start_battle(
            alice_skills=["xiao_niu", "ca_han"],
            bob_skills=["tu_ran_hao_qi", "yao_yan"],
        )
        now = 1001.0
        engine.act("Alice", "xiao_niu", now); now += 1
        snap = engine.act("Bob", "tu_ran_hao_qi", now); now += 1
        # 物理：1.7 * 80 - 80 = 56，减半为 28
        self.assertEqual(self.match_of(snap)["stats"]["Alice"]["hp"], 500 - 28)
        self.assertIn("物理伤害减半", self.match_of(snap)["log"][-1]["text"])
        self.assertEqual(self.match_of(snap)["stats"]["Alice"]["effects"]["physicalHalfTurns"], 4)
        # 下一回合特攻不受小牛影响：1.9 * 100 - 90 = 100
        engine.act("Alice", "ca_han", now); now += 1
        snap = engine.act("Bob", "yao_yan", now); now += 1
        self.assertEqual(self.match_of(snap)["stats"]["Alice"]["hp"], 500 - 28 - 100)
        self.assertTrue(any("物理伤害减半" in item["text"] for item in self.match_of(snap)["log"]))
        self.assertNotIn("特攻伤害减半", self.match_of(snap)["log"][-1]["text"])

    def test_special_damage_half_effects_and_expiry(self):
        engine, _, _ = self.start_battle(
            alice_skills=["tian_yuan_cui_ji_bao", "bu_shui_la"],
            bob_skills=["yao_yan"],
        )
        now = 1001.0
        engine.act("Alice", "tian_yuan_cui_ji_bao", now); now += 1
        snap = engine.act("Bob", "yao_yan", now); now += 1
        self.assertEqual(self.match_of(snap)["stats"]["Alice"]["hp"], 500 - 50)
        self.assertIn("特攻伤害减半", self.match_of(snap)["log"][-1]["text"])
        engine, _, _ = self.start_battle(alice_skills=["tian_yuan_cui_ji_bao", "ca_han"], bob_skills=["yao_yan"])
        now = 1001.0
        engine.act("Alice", "tian_yuan_cui_ji_bao", now); now += 1
        engine.act("Bob", "yao_yan", now); now += 1
        for _ in range(4):
            engine.act("Alice", "ca_han", now); now += 1
            snap = engine.act("Bob", "yao_yan", now); now += 1
        hp_after_five = self.match_of(snap)["stats"]["Alice"]["hp"]
        self.assertEqual(hp_after_five, 500 - 50 * 5)
        self.assertEqual(self.match_of(snap)["stats"]["Alice"]["effects"]["specialHalfTurns"], 0)
        engine.act("Alice", "ca_han", now); now += 1
        snap = engine.act("Bob", "yao_yan", now); now += 1
        self.assertEqual(self.match_of(snap)["stats"]["Alice"]["hp"], hp_after_five - 100)

    def test_chuan_xi_regen_for_three_rounds(self):
        engine, _, _ = self.start_battle(alice_skills=["chuan_xi", "ai_dui_le"], bob_skills=["bu_shui_la"])
        engine._match["stats"]["Alice"]["hp"] = 300
        now = 1001.0
        snap = engine.act("Alice", "chuan_xi", now); now += 1
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 500 - 100)
        engine.act("Bob", "bu_shui_la", now); now += 1
        self.assertEqual(self.match_of(engine.state("Alice", now))["stats"]["Alice"]["hp"], 330)
        for expected in (360, 390):
            engine.act("Alice", "ai_dui_le", now); now += 1
            engine.act("Bob", "bu_shui_la", now); now += 1
            self.assertEqual(self.match_of(engine.state("Alice", now))["stats"]["Alice"]["hp"], expected)
        engine.act("Alice", "ai_dui_le", now); now += 1
        snap = engine.act("Bob", "bu_shui_la", now); now += 1
        self.assertEqual(self.match_of(snap)["stats"]["Alice"]["hp"], 390)

    def test_ni_feng_niao_dot_for_three_rounds(self):
        engine, _, _ = self.start_battle(alice_skills=["ni_feng_niao", "ca_han"], bob_skills=["bu_shui_la"])
        now = 1001.0
        snap = engine.act("Alice", "ni_feng_niao", now); now += 1
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 330)
        engine.act("Bob", "bu_shui_la", now); now += 1
        self.assertEqual(self.match_of(engine.state("Bob", now))["stats"]["Bob"]["hp"], 280)
        for expected in (230, 180):
            engine.act("Alice", "ca_han", now); now += 1
            engine.act("Bob", "bu_shui_la", now); now += 1
            self.assertEqual(self.match_of(engine.state("Bob", now))["stats"]["Bob"]["hp"], expected)
        engine.act("Alice", "ca_han", now); now += 1
        snap = engine.act("Bob", "bu_shui_la", now); now += 1
        self.assertEqual(self.match_of(snap)["stats"]["Bob"]["hp"], 180)

    # ---------- PP / 超时 ----------
    def test_pp_consumption_and_no_pp_error(self):
        engine, _, _ = self.start_battle()
        snap = engine.act("Alice", "ai_dui_le", 1001.0)
        self.assertEqual(self.match_of(snap)["stats"]["Alice"]["pp"]["ai_dui_le"], 39)
        engine._match["stats"]["Bob"]["pp"]["ai_dui_le"] = 0
        with self.assertRaises(ApiError) as ctx:
            engine.act("Bob", "ai_dui_le", 1002.0)
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(ctx.exception.code, "NO_PP")

    def test_timeout_auto_random_skill(self):
        engine, _, _ = self.start_battle(choice_value="pao_bu")
        snap = engine.state("Alice", 1000.0 + TURN_SECONDS - 0.1)
        m = self.match_of(snap)
        self.assertEqual(m["round"], 1)
        self.assertEqual(m["turn"], "Alice")
        snap = engine.state("Alice", 1000.0 + TURN_SECONDS + 0.1)
        m = self.match_of(snap)
        self.assertEqual(m["turn"], "Bob")
        self.assertEqual(m["round"], 1)
        self.assertEqual(m["stats"]["Bob"]["hp"], 500 - 70)
        self.assertEqual(m["stats"]["Alice"]["pp"]["pao_bu"], 29)
        self.assertTrue(any("自动随机释放" in e["text"] for e in m["log"]))

    def test_timeout_skips_when_no_pp_left(self):
        engine, _, _ = self.start_battle()
        for sid in engine._match["stats"]["Alice"]["pp"]:
            engine._match["stats"]["Alice"]["pp"][sid] = 0
        snap = engine.state("Alice", 1000.0 + TURN_SECONDS + 0.1)
        m = self.match_of(snap)
        self.assertEqual(m["turn"], "Bob")
        self.assertTrue(any("没有可用技能" in e["text"] for e in m["log"]))

    # ---------- 离开 / 掉线 / 结算 ----------
    def test_leave_during_battle_forfeits(self):
        engine, awards, _ = self.start_battle()
        snap = engine.leave("Bob", 1001.0)
        self.assertFalse(snap["inMarket"])
        bob_view = engine.state("Bob", 1002.0)
        m = bob_view["market"]["match"]
        self.assertEqual(m["phase"], "finished")
        self.assertEqual(m["winner"], "Alice")
        self.assertTrue(m["awarded"])
        self.assertEqual(awards, [("Alice", WIN_POINTS)])

    def test_disconnect_stale_and_both_stale(self):
        engine, awards, _ = self.start_battle()
        engine.state("Bob", 1000.0 + STALE_SECONDS + 1)
        m = engine.state("Bob", 1000.0 + STALE_SECONDS + 2)["market"]["match"]
        self.assertEqual(m["winner"], "Bob")
        self.assertEqual(awards, [("Bob", WIN_POINTS)])

        engine2, awards2, _ = self.start_battle()
        snap = engine2.enter("Carol", 1000.0 + STALE_SECONDS + 5)
        self.assertEqual([p["username"] for p in snap["market"]["players"]], ["Carol"])
        self.assertIsNone(snap["market"]["match"])
        self.assertEqual(awards2, [])

    def test_finished_and_rematch_flow(self):
        engine, awards, _ = self.start_battle(
            alice_skills=["guai_dan_ke_ke_qiu", "ai_dui_le"],
            bob_skills=["bu_shui_la", "ai_dui_le"],
        )
        now = 1001.0
        engine.act("Alice", "guai_dan_ke_ke_qiu", now); now += 1
        engine.act("Bob", "bu_shui_la", now); now += 1
        snap = engine.act("Alice", "guai_dan_ke_ke_qiu", now); now += 1
        m = self.match_of(snap)
        self.assertEqual(m["phase"], "finished")
        self.assertEqual(m["winner"], "Alice")
        self.assertEqual(awards, [("Alice", WIN_POINTS)])

        snap = engine.set_ready("Alice", True, 1003.0)
        self.assertEqual(snap["market"]["phase"], "waiting")
        self.assertIsNone(snap["market"]["match"])
        ready_map = {p["username"]: p["ready"] for p in snap["market"]["players"]}
        self.assertEqual(ready_map, {"Alice": True, "Bob": False})
        snap = engine.set_ready("Bob", True, 1004.0)
        m = self.match_of(snap)
        self.assertEqual(m["phase"], "battle")
        self.assertEqual(m["stats"]["Alice"]["hp"], BASE_HP)
        self.assertEqual(m["stats"]["Bob"]["stages"]["def"], 0)
        self.assertEqual(m["stats"]["Alice"]["pp"]["guai_dan_ke_ke_qiu"], 5)


    def test_record_result_called_once_for_win_and_not_for_both_stale(self):
        results = []
        engine = MarketEngine(
            award_points=lambda u, a: a,
            rng=FakeRng(),
            record_result=lambda w, l: results.append((w, l)),
        )
        engine.enter("Alice", 1000.0)
        engine.enter("Bob", 1000.0)
        engine.set_ready("Alice", True, 1000.0)
        engine.set_ready("Bob", True, 1000.0)
        engine.leave("Bob", 1001.0)
        self.assertEqual(results, [("Alice", "Bob")])
        engine.state("Alice", 1002.0)
        self.assertEqual(results, [("Alice", "Bob")])

        results2 = []
        engine2 = MarketEngine(rng=FakeRng(), record_result=lambda w, l: results2.append((w, l)))
        engine2.enter("Alice", 1000.0)
        engine2.enter("Bob", 1000.0)
        engine2.set_ready("Alice", True, 1000.0)
        engine2.set_ready("Bob", True, 1000.0)
        engine2.enter("Carol", 1000.0 + STALE_SECONDS + 5)
        self.assertEqual(results2, [])

    def test_action_snapshot_includes_animation_frames(self):
        def teams(name):
            return [
                {"id": name + "_1", "name": name + "一号", "element": "water",
                 "level": 1, "assembled": True,
                 "skills": ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la"]},
                {"id": name + "_2", "name": name + "二号", "element": "fire",
                 "level": 1, "assembled": False,
                 "skills": ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la"]},
            ]
        engine = MarketEngine(rng=FakeRng(random_values=[0.99]), pets_for=teams)
        engine.enter("alice", 100.0)
        engine.enter("bob", 100.0)
        engine.set_ready("alice", True, 100.0)
        state = engine.set_ready("bob", True, 100.0)
        match = state["market"]["match"]
        self.assertEqual(match["animSeq"], 0)
        self.assertEqual(match["animations"], [])
        turn = match["turn"]
        other = "bob" if turn == "alice" else "alice"
        state = engine.act(turn, "ai_dui_le", 101.0)
        match = state["market"]["match"]
        self.assertEqual(match["animSeq"], 1)
        self.assertEqual(len(match["animations"]), 1)
        frame = match["animations"][0]
        self.assertEqual(frame["actor"], turn)
        self.assertEqual(frame["action"], "skill")
        self.assertEqual(frame["skillName"], "诶对了")
        self.assertTrue(frame["logs"])
        self.assertIn("stats", frame["state"])
        self.assertEqual(frame["state"]["turn"], other)
        # 主动切换也会记录帧
        state = engine.switch_pet(other, other + "_2", 102.0)
        match = state["market"]["match"]
        self.assertEqual(match["animSeq"], 2)
        self.assertEqual(match["animations"][-1]["action"], "switch")
        self.assertEqual(match["animations"][-1]["actor"], other)

    def test_fainted_pet_requires_manual_switch_instead_of_auto_switch(self):
        def teams(name):
            return [
                {"id": name + "_1", "name": name + "一号", "element": "water",
                 "level": 1, "assembled": True,
                 "skills": ["gen_ni_mei_wan", "ai_dui_le", "pao_bu", "bu_shui_la"]},
                {"id": name + "_2", "name": name + "二号", "element": "water",
                 "level": 1, "assembled": False,
                 "skills": ["gen_ni_mei_wan", "ai_dui_le", "pao_bu", "bu_shui_la"]},
            ]
        engine = MarketEngine(rng=FakeRng(random_values=[0.99]), pets_for=teams)
        engine.enter("alice", 100.0)
        engine.enter("bob", 100.0)
        engine.set_ready("alice", True, 100.0)
        state = engine.set_ready("bob", True, 100.0)
        self.assertEqual(state["market"]["match"]["turn"], "alice")
        state = engine.act("alice", "gen_ni_mei_wan", 101.0)
        match = state["market"]["match"]
        self.assertEqual(match["stats"]["bob"]["hp"], 0)
        self.assertEqual(match["activePet"]["bob"], "bob_1")
        self.assertEqual(match["awaitingSwitch"], ["bob"])
        self.assertEqual(match["turn"], "bob")
        self.assertEqual(match["animations"][-1]["state"]["awaitingSwitch"], ["bob"])
        self.assertTrue(any("请选择下一只囧哥登场" in item["text"] for item in match["log"]))
        self.assertFalse(any("被动切换" in item["text"] for item in match["log"]))
        with self.assertRaises(ApiError) as ctx:
            engine.act("bob", "ai_dui_le", 102.0)
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(ctx.exception.code, "SWITCH_REQUIRED")
        with self.assertRaises(ApiError) as ctx:
            engine.switch_pet("alice", "alice_2", 102.0)
        self.assertEqual(ctx.exception.code, "NOT_YOUR_TURN")

        state = engine.switch_pet("bob", "bob_2", 102.0)
        match = state["market"]["match"]
        self.assertEqual(match["awaitingSwitch"], [])
        self.assertEqual(match["activePet"]["bob"], "bob_2")
        self.assertEqual(match["turn"], "bob")
        self.assertEqual(match["animations"][-1]["action"], "switch")
        self.assertTrue(match["animations"][-1].get("afterFaint"))
        self.assertTrue(any("选择" in item["text"] and "二号" in item["text"] for item in match["log"]))
        # 选择替补不消耗行动：bob 可以立刻出招
        state = engine.act("bob", "ai_dui_le", 103.0)
        self.assertNotEqual(state["market"]["match"]["turn"], "bob")

    def test_faint_after_round_ends_waits_for_replacement_before_next_round(self):
        def teams(name):
            return [
                {"id": name + "_1", "name": name + "一号", "element": "water",
                 "level": 1, "assembled": True,
                 "skills": ["gen_ni_mei_wan", "ai_dui_le", "pao_bu", "bu_shui_la"]},
                {"id": name + "_2", "name": name + "二号", "element": "water",
                 "level": 1, "assembled": False,
                 "skills": ["gen_ni_mei_wan", "ai_dui_le", "pao_bu", "bu_shui_la"]},
            ]
        engine = MarketEngine(rng=FakeRng(random_values=[0.99]), pets_for=teams)
        engine.enter("alice", 100.0)
        engine.enter("bob", 100.0)
        engine.set_ready("alice", True, 100.0)
        engine.set_ready("bob", True, 100.0)
        engine.act("alice", "ai_dui_le", 101.0)
        state = engine.act("bob", "gen_ni_mei_wan", 102.0)
        match = state["market"]["match"]
        # bob 后手击败 alice 当前囧哥：回合结束，等待 alice 自己选择替补
        self.assertEqual(match["stats"]["alice"]["hp"], 0)
        self.assertEqual(match["activePet"]["alice"], "alice_1")
        self.assertEqual(match["awaitingSwitch"], ["alice"])
        self.assertEqual(match["round"], 2)
        self.assertEqual(match["turn"], "alice")
        with self.assertRaises(ApiError) as ctx:
            engine.act("bob", "ai_dui_le", 103.0)
        self.assertEqual(ctx.exception.code, "SWITCH_REQUIRED")

        state = engine.switch_pet("alice", "alice_2", 103.0)
        match = state["market"]["match"]
        self.assertEqual(match["awaitingSwitch"], [])
        self.assertEqual(match["activePet"]["alice"], "alice_2")
        self.assertEqual(match["round"], 2)
        self.assertEqual(match["turn"], "alice")
        state = engine.act("alice", "ai_dui_le", 104.0)
        self.assertEqual(state["market"]["match"]["turn"], "bob")

    def test_unknown_skill_and_not_in_market(self):
        engine, _, _ = self.start_battle(choice_value="ai_dui_le")
        with self.assertRaises(ApiError) as ctx:
            engine.act("Alice", "hack", 1001.0)
        self.assertEqual(ctx.exception.code, "INVALID_SKILL")
        with self.assertRaises(ApiError) as ctx:
            engine.set_ready("Carol", True, 1001.0)
        self.assertEqual(ctx.exception.code, "NOT_IN_MARKET")

    def test_skill_not_equipped_cannot_be_used(self):
        engine, _, _ = self.start_battle(
            alice_skills=["ai_dui_le", "po_jie"],
            bob_skills=["pao_bu"],
        )
        with self.assertRaises(ApiError) as ctx:
            engine.act("Alice", "pao_bu", 1001.0)
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(ctx.exception.code, "SKILL_NOT_EQUIPPED")


if __name__ == "__main__":
    unittest.main()
