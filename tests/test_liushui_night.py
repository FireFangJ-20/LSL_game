"""流水夜行（第六槽）服务端测试：准入、元数据、在线状态与圈速排行榜。"""

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import config
from app.application import create_application
from app.errors import ApiError, DataFileError


class LiuShuiNightApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = create_application(admin_file=os.path.join(self.temp.name, "admin.json"))
        self.app.initialize()
        self.app.storage.save({"users": [
            {"username": "囧哥", "password": "test1234", "totalPoints": 10},
            {"username": "路人甲", "password": "test1234", "totalPoints": 20},
        ]})
        self.tester = self.app.sessions.create("囧哥")
        self.other = self.app.sessions.create("路人甲")

    def req(self, method, path, token=None, body=None, version=True):
        headers = {}
        if version:
            headers.update({"X-LSL-Version": config.VERSION, "X-LSL-Code": config.VERSION_CODE})
        if token:
            headers["Authorization"] = "Bearer " + token
        return self.app.router.dispatch(
            method, path, headers=headers,
            raw_body=json.dumps(body).encode("utf-8") if body is not None else b"",
        )

    def test_registry_meta_and_sixth_slot(self):
        games = [g.id for g in self.app.games.all()]
        self.assertEqual(games, ["lol_ge", "market", "liushui_zhishang", "chat_runner",
                                 "military_club_split", "liushui_night"])
        game = self.app.games.get("liushui_night")
        self.assertIsNotNone(game)
        status, data = self.req("GET", "/api/games", token=self.other)
        self.assertEqual(status, 200)
        card = next(g for g in data["games"] if g["id"] == "liushui_night")
        self.assertEqual((card["order"], card["name"], card["status"]), (6, "流水夜行", "available"))
        self.assertEqual(card["tag"], "第一视角驾驶")

    def test_access_open_to_all_logged_in_accounts(self):
        for token in (self.tester, self.other):
            status, data = self.req("GET", "/api/liushui_night/access", token=token)
            self.assertEqual(status, 200)
            self.assertTrue(data["allowed"])
            self.assertEqual(data["gameId"], "liushui_night")
            self.assertEqual(data["message"], "")

        with self.assertRaises(ApiError) as err:
            self.req("GET", "/api/liushui_night/access")
        self.assertEqual(err.exception.status, 401)
        self.assertEqual(err.exception.code, "UNAUTHORIZED")

        with self.assertRaises(ApiError) as err:
            self.req("GET", "/api/liushui_night/access", token=self.tester, version=False)
        self.assertEqual(err.exception.code, "VERSION_OUTDATED")

    def test_presence_and_heartbeat_accept_liushui_night(self):
        status, data = self.req("POST", "/api/presence/heartbeat", token=self.tester,
                                body={"gameId": "liushui_night"})
        self.assertEqual(status, 200)
        self.assertEqual(data["gameId"], "liushui_night")
        status, data = self.req("GET", "/api/users", token=self.other)
        self.assertEqual(status, 200)
        row = next(u for u in data["users"] if u["username"] == "囧哥")
        self.assertEqual((row["status"], row["gameId"], row["gameName"]),
                         ("ingame", "liushui_night", "流水夜行"))

    def test_no_unexpected_extra_endpoints(self):
        with self.assertRaises(ApiError) as err:
            self.req("GET", "/api/liushui_night/score", token=self.other)
        self.assertEqual(err.exception.status, 404)
        self.assertEqual(err.exception.code, "NOT_FOUND")

    def test_leaderboard_empty_and_auth_guards(self):
        status, data = self.req("GET", "/api/liushui_night/leaderboard", token=self.tester)
        self.assertEqual(status, 200)
        self.assertEqual(data["gameId"], "liushui_night")
        self.assertEqual(data["leaderboard"], [])
        self.assertEqual(data["total"], 0)

        with self.assertRaises(ApiError) as err:
            self.req("GET", "/api/liushui_night/leaderboard")
        self.assertEqual(err.exception.status, 401)
        self.assertEqual(err.exception.code, "UNAUTHORIZED")

        with self.assertRaises(ApiError) as err:
            self.req("GET", "/api/liushui_night/leaderboard", token=self.tester, version=False)
        self.assertEqual(err.exception.code, "VERSION_OUTDATED")

    def test_submit_lap_for_any_account_and_keep_best(self):
        status, data = self.req("POST", "/api/liushui_night/lap", token=self.other,
                                body={"lapTime": 120.25})
        self.assertEqual(status, 200)
        self.assertEqual(data["bestLap"], 120.25)
        self.assertTrue(data["isPersonalBest"])
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["leaderboard"][0]["username"], "路人甲")

        for bad in (None, "100", True, -1, 10, 64.99, 3600.01, float("nan"), float("inf")):
            with self.assertRaises(ApiError) as err:
                self.req("POST", "/api/liushui_night/lap", token=self.tester, body={"lapTime": bad})
            self.assertEqual(err.exception.status, 400, msg=str(bad))
            self.assertEqual(err.exception.code, "INVALID_LAP_TIME")

        status, data = self.req("POST", "/api/liushui_night/lap", token=self.tester,
                                body={"lapTime": 102.4567})
        self.assertEqual(status, 200)
        self.assertEqual(data["bestLap"], 102.457)
        self.assertTrue(data["isPersonalBest"])
        self.assertEqual(data["total"], 2)
        row = data["leaderboard"][0]
        self.assertEqual((row["rank"], row["username"], row["lapTime"]), (1, "囧哥", 102.457))

        status, data = self.req("POST", "/api/liushui_night/lap", token=self.tester,
                                body={"lapTime": 108})
        self.assertEqual(status, 200)
        self.assertEqual(data["bestLap"], 102.457)
        self.assertFalse(data["isPersonalBest"])

        status, data = self.req("POST", "/api/liushui_night/lap", token=self.tester,
                                body={"lapTime": 98.2})
        self.assertEqual(status, 200)
        self.assertEqual(data["bestLap"], 98.2)
        self.assertTrue(data["isPersonalBest"])

        with self.app.storage.lock:
            db = self.app.storage.load()
        user = self.app.storage.find_user(db, "囧哥")
        self.assertEqual(user["liushuiNightBestLap"], 98.2)

        # 普通账号同样可以查看排行榜
        status, data = self.req("GET", "/api/liushui_night/leaderboard", token=self.other)
        self.assertEqual(status, 200)
        self.assertEqual(data["leaderboard"][0]["username"], "囧哥")
        self.assertEqual(data["total"], 2)

    def test_leaderboard_sorting_ties_and_validation(self):
        self.app.storage.save({"users": [
            {"username": "囧哥", "password": "test1234", "totalPoints": 10,
             "liushuiNightBestLap": 101.5},
            {"username": "路人甲", "password": "test1234", "totalPoints": 20,
             "liushuiNightBestLap": 99.25},
            {"username": "路人乙", "password": "test1234", "totalPoints": 30,
             "liushuiNightBestLap": 101.5},
            {"username": "无圈速", "password": "test1234", "totalPoints": 40},
        ]})
        status, data = self.req("GET", "/api/liushui_night/leaderboard", token=self.tester)
        self.assertEqual(status, 200)
        self.assertEqual(data["total"], 3)
        rows = [(r["rank"], r["username"], r["lapTime"]) for r in data["leaderboard"]]
        self.assertEqual(rows, [
            (1, "路人甲", 99.25),
            (2, "囧哥", 101.5),
            (2, "路人乙", 101.5),
        ])
        with open(self.app.storage.path, "w", encoding="utf-8") as f:
            json.dump({"users": [{"username": "bad", "password": "p", "totalPoints": 0,
                                  "liushuiNightBestLap": -3}]}, f)
        with self.assertRaises(DataFileError):
            self.app.storage.load()


if __name__ == "__main__":
    unittest.main()
