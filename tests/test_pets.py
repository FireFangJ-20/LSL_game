"""v0.2.5 囧哥系统测试：系别、隆昌厂房/统领C16、独立技能与对战切换。"""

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
from app.games.market_engine import MarketEngine, WIN_POINTS
from app.http_server import create_http_server
from app.pets import (
    BACKPACK_CAPACITY,
    DEFAULT_PET_ELEMENTS,
    PET_LEVEL_HP,
    PET_LEVEL_MAX,
    PET_LEVEL_MIN,
    PET_LEVEL_UP_COST,
    WAREHOUSE_CAPACITY,
    add_pet,
    backpack_battle_pets,
    default_pets,
    effective_assembled_id,
    effective_level,
    element_counters,
    element_multiplier,
    ensure_pets,
    find_pet,
    normalize_assembly,
    normalize_pet,
    pet_level_hp,
    public_level_meta,
    public_pet,
)
from app.skills import DEFAULT_EQUIPPED_SKILLS, SKILL_ORDER
from app.storage import AdminStore


class FakeRng:
    def __init__(self, random_values=None, choice_value=None):
        self.random_values = list(random_values) if random_values else [0.99]
        self.random_index = 0
        self.choice_value = choice_value

    def random(self):
        value = self.random_values[min(self.random_index, len(self.random_values) - 1)]
        self.random_index += 1
        return value

    def choice(self, seq):
        return self.choice_value if self.choice_value is not None else seq[0]


class PetModelStorageTests(unittest.TestCase):
    def test_default_three_pets_and_element_counters(self):
        pets = default_pets()
        self.assertEqual([pet["element"] for pet in pets], list(DEFAULT_PET_ELEMENTS))
        self.assertEqual(len({pet["id"] for pet in pets}), 3)
        for pet in pets:
            self.assertEqual(pet["location"], "backpack")
            self.assertEqual(pet["level"], 1)
            self.assertEqual(pet["learnedSkills"], list(DEFAULT_EQUIPPED_SKILLS))
            self.assertEqual(pet["equippedSkills"], list(DEFAULT_EQUIPPED_SKILLS))
        self.assertTrue(pets[0]["assembled"])
        self.assertFalse(any(pet["assembled"] for pet in pets[1:]))

        # 水火草循环克制；可可系克制其他所有系，但不克制可可系
        self.assertTrue(element_counters("water", "fire"))
        self.assertTrue(element_counters("fire", "grass"))
        self.assertTrue(element_counters("grass", "water"))
        self.assertFalse(element_counters("fire", "water"))
        self.assertFalse(element_counters("water", "grass"))
        for defender in ("water", "fire", "grass"):
            self.assertTrue(element_counters("coco", defender))
            self.assertEqual(element_multiplier("coco", defender), 1.4)
        self.assertFalse(element_counters("coco", "coco"))
        self.assertEqual(element_multiplier("water", "fire"), 1.4)
        self.assertEqual(element_multiplier("fire", "water"), 1.0)

    def test_pet_level_hp_table_and_public_fields(self):
        self.assertEqual(PET_LEVEL_HP, {1: 150, 2: 200, 3: 300, 4: 500})
        self.assertEqual(PET_LEVEL_MIN, 1)
        self.assertEqual(PET_LEVEL_MAX, 4)
        self.assertEqual(PET_LEVEL_UP_COST, 50000)
        for level in (1, 2, 3, 4):
            self.assertEqual(pet_level_hp(level), {1: 150, 2: 200, 3: 300, 4: 500}[level])
        self.assertEqual(public_level_meta(), {
            "minLevel": 1,
            "maxLevel": 4,
            "levelUpCost": 50000,
            "levels": [
                {"level": 1, "hp": 150},
                {"level": 2, "hp": 200},
                {"level": 3, "hp": 300},
                {"level": 4, "hp": 500},
            ],
        })

        pet = default_pets()[0]
        shown = public_pet(pet)
        self.assertEqual(shown["level"], 1)
        self.assertEqual(shown["levelLabel"], "1级")
        self.assertEqual(shown["maxHp"], 150)
        self.assertEqual(shown["nextLevel"], 2)
        self.assertEqual(shown["nextLevelHp"], 200)
        self.assertEqual(shown["levelUpCost"], 50000)
        self.assertTrue(shown["canLevelUp"])

        maxed = dict(pet, level=4)
        shown_max = public_pet(maxed)
        self.assertEqual(shown_max["level"], 4)
        self.assertEqual(shown_max["maxHp"], 500)
        self.assertIsNone(shown_max["nextLevel"])
        self.assertIsNone(shown_max["nextLevelHp"])
        self.assertEqual(shown_max["levelUpCost"], 0)
        self.assertFalse(shown_max["canLevelUp"])

        # 旧数据缺少 level 时按 1 级处理，normalize 后补齐
        legacy = {"id": "pet_old", "element": "water", "location": "backpack", "assembled": False}
        self.assertEqual(effective_level(legacy), 1)
        self.assertEqual(public_pet(legacy)["maxHp"], 150)
        normalize_pet(legacy)
        self.assertEqual(legacy["level"], 1)

        user = {"username": "u", "password": "p", "totalPoints": 0, "pets": default_pets()}
        battle_pets = backpack_battle_pets(user)
        self.assertEqual([p["level"] for p in battle_pets], [1, 1, 1])

    def test_many_same_element_pets_keep_unique_ids_and_capacity(self):
        user = {"username": "u", "password": "p", "totalPoints": 0, "pets": default_pets()}
        # 背包补满 6 只相同系别
        for _ in range(BACKPACK_CAPACITY - 3):
            add_pet(user, "coco", location="backpack")
        self.assertEqual(len(user["pets"]), BACKPACK_CAPACITY)
        with self.assertRaises(ApiError) as ctx:
            add_pet(user, "coco", location="backpack")
        self.assertEqual(ctx.exception.code, "BACKPACK_FULL")
        # 仓库放满 40 只相同系别
        for _ in range(WAREHOUSE_CAPACITY):
            add_pet(user, "coco", location="warehouse")
        self.assertEqual(len(user["pets"]), BACKPACK_CAPACITY + WAREHOUSE_CAPACITY)
        ids = [pet["id"] for pet in user["pets"]]
        self.assertEqual(len(ids), len(set(ids)))
        with self.assertRaises(ApiError) as ctx:
            add_pet(user, "coco", location="warehouse")
        self.assertEqual(ctx.exception.code, "WAREHOUSE_FULL")

    def test_assembly_always_prefers_a_backpack_pet(self):
        user = {"username": "u", "password": "p", "totalPoints": 0, "pets": default_pets()}
        ensure_pets(user)
        self.assertEqual(effective_assembled_id(user), "pet_0001")
        water = find_pet(user, "pet_0001")
        water["location"] = "warehouse"
        water["assembled"] = False
        normalize_assembly(user)
        self.assertEqual(effective_assembled_id(user), "pet_0002")
        self.assertEqual(find_pet(user, "pet_0002")["assembled"], True)

    def test_storage_roundtrip_and_validation(self):
        pets = default_pets()
        add_pet({"pets": pets, "username": "x", "password": "p", "totalPoints": 0}, "coco", "warehouse")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "admin.json")
            data = {"users": [{
                "username": "keeper", "password": "pass1234", "totalPoints": 0, "pets": pets,
            }]}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            store = AdminStore(path)
            loaded = store.load()
            self.assertEqual(len(loaded["users"][0]["pets"]), 4)
            self.assertEqual(loaded["users"][0]["pets"][0]["element"], "water")
            store.save(loaded)
            self.assertEqual(store.load(), loaded)

            # 重复 id / 非法系别 / 非法位置都拒绝
            bad_cases = [
                [dict(pets[0]), dict(pets[0])],
                [dict(pets[0], element="electric")],
                [dict(pets[0], location="pc")],
                [dict(pets[0], assembled="yes")],
                [dict(pets[0], level=0)],
                [dict(pets[0], level=5)],
                [dict(pets[0], level="2")],
                [dict(pets[0], level=True)],
            ]
            for bad in bad_cases:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({"users": [{
                        "username": "bad", "password": "pass1234", "totalPoints": 0, "pets": bad,
                    }]}, f, ensure_ascii=False)
                with self.assertRaises(DataFileError):
                    AdminStore(path).load()

    def test_legacy_user_gets_default_pets_without_changing_load_shape(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "admin.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"users": [
                    {"username": "old", "password": "pass1234", "totalPoints": 0},
                ]}, f, ensure_ascii=False)
            store = AdminStore(path)
            user = store.load()["users"][0]
            self.assertNotIn("pets", user)
            self.assertTrue(ensure_pets(user))
            self.assertEqual([pet["element"] for pet in user["pets"]], ["water", "fire", "grass"])
            self.assertEqual(len(user["pets"]), 3)


class PetBattleEngineTests(unittest.TestCase):
    def make_engine(self, teams, rng=None):
        awards = []
        engine = MarketEngine(
            award_points=lambda u, a: (awards.append((u, a)) or a),
            rng=rng or FakeRng(),
            pets_for=lambda name: teams[name],
        )
        return engine, awards

    def start(self, teams, rng=None):
        engine, awards = self.make_engine(teams, rng=rng)
        engine.enter("Alice", 1000.0)
        engine.enter("Bob", 1000.0)
        engine.set_ready("Alice", True, 1000.0)
        snap = engine.set_ready("Bob", True, 1000.0)
        self.assertEqual(snap["market"]["phase"], "battle")
        return engine, awards, snap["market"]["match"]

    @staticmethod
    def pet(pet_id, element, skills=None, assembled=False, level=4):
        return {
            "id": pet_id,
            "name": "{}囧哥".format(element),
            "element": element,
            "level": level,
            "skills": skills or list(DEFAULT_EQUIPPED_SKILLS),
            "assembled": assembled,
        }

    def test_pet_level_changes_only_hp_in_battle(self):
        teams = {
            "Alice": [
                self.pet("a1", "water", ["ai_dui_le"], True, level=1),
                self.pet("a2", "fire", ["ai_dui_le"], False, level=2),
                self.pet("a3", "grass", ["ai_dui_le"], False, level=3),
                self.pet("a4", "coco", ["ai_dui_le"], False, level=4),
            ],
            "Bob": [self.pet("b1", "fire", ["ai_dui_le"], True, level=2)],
        }
        engine, _, match = self.start(teams)
        alice = match["stats"]["Alice"]
        bob = match["stats"]["Bob"]
        self.assertEqual((alice["hp"], alice["maxHp"], alice["level"]), (150, 150, 1))
        self.assertEqual((bob["hp"], bob["maxHp"], bob["level"]), (200, 200, 2))
        # 等级只改变体力，其余五项属性保持不变
        for stat in (alice, bob):
            self.assertEqual((stat["atk"], stat["def"], stat["spa"], stat["spd"], stat["spe"]),
                             (80, 80, 100, 90, 100))
        team_rows = match["team"]["Alice"]
        self.assertEqual([(p["level"], p["maxHp"]) for p in team_rows],
                         [(1, 150), (2, 200), (3, 300), (4, 500)])
        self.assertEqual(match["team"]["Bob"][0]["level"], 2)
        self.assertEqual(match["team"]["Bob"][0]["maxHp"], 200)
        self.assertTrue(any("1级，体力 150" in item["text"] for item in match["log"]))
        # 切换到 4 级囧哥后体力上限为 500，其他属性仍不变
        snap = engine.switch_pet("Alice", "a4", 1001.0)
        active = snap["market"]["match"]["stats"]["Alice"]
        self.assertEqual((active["hp"], active["maxHp"], active["level"]), (500, 500, 4))
        self.assertEqual(active["atk"], 80)

    def test_element_counter_multiplies_damage_by_1_4(self):
        teams = {
            "Alice": [self.pet("a1", "water", ["ai_dui_le"], True)],
            "Bob": [self.pet("b1", "fire", ["ai_dui_le"], True)],
        }
        engine, _, _ = self.start(teams)
        snap = engine.act("Alice", "ai_dui_le", 1001.0)
        m = snap["market"]["match"]
        # 物理基础伤害 1.6*80-80 = 48；水克火 48*1.4 = 67.2 → 67
        self.assertEqual(m["stats"]["Bob"]["hp"], 500 - 67)
        self.assertIn("系别克制 ×1.4", m["log"][-1]["text"])

        # 可可系克制草系同样 ×1.4；同系不克制
        teams = {
            "Alice": [self.pet("a1", "coco", ["ai_dui_le"], True)],
            "Bob": [self.pet("b1", "grass", ["ai_dui_le"], True)],
        }
        engine, _, _ = self.start(teams)
        snap = engine.act("Alice", "ai_dui_le", 1001.0)
        self.assertEqual(snap["market"]["match"]["stats"]["Bob"]["hp"], 500 - 67)
        teams = {
            "Alice": [self.pet("a1", "coco", ["ai_dui_le"], True)],
            "Bob": [self.pet("b1", "coco", ["ai_dui_le"], True)],
        }
        engine, _, _ = self.start(teams)
        snap = engine.act("Alice", "ai_dui_le", 1001.0)
        self.assertEqual(snap["market"]["match"]["stats"]["Bob"]["hp"], 500 - 48)

    def test_active_switch_consumes_turn(self):
        teams = {
            "Alice": [
                self.pet("a1", "water", ["ai_dui_le"], True),
                self.pet("a2", "fire", ["pao_bu"]),
            ],
            "Bob": [
                self.pet("b1", "grass", ["ai_dui_le"], True),
                self.pet("b2", "coco", ["pao_bu"]),
            ],
        }
        engine, _, match = self.start(teams)
        self.assertEqual(match["turn"], "Alice")
        snap = engine.switch_pet("Alice", "a2", 1001.0)
        m = snap["market"]["match"]
        self.assertEqual(m["activePet"]["Alice"], "a2")
        self.assertEqual(m["stats"]["Alice"]["petId"], "a2")
        self.assertEqual(m["skills"]["Alice"], ["pao_bu"])
        self.assertEqual(m["turn"], "Bob")
        self.assertEqual(m["round"], 1)
        self.assertEqual(engine._match["petStates"]["Alice"]["a1"]["pp"]["ai_dui_le"], 40)
        self.assertIn("主动切换", m["log"][-1]["text"])

        # 不是自己回合不能切换
        with self.assertRaises(ApiError) as ctx:
            engine.switch_pet("Alice", "a1", 1002.0)
        self.assertEqual(ctx.exception.code, "NOT_YOUR_TURN")
        # Bob 行动后进入下一回合，Alice 可以再切回
        engine.act("Bob", "ai_dui_le", 1002.0)
        snap = engine.switch_pet("Alice", "a1", 1003.0)
        self.assertEqual(snap["market"]["match"]["activePet"]["Alice"], "a1")
        self.assertEqual(snap["market"]["match"]["turn"], "Bob")

        # 重复切换当前囧哥 / 不存在的囧哥
        engine.act("Bob", "ai_dui_le", 1004.0)
        with self.assertRaises(ApiError) as ctx:
            engine.switch_pet("Alice", "a1", 1005.0)
        self.assertEqual(ctx.exception.code, "PET_ALREADY_ACTIVE")
        with self.assertRaises(ApiError) as ctx:
            engine.switch_pet("Alice", "nope", 1005.0)
        self.assertEqual(ctx.exception.code, "PET_NOT_IN_TEAM")

    def test_manual_switch_on_faint_does_not_consume_turn(self):
        teams = {
            "Alice": [self.pet("a1", "water", ["ai_dui_le"], True)],
            "Bob": [
                self.pet("b1", "fire", ["ai_dui_le"], True),
                self.pet("b2", "grass", ["ai_dui_le"]),
            ],
        }
        engine, awards, _ = self.start(teams)
        engine._match["stats"]["Bob"]["hp"] = 1
        snap = engine.act("Alice", "ai_dui_le", 1001.0)
        m = snap["market"]["match"]
        self.assertEqual(m["phase"], "battle")
        # 不自动切换：等待 Bob 自己选择替补
        self.assertEqual(m["activePet"]["Bob"], "b1")
        self.assertEqual(m["stats"]["Bob"]["hp"], 0)
        self.assertEqual(m["awaitingSwitch"], ["Bob"])
        self.assertEqual(m["turn"], "Bob")
        self.assertEqual(m["round"], 1)
        self.assertIsNone(m["winner"])
        self.assertEqual(awards, [])
        self.assertTrue(any("请选择下一只囧哥登场" in item["text"] for item in m["log"]))
        self.assertFalse(any("被动切换" in item["text"] for item in m["log"]))
        with self.assertRaises(ApiError) as ctx:
            engine.act("Bob", "ai_dui_le", 1002.0)
        self.assertEqual(ctx.exception.code, "SWITCH_REQUIRED")
        # 已倒下的囧哥不能选中/切回
        with self.assertRaises(ApiError) as ctx:
            engine.switch_pet("Bob", "b1", 1002.0)
        self.assertEqual(ctx.exception.code, "PET_FAINTED")

        # 玩家自己选择草系替补：不消耗本回合行动
        snap = engine.switch_pet("Bob", "b2", 1002.0)
        m = snap["market"]["match"]
        self.assertEqual(m["activePet"]["Bob"], "b2")
        self.assertEqual(m["stats"]["Bob"]["petId"], "b2")
        self.assertEqual(m["stats"]["Bob"]["hp"], 500)
        self.assertEqual(m["awaitingSwitch"], [])
        self.assertEqual(m["turn"], "Bob")
        self.assertEqual(m["round"], 1)
        self.assertTrue(any("选择" in item["text"] for item in m["log"]))

        # Bob 的草系囧哥行动后，Alice 击倒第二只，对手全部囧哥阵亡
        engine.act("Bob", "ai_dui_le", 1003.0)
        engine._match["stats"]["Bob"]["hp"] = 1
        snap = engine.act("Alice", "ai_dui_le", 1004.0)
        m = snap["market"]["match"]
        self.assertEqual(m["phase"], "finished")
        self.assertEqual(m["winner"], "Alice")
        self.assertIn("全部囧哥", m["reason"])
        self.assertEqual(awards, [("Alice", WIN_POINTS)])

    def test_pp_and_hp_persist_across_switches(self):
        teams = {
            "Alice": [
                self.pet("a1", "water", ["ai_dui_le", "po_jie"], True),
                self.pet("a2", "fire", ["ai_dui_le"]),
            ],
            "Bob": [self.pet("b1", "grass", ["ai_dui_le"], True)],
        }
        engine, _, _ = self.start(teams)
        # 第 1 回合：A 水打 B 草（水不克草，48），B 草打 A 水（草克水，48*1.4→67）
        engine.act("Alice", "ai_dui_le", 1001.0)
        engine.act("Bob", "ai_dui_le", 1002.0)
        state0 = engine._match["petStates"]["Alice"]
        self.assertEqual(state0["a1"]["pp"]["ai_dui_le"], 39)
        self.assertEqual(state0["a1"]["hp"], 500 - 67)

        # 第 2 回合：A 主动切火，B 打火（草不克火，48），轮到 A 切回水
        engine.switch_pet("Alice", "a2", 1003.0)
        engine.act("Bob", "ai_dui_le", 1004.0)
        self.assertEqual(engine._match["petStates"]["Alice"]["a2"]["hp"], 500 - 48)
        engine.switch_pet("Alice", "a1", 1005.0)
        engine.act("Bob", "ai_dui_le", 1006.0)
        m = engine.state("Alice", 1007.0)["market"]["match"]
        self.assertEqual(m["activePet"]["Alice"], "a1")
        self.assertEqual(m["stats"]["Alice"]["petId"], "a1")
        # 切回后 PP 与 HP 保留（能力等级等临时状态已重置）
        self.assertEqual(m["stats"]["Alice"]["pp"]["ai_dui_le"], 39)
        self.assertEqual(m["stats"]["Alice"]["hp"], 500 - 67 - 67)
        self.assertEqual(m["stats"]["Alice"]["stages"]["def"], 0)

    def test_ready_rejected_when_backpack_has_no_pets(self):
        teams = {"Alice": [], "Bob": [self.pet("b1", "water", ["ai_dui_le"], True)]}
        engine, _ = self.make_engine(teams)
        engine.enter("Alice", 1000.0)
        engine.enter("Bob", 1000.0)
        with self.assertRaises(ApiError) as ctx:
            engine.set_ready("Alice", True, 1000.0)
        self.assertEqual(ctx.exception.code, "NO_PETS")


class PetApiTests(unittest.TestCase):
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

    def set_points(self, username, points):
        """测试准备：直接写入积分，避免通过 /api/score 提交不符合反外挂上限的分数。"""
        with self.application.storage.lock:
            db = self.application.storage.load()
            user = self.application.storage.find_user(db, username)
            user["totalPoints"] = points
            self.application.storage.save(db)

    def test_initial_pets_and_warehouse_backpack_operations(self):
        token = self.register("PetFlowA")
        status, data = self.request("GET", "/api/pets", token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["backpackCapacity"], 6)
        self.assertEqual(data["warehouseCapacity"], 40)
        self.assertEqual(data["backpackCount"], 3)
        self.assertEqual(data["warehouseCount"], 0)
        self.assertEqual([p["element"] for p in data["backpack"]], ["water", "fire", "grass"])
        self.assertEqual(len({p["id"] for p in data["backpack"]}), 3)
        for pet in data["backpack"]:
            self.assertEqual(pet["learnedSkills"], list(DEFAULT_EQUIPPED_SKILLS))
            self.assertEqual(pet["equippedSkills"], list(DEFAULT_EQUIPPED_SKILLS))
        water, fire, grass = [p["id"] for p in data["backpack"]]
        self.assertEqual(data["assembledPetId"], water)

        # 放回仓库后，装配首发自动切换到剩余背包囧哥
        status, data = self.request("POST", "/api/pets/move", {"petId": water, "to": "warehouse"}, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["warehouseCount"], 1)
        self.assertEqual(data["backpackCount"], 2)
        self.assertEqual(data["assembledPetId"], fire)
        self.assertEqual(data["pet"]["id"], water)
        self.assertEqual(data["pet"]["location"], "warehouse")

        # 仓库里的囧哥不能直接学习/装配，放生只能发生在仓库
        status, data = self.request("POST", "/api/pets/assemble", {"petId": water}, token=token)
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "PET_NOT_IN_BACKPACK")
        status, data = self.request("POST", "/api/pets/learn", {
            "petId": water, "skillId": "tu_ran_hao_qi",
        }, token=token)
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "PET_NOT_IN_BACKPACK")
        status, data = self.request("POST", "/api/pets/release", {"petId": fire}, token=token)
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "PET_NOT_IN_WAREHOUSE")

        # 带进背包、装配、放生
        status, data = self.request("POST", "/api/pets/move", {"petId": water, "to": "backpack"}, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["backpackCount"], 3)
        status, data = self.request("POST", "/api/pets/assemble", {"petId": water}, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["assembledPetId"], water)
        status, data = self.request("POST", "/api/pets/move", {"petId": grass, "to": "warehouse"}, token=token)
        self.assertEqual(status, 200, data)
        status, data = self.request("POST", "/api/pets/release", {"petId": grass}, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["releasedPetId"], grass)
        self.assertEqual(data["backpackCount"], 2)
        self.assertEqual(data["warehouseCount"], 0)

        # 直接写满背包 / 仓库，验证容量限制（同系别多只各自独立 id）
        with self.application.storage.lock:
            db = self.application.storage.load()
            user = self.application.storage.find_user(db, "PetFlowA")
            while sum(1 for p in user["pets"] if p["location"] == "backpack") < BACKPACK_CAPACITY:
                add_pet(user, "coco", "backpack")
            self.application.storage.save(db)
        status, data = self.request("GET", "/api/pets", token=token)
        self.assertEqual(data["backpackCount"], BACKPACK_CAPACITY)
        # 先放一只进仓库再尝试把仓库里的其他囧哥带回背包（背包已满）
        some_backpack = data["backpack"][1]["id"]
        some_other = data["backpack"][0]["id"]
        self.request("POST", "/api/pets/move", {"petId": some_backpack, "to": "warehouse"}, token=token)
        with self.application.storage.lock:
            db = self.application.storage.load()
            user = self.application.storage.find_user(db, "PetFlowA")
            add_pet(user, "water", "warehouse")
            add_pet(user, "coco", "backpack")
            self.application.storage.save(db)
        # 背包满时带进仓库囧哥失败
        status, data = self.request("POST", "/api/pets/move", {"petId": some_backpack, "to": "backpack"}, token=token)
        self.assertEqual(status, 409, data)
        self.assertEqual(data["code"], "BACKPACK_FULL")
        _ = some_other

    def test_assemble_can_change_lead_pet(self):
        token = self.register("PetAssembleA")
        status, data = self.request("GET", "/api/pets", token=token)
        self.assertEqual(status, 200)
        water, fire, grass = [p["id"] for p in data["backpack"]]
        self.assertEqual(data["assembledPetId"], water)

        # 切换到排在后面的火系 / 草系囧哥作为首发
        status, data = self.request("POST", "/api/pets/assemble", {"petId": fire}, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["assembledPetId"], fire)
        self.assertEqual(data["pet"]["id"], fire)
        self.assertTrue(data["pet"]["assembled"])
        flags = {p["id"]: p["assembled"] for p in data["backpack"]}
        self.assertEqual(flags, {water: False, fire: True, grass: False})

        status, data = self.request("GET", "/api/pets", token=token)
        self.assertEqual(data["assembledPetId"], fire)
        self.assertEqual({p["id"]: p["assembled"] for p in data["backpack"]},
                         {water: False, fire: True, grass: False})

        status, data = self.request("POST", "/api/pets/assemble", {"petId": grass}, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["assembledPetId"], grass)
        self.assertEqual({p["id"]: p["assembled"] for p in data["backpack"]},
                         {water: False, fire: False, grass: True})

        # 持久化后仍是草系首发
        status, data = self.request("GET", "/api/pets", token=token)
        self.assertEqual(data["assembledPetId"], grass)

    def test_pet_level_up_independent_and_costs_50000(self):
        token = self.register("PetLevelA")
        status, data = self.request("GET", "/api/pets", token=token)
        self.assertEqual(status, 200, data)
        water, fire, _ = [p["id"] for p in data["backpack"]]
        for pet in data["backpack"]:
            self.assertEqual(pet["level"], 1)
            self.assertEqual(pet["levelLabel"], "1级")
            self.assertEqual(pet["maxHp"], 150)
            self.assertEqual(pet["nextLevel"], 2)
            self.assertEqual(pet["nextLevelHp"], 200)
            self.assertEqual(pet["levelUpCost"], 50000)
            self.assertTrue(pet["canLevelUp"])
        self.assertEqual(data["levelMeta"]["levelUpCost"], 50000)
        self.assertEqual(data["levelMeta"]["maxLevel"], 4)
        self.assertEqual([item["hp"] for item in data["levelMeta"]["levels"]], [150, 200, 300, 500])

        # 积分不足
        status, data = self.request("POST", "/api/pets/level-up", {"petId": water}, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INSUFFICIENT_POINTS")

        # 150000 积分可把水系囧哥从 1 级升到 4 级（每次 50000），其他囧哥等级不变
        self.set_points("PetLevelA", 150000)
        expected = [(2, 200, 3, 300, 100000), (3, 300, 4, 500, 50000), (4, 500, None, None, 0)]
        for index, (level, hp, next_level, next_hp, points_left) in enumerate(expected):
            status, data = self.request("POST", "/api/pets/level-up", {"petId": water}, token=token)
            self.assertEqual(status, 200, data)
            pet = data["pet"]
            self.assertEqual(pet["id"], water)
            self.assertEqual(pet["level"], level)
            self.assertEqual(pet["maxHp"], hp)
            self.assertEqual(pet["nextLevel"], next_level)
            self.assertEqual(pet["nextLevelHp"], next_hp)
            self.assertEqual(data["user"]["totalPoints"], points_left)
            self.assertIn("升级成功", data["message"])
            fire_pet = next(p for p in data["pets"] if p["id"] == fire)
            self.assertEqual(fire_pet["level"], 1)
            self.assertEqual(fire_pet["maxHp"], 150)
        self.assertFalse(data["pet"]["canLevelUp"])
        self.assertEqual(data["pet"]["levelUpCost"], 0)

        # 已满级
        status, data = self.request("POST", "/api/pets/level-up", {"petId": water}, token=token)
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "PET_MAX_LEVEL")

        # 仓库中的囧哥也可以单独升级，且不与其他囧哥共享等级
        self.request("POST", "/api/pets/move", {"petId": fire, "to": "warehouse"}, token=token)
        self.set_points("PetLevelA", 50000)
        status, data = self.request("POST", "/api/pets/level-up", {"petId": fire}, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["pet"]["level"], 2)
        self.assertEqual(data["pet"]["maxHp"], 200)
        self.assertEqual(data["pet"]["location"], "warehouse")
        self.assertEqual(data["user"]["totalPoints"], 0)

        # 持久化到 admin.json
        with open(self.admin_file, "r", encoding="utf-8") as f:
            saved = json.load(f)
        user = next(u for u in saved["users"] if u["username"] == "PetLevelA")
        saved_water = next(p for p in user["pets"] if p["id"] == water)
        saved_fire = next(p for p in user["pets"] if p["id"] == fire)
        self.assertEqual(saved_water["level"], 4)
        self.assertEqual(saved_fire["level"], 2)

    def test_per_pet_independent_learning_and_equip(self):
        token = self.register("PetSkillA")
        self.set_points("PetSkillA", 20000)
        status, data = self.request("GET", "/api/pets", token=token)
        water, fire, grass = [p["id"] for p in data["backpack"]]

        # 必须按顺序解锁：跳级学习返回 SKILL_LOCKED
        status, data = self.request("POST", "/api/pets/learn", {
            "petId": fire, "skillId": "mo_hei",
        }, token=token)
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "SKILL_LOCKED")

        # 水系囧哥花 20000 学习第 5 个技能，只影响这一只
        status, data = self.request("POST", "/api/pets/learn", {
            "petId": water, "skillId": "tu_ran_hao_qi",
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["user"]["totalPoints"], 0)
        self.assertEqual(data["pet"]["id"], water)
        self.assertEqual(data["pet"]["learnedSkills"], list(DEFAULT_EQUIPPED_SKILLS) + ["tu_ran_hao_qi"])
        self.assertEqual(data["pet"]["equippedSkills"], list(DEFAULT_EQUIPPED_SKILLS))
        fire_pet = next(p for p in data["pets"] if p["id"] == fire)
        self.assertEqual(fire_pet["learnedSkills"], list(DEFAULT_EQUIPPED_SKILLS))

        # 积分已花完：火系囧哥学习同样的技能需要独立积分
        status, data = self.request("POST", "/api/pets/learn", {
            "petId": fire, "skillId": "tu_ran_hao_qi",
        }, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INSUFFICIENT_POINTS")

        # 每只囧哥各自携带技能（最多 4 个）
        status, data = self.request("POST", "/api/pets/equip", {
            "petId": water, "skills": ["ai_dui_le", "po_jie", "pao_bu", "tu_ran_hao_qi"],
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["pet"]["equippedSkills"], ["ai_dui_le", "po_jie", "pao_bu", "tu_ran_hao_qi"])
        fire_pet = next(p for p in data["pets"] if p["id"] == fire)
        self.assertEqual(fire_pet["equippedSkills"], list(DEFAULT_EQUIPPED_SKILLS))
        # 火系囧哥还没学 tu_ran_hao_qi，不能携带
        status, data = self.request("POST", "/api/pets/equip", {
            "petId": fire, "skills": ["ai_dui_le", "po_jie", "pao_bu", "tu_ran_hao_qi"],
        }, token=token)
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "SKILL_NOT_LEARNED")

        # 持久化到 admin.json，每只囧哥信息独立
        with open(self.admin_file, "r", encoding="utf-8") as f:
            saved = json.load(f)
        user = next(u for u in saved["users"] if u["username"] == "PetSkillA")
        saved_water = next(p for p in user["pets"] if p["id"] == water)
        saved_fire = next(p for p in user["pets"] if p["id"] == fire)
        self.assertEqual(saved_water["learnedSkills"], list(DEFAULT_EQUIPPED_SKILLS) + ["tu_ran_hao_qi"])
        self.assertEqual(saved_water["equippedSkills"], ["ai_dui_le", "po_jie", "pao_bu", "tu_ran_hao_qi"])
        self.assertEqual(saved_fire["learnedSkills"], list(DEFAULT_EQUIPPED_SKILLS))
        self.assertEqual(saved_fire["equippedSkills"], list(DEFAULT_EQUIPPED_SKILLS))
        _ = grass

    def test_new_skill_boss_unlock_branch_and_user_format(self):
        token = self.register("PetNewSkill")
        status, data = self.request("GET", "/api/pets", token=token)
        self.assertEqual(status, 200, data)
        water = data["backpack"][0]["id"]

        # 新用户数据格式：包含道具仓库与已击败 BOSS 列表
        with open(self.admin_file, "r", encoding="utf-8") as f:
            saved = json.load(f)
        user = next(u for u in saved["users"] if u["username"] == "PetNewSkill")
        self.assertEqual(user["items"], {})
        self.assertEqual(user["liushuiDefeatedBosses"], [])

        # 未击败大专军士长时【禁言】不可学习
        status, data = self.request("POST", "/api/pets/learn", {
            "petId": water, "skillId": "jin_yan",
        }, token=token)
        self.assertEqual(status, 409, data)
        self.assertEqual(data["code"], "SKILL_LOCKED")
        self.assertIn("击败大专军士长", data["message"])

        # 击败指定 BOSS 后免费学习（不扣积分）
        with self.application.storage.lock:
            db = self.application.storage.load()
            user = self.application.storage.find_user(db, "PetNewSkill")
            user["totalPoints"] = 50000
            user["liushuiClearedStages"] = ["stage_01", "stage_02", "stage_03", "stage_04"]
            user["liushuiDefeatedBosses"] = ["xian_bei_guard", "zhou_chang_zhang"]
            self.application.storage.save(db)
        status, data = self.request("POST", "/api/pets/learn", {
            "petId": water, "skillId": "jin_yan",
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["user"]["totalPoints"], 50000)
        self.assertIn("jin_yan", data["pet"]["learnedSkills"])
        status, data = self.request("POST", "/api/pets/learn", {
            "petId": water, "skillId": "zhou_chang_zhang_shi_shui",
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["user"]["totalPoints"], 50000)
        self.assertIn("zhou_chang_zhang_shi_shui", data["pet"]["learnedSkills"])
        by_id = {item["id"]: item for item in data["pet"]["skills"]}
        self.assertTrue(by_id["jin_yan"]["learned"])
        self.assertEqual(by_id["jin_yan"]["cost"], 0)
        self.assertEqual(len(by_id), 24)
        self.assertFalse(by_id["bai_si_xian_jing"]["unlockable"])

        # 分支前置：学会【跟你没完】后可学习【白丝仙境】，仍不能跳过【怪诞可可球】学【绝命双丝】
        with self.application.storage.lock:
            db = self.application.storage.load()
            user = self.application.storage.find_user(db, "PetNewSkill")
            pet = next(item for item in user["pets"] if item["id"] == water)
            pet["learnedSkills"] = list(SKILL_ORDER[:15])
            pet["equippedSkills"] = list(SKILL_ORDER[:4])
            self.application.storage.save(db)
        status, data = self.request("POST", "/api/pets/learn", {
            "petId": water, "skillId": "jue_ming_shuang_si",
        }, token=token)
        self.assertEqual(status, 409, data)
        self.assertEqual(data["code"], "SKILL_LOCKED")
        status, data = self.request("POST", "/api/pets/learn", {
            "petId": water, "skillId": "bai_si_xian_jing",
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["user"]["totalPoints"], 30000)
        self.assertIn("bai_si_xian_jing", data["pet"]["learnedSkills"])
        # 学习后详情里【断了联系】因同分支前置已满足而可解锁
        by_id = {item["id"]: item for item in data["pet"]["skills"]}
        self.assertTrue(by_id["duan_le_lian_xi"]["unlockable"])
        self.assertEqual(by_id["bai_si_xian_jing"]["prerequisiteId"], "gen_ni_mei_wan")

    def test_non_assembled_pet_learn_and_equip_are_persisted(self):
        token = self.register("PetSkillPersist")
        self.set_points("PetSkillPersist", 40000)
        status, data = self.request("GET", "/api/pets", token=token)
        water, fire, grass = [p["id"] for p in data["backpack"]]

        # 对非首发（未装配）的火系囧哥学习技能，必须保存到 admin.json
        status, data = self.request("POST", "/api/pets/learn", {
            "petId": fire, "skillId": "tu_ran_hao_qi",
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["user"]["totalPoints"], 20000)
        self.assertEqual(data["pet"]["learnedSkills"], list(DEFAULT_EQUIPPED_SKILLS) + ["tu_ran_hao_qi"])

        # 重新读取详情仍能看到已学习技能与扣除后的积分
        status, data = self.request("GET", "/api/pets/detail?petId=" + fire, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["pet"]["learnedSkills"], list(DEFAULT_EQUIPPED_SKILLS) + ["tu_ran_hao_qi"])
        self.assertEqual(data["user"]["totalPoints"], 20000)

        # 对非首发囧哥调整携带技能，也必须持久化
        status, data = self.request("POST", "/api/pets/equip", {
            "petId": fire, "skills": ["ai_dui_le", "po_jie", "pao_bu", "tu_ran_hao_qi"],
        }, token=token)
        self.assertEqual(status, 200, data)
        status, data = self.request("GET", "/api/pets/detail?petId=" + fire, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["pet"]["equippedSkills"],
                         ["ai_dui_le", "po_jie", "pao_bu", "tu_ran_hao_qi"])

        # 同时验证仍然只影响该只囧哥，其他囧哥未变化
        status, data = self.request("GET", "/api/pets/detail?petId=" + water, token=token)
        self.assertEqual(data["pet"]["learnedSkills"], list(DEFAULT_EQUIPPED_SKILLS))
        status, data = self.request("GET", "/api/pets/detail?petId=" + grass, token=token)
        self.assertEqual(data["pet"]["learnedSkills"], list(DEFAULT_EQUIPPED_SKILLS))

        with open(self.admin_file, "r", encoding="utf-8") as f:
            saved = json.load(f)
        user = next(u for u in saved["users"] if u["username"] == "PetSkillPersist")
        saved_fire = next(p for p in user["pets"] if p["id"] == fire)
        self.assertEqual(saved_fire["learnedSkills"], list(DEFAULT_EQUIPPED_SKILLS) + ["tu_ran_hao_qi"])
        self.assertEqual(saved_fire["equippedSkills"],
                         ["ai_dui_le", "po_jie", "pao_bu", "tu_ran_hao_qi"])
        self.assertEqual(user["totalPoints"], 20000)

    def test_market_battle_elements_switch_and_manual_replace(self):
        tok_a = self.register("PetBattleA")
        tok_b = self.register("PetBattleB")
        _, data_a = self.request("GET", "/api/pets", token=tok_a)
        _, data_b = self.request("GET", "/api/pets", token=tok_b)
        a_water, a_fire, _ = [p["id"] for p in data_a["backpack"]]
        b_water, b_fire, b_grass = [p["id"] for p in data_b["backpack"]]
        self.assertEqual([p["element"] for p in data_a["backpack"]], ["water", "fire", "grass"])

        self.request("POST", "/api/market/enter", {}, token=tok_a)
        self.request("POST", "/api/market/enter", {}, token=tok_b)
        self.request("POST", "/api/market/ready", {"ready": True}, token=tok_a)
        status, data = self.request("POST", "/api/market/ready", {"ready": True}, token=tok_b)
        self.assertEqual(status, 200, data)
        self.assertIn("elementMeta", data)
        self.assertEqual(data["elementMeta"]["multiplier"], 1.4)
        match = data["market"]["match"]
        self.assertEqual(match["activePet"], {"PetBattleA": a_water, "PetBattleB": b_water})
        self.assertEqual([p["element"] for p in match["team"]["PetBattleA"]], ["water", "fire", "grass"])
        self.assertEqual(match["stats"]["PetBattleA"]["element"], "water")
        self.assertEqual(match["stats"]["PetBattleA"]["level"], 1)
        self.assertEqual((match["stats"]["PetBattleA"]["hp"], match["stats"]["PetBattleA"]["maxHp"]), (150, 150))
        self.assertEqual([(p["level"], p["maxHp"]) for p in match["team"]["PetBattleA"]],
                         [(1, 150), (1, 150), (1, 150)])

        # 第一回合 A 先手：水打水不克制，48 伤害
        status, data = self.request("POST", "/api/market/action", {"skill": "ai_dui_le"}, token=tok_a)
        self.assertEqual(status, 200, data)
        match = data["market"]["match"]
        # 水打水不克制：普通 48，致命一击 ×1.8 为 86，两者都接受
        self.assertIn(150 - match["stats"]["PetBattleB"]["hp"], (48, 86))
        self.assertEqual(match["turn"], "PetBattleB")

        # B 主动切换到火系囧哥：消耗本回合行动，直接进入下一回合 A 先手
        status, data = self.request("POST", "/api/market/action", {
            "action": "switch", "petId": b_fire,
        }, token=tok_b)
        self.assertEqual(status, 200, data)
        match = data["market"]["match"]
        self.assertEqual(match["activePet"]["PetBattleB"], b_fire)
        self.assertEqual(match["stats"]["PetBattleB"]["element"], "fire")
        self.assertEqual(match["stats"]["PetBattleB"]["hp"], 150)
        self.assertEqual(match["stats"]["PetBattleB"]["level"], 1)
        self.assertEqual(match["round"], 2)
        self.assertEqual(match["turn"], "PetBattleA")
        self.assertIn("主动切换", match["log"][-1]["text"])

        # A 的水系囧哥攻击 B 的火系囧哥：48 * 1.4 = 67.2 → 67
        status, data = self.request("POST", "/api/market/action", {"skill": "ai_dui_le"}, token=tok_a)
        self.assertEqual(status, 200, data)
        match = data["market"]["match"]
        # 水克火：普通 48×1.4→67，致命一击 67×1.8→121
        self.assertIn(150 - match["stats"]["PetBattleB"]["hp"], (67, 121))
        self.assertIn("系别克制 ×1.4", match["log"][-1]["text"])
        self.assertEqual(match["turn"], "PetBattleB")

        # B 的火系囧哥只剩 1 血，被 A 击倒后不自动切换，等待 B 自己选择替补（不消耗回合）
        engine = self.application.games.get("market").engine
        with engine._lock:
            engine._match["stats"]["PetBattleB"]["hp"] = 1
        # B 当前回合无法再攻击 A 的水系导致自己死亡；B 先随便用属性技能，然后 A 击杀
        status, data = self.request("POST", "/api/market/action", {"skill": "bu_shui_la"}, token=tok_b)
        self.assertEqual(status, 200, data)
        match = data["market"]["match"]
        self.assertEqual(match["turn"], "PetBattleA")
        self.assertEqual(match["round"], 3)
        status, data = self.request("POST", "/api/market/action", {"skill": "ai_dui_le"}, token=tok_a)
        self.assertEqual(status, 200, data)
        match = data["market"]["match"]
        self.assertEqual(match["phase"], "battle")
        self.assertEqual(match["activePet"]["PetBattleB"], b_fire)
        self.assertEqual(match["stats"]["PetBattleB"]["hp"], 0)
        self.assertEqual(match["awaitingSwitch"], ["PetBattleB"])
        self.assertEqual(match["turn"], "PetBattleB")
        self.assertTrue(any("请选择下一只囧哥登场" in item["text"] for item in match["log"]))
        self.assertFalse(any("被动切换" in item["text"] for item in match["log"]))
        # 未选择替补前不能直接出招
        status, data = self.request("POST", "/api/market/action", {"skill": "ai_dui_le"}, token=tok_b)
        self.assertEqual(status, 409, data)
        self.assertEqual(data["code"], "SWITCH_REQUIRED")
        # B 自己选择首发水系囧哥重新登场（不消耗本回合行动）
        status, data = self.request("POST", "/api/market/switch", {"petId": b_water}, token=tok_b)
        self.assertEqual(status, 200, data)
        match = data["market"]["match"]
        self.assertEqual(match["activePet"]["PetBattleB"], b_water)
        # 首发水系囧哥之前受伤（普通 48 或致命 86）在切换后保留
        self.assertIn(match["stats"]["PetBattleB"]["hp"], (150 - 48, 150 - 86))
        self.assertEqual(match["stats"]["PetBattleB"]["element"], "water")
        self.assertEqual(match["awaitingSwitch"], [])
        self.assertEqual(match["turn"], "PetBattleB")  # 同回合仍可行动
        self.assertTrue(any("选择" in item["text"] for item in match["log"]))
        # 已倒下的火系囧哥不能主动切回
        status, data = self.request("POST", "/api/market/switch", {"petId": b_fire}, token=tok_b)
        self.assertEqual(status, 409, data)
        self.assertEqual(data["code"], "PET_FAINTED")


if __name__ == "__main__":
    unittest.main()
