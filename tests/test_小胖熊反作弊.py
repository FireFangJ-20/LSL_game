"""小胖熊反作弊测试：单局积分上限、账号/IP 频率限流与双开互刷限制。"""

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
from app.小胖熊反作弊 import (
    小胖熊反作弊,
    MAX_IP_POINTS_PER_WINDOW,
    MAX_IP_SUBMISSIONS_PER_WINDOW,
    MAX_MARKET_PAIR_REWARDS,
    MAX_SCORE_PER_ROUND,
    MAX_SCORE_POINTS_PER_WINDOW,
    MAX_SCORE_SUBMISSIONS_PER_WINDOW,
    MARKET_PAIR_WINDOW_SECONDS,
    SCORE_WINDOW_SECONDS,
)
from app.errors import ApiError
from app.games.market_engine import MarketEngine
from app.http_server import create_http_server


class FakeClock:
    def __init__(self, value=1000.0):
        self.value = float(value)

    def __call__(self):
        return self.value


class FakeRng:
    def __init__(self, value=0.5):
        self.value = value

    def random(self):
        return self.value

    def choice(self, seq):
        return seq[0]


class XiaoPangXiongAntiCheatUnitTests(unittest.TestCase):
    def test_constants_define_reasonable_limits(self):
        self.assertEqual(MAX_SCORE_PER_ROUND, 20_000)
        self.assertEqual(SCORE_WINDOW_SECONDS, 60.0)
        self.assertEqual(MAX_SCORE_SUBMISSIONS_PER_WINDOW, 6)
        self.assertEqual(MAX_SCORE_POINTS_PER_WINDOW, 40_000)
        self.assertEqual(MAX_IP_SUBMISSIONS_PER_WINDOW, 12)
        self.assertEqual(MAX_IP_POINTS_PER_WINDOW, 80_000)
        self.assertEqual(MAX_MARKET_PAIR_REWARDS, 5)
        self.assertEqual(MARKET_PAIR_WINDOW_SECONDS, 600.0)

    def test_single_round_score_over_limit_rejected(self):
        clock = FakeClock()
        guard = 小胖熊反作弊(now=clock)
        with self.assertRaises(ApiError) as ctx:
            guard.check_score("Alice", MAX_SCORE_PER_ROUND + 1, "1.1.1.1")
        self.assertEqual(ctx.exception.status, 400)
        self.assertEqual(ctx.exception.code, "SCORE_TOO_HIGH")
        self.assertTrue(guard.check_score("Alice", MAX_SCORE_PER_ROUND, "1.1.1.1"))

    def test_account_submission_frequency_and_points_window(self):
        clock = FakeClock()
        guard = 小胖熊反作弊(now=clock)
        for _ in range(MAX_SCORE_SUBMISSIONS_PER_WINDOW):
            guard.check_score("Alice", 10, "1.1.1.1")
        with self.assertRaises(ApiError) as ctx:
            guard.check_score("Alice", 10, "1.1.1.1")
        self.assertEqual(ctx.exception.status, 429)
        self.assertEqual(ctx.exception.code, "SCORE_RATE_LIMITED")
        # 另一账号不受 Alice 的频率限制影响
        guard.check_score("Bob", 10, "1.1.1.1")
        # 窗口滑过后 Alice 可以继续上报
        clock.value += SCORE_WINDOW_SECONDS + 0.1
        guard.check_score("Alice", 10, "1.1.1.1")

        points_guard = 小胖熊反作弊(now=FakeClock())
        points_guard.check_score("Carol", 20_000, "2.2.2.2")
        points_guard.check_score("Carol", 20_000, "2.2.2.2")
        with self.assertRaises(ApiError) as ctx:
            points_guard.check_score("Carol", 1, "2.2.2.2")
        self.assertEqual(ctx.exception.code, "SCORE_RATE_LIMITED")

    def test_ip_limit_blocks_account_rotation(self):
        clock = FakeClock()
        guard = 小胖熊反作弊(now=clock, max_ip_submissions=2)
        guard.check_score("A", 10, "3.3.3.3")
        guard.check_score("B", 10, "3.3.3.3")
        with self.assertRaises(ApiError) as ctx:
            guard.check_score("C", 10, "3.3.3.3")
        self.assertEqual(ctx.exception.status, 429)
        self.assertEqual(ctx.exception.code, "SCORE_RATE_LIMITED")
        # 其他 IP 正常
        guard.check_score("D", 10, "4.4.4.4")

    def test_market_pair_reward_guard_limits_rematches(self):
        clock = FakeClock()
        guard = 小胖熊反作弊(now=clock)
        for _ in range(MAX_MARKET_PAIR_REWARDS):
            self.assertTrue(guard.allow_market_reward("Alice", "Bob"))
        self.assertFalse(guard.allow_market_reward("Alice", "Bob"))
        # 反过来同样视为同一对，其他对手不受影响
        self.assertFalse(guard.allow_market_reward("Bob", "Alice"))
        self.assertTrue(guard.allow_market_reward("Alice", "Carol"))
        clock.value += MARKET_PAIR_WINDOW_SECONDS + 0.1
        self.assertTrue(guard.allow_market_reward("Alice", "Bob"))


class MarketRewardGuardTests(unittest.TestCase):
    def test_market_engine_skips_reward_when_guard_blocks(self):
        awards = []
        results = []
        skills = ["guai_dan_ke_ke_qiu", "ai_dui_le"]

        def guard(winner, loser, now):
            return False

        engine = MarketEngine(
            award_points=lambda username, amount: (awards.append((username, amount)) or amount),
            rng=FakeRng(),
            skills_for=lambda username: skills,
            record_result=lambda winner, loser: results.append((winner, loser)),
            reward_guard=guard,
        )
        engine.enter("Alice", 1000.0)
        engine.enter("Bob", 1000.0)
        engine.set_ready("Alice", True, 1000.0)
        engine.set_ready("Bob", True, 1000.0)
        now = 1001.0
        engine.act("Alice", "guai_dan_ke_ke_qiu", now); now += 1
        engine.act("Bob", "ai_dui_le", now); now += 1
        snap = engine.act("Alice", "guai_dan_ke_ke_qiu", now); now += 1
        match = snap["market"]["match"]
        self.assertEqual(match["phase"], "finished")
        self.assertEqual(match["winner"], "Alice")
        self.assertFalse(match["awarded"])
        self.assertTrue(match["rewardBlocked"])
        self.assertEqual(awards, [])
        self.assertEqual(results, [])


class XiaoPangXiongAntiCheatApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.admin_file = os.path.join(cls.tmpdir.name, "admin.json")
        cls.application = create_application(admin_file=cls.admin_file, client_dir=os.path.join(ROOT, "client"))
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

    def request(self, method, path, body=None, token=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if body is not None:
            req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        req.add_header("X-LSL-Version", config.VERSION)
        req.add_header("X-LSL-Code", config.VERSION_CODE)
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

    def test_oversized_score_is_rejected_without_points(self):
        token = self.register("CheatLarge")
        status, data = self.request("POST", "/api/score", {
            "points": 1_000_000, "roundId": "cheat-large-1",
        }, token=token)
        self.assertEqual(status, 400, data)
        self.assertEqual(data["code"], "SCORE_TOO_HIGH")

        status, data = self.request("POST", "/api/score", {
            "points": MAX_SCORE_PER_ROUND + 1, "roundId": "cheat-large-2",
        }, token=token)
        self.assertEqual(status, 400, data)
        self.assertEqual(data["code"], "SCORE_TOO_HIGH")

        status, data = self.request("GET", "/api/me", token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["user"]["totalPoints"], 0)

        status, data = self.request("POST", "/api/score", {
            "points": MAX_SCORE_PER_ROUND, "roundId": "legit-max-1",
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["added"], MAX_SCORE_PER_ROUND)
        self.assertEqual(data["user"]["totalPoints"], MAX_SCORE_PER_ROUND)

    def test_rapid_score_submissions_are_rate_limited(self):
        token = self.register("CheatRapid")
        for index in range(MAX_SCORE_SUBMISSIONS_PER_WINDOW):
            status, data = self.request("POST", "/api/score", {
                "points": 100, "roundId": "rapid-{}".format(index),
            }, token=token)
            self.assertEqual(status, 200, data)
        status, data = self.request("POST", "/api/score", {
            "points": 100, "roundId": "rapid-overflow",
        }, token=token)
        self.assertEqual(status, 429, data)
        self.assertEqual(data["code"], "SCORE_RATE_LIMITED")
        status, data = self.request("GET", "/api/me", token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["user"]["totalPoints"], 100 * MAX_SCORE_SUBMISSIONS_PER_WINDOW)


if __name__ == "__main__":
    unittest.main()
