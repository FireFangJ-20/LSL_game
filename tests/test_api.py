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
        stat = match["stats"]["MarketA"]
        self.assertEqual((stat["hp"], stat["maxHp"]), (500, 500))
        self.assertEqual((stat["atk"], stat["def"], stat["spa"], stat["spd"], stat["spe"]),
                         (80, 80, 100, 90, 100))
        self.assertEqual(stat["stages"], {"atk": 0, "def": 0, "spa": 0, "spd": 0, "spe": 0})
        self.assertEqual(stat["pp"]["ai_dui_le"], 40)
        self.assertEqual(match["skills"]["MarketA"],
                         ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la"])
        # 接口附带技能基础信息表（16 个技能）
        self.assertEqual(len(data["skillMeta"]), 16)
        self.assertEqual(data["skillMeta"]["ai_dui_le"]["name"], "诶对了")
        self.assertEqual(data["skillMeta"]["ai_dui_le"]["type"], "physical")
        self.assertEqual(data["skillMeta"]["guai_dan_ke_ke_qiu"]["pp"], 5)

        turn_token = tok_a if match["turn"] == "MarketA" else tok_b
        other_token = tok_b if turn_token == tok_a else tok_a
        # 非法技能
        status, data = self.request("POST", "/api/market/action", {"skill": "hack"}, token=turn_token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INVALID_SKILL")
        # 非当前回合
        status, data = self.request("POST", "/api/market/action", {"skill": "ai_dui_le"}, token=other_token)
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "NOT_YOUR_TURN")
        # 当前回合使用 补水啦：防御、特防等级 +1
        actor = match["turn"]
        status, data = self.request("POST", "/api/market/action", {"skill": "bu_shui_la"}, token=turn_token)
        self.assertEqual(status, 200)
        actor_stat = data["market"]["match"]["stats"][actor]
        self.assertEqual((actor_stat["stages"]["def"], actor_stat["stages"]["spd"]), (1, 1))
        self.assertEqual((actor_stat["def"], actor_stat["spd"]), (96, 108))
        self.assertEqual(actor_stat["pp"]["bu_shui_la"], 19)

        status, data = self.request("GET", "/api/market/state", token=tok_c)
        self.assertEqual(status, 200)
        self.assertFalse(data["inMarket"])
        self.assertTrue(data["market"]["isFull"])
        self.assertEqual(len(data["skillMeta"]), 16)


class UsersPresenceApiTests(ApiTestBase):
    def test_users_list_online_ingame_offline_flow(self):
        # 未登录不可查看用户列表
        status, data = self.request("GET", "/api/users")
        self.assertEqual(status, 401)
        self.assertEqual(data["code"], "UNAUTHORIZED")

        tok_a, _ = self.register("PresenceA")
        tok_b, _ = self.register("PresenceB")

        status, data = self.request("GET", "/api/users", token=tok_a)
        self.assertEqual(status, 200)
        self.assertEqual(data["total"], 2)
        self.assertEqual((data["online"], data["ingame"], data["offline"]), (2, 0, 0))
        rows = {row["username"]: row for row in data["users"]}
        self.assertEqual(rows["PresenceA"], {
            "username": "PresenceA", "status": "online", "gameId": None, "gameName": None,
        })
        self.assertEqual(rows["PresenceB"]["status"], "online")

        # 心跳上报正在玩 LOL哥真胆大
        status, data = self.request("POST", "/api/presence/heartbeat", {"gameId": "lol_ge"}, token=tok_a)
        self.assertEqual(status, 200)
        self.assertEqual(data["gameId"], "lol_ge")
        status, data = self.request("GET", "/api/users", token=tok_b)
        rows = {row["username"]: row for row in data["users"]}
        self.assertEqual(rows["PresenceA"], {
            "username": "PresenceA", "status": "ingame", "gameId": "lol_ge", "gameName": "LOL哥真胆大",
        })
        self.assertEqual(rows["PresenceB"]["status"], "online")
        self.assertEqual((data["online"], data["ingame"], data["offline"]), (1, 1, 0))

        # 不支持的游戏 / 占位席位不允许上报
        for bad_id in ("slot_3", "not_a_game"):
            status, data = self.request("POST", "/api/presence/heartbeat", {"gameId": bad_id}, token=tok_a)
            self.assertEqual(status, 400, data)
            self.assertEqual(data["code"], "INVALID_GAME")

        # 上报空 gameId 回到在线空闲
        status, data = self.request("POST", "/api/presence/heartbeat", {"gameId": ""}, token=tok_a)
        self.assertEqual(status, 200)
        status, data = self.request("GET", "/api/users", token=tok_a)
        rows = {row["username"]: row for row in data["users"]}
        self.assertEqual(rows["PresenceA"]["status"], "online")

        # 页面关闭主动标记离线
        status, data = self.request("POST", "/api/presence/heartbeat", {"gameId": "market"}, token=tok_a)
        self.assertEqual(status, 200)
        status, data = self.request("POST", "/api/presence/offline", {}, token=tok_a)
        self.assertEqual(status, 200)
        status, data = self.request("GET", "/api/users", token=tok_b)
        rows = {row["username"]: row for row in data["users"]}
        self.assertEqual(rows["PresenceA"]["status"], "offline")
        self.assertIsNone(rows["PresenceA"]["gameId"])
        self.assertIsNone(rows["PresenceA"]["gameName"])

        # 退出登录后 token 失效且立刻显示离线
        status, data = self.request("POST", "/api/logout", {}, token=tok_b)
        self.assertEqual(status, 200)
        status, data = self.request("GET", "/api/me", token=tok_b)
        self.assertEqual(status, 401)
        status, data = self.request("GET", "/api/users", token=tok_a)
        rows = {row["username"]: row for row in data["users"]}
        self.assertEqual(rows["PresenceB"]["status"], "offline")
        self.assertEqual(rows["PresenceA"]["status"], "online")
        self.assertEqual(data["online"] + data["ingame"], 1)
        self.assertEqual(data["offline"], 1)


class SkillLibraryApiTests(ApiTestBase):
    DEFAULT = ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la"]

    def test_library_defaults_and_equip_validation(self):
        token, _ = self.register("SkillA")
        status, data = self.request("GET", "/api/skills/library", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(data["limit"], 4)
        self.assertEqual(data["equipped"], self.DEFAULT)
        self.assertEqual([s["id"] for s in data["learned"]], self.DEFAULT)
        self.assertEqual(len(data["unlearned"]), 12)
        first_unlearned = data["unlearned"][0]
        self.assertEqual(first_unlearned["id"], "tu_ran_hao_qi")
        self.assertEqual(first_unlearned["name"], "突然好奇")
        self.assertEqual(first_unlearned["cost"], 20000)
        self.assertTrue(first_unlearned["unlockable"])
        second_unlearned = data["unlearned"][1]
        self.assertEqual(second_unlearned["id"], "mo_hei")
        self.assertFalse(second_unlearned["unlockable"])
        self.assertEqual(second_unlearned["previousName"], "突然好奇")
        self.assertEqual(len(data["skills"]), 16)
        self.assertEqual(data["user"], {"username": "SkillA", "totalPoints": 0})

        status, data = self.request("POST", "/api/skills/equip", {"skills": ["ai_dui_le", "water"]}, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INVALID_SKILL")
        status, data = self.request("POST", "/api/skills/equip", {"skills": ["tu_ran_hao_qi"]}, token=token)
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "SKILL_NOT_LEARNED")
        status, data = self.request("POST", "/api/skills/equip", {
            "skills": ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la", "ai_dui_le"],
        }, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "TOO_MANY_SKILLS")
        status, data = self.request("POST", "/api/skills/equip", {"skills": []}, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "MIN_EQUIPPED")
        status, data = self.request("POST", "/api/skills/equip", {"skills": ["po_jie", "po_jie"]}, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "DUPLICATE_SKILLS")

        status, data = self.request("POST", "/api/skills/equip", {"skills": ["po_jie", "ai_dui_le"]}, token=token)
        self.assertEqual(status, 200)
        self.assertEqual(data["equipped"], ["po_jie", "ai_dui_le"])
        self.assertEqual([s["id"] for s in data["learned"]], self.DEFAULT)

    def test_sequential_learning_costs_20000_and_persists(self):
        token, _ = self.register("SkillB")
        status, data = self.request("POST", "/api/score", {
            "points": 19999, "roundId": "skill-b-1",
        }, token=token)
        self.assertEqual(status, 200)
        self.assertEqual(data["user"]["totalPoints"], 19999)

        # 积分不足学习第 5 个技能
        status, data = self.request("POST", "/api/skills/learn", {"skillId": "tu_ran_hao_qi"}, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INSUFFICIENT_POINTS")
        self.assertIn("20000", data["message"])
        # 未解锁前一个技能时，不能跳级学习后面的技能
        status, data = self.request("POST", "/api/skills/learn", {"skillId": "mo_hei"}, token=token)
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "SKILL_LOCKED")
        self.assertIn("突然好奇", data["message"])
        status, data = self.request("GET", "/api/skills/library", token=token)
        self.assertEqual(data["user"]["totalPoints"], 19999)
        self.assertEqual(len(data["unlearned"]), 12)

        # 恰好 20000 积分，学习第 5 个技能后扣到 0
        status, data = self.request("POST", "/api/score", {
            "points": 1, "roundId": "skill-b-2",
        }, token=token)
        self.assertEqual(data["user"]["totalPoints"], 20000)
        status, data = self.request("POST", "/api/skills/learn", {"skillId": "tu_ran_hao_qi"}, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["user"]["totalPoints"], 0)
        self.assertEqual([s["id"] for s in data["learned"]], self.DEFAULT + ["tu_ran_hao_qi"])
        self.assertEqual(len(data["unlearned"]), 11)
        self.assertTrue(data["unlearned"][0]["unlockable"])   # 抹黑已解锁可学习
        self.assertFalse(data["unlearned"][1]["unlockable"])  # 谣言仍需前置
        self.assertEqual(data["equipped"], self.DEFAULT)      # 学习不会自动携带

        status, data = self.request("POST", "/api/skills/learn", {"skillId": "tu_ran_hao_qi"}, token=token)
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "SKILL_ALREADY_LEARNED")
        # 下一个技能已解锁但积分不足
        status, data = self.request("POST", "/api/skills/learn", {"skillId": "mo_hei"}, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INSUFFICIENT_POINTS")
        status, data = self.request("POST", "/api/skills/learn", {"skillId": "hack"}, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INVALID_SKILL")

        # 学习后即可携带（最多 4 个）
        status, data = self.request("POST", "/api/skills/equip", {
            "skills": ["ai_dui_le", "po_jie", "pao_bu", "tu_ran_hao_qi"],
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["equipped"], ["ai_dui_le", "po_jie", "pao_bu", "tu_ran_hao_qi"])

        # 持久化到 admin.json
        with open(self.admin_file, "r", encoding="utf-8") as f:
            saved = json.load(f)
        user = next(u for u in saved["users"] if u["username"] == "SkillB")
        self.assertEqual(user["totalPoints"], 0)
        self.assertEqual(user["learnedSkills"], self.DEFAULT + ["tu_ran_hao_qi"])
        self.assertEqual(user["equippedSkills"], ["ai_dui_le", "po_jie", "pao_bu", "tu_ran_hao_qi"])

    def test_market_battle_uses_equipped_skills_and_new_damage(self):
        tok_a, _ = self.register("MarketSkillA")
        tok_b, _ = self.register("MarketSkillB")
        status, data = self.request("POST", "/api/score", {
            "points": 20000, "roundId": "market-skill-a",
        }, token=tok_a)
        self.assertEqual(data["user"]["totalPoints"], 20000)
        status, data = self.request("POST", "/api/skills/learn", {"skillId": "tu_ran_hao_qi"}, token=tok_a)
        self.assertEqual(status, 200, data)
        status, data = self.request("POST", "/api/skills/equip", {
            "skills": ["ai_dui_le", "po_jie", "pao_bu", "tu_ran_hao_qi"],
        }, token=tok_a)
        self.assertEqual(status, 200, data)

        self.request("POST", "/api/market/enter", {}, token=tok_a)
        self.request("POST", "/api/market/enter", {}, token=tok_b)
        self.request("POST", "/api/market/ready", {"ready": True}, token=tok_a)
        status, data = self.request("POST", "/api/market/ready", {"ready": True}, token=tok_b)
        self.assertEqual(status, 200, data)
        match = data["market"]["match"]
        self.assertEqual(match["phase"], "battle")
        self.assertEqual(match["skills"]["MarketSkillA"], ["ai_dui_le", "po_jie", "pao_bu", "tu_ran_hao_qi"])
        self.assertEqual(match["skills"]["MarketSkillB"], self.DEFAULT)
        # 物理伤害 1.7 * 80 - 80 = 56
        status, data = self.request("POST", "/api/market/action", {"skill": "tu_ran_hao_qi"}, token=tok_a)
        self.assertEqual(status, 200, data)
        m = data["market"]["match"]
        # 物理基础伤害 56；10% 概率致命一击 ×1.8（101），两者都接受
        self.assertIn(500 - m["stats"]["MarketSkillB"]["hp"], (56, 101))
        self.assertEqual(m["stats"]["MarketSkillA"]["pp"]["tu_ran_hao_qi"], 24)
        # 对手未携带/未学习 tu_ran_hao_qi
        status, data = self.request("POST", "/api/market/action", {"skill": "tu_ran_hao_qi"}, token=tok_b)
        self.assertEqual(status, 409, data)
        self.assertEqual(data["code"], "SKILL_NOT_EQUIPPED")


class MarketLeaderboardApiTests(ApiTestBase):
    def test_market_leaderboard_starts_at_zero_and_counts_wins(self):
        status, data = self.request("GET", "/api/market/leaderboard")
        self.assertEqual(status, 401)
        self.assertEqual(data["code"], "UNAUTHORIZED")

        tok_a, _ = self.register("BoardA")
        tok_b, _ = self.register("BoardB")

        status, data = self.request("GET", "/api/market/leaderboard", token=tok_a)
        self.assertEqual(status, 200)
        self.assertEqual(data["total"], 2)
        rows = {row["username"]: row for row in data["leaderboard"]}
        for name in ("BoardA", "BoardB"):
            self.assertEqual(rows[name], {
                "rank": 1, "username": name, "wins": 0, "games": 0, "winRate": 0.0,
            })

        # 对战中对手离开：留下的玩家获胜，双方各记一场
        self.request("POST", "/api/market/enter", {}, token=tok_a)
        self.request("POST", "/api/market/enter", {}, token=tok_b)
        self.request("POST", "/api/market/ready", {"ready": True}, token=tok_a)
        status, data = self.request("POST", "/api/market/ready", {"ready": True}, token=tok_b)
        self.assertEqual(data["market"]["phase"], "battle")
        status, data = self.request("POST", "/api/market/leave", {}, token=tok_b)
        self.assertEqual(status, 200)

        status, data = self.request("GET", "/api/market/leaderboard", token=tok_a)
        self.assertEqual(status, 200)
        board = data["leaderboard"]
        self.assertEqual(board[0], {
            "rank": 1, "username": "BoardA", "wins": 1, "games": 1, "winRate": 100.0,
        })
        self.assertEqual(board[1], {
            "rank": 2, "username": "BoardB", "wins": 0, "games": 1, "winRate": 0.0,
        })

        with open(self.admin_file, "r", encoding="utf-8") as f:
            saved = json.load(f)
        user_a = next(u for u in saved["users"] if u["username"] == "BoardA")
        user_b = next(u for u in saved["users"] if u["username"] == "BoardB")
        self.assertEqual((user_a["marketWins"], user_a["marketGames"]), (1, 1))
        self.assertEqual((user_b.get("marketWins", 0), user_b["marketGames"]), (0, 1))


if __name__ == "__main__":
    unittest.main()
