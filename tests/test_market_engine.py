"""八圣农贸市场大战 —— 规则引擎单元测试（纯 Python，不启动 HTTP）。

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
)


class FakeRng:
    """可控随机源：choice 默认返回序列第一个；random 返回指定值。"""

    def __init__(self, random_value=0.5, choice_value=None):
        self.random_value = random_value
        self.choice_value = choice_value

    def random(self):
        return self.random_value

    def choice(self, seq):
        if self.choice_value is not None:
            return self.choice_value
        return seq[0]


class MarketEngineTests(unittest.TestCase):
    def make_engine(self, random_value=0.5, choice_value=None, skills_for=None):
        awards = []
        rng = FakeRng(random_value=random_value, choice_value=choice_value)

        def award(username, amount):
            awards.append((username, amount))
            return amount

        engine = MarketEngine(award_points=award, rng=rng, skills_for=skills_for)
        return engine, awards

    def start_battle(self, random_value=0.5, choice_value=None, skills_for=None):
        # 开战时 choice 返回先手玩家；开战后再把 choice_value 设为想测的随机技能
        engine, awards = self.make_engine(random_value=random_value, skills_for=skills_for)
        engine.enter("Alice", 1000.0)
        engine.enter("Bob", 1000.0)
        engine.set_ready("Alice", True, 1000.0)
        snap = engine.set_ready("Bob", True, 1000.0)
        self.assertEqual(snap["market"]["phase"], "battle")
        if choice_value is not None:
            engine._rng.choice_value = choice_value
        return engine, awards, snap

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
        self.assertFalse(spectator["market"]["canEnter"])

    def test_both_ready_required_to_start(self):
        engine, _ = self.make_engine()
        engine.enter("Alice", 1000.0)
        engine.enter("Bob", 1000.0)
        snap = engine.set_ready("Alice", True, 1000.0)
        self.assertEqual(snap["market"]["phase"], "waiting")
        self.assertIsNone(snap["market"]["match"])
        snap = engine.set_ready("Bob", True, 1000.0)
        self.assertEqual(snap["market"]["phase"], "battle")
        self.assertIsNotNone(snap["market"]["match"])

    def test_initial_stats(self):
        _, _, snap = self.start_battle()
        for name in ("Alice", "Bob"):
            stat = snap["market"]["match"]["stats"][name]
            self.assertEqual((stat["hp"], stat["maxHp"], stat["atk"], stat["def"]),
                             (BASE_HP, BASE_HP, BASE_ATK, BASE_DEF))

    # ---------- 技能结算 ----------
    def test_water_damage_formula(self):
        engine, awards, snap = self.start_battle()
        # 先手固定为 Alice（FakeRng.choice 返回第一个）
        self.assertEqual(snap["market"]["match"]["turn"], "Alice")
        # 40 * 1.2 - 20 = 28
        snap = engine.act("Alice", "water", 1001.0)
        self.assertEqual(snap["market"]["match"]["stats"]["Bob"]["hp"], 72)
        self.assertEqual(snap["market"]["match"]["turn"], "Bob")
        # 非当前回合不能行动
        with self.assertRaises(ApiError) as ctx:
            engine.act("Alice", "water", 1002.0)
        self.assertEqual(ctx.exception.code, "NOT_YOUR_TURN")
        # Bob 攻击：40 * 1.2 - 20 = 28
        snap = engine.act("Bob", "water", 1002.0)
        self.assertEqual(snap["market"]["match"]["stats"]["Alice"]["hp"], 72)

    def test_water_damage_uses_rounding_and_floor_zero(self):
        engine, awards, _ = self.start_battle()
        # Alice 补水 -> 48 / 24
        engine.act("Alice", "refill", 1001.0)
        # Bob 流水：40 * 1.2 - 24 = 24
        snap = engine.act("Bob", "water", 1002.0)
        self.assertEqual(snap["market"]["match"]["stats"]["Alice"]["hp"], 76)
        # Alice 流水：48 * 1.2 - 20 = 37.6 -> 38
        snap = engine.act("Alice", "water", 1003.0)
        self.assertEqual(snap["market"]["match"]["stats"]["Bob"]["hp"], 62)
        # 防御堆高后伤害最低为 0
        engine._match["stats"]["Bob"]["def"] = 200
        snap = engine.act("Bob", "refill", 1004.0)  # 轮到 Bob
        engine._match["stats"]["Bob"]["def"] = 200
        snap = engine.act("Alice", "water", 1005.0)
        self.assertEqual(snap["market"]["match"]["stats"]["Bob"]["hp"], 62)
        self.assertIn("造成 0 点伤害", snap["market"]["match"]["log"][-1]["text"])

    def test_refill_stacks_and_rounds(self):
        engine, _, _ = self.start_battle()
        expected = [((48, 24), "Alice"), ((58, 29), "Alice"), ((70, 35), "Alice")]
        now = 1001.0
        # 让 Alice 连续三次行动（中间让 Bob 跳过式测试：手动把回合交回 Alice）
        for (atk, defe), actor in expected:
            engine._match["turn"] = "Alice"
            engine._match["turnStartedAt"] = now
            snap = engine.act("Alice", "refill", now)
            stat = snap["market"]["match"]["stats"]["Alice"]
            self.assertEqual((stat["atk"], stat["def"]), (atk, defe))
            now += 1.0

    def test_instant_kill_probability_boundary(self):
        # random >= 0.10：不触发
        engine, _, _ = self.start_battle(random_value=0.10)
        snap = engine.act("Alice", "instant", 1001.0)
        self.assertEqual(snap["market"]["match"]["phase"], "battle")
        self.assertEqual(snap["market"]["match"]["stats"]["Bob"]["hp"], 100)
        self.assertEqual(snap["market"]["match"]["turn"], "Bob")

        # random < 0.10：秒杀并结算
        engine, awards, _ = self.start_battle(random_value=0.0999)
        snap = engine.act("Alice", "instant", 1001.0)
        m = snap["market"]["match"]
        self.assertEqual(m["phase"], "finished")
        self.assertEqual(m["winner"], "Alice")
        self.assertEqual(m["stats"]["Bob"]["hp"], 0)
        self.assertTrue(m["awarded"])
        self.assertEqual(awards, [("Alice", WIN_POINTS)])

    def test_win_awards_once(self):
        engine, awards, _ = self.start_battle(random_value=0.05)
        engine.act("Alice", "instant", 1001.0)
        # 再次读取/轮询不会重复加分
        engine.state("Alice", 1002.0)
        engine.state("Bob", 1003.0)
        self.assertEqual(awards, [("Alice", WIN_POINTS)])

    # ---------- 超时 / 掉线 / 离开 ----------
    def test_timeout_auto_random_skill(self):
        engine, _, _ = self.start_battle(choice_value="water")
        # 未到 15 秒不触发
        snap = engine.state("Alice", 1000.0 + TURN_SECONDS - 0.1)
        self.assertEqual(snap["market"]["match"]["round"], 1)
        self.assertEqual(snap["market"]["match"]["turn"], "Alice")
        # 超过 15 秒自动随机释放流水啦（28 伤害）并切换回合
        snap = engine.state("Alice", 1000.0 + TURN_SECONDS + 0.1)
        m = snap["market"]["match"]
        self.assertEqual(m["round"], 2)
        self.assertEqual(m["turn"], "Bob")
        self.assertEqual(m["stats"]["Bob"]["hp"], 72)
        self.assertTrue(any("自动随机释放" in e["text"] for e in m["log"]))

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
        # Bob 活跃，Alice 超时掉线 -> Bob 获胜
        engine.state("Bob", 1000.0 + STALE_SECONDS + 1)
        m = engine.state("Bob", 1000.0 + STALE_SECONDS + 2)["market"]["match"]
        self.assertEqual(m["winner"], "Bob")
        self.assertEqual(awards, [("Bob", WIN_POINTS)])

        engine2, awards2, _ = self.start_battle()
        # 双方都超时后，新玩家进入触发清理 -> 取消对局，不结算积分
        snap = engine2.enter("Carol", 1000.0 + STALE_SECONDS + 5)
        self.assertEqual([p["username"] for p in snap["market"]["players"]], ["Carol"])
        self.assertIsNone(snap["market"]["match"])
        self.assertEqual(awards2, [])

    def test_finished_and_rematch_flow(self):
        engine, awards, _ = self.start_battle(random_value=0.05)
        engine.act("Alice", "instant", 1001.0)
        # 点击再来一局：清空结果，Alice 已准备，Bob 未准备
        snap = engine.set_ready("Alice", True, 1002.0)
        self.assertEqual(snap["market"]["phase"], "waiting")
        self.assertIsNone(snap["market"]["match"])
        ready_map = {p["username"]: p["ready"] for p in snap["market"]["players"]}
        self.assertEqual(ready_map, {"Alice": True, "Bob": False})
        # Bob 也准备 -> 开始新一局，属性重置
        snap = engine.set_ready("Bob", True, 1003.0)
        m = snap["market"]["match"]
        self.assertEqual(m["phase"], "battle")
        self.assertEqual(m["stats"]["Alice"]["atk"], 40)
        self.assertEqual(m["stats"]["Bob"]["def"], 20)

    def test_carried_skills_limit_actions_and_shelter_effect(self):
        loadouts = {
            "Alice": ["water", "shelter"],
            "Bob": ["water", "refill"],
        }
        engine, _, snap = self.start_battle(skills_for=lambda name: loadouts[name])
        match = snap["market"]["match"]
        self.assertEqual(match["skills"], loadouts)
        self.assertEqual(match["turn"], "Alice")
        # 未携带的技能即使已学习也不能在战斗中使用
        with self.assertRaises(ApiError) as ctx:
            engine.act("Alice", "refill", 1001.0)
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(ctx.exception.code, "SKILL_NOT_EQUIPPED")
        # 水流庇护只提升 20% 防御，不提升攻击
        snap = engine.act("Alice", "shelter", 1001.0)
        alice = snap["market"]["match"]["stats"]["Alice"]
        self.assertEqual((alice["atk"], alice["def"]), (40, 24))
        self.assertEqual(snap["market"]["match"]["turn"], "Bob")
        # Bob 流水啦：40 * 1.2 - 24 = 24 伤害
        snap = engine.act("Bob", "water", 1002.0)
        self.assertEqual(snap["market"]["match"]["stats"]["Alice"]["hp"], 76)
        self.assertTrue(any("水流庇护" in item["text"] for item in snap["market"]["match"]["log"]))

    def test_shelter_stacks_and_rounds_defense(self):
        engine, _, _ = self.start_battle(skills_for=lambda name: ["shelter"] if name == "Alice" else ["water"])
        self.assertEqual(engine.act("Alice", "shelter", 1001.0)["market"]["match"]["stats"]["Alice"]["def"], 24)
        # 手动把回合交回 Alice，再叠一次：24 * 1.2 = 28.8 -> 29
        engine._match["turn"] = "Alice"
        engine._match["turnStartedAt"] = 1002.0
        snap = engine.act("Alice", "shelter", 1002.0)
        stat = snap["market"]["match"]["stats"]["Alice"]
        self.assertEqual((stat["atk"], stat["def"]), (40, 29))

    def test_timeout_auto_uses_carried_skill(self):
        engine, _, _ = self.start_battle(skills_for=lambda name: ["shelter"] if name == "Alice" else ["water"])
        engine._rng.choice_value = "shelter"
        snap = engine.state("Alice", 1000.0 + TURN_SECONDS + 0.1)
        m = snap["market"]["match"]
        self.assertEqual(m["turn"], "Bob")
        self.assertEqual(m["stats"]["Alice"]["def"], 24)
        self.assertTrue(any("自动随机释放【水流庇护】" in item["text"] for item in m["log"]))

    def test_unknown_skill_and_not_in_market(self):
        engine, _, _ = self.start_battle(choice_value="water")
        with self.assertRaises(ApiError) as ctx:
            engine.act("Alice", "hack", 1001.0)
        self.assertEqual(ctx.exception.code, "INVALID_SKILL")
        with self.assertRaises(ApiError) as ctx:
            engine.set_ready("Carol", True, 1001.0)
        self.assertEqual(ctx.exception.code, "NOT_IN_MARKET")


if __name__ == "__main__":
    unittest.main()
