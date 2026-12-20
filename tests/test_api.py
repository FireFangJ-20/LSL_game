"""HTTP 接口集成测试（启动真实 HTTP 服务，使用临时 admin.json，不触碰线上数据）。

运行方式：
    cd /root/game
    python3 -m unittest discover -s tests -v
"""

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
from app.http_server import create_http_server


class ApiTestBase(unittest.TestCase):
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
                raw = resp.read().decode("utf-8")
                return resp.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8")
            return e.code, json.loads(raw) if raw else None

    def register(self, username, password="pass1234"):
        status, data = self.request("POST", "/api/register", {
            "username": username, "password": password, "confirmPassword": password,
        })
        self.assertEqual(status, 201, data)
        return data["token"], data["user"]


class CoreAndAuthApiTests(ApiTestBase):
    def test_health_has_no_version_requirement(self):
        status, data = self.request("GET", "/api/health", version=None, code=None)
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["version"], config.VERSION)

    def test_version_headers_required(self):
        for headers in [(None, None), (config.VERSION, "0000000000000000"), ("LSL_V0.1", config.VERSION_CODE)]:
            status, data = self.request("GET", "/api/version", version=headers[0], code=headers[1])
            self.assertEqual(status, 426)
            self.assertEqual(data["code"], "VERSION_OUTDATED")
            self.assertEqual(data["requiredVersion"], config.VERSION)
        status, data = self.request("GET", "/api/version")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])

    def test_register_duplicate_username_case_insensitive(self):
        token_a, user_a = self.register("CaseUser")
        self.assertEqual(user_a, {"username": "CaseUser", "totalPoints": 0})
        for name in ("caseuser", "CASEUSER", "  caseuser  "):
            status, data = self.request("POST", "/api/register", {
                "username": name, "password": "pass1234", "confirmPassword": "pass1234",
            })
            self.assertEqual(status, 409, data)
            self.assertEqual(data["code"], "USERNAME_TAKEN")

    def test_login_change_password_and_session_invalidation(self):
        token, _ = self.register("AuthUser")
        status, data = self.request("POST", "/api/login", {"username": "AuthUser", "password": "bad"})
        self.assertEqual(status, 401)
        self.assertEqual(data["code"], "INVALID_CREDENTIALS")

        status, data = self.request("POST", "/api/change-password", {
            "username": "AuthUser", "oldPassword": "bad", "newPassword": "newpass1", "confirmPassword": "newpass1",
        })
        self.assertEqual(status, 401)
        status, data = self.request("POST", "/api/change-password", {
            "username": "AuthUser", "oldPassword": "pass1234", "newPassword": "newpass1", "confirmPassword": "newpass2",
        })
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "PASSWORD_MISMATCH")

        status, data = self.request("POST", "/api/change-password", {
            "username": "AuthUser", "oldPassword": "pass1234", "newPassword": "newpass1", "confirmPassword": "newpass1",
        })
        self.assertEqual(status, 200)
        # 旧 token 和旧密码都失效
        status, _ = self.request("GET", "/api/me", token=token)
        self.assertEqual(status, 401)
        status, _ = self.request("POST", "/api/login", {"username": "AuthUser", "password": "pass1234"})
        self.assertEqual(status, 401)
        status, data = self.request("POST", "/api/login", {"username": "AuthUser", "password": "newpass1"})
        self.assertEqual(status, 200)
        self.assertTrue(data["token"])

    def test_games_metadata_has_four_slots(self):
        token, _ = self.register("GamesUser")
        status, data = self.request("GET", "/api/games", token=token)
        self.assertEqual(status, 200)
        games = data["games"]
        self.assertEqual([g["id"] for g in games], ["lol_ge", "market", "slot_3", "slot_4"])
        self.assertEqual([g["status"] for g in games], ["available", "available", "coming_soon", "coming_soon"])
        for game in games:
            for field in ("order", "name", "tag", "emoji", "description", "chips",
                          "footer_note", "action_label", "action_icon", "status", "theme"):
                self.assertIn(field, game, "missing meta field %s in %s" % (field, game.get("id")))
        # 未登录不可访问大厅数据
        status, _ = self.request("GET", "/api/games")
        self.assertEqual(status, 401)


class ScoreAndLeaderboardApiTests(ApiTestBase):
    def test_score_dedupe_and_leaderboard_without_points(self):
        tok_a, _ = self.register("ScoreA")
        tok_b, _ = self.register("ScoreB")
        tok_c, _ = self.register("ScoreC")
        for token, points, rid in [(tok_a, 300, "ra-1"), (tok_b, 500, "rb-1"), (tok_c, 300, "rc-1")]:
            status, data = self.request("POST", "/api/score", {"points": points, "roundId": rid}, token=token)
            self.assertEqual(status, 200)
            self.assertEqual(data["added"], points)
        # 同一 roundId 不重复加分
        status, data = self.request("POST", "/api/score", {"points": 300, "roundId": "ra-1"}, token=tok_a)
        self.assertEqual(status, 200)
        self.assertTrue(data["duplicate"])
        self.assertEqual(data["added"], 0)
        self.assertEqual(data["user"]["totalPoints"], 300)

        status, data = self.request("GET", "/api/leaderboard", token=tok_a)
        self.assertEqual(status, 200)
        self.assertEqual(data["leaderboard"], [
            {"rank": 1, "username": "ScoreB"},
            {"rank": 2, "username": "ScoreA"},
            {"rank": 2, "username": "ScoreC"},
        ])
        self.assertNotIn("totalPoints", json.dumps(data))
        for row in data["leaderboard"]:
            self.assertEqual(set(row.keys()), {"rank", "username"})


class MarketApiTests(ApiTestBase):
    def test_full_market_and_battle_http_flow(self):
        tok_a, _ = self.register("MarketA")
        tok_b, _ = self.register("MarketB")
        tok_c, _ = self.register("MarketC")

        status, data = self.request("POST", "/api/market/enter", {}, token=tok_a)
        self.assertEqual(status, 200)
        self.assertTrue(data["inMarket"])
        status, data = self.request("POST", "/api/market/enter", {}, token=tok_b)
        self.assertEqual(status, 200)
        self.assertEqual(data["market"]["count"], 2)
        status, data = self.request("POST", "/api/market/enter", {}, token=tok_c)
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "MARKET_FULL")
        self.assertEqual(data["message"], "人满了，你只能看着")

        status, data = self.request("POST", "/api/market/ready", {"ready": True}, token=tok_a)
        self.assertEqual(data["market"]["phase"], "waiting")
        status, data = self.request("POST", "/api/market/ready", {"ready": True}, token=tok_b)
        self.assertEqual(data["market"]["phase"], "battle")
        match = data["market"]["match"]
        self.assertEqual(match["turnSeconds"], 15)
        self.assertIsNotNone(match["turn"])
        self.assertEqual(match["stats"]["MarketA"]["hp"], 100)
        self.assertEqual(match["stats"]["MarketA"]["atk"], 40)
        self.assertEqual(match["stats"]["MarketA"]["def"], 20)

        # 非法技能
        turn_token = tok_a if match["turn"] == "MarketA" else tok_b
        other_token = tok_b if turn_token == tok_a else tok_a
        status, data = self.request("POST", "/api/market/action", {"skill": "hack"}, token=turn_token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INVALID_SKILL")
        # 非当前回合
        status, data = self.request("POST", "/api/market/action", {"skill": "water"}, token=other_token)
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "NOT_YOUR_TURN")
        # 当前回合使用 补水啦
        actor = match["turn"]
        status, data = self.request("POST", "/api/market/action", {"skill": "refill"}, token=turn_token)
        self.assertEqual(status, 200)
        self.assertEqual(data["market"]["match"]["stats"][actor]["atk"], 48)
        self.assertEqual(data["market"]["match"]["stats"][actor]["def"], 24)

        # 不经过 http 层直接验证：接口返回结构与错误码由单元测试 + 浏览器端到端测试共同覆盖
        status, data = self.request("GET", "/api/market/state", token=tok_c)
        self.assertEqual(status, 200)
        self.assertFalse(data["inMarket"])
        self.assertTrue(data["market"]["isFull"])


if __name__ == "__main__":
    unittest.main()
