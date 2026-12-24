"""LOL哥真胆大通关掉落与农贸市场 10000 积分奖励测试。"""

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import create_application, config
from app.games.lol_ge import (
    BOOSTED_DROP_CHANCE,
    COMPLETION_DROP_CHANCE,
    DROP_ELEMENT_TABLE,
    LOLGeGame,
    current_drop_chance,
    in_boost_window,
)
from app.games.market_engine import WIN_POINTS
from app.http_server import create_http_server
from app.pets import WAREHOUSE_CAPACITY, add_pet, default_pets
from app.skills import DEFAULT_EQUIPPED_SKILLS


class SeqRng:
    def __init__(self, values):
        self.values = list(values)
        self.index = 0

    def random(self):
        value = self.values[min(self.index, len(self.values) - 1)]
        self.index += 1
        return value


OFF_PEAK = datetime(2026, 12, 21, 12, 0, 0)
BOOST_TIME = datetime(2026, 12, 21, 23, 5, 0)


class LolDropLogicTests(unittest.TestCase):
    def test_drop_probabilities_and_element_weights(self):
        self.assertEqual(COMPLETION_DROP_CHANCE, 0.20)
        self.assertEqual(BOOSTED_DROP_CHANCE, 0.80)
        self.assertEqual(
            DROP_ELEMENT_TABLE,
            (("water", 0.30), ("fire", 0.30), ("grass", 0.30), ("coco", 0.10)),
        )
        self.assertAlmostEqual(sum(weight for _, weight in DROP_ELEMENT_TABLE), 1.0)

    def test_boost_window_boundaries(self):
        cases = [
            (datetime(2026, 12, 21, 22, 59, 59), False),
            (datetime(2026, 12, 21, 23, 0, 0), True),
            (datetime(2026, 12, 21, 23, 15, 0), True),
            (datetime(2026, 12, 21, 23, 29, 59), True),
            (datetime(2026, 12, 21, 23, 30, 0), False),
            (datetime(2026, 12, 21, 23, 31, 0), False),
            (datetime(2026, 12, 22, 0, 0, 0), False),
        ]
        for moment, expected in cases:
            self.assertEqual(in_boost_window(moment), expected, moment)
        self.assertEqual(current_drop_chance(datetime(2026, 12, 21, 22, 59)), 0.20)
        self.assertEqual(current_drop_chance(datetime(2026, 12, 21, 23, 0)), 0.80)
        self.assertEqual(current_drop_chance(datetime(2026, 12, 21, 23, 30)), 0.20)

    def test_twenty_percent_threshold(self):
        # 非限时时段：第一个随机数 >= 0.20 不掉落，也不再消耗系别随机数
        game = LOLGeGame(rng=SeqRng([0.20, 0.0]), now=lambda: OFF_PEAK)
        self.assertIsNone(game.roll_drop_element())
        game = LOLGeGame(rng=SeqRng([0.1999, 0.0]), now=lambda: OFF_PEAK)
        self.assertEqual(game.roll_drop_element(), "water")
        # 平时 0.5 命中不到掉落
        game = LOLGeGame(rng=SeqRng([0.5, 0.0]), now=lambda: OFF_PEAK)
        self.assertIsNone(game.roll_drop_element())

    def test_eighty_percent_threshold_during_boost_window(self):
        game = LOLGeGame(rng=SeqRng([0.7999, 0.0]), now=lambda: BOOST_TIME)
        self.assertEqual(game.roll_drop_element(), "water")
        game = LOLGeGame(rng=SeqRng([0.80, 0.0]), now=lambda: BOOST_TIME)
        self.assertIsNone(game.roll_drop_element())
        # 平时不掉落的 0.5 在限时时段会掉落
        game = LOLGeGame(rng=SeqRng([0.5, 0.0]), now=lambda: OFF_PEAK)
        self.assertIsNone(game.roll_drop_element())
        game = LOLGeGame(rng=SeqRng([0.5, 0.0]), now=lambda: BOOST_TIME)
        self.assertEqual(game.roll_drop_element(), "water")
        # 也可以直接给单次调用传入时间
        game = LOLGeGame(rng=SeqRng([0.5, 0.95]))
        self.assertEqual(game.roll_drop_element(now=BOOST_TIME), "coco")

    def test_element_boundaries_30_30_30_10(self):
        cases = [
            (0.0, "water"),
            (0.2999, "water"),
            (0.30, "fire"),
            (0.5999, "fire"),
            (0.60, "grass"),
            (0.8999, "grass"),
            (0.90, "coco"),
            (0.9999, "coco"),
        ]
        for roll, expected in cases:
            game = LOLGeGame(rng=SeqRng([0.05, roll]), now=lambda: OFF_PEAK)
            self.assertEqual(game.roll_drop_element(), expected, roll)

    def test_on_score_recorded_adds_pet_to_warehouse_with_defaults(self):
        user = {"username": "DropA", "password": "pass1234", "totalPoints": 0, "pets": default_pets()}
        game = LOLGeGame(rng=SeqRng([0.05, 0.95]), now=lambda: OFF_PEAK)
        dropped = game.on_score_recorded(user)
        self.assertIsNotNone(dropped)
        self.assertEqual(dropped["element"], "coco")
        self.assertEqual(dropped["elementLabel"], "可可系")
        self.assertEqual(dropped["location"], "warehouse")
        self.assertFalse(dropped["assembled"])
        self.assertEqual(dropped["learnedSkills"], list(DEFAULT_EQUIPPED_SKILLS))
        self.assertEqual(dropped["equippedSkills"], list(DEFAULT_EQUIPPED_SKILLS))
        self.assertEqual(len(user["pets"]), 4)
        warehouse = [pet for pet in user["pets"] if pet["location"] == "warehouse"]
        self.assertEqual(len(warehouse), 1)
        self.assertEqual(warehouse[0]["id"], dropped["id"])
        self.assertEqual(warehouse[0]["element"], "coco")

        # 不触发掉落时不新增囧哥
        before = len(user["pets"])
        game2 = LOLGeGame(rng=SeqRng([0.20]), now=lambda: OFF_PEAK)
        self.assertIsNone(game2.on_score_recorded(user))
        self.assertEqual(len(user["pets"]), before)

    def test_boost_window_triggers_drop_at_fifty_percent_roll(self):
        user = {"username": "DropBoost", "password": "pass1234", "totalPoints": 0, "pets": default_pets()}
        game = LOLGeGame(rng=SeqRng([0.5, 0.0]), now=lambda: BOOST_TIME)
        dropped = game.on_score_recorded(user)
        self.assertIsNotNone(dropped)
        self.assertEqual(dropped["element"], "water")

    def test_legacy_user_gets_initial_pets_and_drop(self):
        user = {"username": "DropOld", "password": "pass1234", "totalPoints": 0}
        game = LOLGeGame(rng=SeqRng([0.01, 0.30]), now=lambda: OFF_PEAK)
        dropped = game.on_score_recorded(user)
        self.assertEqual(dropped["element"], "fire")
        self.assertEqual(dropped["location"], "warehouse")
        backpack = [pet for pet in user["pets"] if pet["location"] == "backpack"]
        warehouse = [pet for pet in user["pets"] if pet["location"] == "warehouse"]
        self.assertEqual([pet["element"] for pet in backpack], ["water", "fire", "grass"])
        self.assertEqual(len(warehouse), 1)

    def test_warehouse_full_drop_is_skipped_without_crash(self):
        user = {"username": "DropFull", "password": "pass1234", "totalPoints": 0, "pets": default_pets()}
        for _ in range(WAREHOUSE_CAPACITY):
            add_pet(user, "water", location="warehouse")
        self.assertEqual(len(user["pets"]), 3 + WAREHOUSE_CAPACITY)
        game = LOLGeGame(rng=SeqRng([0.01, 0.0]), now=lambda: OFF_PEAK)
        self.assertIsNone(game.on_score_recorded(user))
        self.assertEqual(len(user["pets"]), 3 + WAREHOUSE_CAPACITY)

    def test_market_winner_reward_is_10000(self):
        self.assertEqual(WIN_POINTS, 10000)


class LolDropApiTests(unittest.TestCase):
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

    def setUp(self):
        self.set_time(OFF_PEAK)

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

    def set_rng(self, values):
        self.application.games.get("lol_ge")._rng = SeqRng(values)

    def set_time(self, moment):
        self.application.games.get("lol_ge")._now = lambda: moment

    def test_runner_warehouse_score_and_drop_limits(self):
        token = self.register("RunnerDrop")
        game = self.application.games.get("chat_runner")
        rng = SeqRng([0.1999, 0.95, 0.20])
        self.addCleanup(setattr, game, "_rng", game._rng)
        game._rng = rng
        win = dict(gameId="chat_runner", success=True, stage=1, tired=0, points=10000, roundId="runner-good")
        for invalid in (dict(success=False), dict(roundId=""), dict(points=1500), dict(points=0),
                        dict(stage=2), dict(stage=3), dict(stage=True), dict(points=20000),
                        dict(tired=1, points=9950), dict(tired=100, points=5000),
                        dict(tired=-2, points=5100), dict(tired=24), dict(tired=False)):
            status, _ = self.request("POST", "/api/score", {**win, **invalid}, token=token)
            self.assertEqual(status, 400)
        self.assertEqual(rng.index, 0)
        status, data = self.request("POST", "/api/score", win, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["added"], 10000)
        self.assertEqual(data["droppedPet"]["element"], "coco")
        self.assertEqual(data["droppedPet"]["location"], "warehouse")
        _, duplicate = self.request("POST", "/api/score", win, token=token)
        self.assertTrue(duplicate["duplicate"])
        self.assertIsNone(duplicate["droppedPet"])
        self.assertEqual(rng.index, 2)
        status, miss = self.request("POST", "/api/score", dict(
            win, roundId="runner-2", stage=2, tired=24, points=17600), token=token)
        self.assertEqual(status, 200)
        self.assertIsNone(miss["droppedPet"])
        self.assertEqual(miss["added"], 17600)
        self.assertEqual(miss["user"]["totalPoints"], 27600)
        _, pets = self.request("GET", "/api/pets", token=token)
        self.assertEqual(pets["warehouseCount"], 1)

    def test_runner_third_stage_scaled_limit_and_score(self):
        token = self.register("RunnerSkills")
        win = dict(gameId="chat_runner", stage=3, roundId="runner-manga", success=True,
                   tired=105, tiredMax=140, points=18750)
        for invalid in (dict(stage=2), dict(tiredMax=141), dict(tiredMax=220),
                        dict(tired=140), dict(points=30000), dict(tiredMax=True)):
            status, _ = self.request("POST", "/api/score", {**win, **invalid}, token=token)
            self.assertEqual(status, 400)
        status, data = self.request("POST", "/api/score", win, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["added"], 18750)
        status, full = self.request("POST", "/api/score", dict(
            win, roundId="runner-perfect", tired=0, tiredMax=200, points=30000), token=token)
        self.assertEqual(status, 200, full)
        self.assertEqual(full["user"]["totalPoints"], 48750)

    def test_runner_fourth_stage_scoring_and_retry(self):
        token = self.register("RunnerShadow")
        win = dict(gameId="chat_runner", stage=4, roundId="shadow", success=True,
                   tired=105, tiredMax=140, points=25000)
        for invalid in (dict(stage=5), dict(tiredMax=220), dict(points=40000), dict(success=False)):
            status, _ = self.request("POST", "/api/score", {**win, **invalid}, token=token)
            self.assertEqual(status, 400)
        for added in (25000, 0):
            status, data = self.request("POST", "/api/score", win, token=token)
            self.assertEqual(status, 200, data)
            self.assertEqual(data["added"], added)
            self.assertEqual(data["user"]["totalPoints"], 25000)
        status, full = self.request("POST", "/api/score", dict(
            win, roundId="shadow-perfect", tired=0, points=40000), token=token)
        self.assertEqual(status, 200)
        self.assertEqual(full["added"], 40000)

    def test_runner_boss_needs_defeat_and_grants_title_once(self):
        token = self.register("RunnerBoss")
        win = dict(gameId="chat_runner", stage=5, roundId="boss", success=True,
                   tired=0, tiredMax=100, points=50000)
        for hp in (None, 1, False, -1):
            status, _ = self.request("POST", "/api/score", dict(win, bossHp=hp), token=token)
            self.assertEqual(status, 400)
        for rid, added, unlock in (("boss", 50000, True), ("boss", 0, False), ("again", 50000, False)):
            status, data = self.request("POST", "/api/score", dict(win, roundId=rid, bossHp=0), token=token)
            self.assertEqual(status, 200, data)
            self.assertEqual(data["added"], added)
            self.assertEqual(any(t["name"] == "水肥足啊" for t in data["unlockedTitles"]), unlock)
        status, data = self.request("POST", "/api/titles/equip", {"titleId":"shui_fei_zu_a"}, token=token)
        self.assertEqual(status, 200, data)

    def test_successful_completion_drop_persists_and_deduplicates(self):
        token = self.register("DropApiA")
        status, data = self.request("GET", "/api/pets", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(data["backpackCount"], 3)
        self.assertEqual(data["warehouseCount"], 0)

        # 第一次随机数 0.05 < 0.20 触发掉落；系别 0.95 -> 可可系
        self.set_rng([0.05, 0.95])
        status, data = self.request("POST", "/api/score", {
            "points": 120, "roundId": "lol-win-1", "gameId": "lol_ge", "success": True,
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertFalse(data["duplicate"])
        self.assertEqual(data["added"], 120)
        self.assertEqual(data["user"]["totalPoints"], 120)
        dropped = data["droppedPet"]
        self.assertIsNotNone(dropped)
        self.assertEqual(dropped["element"], "coco")
        self.assertEqual(dropped["fullName"], "可可系囧哥")
        self.assertEqual(dropped["location"], "warehouse")
        self.assertEqual(dropped["learnedSkills"], list(DEFAULT_EQUIPPED_SKILLS))

        status, data = self.request("GET", "/api/pets", token=token)
        self.assertEqual(data["backpackCount"], 3)
        self.assertEqual(data["warehouseCount"], 1)
        self.assertEqual(data["warehouse"][0]["id"], dropped["id"])
        self.assertEqual(data["warehouse"][0]["element"], "coco")

        # 同一 roundId 重复上报：不加分、不重复掉落
        self.set_rng([0.01, 0.01])
        status, data = self.request("POST", "/api/score", {
            "points": 120, "roundId": "lol-win-1", "gameId": "lol_ge", "success": True,
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertTrue(data["duplicate"])
        self.assertEqual(data["added"], 0)
        self.assertIsNone(data["droppedPet"])
        status, data = self.request("GET", "/api/pets", token=token)
        self.assertEqual(data["warehouseCount"], 1)

        # 失败未通关：即使随机数命中也不掉落
        self.set_rng([0.01, 0.01])
        status, data = self.request("POST", "/api/score", {
            "points": 30, "roundId": "lol-fail-1", "gameId": "lol_ge", "success": False,
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertIsNone(data["droppedPet"])
        self.assertEqual(data["user"]["totalPoints"], 150)
        status, data = self.request("GET", "/api/pets", token=token)
        self.assertEqual(data["warehouseCount"], 1)

        # 未显式传 gameId 的 success=true 默认按 lol_ge 处理，掉落水系
        self.set_rng([0.01, 0.0])
        status, data = self.request("POST", "/api/score", {
            "points": 10, "roundId": "lol-win-2", "success": True,
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["droppedPet"]["element"], "water")
        status, data = self.request("GET", "/api/pets", token=token)
        self.assertEqual(data["warehouseCount"], 2)

        # 非布尔 success 参数拒绝
        status, data = self.request("POST", "/api/score", {
            "points": 10, "roundId": "bad-success", "success": "yes",
        }, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INVALID_SUCCESS")

        # 持久化到 admin.json
        with open(self.admin_file, "r", encoding="utf-8") as f:
            saved = json.load(f)
        user = next(u for u in saved["users"] if u["username"] == "DropApiA")
        self.assertEqual(sum(1 for p in user["pets"] if p["location"] == "warehouse"), 2)
        self.assertEqual(len(user["pets"]), 5)

    def test_boost_window_completion_drop_via_api(self):
        token = self.register("DropApiBoost")
        # 23:05 处于限时提升时段，0.5 的随机数也能触发掉落
        self.set_time(BOOST_TIME)
        self.set_rng([0.5, 0.0])
        status, data = self.request("POST", "/api/score", {
            "points": 60, "roundId": "lol-boost-1", "gameId": "lol_ge", "success": True,
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertIsNotNone(data["droppedPet"])
        self.assertEqual(data["droppedPet"]["element"], "water")
        self.assertEqual(data["droppedPet"]["location"], "warehouse")

        # 大厅卡片元数据同步说明限时提升规则
        status, data = self.request("GET", "/api/games", token=token)
        self.assertEqual(status, 200, data)
        lol_meta = next(item for item in data["games"] if item["id"] == "lol_ge")
        self.assertIn("23:00-23:30", lol_meta["description"])
        self.assertIn("80%", lol_meta["description"])


if __name__ == "__main__":
    unittest.main()
