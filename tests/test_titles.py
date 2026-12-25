"""v0.2.6 称号系统测试：称号目录、获得条件、装配接口与展示字段。"""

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
from app.errors import DataFileError
from app.games.lol_ge import LOLGeGame
from app.http_server import create_http_server
from app.pets import (
    BACKPACK_CAPACITY,
    WAREHOUSE_CAPACITY,
    add_pet,
    default_pets,
    make_pet,
    sync_pet_titles,
)
from app.storage import AdminStore
from app.titles import (
    TITLE_CE_JING_CHE_SI_JI,
    TITLE_CHONG_PO_MENG_JING,
    TITLE_JIONG_GE_HE_NI_WAN,
    TITLE_KE_KE_XI_LI_DE_JIONG,
    TITLE_LIU_SHUI_LA,
    TITLE_MILITARY_CLUB_SPLIT_S,
    TITLE_LONG_CHANG_DA_SHU,
    TITLE_ORDER,
    TITLE_SHUI_FEI_ZU_A,
    TITLE_TONG_LING_KUAI_PAO,
    TITLE_UMEU_QUN_ZHU,
    TITLE_ZOU_CHU_CHU_ZU_WU,
    equipped_title_id,
    public_title_for_user,
    title_catalog,
    unlock_title,
)


class SeqRng:
    def __init__(self, values):
        self.values = list(values)
        self.index = 0

    def random(self):
        value = self.values[min(self.index, len(self.values) - 1)]
        self.index += 1
        return value


class TitleModelStorageTests(unittest.TestCase):
    def test_title_catalog_defines_initial_titles(self):
        self.assertEqual(
            TITLE_ORDER,
            (
                TITLE_LIU_SHUI_LA,
                TITLE_JIONG_GE_HE_NI_WAN,
                TITLE_ZOU_CHU_CHU_ZU_WU,
                TITLE_LONG_CHANG_DA_SHU,
                TITLE_CE_JING_CHE_SI_JI,
                TITLE_UMEU_QUN_ZHU,
                TITLE_CHONG_PO_MENG_JING,
                TITLE_KE_KE_XI_LI_DE_JIONG,
                TITLE_TONG_LING_KUAI_PAO,
                TITLE_SHUI_FEI_ZU_A,
                TITLE_MILITARY_CLUB_SPLIT_S,
            ),
        )
        catalog = title_catalog()
        by_id = {item["id"]: item for item in catalog}
        self.assertEqual(by_id[TITLE_LIU_SHUI_LA]["name"], "流水啦！")
        self.assertEqual(by_id[TITLE_LIU_SHUI_LA]["description"], "成功进行一次 LOL哥真胆大游戏即可获得")
        self.assertEqual(by_id[TITLE_JIONG_GE_HE_NI_WAN]["name"], "囧哥和你玩")
        self.assertEqual(by_id[TITLE_JIONG_GE_HE_NI_WAN]["description"], "成功获得一只新的囧哥即可获得")
        self.assertEqual(by_id[TITLE_ZOU_CHU_CHU_ZU_WU]["name"], "走出出租屋")
        self.assertEqual(by_id[TITLE_ZOU_CHU_CHU_ZU_WU]["description"], "通关流水之殇第一关「突破出租屋」即可获得")
        self.assertEqual(by_id[TITLE_LONG_CHANG_DA_SHU]["name"], "隆昌大叔")
        self.assertEqual(by_id[TITLE_LONG_CHANG_DA_SHU]["description"], "通关流水之殇第二关「新厂房之战」即可获得")
        self.assertEqual(by_id[TITLE_CE_JING_CHE_SI_JI]["name"], "测井车司机")
        self.assertEqual(by_id[TITLE_CE_JING_CHE_SI_JI]["description"], "通关流水之殇第三关「测井之道」即可获得")
        self.assertEqual(by_id[TITLE_UMEU_QUN_ZHU]["name"], "UMEU群主")
        self.assertEqual(by_id[TITLE_UMEU_QUN_ZHU]["description"], "通关流水之殇第四关「仙贝的试炼」即可获得")
        self.assertEqual(by_id[TITLE_CHONG_PO_MENG_JING]["name"], "冲破梦境")
        self.assertEqual(by_id[TITLE_CHONG_PO_MENG_JING]["description"],
                         "通关流水之殇外传第一关「囧哥的幻境」即可获得")
        self.assertEqual(by_id[TITLE_KE_KE_XI_LI_DE_JIONG]["name"], "可可吸李的囧")
        self.assertEqual(by_id[TITLE_KE_KE_XI_LI_DE_JIONG]["description"], "得到一只可可系的囧哥即可获得")
        self.assertEqual(by_id[TITLE_TONG_LING_KUAI_PAO]["name"], "统领快跑")
        self.assertEqual(by_id[TITLE_TONG_LING_KUAI_PAO]["description"], "背包里放满六只囧哥即可获得")
        self.assertEqual(by_id[TITLE_MILITARY_CLUB_SPLIT_S]["name"], "🥺")
        self.assertEqual(by_id[TITLE_MILITARY_CLUB_SPLIT_S]["emoji"], "")
        for item in catalog:
            for field in ("id", "name", "emoji", "theme", "description"):
                self.assertIn(field, item)

    def test_unlock_and_equip_helpers(self):
        user = {"username": "u", "password": "p", "totalPoints": 0, "pets": default_pets()}
        self.assertEqual(equipped_title_id(user), "")
        self.assertIsNone(public_title_for_user(user))
        self.assertTrue(unlock_title(user, TITLE_LIU_SHUI_LA))
        self.assertFalse(unlock_title(user, TITLE_LIU_SHUI_LA))
        self.assertEqual(user["unlockedTitles"], [TITLE_LIU_SHUI_LA])
        user["equippedTitle"] = TITLE_LIU_SHUI_LA
        self.assertEqual(equipped_title_id(user), TITLE_LIU_SHUI_LA)
        self.assertEqual(public_title_for_user(user)["name"], "流水啦！")
        # 未获得的称号即使写进 equippedTitle 也不会生效
        user["equippedTitle"] = TITLE_JIONG_GE_HE_NI_WAN
        self.assertEqual(equipped_title_id(user), "")
        self.assertIsNone(public_title_for_user(user))

    def test_obtaining_new_pet_unlocks_jiong_title(self):
        user = {"username": "u", "password": "p", "totalPoints": 0, "pets": default_pets()}
        add_pet(user, "water", location="warehouse")
        self.assertIn(TITLE_JIONG_GE_HE_NI_WAN, user["unlockedTitles"])
        # 初始三只囧哥不算新获得称号
        fresh = {"username": "fresh", "password": "p", "totalPoints": 0, "pets": default_pets()}
        self.assertNotIn("unlockedTitles", fresh)

    def test_obtaining_coco_pet_unlocks_coco_title(self):
        user = {"username": "u", "password": "p", "totalPoints": 0, "pets": default_pets()}
        self.assertNotIn(TITLE_KE_KE_XI_LI_DE_JIONG, user.get("unlockedTitles", []))
        add_pet(user, "water", location="warehouse")
        self.assertNotIn(TITLE_KE_KE_XI_LI_DE_JIONG, user["unlockedTitles"])
        add_pet(user, "coco", location="warehouse")
        self.assertIn(TITLE_KE_KE_XI_LI_DE_JIONG, user["unlockedTitles"])
        self.assertIn(TITLE_JIONG_GE_HE_NI_WAN, user["unlockedTitles"])

    def test_full_backpack_unlocks_tong_ling_kuai_pao(self):
        user = {"username": "u", "password": "p", "totalPoints": 0, "pets": default_pets()}
        add_pet(user, "water", location="backpack")
        add_pet(user, "fire", location="backpack")
        # 此时背包 5 只，尚未满 6 只
        self.assertEqual(sum(1 for p in user["pets"] if p["location"] == "backpack"), BACKPACK_CAPACITY - 1)
        self.assertNotIn(TITLE_TONG_LING_KUAI_PAO, user["unlockedTitles"])
        add_pet(user, "grass", location="backpack")
        self.assertEqual(sum(1 for p in user["pets"] if p["location"] == "backpack"), BACKPACK_CAPACITY)
        self.assertIn(TITLE_TONG_LING_KUAI_PAO, user["unlockedTitles"])

    def test_sync_pet_titles_backfills_existing_conditions(self):
        user = {
            "username": "legacy",
            "password": "p",
            "totalPoints": 0,
            "pets": default_pets() + [
                make_pet("pet_0010", "coco", location="warehouse"),
            ],
        }
        self.assertTrue(sync_pet_titles(user))
        self.assertEqual(user["unlockedTitles"], [TITLE_KE_KE_XI_LI_DE_JIONG])
        self.assertFalse(sync_pet_titles(user))

        full_user = {
            "username": "full",
            "password": "p",
            "totalPoints": 0,
            "pets": default_pets() + [
                make_pet("pet_{:04d}".format(i), "water", location="backpack")
                for i in range(4, BACKPACK_CAPACITY + 1)
            ],
        }
        self.assertTrue(sync_pet_titles(full_user))
        self.assertIn(TITLE_TONG_LING_KUAI_PAO, full_user["unlockedTitles"])

    def test_lol_completion_unlocks_title_even_without_drop(self):
        user = {"username": "u", "password": "p", "totalPoints": 0, "pets": default_pets()}
        game = LOLGeGame(rng=SeqRng([0.99]))
        self.assertIsNone(game.on_score_recorded(user))
        self.assertEqual(user["unlockedTitles"], [TITLE_LIU_SHUI_LA])

    def test_lol_completion_with_full_warehouse_still_unlocks_completion_title(self):
        user = {"username": "u", "password": "p", "totalPoints": 0, "pets": default_pets()}
        for _ in range(WAREHOUSE_CAPACITY):
            add_pet(user, "water", location="warehouse")
        user["unlockedTitles"] = []
        user["equippedTitle"] = ""
        game = LOLGeGame(rng=SeqRng([0.01, 0.0]))
        self.assertIsNone(game.on_score_recorded(user))
        self.assertEqual(user["unlockedTitles"], [TITLE_LIU_SHUI_LA])

    def test_storage_roundtrip_and_validation(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "admin.json")
            data = {"users": [{
                "username": "keeper",
                "password": "pass1234",
                "totalPoints": 0,
                "unlockedTitles": [TITLE_LIU_SHUI_LA, TITLE_JIONG_GE_HE_NI_WAN],
                "equippedTitle": TITLE_JIONG_GE_HE_NI_WAN,
            }]}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            store = AdminStore(path)
            loaded = store.load()
            user = loaded["users"][0]
            self.assertEqual(user["unlockedTitles"], [TITLE_LIU_SHUI_LA, TITLE_JIONG_GE_HE_NI_WAN])
            self.assertEqual(user["equippedTitle"], TITLE_JIONG_GE_HE_NI_WAN)
            store.save(loaded)
            self.assertEqual(store.load(), loaded)

            bad_cases = [
                {"unlockedTitles": "not-a-list"},
                {"unlockedTitles": ["unknown_title"]},
                {"unlockedTitles": [TITLE_LIU_SHUI_LA, TITLE_LIU_SHUI_LA]},
                {"equippedTitle": 123},
                {"unlockedTitles": [], "equippedTitle": TITLE_LIU_SHUI_LA},
                {"unlockedTitles": [TITLE_LIU_SHUI_LA], "equippedTitle": "unknown_title"},
            ]
            for fields in bad_cases:
                bad_user = {"username": "bad", "password": "pass1234", "totalPoints": 0}
                bad_user.update(fields)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({"users": [bad_user]}, f, ensure_ascii=False)
                with self.assertRaises(DataFileError, msg=str(fields)):
                    AdminStore(path).load()

    def test_missing_title_fields_stay_optional_for_old_accounts(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "admin.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"users": [{
                    "username": "old", "password": "pass1234", "totalPoints": 0,
                }]}, f, ensure_ascii=False)
            user = AdminStore(path).load()["users"][0]
            self.assertNotIn("unlockedTitles", user)
            self.assertNotIn("equippedTitle", user)
            self.assertTrue(unlock_title(user, TITLE_LIU_SHUI_LA))
            self.assertEqual(user["unlockedTitles"], [TITLE_LIU_SHUI_LA])
            self.assertEqual(user["equippedTitle"], "")


class TitleApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.admin_file = os.path.join(cls.tmpdir.name, "admin.json")
        cls.application = create_application(
            admin_file=cls.admin_file, client_dir=os.path.join(ROOT, "client")
        )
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

    def set_lol_rng(self, values):
        self.application.games.get("lol_ge")._rng = SeqRng(values)

    def test_titles_requires_login_and_lists_unobtained(self):
        status, data = self.request("GET", "/api/titles")
        self.assertEqual(status, 401)
        self.assertEqual(data["code"], "UNAUTHORIZED")

        token = self.register("TitleNew")
        status, data = self.request("GET", "/api/titles", token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["obtainedCount"], 0)
        self.assertEqual(data["total"], len(TITLE_ORDER))
        self.assertEqual(data["equippedTitle"], "")
        self.assertIsNone(data["equippedTitleInfo"])
        self.assertEqual(data["unlockedTitles"], [])
        by_id = {item["id"]: item for item in data["titles"]}
        self.assertEqual(set(by_id), {
            TITLE_LIU_SHUI_LA,
            TITLE_JIONG_GE_HE_NI_WAN,
            TITLE_ZOU_CHU_CHU_ZU_WU,
            TITLE_LONG_CHANG_DA_SHU,
            TITLE_CE_JING_CHE_SI_JI,
            TITLE_UMEU_QUN_ZHU,
            TITLE_CHONG_PO_MENG_JING,
            TITLE_KE_KE_XI_LI_DE_JIONG,
            TITLE_TONG_LING_KUAI_PAO,
            TITLE_SHUI_FEI_ZU_A,
            TITLE_MILITARY_CLUB_SPLIT_S,
        })
        for item in data["titles"]:
            self.assertFalse(item["obtained"])
            self.assertFalse(item["equipped"])
            self.assertTrue(item["description"])

        status, data = self.request("POST", "/api/titles/equip", {"titleId": TITLE_LIU_SHUI_LA}, token=token)
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "TITLE_NOT_OWNED")
        status, data = self.request("POST", "/api/titles/equip", {"titleId": "nope"}, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INVALID_TITLE")
        status, data = self.request("POST", "/api/titles/equip", {"titleId": ""}, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INVALID_TITLE")

    def test_lol_completion_unlocks_title_and_can_equip(self):
        token = self.register("TitlePlayer")
        # 失败不通关不获得称号
        self.set_lol_rng([0.01, 0.0])
        status, data = self.request("POST", "/api/score", {
            "points": 5, "roundId": "title-fail-1", "gameId": "lol_ge", "success": False,
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["unlockedTitles"], [])
        status, data = self.request("GET", "/api/titles", token=token)
        self.assertEqual(data["obtainedCount"], 0)

        # 通关成功且不掉落：获得「流水啦！」
        self.set_lol_rng([0.99])
        status, data = self.request("POST", "/api/score", {
            "points": 80, "roundId": "title-win-1", "gameId": "lol_ge", "success": True,
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertIsNone(data["droppedPet"])
        self.assertEqual([item["id"] for item in data["unlockedTitles"]], [TITLE_LIU_SHUI_LA])
        self.assertEqual(data["unlockedTitles"][0]["name"], "流水啦！")

        # 同一 roundId 重复上报不重复发放
        status, data = self.request("POST", "/api/score", {
            "points": 80, "roundId": "title-win-1", "gameId": "lol_ge", "success": True,
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertTrue(data["duplicate"])
        self.assertEqual(data["unlockedTitles"], [])

        status, data = self.request("GET", "/api/titles", token=token)
        self.assertEqual(data["obtainedCount"], 1)
        self.assertEqual(data["unlockedTitles"], [TITLE_LIU_SHUI_LA])
        by_id = {item["id"]: item for item in data["titles"]}
        self.assertTrue(by_id[TITLE_LIU_SHUI_LA]["obtained"])
        self.assertFalse(by_id[TITLE_LIU_SHUI_LA]["equipped"])
        self.assertFalse(by_id[TITLE_JIONG_GE_HE_NI_WAN]["obtained"])

        status, data = self.request("POST", "/api/titles/equip", {"titleId": TITLE_LIU_SHUI_LA}, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["equippedTitle"], TITLE_LIU_SHUI_LA)
        self.assertEqual(data["equippedTitleInfo"]["name"], "流水啦！")
        self.assertIn("流水啦！", data["message"])
        by_id = {item["id"]: item for item in data["titles"]}
        self.assertTrue(by_id[TITLE_LIU_SHUI_LA]["equipped"])

        # 所有用户列表也展示已装配称号
        status, data = self.request("GET", "/api/users", token=token)
        self.assertEqual(status, 200, data)
        row = next(item for item in data["users"] if item["username"] == "TitlePlayer")
        self.assertEqual(row["title"]["id"], TITLE_LIU_SHUI_LA)
        self.assertEqual(row["title"]["name"], "流水啦！")

        # 积分排行榜与农贸市场排行榜都展示已装配称号
        status, data = self.request("GET", "/api/leaderboard", token=token)
        row = next(item for item in data["leaderboard"] if item["username"] == "TitlePlayer")
        self.assertEqual(row["title"]["id"], TITLE_LIU_SHUI_LA)
        self.assertEqual(row["title"]["name"], "流水啦！")
        status, data = self.request("GET", "/api/market/leaderboard", token=token)
        row = next(item for item in data["leaderboard"] if item["username"] == "TitlePlayer")
        self.assertEqual(row["title"]["id"], TITLE_LIU_SHUI_LA)
        self.assertEqual(row["title"]["name"], "流水啦！")

        # 卸下称号后排行榜不再展示
        status, data = self.request("POST", "/api/titles/unequip", {}, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["equippedTitle"], "")
        self.assertIsNone(data["equippedTitleInfo"])
        status, data = self.request("GET", "/api/leaderboard", token=token)
        row = next(item for item in data["leaderboard"] if item["username"] == "TitlePlayer")
        self.assertIsNone(row["title"])
        status, data = self.request("GET", "/api/users", token=token)
        row = next(item for item in data["users"] if item["username"] == "TitlePlayer")
        self.assertIsNone(row["title"])

        # 持久化到 admin.json
        with open(self.admin_file, "r", encoding="utf-8") as f:
            saved = json.load(f)
        user = next(u for u in saved["users"] if u["username"] == "TitlePlayer")
        self.assertEqual(user["unlockedTitles"], [TITLE_LIU_SHUI_LA])
        self.assertEqual(user["equippedTitle"], "")

    def test_drop_unlocks_both_titles_and_market_shows_equipped_title(self):
        tok_a = self.register("TitleMarketA")
        tok_b = self.register("TitleMarketB")
        tok_c = self.register("TitleMarketC")

        self.set_lol_rng([0.01, 0.0])
        for token, round_id in ((tok_a, "title-win-both-a"), (tok_b, "title-win-both-b")):
            status, data = self.request("POST", "/api/score", {
                "points": 50, "roundId": round_id, "gameId": "lol_ge", "success": True,
            }, token=token)
            self.assertEqual(status, 200, data)
            self.assertIsNotNone(data["droppedPet"])
            self.assertEqual({item["id"] for item in data["unlockedTitles"]},
                             {TITLE_LIU_SHUI_LA, TITLE_JIONG_GE_HE_NI_WAN})
        status, data = self.request("POST", "/api/titles/equip", {"titleId": TITLE_LIU_SHUI_LA}, token=tok_a)
        self.assertEqual(status, 200, data)
        status, data = self.request("POST", "/api/titles/equip", {"titleId": TITLE_JIONG_GE_HE_NI_WAN}, token=tok_b)
        self.assertEqual(status, 200, data)

        # 等待房间：已进入玩家的称号对所有查看者可见
        status, data = self.request("POST", "/api/market/enter", {}, token=tok_a)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["market"]["players"][0]["title"]["id"], TITLE_LIU_SHUI_LA)
        status, data = self.request("POST", "/api/market/enter", {}, token=tok_b)
        self.assertEqual(status, 200, data)
        titles = {p["username"]: p["title"] for p in data["market"]["players"]}
        self.assertEqual(titles["TitleMarketA"]["id"], TITLE_LIU_SHUI_LA)
        self.assertEqual(titles["TitleMarketB"]["id"], TITLE_JIONG_GE_HE_NI_WAN)

        self.request("POST", "/api/market/ready", {"ready": True}, token=tok_a)
        status, data = self.request("POST", "/api/market/ready", {"ready": True}, token=tok_b)
        self.assertEqual(data["market"]["phase"], "battle")
        # 旁观者也能在 match.titles 中看到双方称号
        status, data = self.request("GET", "/api/market/state", token=tok_c)
        self.assertEqual(status, 200, data)
        match = data["market"]["match"]
        self.assertEqual(match["titles"]["TitleMarketA"]["id"], TITLE_LIU_SHUI_LA)
        self.assertEqual(match["titles"]["TitleMarketB"]["id"], TITLE_JIONG_GE_HE_NI_WAN)
        self.assertEqual(match["titles"]["TitleMarketA"]["name"], "流水啦！")
        self.assertEqual(match["titles"]["TitleMarketB"]["name"], "囧哥和你玩")
        for name in match["order"]:
            self.assertIn(name, match["titles"])

    def test_coco_drop_unlocks_coco_title_and_full_backpack_unlocks_leader_title(self):
        token = self.register("TitleCocoDrop")
        self.set_lol_rng([0.01, 0.95])
        status, data = self.request("POST", "/api/score", {
            "points": 40, "roundId": "title-coco-drop", "gameId": "lol_ge", "success": True,
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["droppedPet"]["element"], "coco")
        self.assertEqual(
            {item["id"] for item in data["unlockedTitles"]},
            {TITLE_LIU_SHUI_LA, TITLE_JIONG_GE_HE_NI_WAN, TITLE_KE_KE_XI_LI_DE_JIONG},
        )
        status, data = self.request("GET", "/api/titles", token=token)
        by_id = {item["id"]: item for item in data["titles"]}
        self.assertTrue(by_id[TITLE_KE_KE_XI_LI_DE_JIONG]["obtained"])
        self.assertFalse(by_id[TITLE_TONG_LING_KUAI_PAO]["obtained"])

        # 背包放满 6 只囧哥时获得「统领快跑」
        token_full = self.register("TitleFullPack")
        status, data = self.request("GET", "/api/pets", token=token_full)
        self.assertEqual(status, 200, data)
        with self.application.storage.lock:
            db = self.application.storage.load()
            user = self.application.storage.find_user(db, "TitleFullPack")
            for _ in range(BACKPACK_CAPACITY - len(user["pets"])):
                add_pet(user, "water", location="warehouse")
            user["unlockedTitles"] = []
            user["equippedTitle"] = ""
            self.application.storage.save(db)
        status, data = self.request("GET", "/api/pets", token=token_full)
        warehouse_ids = [pet["id"] for pet in data["warehouse"]]
        self.assertEqual(len(warehouse_ids), 3)
        for index, pet_id in enumerate(warehouse_ids):
            status, data = self.request("POST", "/api/pets/move", {
                "petId": pet_id, "to": "backpack",
            }, token=token_full)
            self.assertEqual(status, 200, data)
            if index < 2:
                self.assertEqual(data["backpackCount"], 4 + index)
        status, data = self.request("GET", "/api/titles", token=token_full)
        self.assertEqual(status, 200, data)
        by_id = {item["id"]: item for item in data["titles"]}
        self.assertTrue(by_id[TITLE_TONG_LING_KUAI_PAO]["obtained"])
        self.assertFalse(by_id[TITLE_KE_KE_XI_LI_DE_JIONG]["obtained"])

        # 旧账号已拥有可可系囧哥时，打开称号列表会自动补发对应称号
        token_old = self.register("TitleCocoBackfill")
        with self.application.storage.lock:
            db = self.application.storage.load()
            user = self.application.storage.find_user(db, "TitleCocoBackfill")
            user["pets"] = default_pets() + [make_pet("pet_0010", "coco", location="warehouse")]
            user["unlockedTitles"] = []
            user["equippedTitle"] = ""
            self.application.storage.save(db)
        status, data = self.request("GET", "/api/titles", token=token_old)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["unlockedTitles"], [TITLE_KE_KE_XI_LI_DE_JIONG])


if __name__ == "__main__":
    unittest.main()
