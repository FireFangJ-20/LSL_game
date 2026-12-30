"""v0.4.0 道具系统测试：道具仓库/商店、PP 药水回复与战斗回合消耗。"""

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
from app.errors import ApiError, DataFileError
from app.games.liushui_zhishang import STAGES
from app.games.liushui_zhishang_battle import LiuShuiZhiShangBattle
from app.games.market_engine import MarketEngine
from app.http_server import create_http_server
from app.items import (
    ITEM_CATALOG,
    ITEM_ORDER,
    ITEM_PP_POTION, ITEM_DOU_ER_DUN,
    add_item,
    consume_item,
    ensure_item_fields,
    item_catalog,
    item_catalog_with_counts,
    item_state_payload,
    restore_active_pet_pp,
    user_item_counts,
)
from app.pets import default_pets, make_pet
from app.skills import DEFAULT_EQUIPPED_SKILLS, SKILL_BY_ID
from app.storage import AdminStore


class FixedRng:
    def __init__(self, value=0.99):
        self.value = value

    def random(self):
        return self.value

    def choice(self, seq):
        return seq[0]


class ItemModelTests(unittest.TestCase):
    def test_pp_potion_catalog_and_price(self):
        self.assertEqual(ITEM_ORDER, (ITEM_PP_POTION, ITEM_DOU_ER_DUN))
        catalog = item_catalog()
        self.assertEqual(len(catalog), 2)
        potion = catalog[0]
        self.assertEqual(potion["id"], ITEM_PP_POTION)
        self.assertEqual(potion["name"], "PP药水")
        self.assertEqual(potion["emoji"], "🧪")
        self.assertEqual(potion["price"], 5000)
        self.assertEqual(potion["ppRestore"], 10)
        self.assertIn("10 PP", potion["description"])
        self.assertIn("本回合不能使用技能", potion["description"])
        self.assertEqual(ITEM_CATALOG[ITEM_PP_POTION]["price"], 5000)

    def test_restore_active_pet_pp_caps_each_skill_at_max(self):
        pp = {
            "ai_dui_le": 5,
            "po_jie": 10,
            "pao_bu": 0,
            "bu_shui_la": 15,
        }
        new_pp, restored = restore_active_pet_pp(pp, list(DEFAULT_EQUIPPED_SKILLS))
        self.assertEqual(new_pp, {
            "ai_dui_le": 15,
            "po_jie": 15,
            "pao_bu": 10,
            "bu_shui_la": 20,
        })
        self.assertEqual(restored, 30)
        # 不修改原字典；所有技能满 PP 时回复量为 0
        self.assertEqual(pp["ai_dui_le"], 5)
        full = {sid: int(SKILL_BY_ID[sid]["pp"]) for sid in DEFAULT_EQUIPPED_SKILLS}
        _, restored_full = restore_active_pet_pp(full, list(DEFAULT_EQUIPPED_SKILLS))
        self.assertEqual(restored_full, 0)

    def test_item_helpers_and_storage_roundtrip(self):
        user = {"username": "u", "password": "p", "totalPoints": 0}
        self.assertTrue(ensure_item_fields(user))
        self.assertEqual(user["items"], {})
        self.assertEqual(add_item(user, ITEM_PP_POTION, 2), 2)
        self.assertEqual(user_item_counts(user), {ITEM_PP_POTION: 2})
        self.assertEqual(consume_item(user, ITEM_PP_POTION, 1), 1)
        self.assertEqual(consume_item(user, ITEM_PP_POTION, 1), 0)
        self.assertNotIn(ITEM_PP_POTION, user["items"])
        with self.assertRaises(ApiError) as ctx:
            consume_item(user, ITEM_PP_POTION, 1)
        self.assertEqual(ctx.exception.code, "NO_ITEM")
        with self.assertRaises(ApiError) as ctx:
            consume_item(user, "missing", 1)
        self.assertEqual(ctx.exception.code, "INVALID_ITEM")

        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "admin.json")
            data = {"users": [{
                "username": "keeper", "password": "pass1234", "totalPoints": 0,
                "items": {ITEM_PP_POTION: 3},
            }]}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            store = AdminStore(path)
            loaded = store.load()
            self.assertEqual(loaded["users"][0]["items"], {ITEM_PP_POTION: 3})
            rows = item_catalog_with_counts(loaded["users"][0])
            self.assertEqual(rows[0]["count"], 3)
            store.save(loaded)
            self.assertEqual(store.load(), loaded)

            for bad in ("not-a-dict", {"bad_item": 1}, {ITEM_PP_POTION: -1}, {ITEM_PP_POTION: True}):
                bad_user = {"username": "bad", "password": "pass1234", "totalPoints": 0, "items": bad}
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({"users": [bad_user]}, f, ensure_ascii=False)
                with self.assertRaises(DataFileError, msg=str(bad)):
                    AdminStore(path).load()


class MarketItemEngineTests(unittest.TestCase):
    def make_engine(self, consume_item=None):
        def pets_for(_name):
            return [{
                "id": "pet_0001",
                "name": "测试囧哥",
                "element": "water",
                "level": 4,
                "skills": list(DEFAULT_EQUIPPED_SKILLS),
                "assembled": True,
            }]

        return MarketEngine(
            rng=FixedRng(),
            pets_for=pets_for,
            consume_item=consume_item,
        )

    def start_battle(self, consume_item=None):
        engine = self.make_engine(consume_item=consume_item)
        engine.enter("Alice", 1000.0)
        engine.enter("Bob", 1000.0)
        engine.set_ready("Alice", True, 1000.0)
        snap = engine.set_ready("Bob", True, 1000.0)
        self.assertEqual(snap["market"]["phase"], "battle")
        return engine, snap

    def test_use_item_restores_pp_and_consumes_turn(self):
        consumed = []
        engine, snap = self.start_battle(
            consume_item=lambda username, item_id: consumed.append((username, item_id))
        )
        match = snap["market"]["match"]
        self.assertEqual(match["turn"], "Alice")
        state = engine._match["stats"]["Alice"]
        state["pp"].update({"ai_dui_le": 5, "po_jie": 10, "pao_bu": 0, "bu_shui_la": 15})
        snap = engine.use_item("Alice", ITEM_PP_POTION, 1001.0)
        match = snap["market"]["match"]
        new_state = match["stats"]["Alice"]
        self.assertEqual(new_state["pp"], {
            "ai_dui_le": 15,
            "po_jie": 15,
            "pao_bu": 10,
            "bu_shui_la": 20,
        })
        self.assertEqual(consumed, [("Alice", ITEM_PP_POTION)])
        self.assertEqual(match["turn"], "Bob")
        self.assertEqual(match["log"][-1]["kind"], "item")
        self.assertIn("PP药水", match["log"][-1]["text"])
        animation = match["animations"][-1]
        self.assertEqual(animation["action"], "item")
        self.assertEqual(animation["skillId"], ITEM_PP_POTION)
        self.assertEqual(animation["restoredPp"], 30)
        self.assertEqual(animation["state"]["stats"]["Alice"]["pp"]["ai_dui_le"], 15)

    def test_use_item_rejects_full_pp_empty_inventory_and_wrong_turn(self):
        consumed = []

        def consume(username, item_id):
            consumed.append((username, item_id))
            if len(consumed) > 1:
                raise ApiError(409, "NO_ITEM", "道具仓库中没有足够的【PP药水】")

        engine, snap = self.start_battle(consume_item=consume)
        with self.assertRaises(ApiError) as ctx:
            engine.use_item("Alice", ITEM_PP_POTION, 1001.0)
        self.assertEqual(ctx.exception.code, "PP_FULL")
        self.assertEqual(consumed, [])

        engine._match["stats"]["Alice"]["pp"]["ai_dui_le"] = 39
        with self.assertRaises(ApiError) as ctx:
            engine.use_item("Alice", "bad_item", 1001.0)
        self.assertEqual(ctx.exception.code, "INVALID_ITEM")

        # 第一次使用成功并轮到 Bob；Alice 不能连续行动
        snap = engine.use_item("Alice", ITEM_PP_POTION, 1001.0)
        self.assertEqual(len(consumed), 1)
        engine._match["stats"]["Alice"]["pp"]["ai_dui_le"] = 39
        with self.assertRaises(ApiError) as ctx:
            engine.use_item("Alice", ITEM_PP_POTION, 1001.0)
        self.assertEqual(ctx.exception.code, "NOT_YOUR_TURN")

        # 轮到 Bob 后，库存扣除回调报错时状态不发生变化
        engine._match["stats"]["Bob"]["pp"]["ai_dui_le"] = 39
        before_pp = dict(engine._match["stats"]["Bob"]["pp"])
        before_turn = engine._match["turn"]
        with self.assertRaises(ApiError) as ctx:
            engine.use_item("Bob", ITEM_PP_POTION, 1001.0)
        self.assertEqual(ctx.exception.code, "NO_ITEM")
        self.assertEqual(engine._match["stats"]["Bob"]["pp"], before_pp)
        self.assertEqual(engine._match["turn"], before_turn)


class LiuShuiItemBattleTests(unittest.TestCase):
    def make_battle(self):
        team = [{
            "id": "pet_0001",
            "name": "测试囧哥",
            "element": "water",
            "level": 4,
            "skills": list(DEFAULT_EQUIPPED_SKILLS),
        }]
        return LiuShuiZhiShangBattle(
            STAGES[0]["bosses"][0], team, rng=FixedRng(), crit_enabled=False
        )

    def test_use_item_restores_pp_and_gives_boss_a_turn(self):
        battle = self.make_battle()
        pet = battle.active_pet
        pet["pp"].update({"ai_dui_le": 5, "po_jie": 10, "pao_bu": 0, "bu_shui_la": 15})
        snap = battle.player_use_item(ITEM_PP_POTION)
        self.assertEqual(battle.active_pet["pp"], {
            "ai_dui_le": 15,
            "po_jie": 15,
            "pao_bu": 10,
            "bu_shui_la": 20,
        })
        self.assertEqual(snap["round"], 1)
        self.assertEqual(snap["timeline"][0]["action"], "item")
        self.assertEqual(snap["timeline"][0]["skillId"], ITEM_PP_POTION)
        self.assertEqual(snap["timeline"][0]["restoredPp"], 30)
        self.assertTrue(any(frame["actor"] == "boss" for frame in snap["timeline"]))
        self.assertTrue(any(entry["kind"] == "item" and "PP药水" in entry["text"]
                            for entry in snap["log"]))

    def test_use_item_pending_action_ends_round_without_boss_turn(self):
        battle = self.make_battle()
        pet = battle.active_pet
        pet["pp"]["ai_dui_le"] = 39
        battle.pending_attack = True
        snap = battle.player_use_item(ITEM_PP_POTION)
        self.assertFalse(snap["pendingAction"])
        self.assertEqual(battle.active_pet["pp"]["ai_dui_le"], 40)
        self.assertEqual(snap["round"], 0)
        self.assertEqual([frame["actor"] for frame in snap["timeline"]], ["player"])
        self.assertEqual(snap["timeline"][0]["action"], "item")

    def test_special_file_two_round_silence_and_three_uses(self):
        team = [{"id": "pet_0001", "name": "测试", "element": "water",
                 "level": 4, "skills": list(DEFAULT_EQUIPPED_SKILLS)}]
        battle = LiuShuiZhiShangBattle(STAGES[3]["bosses"][0], team,
                                     rng=FixedRng(), dou_er_dun_owned=True)
        battle.boss_state["rageTurns"] = 3
        hp = battle.active_pet["hp"]
        pp = dict(battle.active_pet["pp"])
        snap = battle.player_use_item(ITEM_DOU_ER_DUN)
        self.assertEqual(snap["round"], 1)
        self.assertEqual(snap["douErDunUses"], 2)
        self.assertEqual(snap["boss"]["rageTurns"], 0)
        self.assertEqual(snap["boss"]["silenceTurns"], 1)
        self.assertEqual(battle.active_pet["hp"], hp)
        self.assertEqual(battle.active_pet["pp"], pp)
        self.assertEqual(snap["timeline"][1]["reason"], "沉默")
        snap = battle.player_use_skill("po_jie")
        self.assertEqual(snap["boss"]["silenceTurns"], 0)
        self.assertEqual(snap["timeline"][1]["reason"], "沉默")
        self.assertIsNotNone(battle.choose_boss_skill())
        battle.player_use_item(ITEM_DOU_ER_DUN)
        snap = battle.player_use_item(ITEM_DOU_ER_DUN)
        self.assertEqual(snap["douErDunUses"], 0)
        with self.assertRaises(ApiError) as ctx:
            battle.player_use_item(ITEM_DOU_ER_DUN)
        self.assertEqual(ctx.exception.code, "NO_ITEM_USES")
        with self.assertRaises(ApiError) as ctx:
            self.make_battle().player_use_item(ITEM_DOU_ER_DUN)
        self.assertEqual(ctx.exception.code, "ITEM_STAGE_ONLY")
        empty = LiuShuiZhiShangBattle(STAGES[3]["bosses"][0], team)
        with self.assertRaises(ApiError) as ctx:
            empty.player_use_item(ITEM_DOU_ER_DUN)
        self.assertEqual(ctx.exception.code, "NO_ITEM_USES")

    def test_use_item_validation_errors(self):
        battle = self.make_battle()
        with self.assertRaises(ApiError) as ctx:
            battle.player_use_item(ITEM_PP_POTION)
        self.assertEqual(ctx.exception.code, "PP_FULL")
        battle.active_pet["pp"]["ai_dui_le"] = 39
        with self.assertRaises(ApiError) as ctx:
            battle.player_use_item("bad_item")
        self.assertEqual(ctx.exception.code, "INVALID_ITEM")
        battle.awaiting_switch = True
        with self.assertRaises(ApiError) as ctx:
            battle.player_use_item(ITEM_PP_POTION)
        self.assertEqual(ctx.exception.code, "SWITCH_REQUIRED")


class ItemApiTests(unittest.TestCase):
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

    def set_points(self, username, points):
        with self.application.storage.lock:
            db = self.application.storage.load()
            user = self.application.storage.find_user(db, username)
            user["totalPoints"] = points
            self.application.storage.save(db)

    def test_health_and_version_report_codename(self):
        req = urllib.request.Request(self.base + "/api/health")
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(data["version"], config.VERSION)
        self.assertEqual(data["versionName"], config.VERSION_NAME)
        status, data = self.request("GET", "/api/version")
        self.assertEqual(status, 200)
        self.assertEqual(data["versionName"], config.VERSION_NAME)

    def test_items_shop_buy_and_warehouse_state(self):
        token = self.register("ItemBuyer")
        status, _ = self.request("GET", "/api/items")
        self.assertEqual(status, 401)

        status, data = self.request("GET", "/api/items", token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["items"][0]["name"], "PP药水")
        self.assertEqual(data["items"][0]["price"], 5000)
        self.assertEqual(data["items"][0]["count"], 0)
        self.assertEqual(data["inventory"], {ITEM_PP_POTION: 0, ITEM_DOU_ER_DUN: 0})
        self.assertEqual(data["user"]["totalPoints"], 0)

        status, data = self.request("POST", "/api/items/buy", {
            "itemId": ITEM_PP_POTION, "quantity": 1,
        }, token=token)
        self.assertEqual(status, 409, data)
        self.assertEqual(data["code"], "INSUFFICIENT_POINTS")

        self.set_points("ItemBuyer", 10000)
        status, data = self.request("POST", "/api/items/buy", {
            "itemId": ITEM_PP_POTION, "quantity": 2,
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["user"]["totalPoints"], 0)
        self.assertEqual(data["items"][0]["count"], 2)
        self.assertIn("PP药水", data["message"])

        status, data = self.request("POST", "/api/items/buy", {
            "itemId": "bad_item", "quantity": 1,
        }, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INVALID_ITEM")
        status, data = self.request("POST", "/api/items/buy", {
            "itemId": ITEM_PP_POTION, "quantity": True,
        }, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INVALID_QUANTITY")

        status, data = self.request("GET", "/api/items", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(data["items"][0]["count"], 2)
        self.assertEqual(data["inventory"][ITEM_PP_POTION], 2)

    def set_team(self, username, pets):
        with self.application.storage.lock:
            db = self.application.storage.load()
            user = self.application.storage.find_user(db, username)
            user["pets"] = pets
            self.application.storage.save(db)

    def test_special_story_unlock_claim_and_per_battle_limit(self):
        from app.games.lol_ge import DOU_ER_DUN_STORY
        name = "SpecialFile"
        token = self.register(name)
        base = "/api/lol_ge/special_story"
        def score(round_id, success=False, game="lol_ge"):
            status, data = self.request("POST", "/api/score", {
                "points": 0, "roundId": round_id, "gameId": game, "success": success,
            }, token=token)
            self.assertEqual(status, 200, data)
            return data
        self.assertIsNone(score("before")["specialStory"])
        status, data = self.request("POST", base + "/advance", {"index": 0}, token=token)
        self.assertEqual(status, 403)
        with self.application.storage.lock:
            db = self.application.storage.load()
            user = self.application.storage.find_user(db, name)
            user["liushuiClearedStages"] = ["stage_01", "stage_02", "stage_03"]
            self.application.storage.save(db)
        self.assertIsNone(score("win", True)["specialStory"])
        self.assertIsNone(score("other", game="market")["specialStory"])
        first = score("after")["specialStory"]
        self.assertEqual(first["text"], DOU_ER_DUN_STORY[0])
        self.assertEqual(score("after")["specialStory"], first)
        status, data = self.request("POST", "/api/items/buy", {"itemId": ITEM_DOU_ER_DUN}, token=token)
        self.assertEqual(status, 403)
        status, data = self.request("POST", base + "/advance", {"index": len(DOU_ER_DUN_STORY)-1}, token=token)
        self.assertEqual(data["story"], first)
        for index, text in enumerate(DOU_ER_DUN_STORY):
            status, data = self.request("GET", base, token=token)
            self.assertEqual(data["story"]["text"], text)
            status, data = self.request("POST", base + "/advance", {"index": index}, token=token)
            self.assertEqual(status, 200, data)
            self.assertEqual(data["inventory"][ITEM_DOU_ER_DUN], int(index == len(DOU_ER_DUN_STORY)-1))
        self.assertIsNone(data["story"])
        status, data = self.request("POST", base + "/advance", {"index": index}, token=token)
        self.assertEqual(data["inventory"][ITEM_DOU_ER_DUN], 1)
        self.assertIsNone(score("another")["specialStory"])
        self.set_team(name, [make_pet("pet_0001", "water", assembled=True, level=4)])
        path = "/api/liushui_zhishang/battle/"
        status, data = self.request("POST", path+"start", {"stageId": "stage_04"}, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["battle"]["douErDunUses"], 3)
        for _ in range(3):
            status, data = self.request("POST", path+"action", {"action": "item", "itemId": ITEM_DOU_ER_DUN}, token=token)
            self.assertEqual(status, 200, data)
            self.assertEqual(next(i["count"] for i in data["items"] if i["id"] == ITEM_DOU_ER_DUN), 1)
        status, data = self.request("POST", path+"action", {"action": "item", "itemId": ITEM_DOU_ER_DUN}, token=token)
        self.assertEqual(data["code"], "NO_ITEM_USES")
        status, data = self.request("POST", path+"start", {"stageId": "stage_04"}, token=token)
        self.assertEqual(data["battle"]["douErDunUses"], 3)

    def test_liushui_battle_uses_item_from_warehouse(self):
        token = self.register("ItemBattle")
        self.set_team("ItemBattle", [
            make_pet("pet_%04d" % i, "water", assembled=i == 1, level=4)
            for i in range(1, 4)
        ])
        self.set_points("ItemBattle", 5000)
        status, data = self.request("POST", "/api/items/buy", {
            "itemId": ITEM_PP_POTION, "quantity": 1,
        }, token=token)
        self.assertEqual(status, 200, data)

        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_01",
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["items"][0]["count"], 1)
        self.assertEqual(data["battle"]["team"][0]["pp"]["ai_dui_le"], 40)

        # 先消耗一次技能 PP（BOSS 行动并推进一回合）
        status, data = self.request("POST", "/api/liushui_zhishang/battle/action", {
            "skill": "ai_dui_le",
        }, token=token)
        self.assertEqual(status, 200, data)
        active = next(p for p in data["battle"]["team"] if p["id"] == data["battle"]["activePetId"])
        self.assertEqual(active["pp"]["ai_dui_le"], 39)

        # 使用 PP 药水：回复 PP、占用本回合，仓库数量扣减
        status, data = self.request("POST", "/api/liushui_zhishang/battle/action", {
            "action": "item", "itemId": ITEM_PP_POTION,
        }, token=token)
        self.assertEqual(status, 200, data)
        active = next(p for p in data["battle"]["team"] if p["id"] == data["battle"]["activePetId"])
        self.assertEqual(active["pp"]["ai_dui_le"], 40)
        self.assertEqual(data["items"][0]["count"], 0)
        self.assertTrue(any(entry["kind"] == "item" for entry in data["battle"]["log"]))
        self.assertTrue(any(frame["action"] == "item" for frame in data["battle"]["timeline"]))

        # 再次使用：已经没有库存（先消耗一次 PP 避免触发 PP 已满校验）
        status, data = self.request("POST", "/api/liushui_zhishang/battle/action", {
            "skill": "ai_dui_le",
        }, token=token)
        self.assertEqual(status, 200, data)
        status, data = self.request("POST", "/api/liushui_zhishang/battle/action", {
            "action": "item", "itemId": ITEM_PP_POTION,
        }, token=token)
        self.assertEqual(status, 409, data)
        self.assertEqual(data["code"], "NO_ITEM")

    def test_market_battle_uses_item_from_warehouse(self):
        token_a = self.register("MarketItemA")
        token_b = self.register("MarketItemB")
        self.set_points("MarketItemA", 5000)
        status, data = self.request("POST", "/api/items/buy", {
            "itemId": ITEM_PP_POTION, "quantity": 1,
        }, token=token_a)
        self.assertEqual(status, 200, data)

        for token in (token_a, token_b):
            status, data = self.request("POST", "/api/market/enter", {}, token=token)
            self.assertEqual(status, 200, data)
        status, data = self.request("POST", "/api/market/ready", {"ready": True}, token=token_a)
        self.assertEqual(status, 200, data)
        status, data = self.request("POST", "/api/market/ready", {"ready": True}, token=token_b)
        self.assertEqual(status, 200, data)
        match = data["market"]["match"]
        self.assertEqual(match["phase"], "battle")
        self.assertEqual(match["turn"], "MarketItemA")

        for token in (token_a, token_b):
            status, data = self.request("POST", "/api/market/action", {
                "skill": "ai_dui_le",
            }, token=token)
            self.assertEqual(status, 200, data)
        self.assertEqual(data["market"]["match"]["turn"], "MarketItemA")
        self.assertEqual(data["market"]["match"]["stats"]["MarketItemA"]["pp"]["ai_dui_le"], 39)

        status, data = self.request("POST", "/api/market/action", {
            "action": "item", "itemId": ITEM_PP_POTION,
        }, token=token_a)
        self.assertEqual(status, 200, data)
        match = data["market"]["match"]
        self.assertEqual(match["stats"]["MarketItemA"]["pp"]["ai_dui_le"], 40)
        self.assertEqual(match["turn"], "MarketItemB")
        self.assertEqual(data["items"][0]["count"], 0)
        self.assertEqual(match["log"][-1]["kind"], "item")
        self.assertTrue(any(frame["action"] == "item" for frame in match["animations"]))


if __name__ == "__main__":
    unittest.main()
