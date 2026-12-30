"""HTTP 接口集成测试（启动真实 HTTP 服务，使用临时 admin.json，不触碰线上数据）。

运行方式：
    cd /root/game
    python3 -m unittest discover -s tests -v
"""

import gzip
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
    def test_battle_ui_assets_and_audio_range_are_served(self):
        req = urllib.request.Request(self.base + "/audio/seer.mp3", headers={"Range": "bytes=0-15"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            self.assertEqual(resp.status, 206)
            self.assertEqual(resp.headers.get("Content-Type"), "audio/mpeg")
            self.assertEqual(resp.headers.get("Accept-Ranges"), "bytes")
            self.assertTrue(resp.headers.get("Content-Range", "").startswith("bytes 0-15/"))
            self.assertEqual(len(resp.read()), 16)
        for path in (
            "/css/battle_ui.css", "/js/core/battle_ui.js", "/img/hero/hero-fire.png",
            "/css/items.css", "/js/core/items.js",
            "/css/chat_runner.css", "/js/games/chat_runner_scene.js",
            "/js/games/chat_runner_walls.js", "/js/games/chat_runner_level.js",
            "/js/games/chat_runner.js", "/js/games/chat_runner_skills.js",
            "/img/chat_runner/canteen.svg", "/img/chat_runner/farm.svg", "/img/chat_runner/manga.svg",
            "/js/games/chat_runner_boss.js", "/img/chat_runner/dawn.svg",
            "/img/chat_runner/shadow.svg", "/audio/chat_runner_guitar.mp3",
            "/img/chat_runner/jiong.jpg", "/img/chat_runner/lanzhou.png", "/img/chat_runner/cow.png",
            "/img/chat_runner/lanzhou-daydream.png",
            "/css/liushui_night.css", "/js/games/liushui_night.js",
            "/js/games/liushui_night/main.js", "/js/games/liushui_night/track.js",
            "/js/games/liushui_night/city.js", "/js/games/liushui_night/vehicle.js",
            "/js/games/liushui_night/audio.js", "/js/games/liushui_night/textures.js",
            "/js/vendor/three/build/three.module.js", "/js/vendor/three/build/three.core.js",
            "/js/vendor/three/examples/jsm/postprocessing/EffectComposer.js",
            "/js/vendor/three/examples/jsm/postprocessing/UnrealBloomPass.js",
            "/img/liushui_night/loading.png", "/img/liushui_night/cockpit.png",
        ):
            with urllib.request.urlopen(self.base + path, timeout=8) as resp:
                self.assertEqual(resp.status, 200)
                self.assertGreater(len(resp.read()), 100)
        with urllib.request.urlopen(self.base + "/img/hero/hero-fire.png", timeout=8) as resp:
            self.assertEqual(resp.headers.get("Content-Type"), "image/png")
        with urllib.request.urlopen(self.base + "/img/liushui_night/loading.png", timeout=8) as resp:
            self.assertEqual(resp.headers.get("Content-Type"), "image/png")
            self.assertGreater(len(resp.read()), 100000)
        with urllib.request.urlopen(self.base + "/img/liushui_night/cockpit.png", timeout=8) as resp:
            self.assertEqual(resp.headers.get("Content-Type"), "image/png")
            self.assertGreater(len(resp.read()), 100000)

    def test_static_gzip_etag_and_range(self):
        target = "/js/games/liushui_night.js"
        req = urllib.request.Request(self.base + target, headers={"Accept-Encoding": "gzip"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get("Content-Encoding"), "gzip")
            self.assertIn("Accept-Encoding", resp.headers.get("Vary", ""))
            etag = resp.headers.get("ETag")
            self.assertTrue(etag)
            body = gzip.decompress(resp.read()).decode("utf-8")
            self.assertIn("LSL.games.register", body)
        # 未变化时 ETag 命中 304，不再重传资源
        req = urllib.request.Request(self.base + target, headers={"If-None-Match": etag})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=8)
        self.assertEqual(ctx.exception.code, 304)
        self.assertEqual(ctx.exception.headers.get("ETag"), etag)
        ctx.exception.close()
        # 图片同样支持 ETag 缓存
        req = urllib.request.Request(self.base + "/img/liushui_night/loading.png")
        with urllib.request.urlopen(req, timeout=8) as resp:
            image_etag = resp.headers.get("ETag")
            self.assertTrue(image_etag)
            resp.read()
        req = urllib.request.Request(self.base + "/img/liushui_night/loading.png", headers={"If-None-Match": image_etag})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=8)
        self.assertEqual(ctx.exception.code, 304)
        ctx.exception.close()
        # Range 请求保持原始字节，不使用 gzip
        req = urllib.request.Request(self.base + target, headers={"Range": "bytes=0-9", "Accept-Encoding": "gzip"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            self.assertEqual(resp.status, 206)
            self.assertIsNone(resp.headers.get("Content-Encoding"))
            self.assertEqual(len(resp.read()), 10)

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

    def test_games_metadata_has_six_slots(self):
        token, _ = self.register("GamesUser")
        status, data = self.request("GET", "/api/games", token=token)
        self.assertEqual(status, 200)
        games = data["games"]
        self.assertEqual(
            [g["id"] for g in games],
            ["lol_ge", "market", "liushui_zhishang", "chat_runner", "military_club_split", "liushui_night"],
        )
        self.assertEqual(
            [g["status"] for g in games],
            ["available"] * 6,
        )
        self.assertEqual((games[3]["order"], games[3]["name"]), (4, "灵跑"))
        self.assertEqual(games[3]["chips"], ["诶对了", "突然好奇", "hello"])
        self.assertEqual(games[2]["name"], "流水之殇")
        self.assertEqual(games[2]["order"], 3)
        self.assertEqual((games[4]["order"], games[4]["tag"]), (5, "单人剧情谈判"))
        self.assertEqual((games[5]["order"], games[5]["name"], games[5]["tag"]), (6, "流水夜行", "第一视角驾驶"))
        self.assertEqual([g["action_label"] for g in games[4:]], ["进入回忆", "开始夜行"])
        for game in games:
            for field in ("order", "name", "tag", "emoji", "description", "chips",
                          "footer_note", "action_label", "action_icon", "status", "theme"):
                self.assertIn(field, game, "missing meta field %s in %s" % (field, game.get("id")))
        # 未登录不可访问大厅数据
        status, _ = self.request("GET", "/api/games")
        self.assertEqual(status, 401)


    def test_legacy_skill_library_endpoints_removed(self):
        token, _ = self.register("NoSkillLib")
        status, data = self.request("GET", "/api/skills/library", token=token)
        self.assertEqual(status, 404)
        self.assertEqual(data["code"], "NOT_FOUND")
        status, data = self.request("POST", "/api/skills/learn", {"skillId": "tu_ran_hao_qi"}, token=token)
        self.assertEqual(status, 404)
        self.assertEqual(data["code"], "NOT_FOUND")
        status, data = self.request("POST", "/api/skills/equip", {"skills": ["ai_dui_le"]}, token=token)
        self.assertEqual(status, 404)
        self.assertEqual(data["code"], "NOT_FOUND")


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
            {"rank": 1, "username": "ScoreB", "title": None},
            {"rank": 2, "username": "ScoreA", "title": None},
            {"rank": 2, "username": "ScoreC", "title": None},
        ])
        self.assertNotIn("totalPoints", json.dumps(data))
        for row in data["leaderboard"]:
            self.assertEqual(set(row.keys()), {"rank", "username", "title"})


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
        self.assertEqual((stat["hp"], stat["maxHp"], stat["level"]), (150, 150, 1))
        self.assertEqual(match["team"]["MarketA"][0]["level"], 1)
        self.assertEqual(match["team"]["MarketA"][0]["maxHp"], 150)
        self.assertEqual((stat["atk"], stat["def"], stat["spa"], stat["spd"], stat["spe"]),
                         (80, 80, 100, 90, 100))
        self.assertEqual(stat["stages"], {"atk": 0, "def": 0, "spa": 0, "spd": 0, "spe": 0})
        self.assertEqual(stat["pp"]["ai_dui_le"], 40)
        self.assertEqual(match["skills"]["MarketA"],
                         ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la"])
        # 接口附带技能基础信息表（24 个技能）
        self.assertEqual(len(data["skillMeta"]), 24)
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
        self.assertEqual(len(data["skillMeta"]), 24)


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
            "username": "PresenceA", "status": "online", "gameId": None, "gameName": None, "title": None,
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
            "title": None,
        })
        self.assertEqual(rows["PresenceB"]["status"], "online")
        self.assertEqual((data["online"], data["ingame"], data["offline"]), (1, 1, 0))

        # 已移除的第四槽占位 ID、尚未开放的预留席位与不存在的游戏均无效
        for bad_id in ("slot_4", "slot_5", "slot_6", "not_a_game"):
            status, data = self.request("POST", "/api/presence/heartbeat", {"gameId": bad_id}, token=tok_a)
            self.assertEqual(status, 400, data)
            self.assertEqual(data["code"], "INVALID_GAME")

        # 流水之殇已上线，允许上报当前游戏
        status, data = self.request("POST", "/api/presence/heartbeat", {"gameId": "liushui_zhishang"}, token=tok_a)
        self.assertEqual(status, 200)
        self.assertEqual(data["gameId"], "liushui_zhishang")
        status, data = self.request("GET", "/api/users", token=tok_b)
        rows = {row["username"]: row for row in data["users"]}
        self.assertEqual(rows["PresenceA"]["gameId"], "liushui_zhishang")
        self.assertEqual(rows["PresenceA"]["gameName"], "流水之殇")

        status, data = self.request("POST", "/api/presence/heartbeat", {"gameId": "chat_runner"}, token=tok_a)
        self.assertEqual(status, 200)
        status, data = self.request("GET", "/api/users", token=tok_b)
        rows = {row["username"]: row for row in data["users"]}
        self.assertEqual(rows["PresenceA"]["gameName"], "灵跑")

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
                "rank": 1, "username": name, "wins": 0, "games": 0, "winRate": 0.0, "title": None,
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
            "rank": 1, "username": "BoardA", "wins": 1, "games": 1, "winRate": 100.0, "title": None,
        })
        self.assertEqual(board[1], {
            "rank": 2, "username": "BoardB", "wins": 0, "games": 1, "winRate": 0.0, "title": None,
        })

        with open(self.admin_file, "r", encoding="utf-8") as f:
            saved = json.load(f)
        user_a = next(u for u in saved["users"] if u["username"] == "BoardA")
        user_b = next(u for u in saved["users"] if u["username"] == "BoardB")
        self.assertEqual((user_a["marketWins"], user_a["marketGames"]), (1, 1))
        self.assertEqual((user_b.get("marketWins", 0), user_b["marketGames"]), (0, 1))


if __name__ == "__main__":
    unittest.main()
