"""v0.3.0 流水之殇测试：关卡顺序、背景对话与预留战斗接口。"""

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
from app.games.liushui_zhishang import (
    BOSS_STAT_KEYS,
    STAGES,
    LiuShuiZhiShangGame,
    background_lines,
    public_battle_dialogues,
    public_bosses,
    public_stage_choices,
    public_stage_detail,
    public_stage_summary,
)
from app.games.liushui_zhishang_battle import (
    BATTLE_STATUS_RESERVED,
    BOSS_SKILL_ATTACK,
    BOSS_SKILL_LISTEN,
    BOSS_SKILL_VACATION,
    LiuShuiZhiShangBattle,
    build_battle_reservation,
    choose_boss_skill,
)
from app.skills import DEFAULT_EQUIPPED_SKILLS
from app.http_server import create_http_server
from app.pets import default_pets, make_pet
from app.storage import AdminStore
from app.titles import TITLE_ZOU_CHU_CHU_ZU_WU

EXPECTED_STAGE_NAMES = [
    "突破出租屋",
    "新厂房之战",
    "测井之道",
    "仙贝的试炼",
    "再战水流音",
    "科大双雄",
    "冷战之剑",
    "哈工谜团",
]


class FixedRng:
    def __init__(self, value=0.99):
        self.value = value

    def random(self):
        return self.value


class LiuShuiZhiShangStageDataTests(unittest.TestCase):
    def test_stages_are_ordered_and_named_as_required(self):
        self.assertEqual([stage["name"] for stage in STAGES], EXPECTED_STAGE_NAMES)
        self.assertEqual([stage["order"] for stage in STAGES], list(range(1, 9)))
        self.assertEqual(len({stage["id"] for stage in STAGES}), 8)
        for stage in STAGES:
            self.assertTrue(stage["id"])
            self.assertTrue(stage["subtitle"])
            self.assertTrue(stage["description"])
            self.assertGreaterEqual(len(stage["dialogues"]), 1)
            for line in stage["dialogues"]:
                self.assertIn(line["role"], ("narrator", "ally", "boss"))
                self.assertTrue(line["speaker"])
                self.assertTrue(line["text"])

    def test_public_stage_summary_and_detail(self):
        summary = public_stage_summary(STAGES[0])
        self.assertNotIn("dialogues", summary)
        self.assertEqual(summary["name"], "突破出租屋")
        self.assertEqual(
            summary["dialogueCount"],
            len(background_lines(STAGES[0])) + len(STAGES[0]["dialogues"]),
        )
        self.assertFalse(summary["battleReserved"])
        self.assertTrue(summary["implemented"])
        self.assertEqual(summary["status"], "available")
        self.assertTrue(public_stage_summary(STAGES[1])["battleReserved"])
        self.assertFalse(public_stage_summary(STAGES[1])["implemented"])
        self.assertEqual(public_stage_summary(STAGES[1])["status"], "coming_soon")
        detail = public_stage_detail(STAGES[4])
        self.assertEqual(detail["name"], "再战水流音")
        self.assertEqual(len(detail["dialogues"]), len(STAGES[4]["dialogues"]))
        self.assertEqual(detail["background"], "")
        self.assertEqual(detail["choices"]["enter"]["next"], "battle")
        self.assertEqual(detail["choices"]["enter"]["dialogues"], [])
        self.assertEqual(detail["choices"]["decline"]["next"], "return")
        self.assertEqual(detail["battleDialogues"], {"win": [], "lose": []})
        self.assertNotIn("dialogues", public_stage_summary(STAGES[4]))

    def test_stage_one_script_matches_provided_story(self):
        stage = STAGES[0]
        self.assertEqual(stage["name"], "突破出租屋")
        self.assertEqual(
            background_lines(stage),
            [
                "火锅集已经多年没回消息了。囧哥从最初的只看着，到疯狂刷新聊天界面，最后盯着那个头像，做了一个决定：去找他。",
                "然而，出租屋的大门，被合租室友乐山哥堵得严严实实。",
            ],
        )
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in stage["dialogues"]],
            [
                ("乐山哥", "站住。去哪儿？"),
                ("囧哥", "……让开，乐山哥。火锅集失联了，我得去找他。"),
                ("乐山哥", "失联？我失联三年都没人找我。多大点事。"),
                ("囧哥", "他连消息都不回了。这不是他。"),
                ("乐山哥", "（沉默两秒）……那确实不太对。"),
                ("乐山哥", "但你出去也没用。外面现在乱得很，你这身板，出门就是送经验。"),
                ("囧哥", "你到底让不让？"),
                ("乐山哥", "不让。"),
            ],
        )

        choices = public_stage_choices(stage)
        self.assertEqual(choices["enter"]["label"], "A. 「那对不起了。」（进入战斗）")
        self.assertEqual(choices["enter"]["next"], "battle")
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in choices["enter"]["dialogues"]],
            [
                ("囧哥", "那对不起了。"),
                ("乐山哥", "哟？想动手？我住了这么多年，还怕你个……等等，你真上啊？！"),
            ],
        )
        self.assertEqual(choices["decline"]["label"], "B. 「行，我听你的，不走了。」（不进入战斗）")
        self.assertEqual(choices["decline"]["next"], "return")
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in choices["decline"]["dialogues"]],
            [
                ("囧哥", "……行，我听你的，不走了。"),
                ("乐山哥", "（愣了一下）这就对了嘛。"),
            ],
        )

        battle_dialogues = public_battle_dialogues(stage)
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in battle_dialogues["win"]],
            [
                ("乐山哥", "囧哥...好厉害..."),
                ("囧哥", "少废话，让开！"),
            ],
        )
        self.assertEqual(
            [(line["speaker"], line["text"]) for line in battle_dialogues["lose"]],
            [
                ("乐山哥", "垃圾，你只能看着！"),
            ],
        )

    def test_stage_one_boss_and_skills(self):
        bosses = public_bosses(STAGES[0])
        self.assertEqual(len(bosses), 1)
        boss = bosses[0]
        self.assertEqual(boss["id"], "leshan_ge")
        self.assertEqual(boss["name"], "乐山哥")
        self.assertEqual(boss["emoji"], "🛡️")
        self.assertEqual(boss["element"], "water")
        self.assertEqual(boss["elementLabel"], "水系")
        self.assertEqual(set(boss["stats"]), set(BOSS_STAT_KEYS))
        self.assertEqual(
            boss["stats"],
            {"hp": 1800, "atk": 90, "def": 90, "spa": 90, "spd": 90, "spe": 90},
        )
        self.assertEqual(
            [skill["name"] for skill in boss["skills"]],
            ["侦听吉他音", "调整流水线", "休假"],
        )
        self.assertEqual(
            [skill["id"] for skill in boss["skills"]],
            ["zhen_ting_ji_ta_yin", "tiao_zheng_liu_shui_xian", "xiu_jia"],
        )
        for skill in boss["skills"]:
            self.assertIsNone(skill["pp"])
            self.assertTrue(skill["ppInfinite"])
            self.assertTrue(skill["description"])
        self.assertIsNone(boss["skills"][0]["power"])
        self.assertEqual(boss["skills"][1]["power"], 1.6)
        self.assertIsNone(boss["skills"][2]["power"])

        detect, pipeline, vacation = boss["skills"]
        self.assertEqual(detect["typeLabel"], "属性")
        self.assertEqual(detect["description"], "减少对方防御等级 -1")
        self.assertEqual(detect["effect"], {
            "kind": "stat_stage_change",
            "target": "opponent",
            "stat": "def",
            "delta": -1,
        })
        self.assertEqual(pipeline["type"], "physical")
        self.assertEqual(pipeline["typeLabel"], "普通攻击")
        self.assertEqual(pipeline["description"], "普通攻击")
        self.assertEqual(pipeline["effect"], {"kind": "attack"})
        self.assertEqual(vacation["typeLabel"], "属性")
        self.assertEqual(vacation["description"], "使对方攻击技能伤害减半")
        self.assertEqual(vacation["effect"], {
            "kind": "damage_halved",
            "target": "opponent",
            "scope": "attack_skills",
            "multiplier": 0.5,
            "turns": 2,
        })

        # 其他关卡暂未配置 BOSS；每个关卡可扩展为多个 BOSS
        self.assertEqual(public_bosses(STAGES[1]), [])
        summary = public_stage_summary(STAGES[0])
        self.assertEqual(summary["bossCount"], 1)
        self.assertEqual(summary["bossNames"], ["乐山哥"])
        self.assertEqual(public_stage_summary(STAGES[1])["bossCount"], 0)
        self.assertEqual(public_stage_summary(STAGES[1])["bossNames"], [])

    def test_battle_reservation_is_reserved_stub(self):
        stage = STAGES[0]
        self.assertTrue(build_battle_reservation(stage))
        battle = build_battle_reservation(stage)
        self.assertEqual(battle["status"], BATTLE_STATUS_RESERVED)
        self.assertFalse(battle["ready"])
        self.assertIsNone(battle["battleId"])
        self.assertEqual(battle["stageId"], stage["id"])
        self.assertIn(stage["name"], battle["message"])
        self.assertEqual(battle["bossCount"], 1)
        self.assertEqual(battle["bossNames"], ["乐山哥"])
        other = build_battle_reservation(STAGES[7])
        self.assertEqual(other["bossCount"], 0)
        self.assertEqual(other["bossNames"], [])


class BossBattleLogicTests(unittest.TestCase):
    def make_team(self, count, element="water"):
        return [{
            "id": "pet_{:04d}".format(index),
            "name": "{}囧哥".format(element),
            "element": element,
            "level": 1,
            "skills": list(DEFAULT_EQUIPPED_SKILLS),
        } for index in range(1, count + 1)]

    def test_boss_ai_priority(self):
        # 没有减伤且休假冷却结束 -> 优先休假
        self.assertEqual(choose_boss_skill(0, 0, 0, ""), BOSS_SKILL_VACATION)
        self.assertEqual(choose_boss_skill(-2, 0, 0, BOSS_SKILL_ATTACK), BOSS_SKILL_VACATION)
        # 已有减伤（休假效果）时不能连续休假；防御等级 > -2 时先侦听吉他音
        self.assertEqual(choose_boss_skill(0, 2, 2, BOSS_SKILL_VACATION), BOSS_SKILL_LISTEN)
        self.assertEqual(choose_boss_skill(-1, 1, 1, BOSS_SKILL_VACATION), BOSS_SKILL_LISTEN)
        # 休假冷却中也不能休假
        self.assertEqual(choose_boss_skill(0, 0, 2, BOSS_SKILL_VACATION), BOSS_SKILL_LISTEN)
        # 上一次刚用过侦听吉他音时不连续使用，改为调整流水线
        self.assertEqual(choose_boss_skill(0, 2, 2, BOSS_SKILL_LISTEN), BOSS_SKILL_ATTACK)
        # 防御已经降到 -2 及以下时不再使用侦听吉他音
        self.assertEqual(choose_boss_skill(-2, 1, 0, BOSS_SKILL_LISTEN), BOSS_SKILL_ATTACK)

    def test_boss_skills_pp_are_infinite_and_vacation_halves_two_attacks(self):
        boss = STAGES[0]["bosses"][0]
        self.assertTrue(all(skill.get("ppInfinite") for skill in boss["skills"]))
        battle = LiuShuiZhiShangBattle(boss, self.make_team(4), crit_enabled=False)
        # 第一回合：玩家先手使用破解触发 BOSS 休假
        battle.player_use_skill("po_jie")
        self.assertEqual(battle.boss_state["lastSkill"], BOSS_SKILL_VACATION)
        attack_texts = []
        for _ in range(3):
            snap = battle.player_use_skill("pao_bu")
            last_player_log = [item for item in snap["log"] if item["actor"] == "player"][-1]
            attack_texts.append(last_player_log["text"])
        self.assertIn("休假减半", attack_texts[0])
        self.assertIn("休假减半", attack_texts[1])
        self.assertNotIn("休假减半", attack_texts[2])
        # BOSS 连续战斗 20+ 回合使用技能也不会耗尽 PP（技能数据 pp 无限）
        while not battle.finished and battle.round < 80:
            pet = battle.active_pet
            if pet["pp"].get("pao_bu", 0) > 0:
                battle.player_use_skill("pao_bu")
            else:
                break
        self.assertGreater(battle.round, 4)

    def test_four_level1_water_pets_just_clear_three_cannot(self):
        boss = STAGES[0]["bosses"][0]
        self.assertEqual(boss["element"], "water")

        def run(team_count):
            battle = LiuShuiZhiShangBattle(boss, self.make_team(team_count), crit_enabled=False)
            while not battle.finished and battle.round < 100:
                pet = battle.active_pet
                # 策略：首只囧哥用 5 次【破解】把 BOSS 防御/特防降到 -5，之后用【跑步】输出
                if (battle.boss_state["stages"]["def"] > -5 and pet is battle.pets[0]
                        and pet["pp"].get("po_jie", 0) > 0):
                    action = "po_jie"
                elif pet["pp"].get("pao_bu", 0) > 0:
                    action = "pao_bu"
                elif pet["pp"].get("ai_dui_le", 0) > 0:
                    action = "ai_dui_le"
                else:
                    break
                battle.player_use_skill(action)
            return battle

        four = run(4)
        self.assertEqual(four.winner, "player")
        self.assertEqual(four.boss_state["hp"], 0)
        # 前三只全部倒下，最后一只剩余少量体力：刚好过关
        alive = [pet for pet in four.pets if pet["hp"] > 0]
        self.assertEqual(len(alive), 1)
        self.assertGreater(alive[0]["hp"], 0)
        self.assertLessEqual(alive[0]["hp"], 150)
        self.assertEqual([pet["hp"] for pet in four.pets[:3]], [0, 0, 0])

        three = run(3)
        self.assertEqual(three.winner, "boss")
        self.assertGreater(three.boss_state["hp"], 0)
        self.assertEqual(sum(pet["hp"] for pet in three.pets), 0)

    def test_battle_uses_pet_level_hp_and_water_element(self):
        boss = STAGES[0]["bosses"][0]
        team = self.make_team(2)
        team[1]["level"] = 2
        team[1]["skills"] = list(DEFAULT_EQUIPPED_SKILLS)
        battle = LiuShuiZhiShangBattle(boss, team, crit_enabled=False)
        snap = battle.snapshot()
        self.assertEqual([(p["level"], p["hp"], p["maxHp"]) for p in snap["team"]],
                         [(1, 150, 150), (2, 200, 200)])
        self.assertEqual(snap["boss"]["element"], "water")
        self.assertEqual(snap["boss"]["maxHp"], 1800)


class LiuShuiProgressStorageTests(unittest.TestCase):
    def test_cleared_stages_storage_roundtrip_and_validation(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "admin.json")
            data = {"users": [{
                "username": "keeper", "password": "pass1234", "totalPoints": 0,
                "liushuiClearedStages": ["stage_01"],
            }]}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            store = AdminStore(path)
            loaded = store.load()
            self.assertEqual(loaded["users"][0]["liushuiClearedStages"], ["stage_01"])
            store.save(loaded)
            self.assertEqual(store.load(), loaded)

            for bad in ("not-a-list", [1], [""], ["stage_01", "stage_01"]):
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({"users": [{
                        "username": "bad", "password": "pass1234", "totalPoints": 0,
                        "liushuiClearedStages": bad,
                    }]}, f, ensure_ascii=False)
                with self.assertRaises(DataFileError):
                    AdminStore(path).load()


class LiuShuiZhiShangApiTests(unittest.TestCase):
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
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def register(self, username):
        status, data = self.request("POST", "/api/register", {
            "username": username, "password": "test1234", "confirmPassword": "test1234",
        })
        self.assertEqual(status, 201, data)
        return data["token"]

    def set_cleared(self, username, stages):
        with self.application.storage.lock:
            db = self.application.storage.load()
            user = self.application.storage.find_user(db, username)
            user["liushuiClearedStages"] = list(stages)
            self.application.storage.save(db)

    def set_team(self, username, pets):
        with self.application.storage.lock:
            db = self.application.storage.load()
            user = self.application.storage.find_user(db, username)
            user["pets"] = pets
            self.application.storage.save(db)

    def test_stages_endpoint_requires_login_and_returns_ordered_stages(self):
        status, data = self.request("GET", "/api/liushui_zhishang/stages")
        self.assertEqual(status, 401)
        self.assertEqual(data["code"], "UNAUTHORIZED")

        token = self.register("LiushuiA")
        status, data = self.request("GET", "/api/liushui_zhishang/stages", token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["gameId"], "liushui_zhishang")
        self.assertEqual(data["gameName"], "流水之殇")
        self.assertEqual(data["total"], 8)
        self.assertEqual(data["stageCount"], 8)
        self.assertEqual([stage["name"] for stage in data["stages"]], EXPECTED_STAGE_NAMES)
        self.assertEqual([stage["order"] for stage in data["stages"]], list(range(1, 9)))
        for stage in data["stages"]:
            self.assertNotIn("dialogues", stage)
            self.assertGreater(stage["dialogueCount"], 0)
        first = data["stages"][0]
        self.assertTrue(first["unlocked"])
        self.assertFalse(first["cleared"])
        self.assertEqual(first["status"], "available")
        self.assertFalse(first["battleReserved"])
        self.assertEqual(first["bossCount"], 1)
        self.assertEqual(first["bossNames"], ["乐山哥"])
        # 未通关第一关时，后续关卡全部锁定
        for stage in data["stages"][1:]:
            self.assertFalse(stage["unlocked"])
            self.assertFalse(stage["cleared"])
            self.assertEqual(stage["status"], "coming_soon")
            self.assertTrue(stage["battleReserved"])
        self.assertEqual(data["progress"], {
            "clearedStages": [],
            "unlockedStages": ["stage_01"],
        })
        self.assertEqual(public_stage_summary(STAGES[1])["bossCount"], 0)

    def test_stage_detail_locked_and_first_stage_script(self):
        token = self.register("LiushuiB")
        # 未通关第一关时不能查看后续关卡
        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=stage_05", token=token)
        self.assertEqual(status, 403, data)
        self.assertEqual(data["code"], "STAGE_LOCKED")
        self.assertIn("仙贝的试炼", data["message"])
        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=stage_02", token=token)
        self.assertEqual(status, 403, data)
        self.assertEqual(data["code"], "STAGE_LOCKED")
        self.assertIn("突破出租屋", data["message"])

        # 第一关详情返回完整脚本：关卡背景 + 对话 + A/B 分支对话 + 战后对话
        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=stage_01", token=token)
        self.assertEqual(status, 200, data)
        first = data["stage"]
        self.assertTrue(first["unlocked"])
        self.assertFalse(first["cleared"])
        self.assertEqual(first["status"], "available")
        self.assertTrue(first["implemented"])
        self.assertEqual(first["name"], "突破出租屋")
        self.assertIn("火锅集已经多年没回消息了", first["background"])
        self.assertEqual(len(first["dialogues"]), 8)
        self.assertEqual(first["choices"]["enter"]["label"], "A. 「那对不起了。」（进入战斗）")
        self.assertEqual(len(first["choices"]["enter"]["dialogues"]), 2)
        self.assertEqual(first["choices"]["decline"]["label"], "B. 「行，我听你的，不走了。」（不进入战斗）")
        self.assertEqual(len(first["choices"]["decline"]["dialogues"]), 2)
        self.assertEqual(first["battleDialogues"]["win"][0]["text"], "囧哥...好厉害...")
        self.assertEqual(first["battleDialogues"]["win"][1]["text"], "少废话，让开！")
        self.assertEqual(first["battleDialogues"]["lose"][0]["text"], "垃圾，你只能看着！")
        self.assertEqual(first["bossCount"], 1)
        self.assertEqual(first["bossNames"], ["乐山哥"])
        self.assertEqual(len(first["bosses"]), 1)
        boss = first["bosses"][0]
        self.assertEqual(boss["name"], "乐山哥")
        self.assertEqual([skill["name"] for skill in boss["skills"]],
                         ["侦听吉他音", "调整流水线", "休假"])
        self.assertEqual(boss["elementLabel"], "水系")
        self.assertEqual(boss["stats"], {
            "hp": 1800, "atk": 90, "def": 90, "spa": 90, "spd": 90, "spe": 90,
        })
        self.assertTrue(all(skill["ppInfinite"] for skill in boss["skills"]))

        status, data = self.request("GET", "/api/liushui_zhishang/stage", token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INVALID_STAGE")
        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=nope", token=token)
        self.assertEqual(status, 404)
        self.assertEqual(data["code"], "STAGE_NOT_FOUND")

    def test_locked_and_coming_soon_stage_guards(self):
        token = self.register("LiushuiC")
        # 初始只有第一关解锁，后续关卡锁定
        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_08",
        }, token=token)
        self.assertEqual(status, 403, data)
        self.assertEqual(data["code"], "STAGE_LOCKED")
        self.assertIn("冷战之剑", data["message"])

        # 模拟已通关第一关：第二关解锁但尚未开发，只提示敬请期待
        self.set_cleared("LiushuiC", ["stage_01"])
        status, data = self.request("GET", "/api/liushui_zhishang/stages", token=token)
        self.assertEqual(status, 200, data)
        stages = {item["id"]: item for item in data["stages"]}
        self.assertTrue(stages["stage_01"]["cleared"])
        self.assertTrue(stages["stage_02"]["unlocked"])
        self.assertFalse(stages["stage_02"]["cleared"])
        self.assertEqual(stages["stage_02"]["status"], "coming_soon")
        self.assertFalse(stages["stage_03"]["unlocked"])
        self.assertEqual(data["progress"]["clearedStages"], ["stage_01"])
        self.assertEqual(data["progress"]["unlockedStages"], ["stage_01", "stage_02"])

        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=stage_02", token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["stage"]["status"], "coming_soon")
        self.assertFalse(data["stage"]["implemented"])
        self.assertTrue(data["stage"]["unlocked"])

        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_02",
        }, token=token)
        self.assertEqual(status, 409, data)
        self.assertEqual(data["code"], "STAGE_COMING_SOON")
        self.assertIn("敬请期待", data["message"])

        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {}, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INVALID_STAGE")
        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_99",
        }, token=token)
        self.assertEqual(status, 404)
        self.assertEqual(data["code"], "STAGE_NOT_FOUND")

    def test_clear_stage_one_unlocks_next_stage_and_awards_title(self):
        token = self.register("LiushuiClear")
        # 使用 4 只 1 级水系初始技能囧哥作为基准队伍
        team = [
            make_pet("pet_0001", "water", location="backpack", assembled=True),
            make_pet("pet_0002", "water", location="backpack"),
            make_pet("pet_0003", "water", location="backpack"),
            make_pet("pet_0004", "water", location="backpack"),
        ]
        self.set_team("LiushuiClear", team)
        game = self.application.games.get("liushui_zhishang")
        game._rng = FixedRng(0.99)  # 不触发致命一击，保证推演结果可复现

        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_01",
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["stage"]["name"], "突破出租屋")
        self.assertIn("skillCatalog", data)
        self.assertEqual([pet["id"] for pet in data["battle"]["team"]],
                         ["pet_0001", "pet_0002", "pet_0003", "pet_0004"])
        self.assertEqual(data["battle"]["boss"]["hp"], 1800)
        self.assertFalse(data["battle"]["finished"])

        final = None
        for _ in range(120):
            snap = final["battle"] if final else data["battle"]
            if snap["finished"]:
                break
            active_id = snap["activePetId"]
            active = next(pet for pet in snap["team"] if pet["id"] == active_id)
            if snap["boss"]["stages"]["def"] > -5 and active_id == "pet_0001" and active["pp"].get("po_jie", 0) > 0:
                body = {"skill": "po_jie"}
            elif active["pp"].get("pao_bu", 0) > 0:
                body = {"skill": "pao_bu"}
            else:
                body = {"skill": "ai_dui_le"}
            status, final = self.request("POST", "/api/liushui_zhishang/battle/action", body, token=token)
            self.assertEqual(status, 200, final)
        self.assertIsNotNone(final)
        self.assertTrue(final["battle"]["finished"])
        self.assertEqual(final["battle"]["winner"], "player")
        self.assertTrue(final["stageCleared"])
        self.assertEqual([title["id"] for title in final["unlockedTitles"]], [TITLE_ZOU_CHU_CHU_ZU_WU])
        self.assertEqual(final["unlockedTitles"][0]["name"], "走出出租屋")
        self.assertEqual(final["progress"], {
            "clearedStages": ["stage_01"],
            "unlockedStages": ["stage_01", "stage_02"],
        })
        self.assertIn("走出出租屋", final["message"])

        # 战斗结束后同一会话不能继续行动
        status, data = self.request("POST", "/api/liushui_zhishang/battle/action", {
            "skill": "pao_bu",
        }, token=token)
        self.assertEqual(status, 409)
        self.assertEqual(data["code"], "NO_BATTLE")

        # 第二关已解锁但仍未开发；第三关仍锁定
        status, data = self.request("GET", "/api/liushui_zhishang/stages", token=token)
        stages = {item["id"]: item for item in data["stages"]}
        self.assertTrue(stages["stage_01"]["cleared"])
        self.assertTrue(stages["stage_02"]["unlocked"])
        self.assertEqual(stages["stage_02"]["status"], "coming_soon")
        self.assertFalse(stages["stage_03"]["unlocked"])

        # 称号已写入用户数据，可在称号接口查看并装配
        status, data = self.request("GET", "/api/titles", token=token)
        self.assertEqual(status, 200, data)
        titles = {item["id"]: item for item in data["titles"]}
        self.assertTrue(titles[TITLE_ZOU_CHU_CHU_ZU_WU]["obtained"])
        self.assertEqual(titles[TITLE_ZOU_CHU_CHU_ZU_WU]["name"], "走出出租屋")
        status, data = self.request("POST", "/api/titles/equip", {
            "titleId": TITLE_ZOU_CHU_CHU_ZU_WU,
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["equippedTitle"], TITLE_ZOU_CHU_CHU_ZU_WU)

        with open(self.admin_file, "r", encoding="utf-8") as f:
            saved = json.load(f)
        user = next(u for u in saved["users"] if u["username"] == "LiushuiClear")
        self.assertEqual(user["liushuiClearedStages"], ["stage_01"])
        self.assertIn(TITLE_ZOU_CHU_CHU_ZU_WU, user["unlockedTitles"])

        # 重复通关第一关不再重复发放称号
        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_01",
        }, token=token)
        self.assertEqual(status, 200, data)
        replay = data
        for _ in range(120):
            snap = replay["battle"]
            if snap["finished"]:
                break
            active_id = snap["activePetId"]
            active = next(pet for pet in snap["team"] if pet["id"] == active_id)
            if snap["boss"]["stages"]["def"] > -5 and active_id == "pet_0001" and active["pp"].get("po_jie", 0) > 0:
                body = {"skill": "po_jie"}
            elif active["pp"].get("pao_bu", 0) > 0:
                body = {"skill": "pao_bu"}
            else:
                body = {"skill": "ai_dui_le"}
            status, replay = self.request("POST", "/api/liushui_zhishang/battle/action", body, token=token)
            self.assertEqual(status, 200, replay)
        self.assertTrue(replay["stageCleared"])
        self.assertEqual(replay["unlockedTitles"], [])
        self.assertEqual(replay["progress"]["clearedStages"], ["stage_01"])

    def test_losing_stage_one_does_not_unlock_or_award_title(self):
        token = self.register("LiushuiLose")
        self.set_team("LiushuiLose", [make_pet("pet_0001", "water", assembled=True)])
        game = self.application.games.get("liushui_zhishang")
        game._rng = FixedRng(0.99)
        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_01",
        }, token=token)
        self.assertEqual(status, 200, data)
        final = None
        for _ in range(120):
            snap = final["battle"] if final else data["battle"]
            if snap["finished"]:
                break
            status, final = self.request("POST", "/api/liushui_zhishang/battle/action", {
                "skill": "pao_bu",
            }, token=token)
            self.assertEqual(status, 200, final)
        self.assertTrue(final["battle"]["finished"])
        self.assertEqual(final["battle"]["winner"], "boss")
        self.assertFalse(final["stageCleared"])
        self.assertEqual(final["unlockedTitles"], [])
        self.assertEqual(final["progress"]["clearedStages"], [])
        self.assertEqual(final["progress"]["unlockedStages"], ["stage_01"])
        status, data = self.request("GET", "/api/liushui_zhishang/stages", token=token)
        stages = {item["id"]: item for item in data["stages"]}
        self.assertFalse(stages["stage_01"]["cleared"])
        self.assertFalse(stages["stage_02"]["unlocked"])
        status, data = self.request("GET", "/api/titles", token=token)
        self.assertEqual(data["obtainedCount"], 0)

    def test_liushui_routes_require_current_version_and_valid_json(self):
        token = self.register("LiushuiD")
        status, data = self.request(
            "GET", "/api/liushui_zhishang/stages", token=token,
            version="LSL_V0.2.5", code="V025K7M2QX9RT4BZ",
        )
        self.assertEqual(status, 426)
        self.assertEqual(data["code"], "VERSION_OUTDATED")
        self.assertEqual(data["requiredVersion"], config.VERSION)

        req = urllib.request.Request(
            self.base + "/api/liushui_zhishang/battle/start",
            data=b"not-json", method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + token,
                "X-LSL-Version": config.VERSION,
                "X-LSL-Code": config.VERSION_CODE,
            },
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=8)
        self.assertEqual(ctx.exception.code, 400)
        payload = json.loads(ctx.exception.read().decode("utf-8"))
        self.assertEqual(payload["code"], "BAD_JSON")


if __name__ == "__main__":
    unittest.main()
