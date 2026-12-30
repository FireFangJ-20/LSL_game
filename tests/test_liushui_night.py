"""流水夜行（第六槽）服务端测试：准入控制、元数据与在线状态。"""

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import config
from app.application import create_application
from app.errors import ApiError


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

    def test_access_only_for_tester_account(self):
        status, data = self.req("GET", "/api/liushui_night/access", token=self.tester)
        self.assertEqual(status, 200)
        self.assertTrue(data["allowed"])
        self.assertEqual(data["gameId"], "liushui_night")
        self.assertEqual(data["message"], "")

        status, data = self.req("GET", "/api/liushui_night/access", token=self.other)
        self.assertEqual(status, 200)
        self.assertFalse(data["allowed"])
        self.assertEqual(data["message"], "游戏开发中，敬请期待")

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


if __name__ == "__main__":
    unittest.main()
