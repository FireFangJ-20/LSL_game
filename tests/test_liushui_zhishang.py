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
        self.assertTrue(summary["battleReserved"])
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
            self.assertTrue(stage["battleReserved"])
        first = data["stages"][0]
        self.assertEqual(first["bossCount"], 1)
        self.assertEqual(first["bossNames"], ["乐山哥"])
        self.assertEqual(public_stage_summary(STAGES[1])["bossCount"], 0)

    def test_stage_detail_includes_background_dialogues(self):
        token = self.register("LiushuiB")
        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=stage_05", token=token)
        self.assertEqual(status, 200, data)
        stage = data["stage"]
        self.assertEqual(stage["id"], "stage_05")
        self.assertEqual(stage["name"], "再战水流音")
        self.assertEqual(
            len(background_lines(STAGES[4])) + len(stage["dialogues"]),
            stage["dialogueCount"],
        )
        for line in stage["dialogues"]:
            self.assertTrue(line["speaker"])
            self.assertTrue(line["text"])
            self.assertIn(line["role"], ("narrator", "ally", "boss"))

        # 第一关详情返回完整脚本：关卡背景 + 对话 + A/B 分支对话 + 战后对话
        status, data = self.request("GET", "/api/liushui_zhishang/stage?stageId=stage_01", token=token)
        self.assertEqual(status, 200, data)
        first = data["stage"]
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

    def test_battle_start_endpoint_is_reserved_placeholder(self):
        token = self.register("LiushuiC")
        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_08",
        }, token=token)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["stage"]["name"], "哈工谜团")
        battle = data["battle"]
        self.assertEqual(battle["stageId"], "stage_08")
        self.assertEqual(battle["status"], "reserved")
        self.assertFalse(battle["ready"])
        self.assertIsNone(battle["battleId"])
        self.assertIsNone(battle["turn"])
        self.assertEqual(battle["bossCount"], 0)
        self.assertEqual(battle["bossNames"], [])
        self.assertIn("哈工谜团", battle["message"])
        self.assertEqual(data["message"], battle["message"])

        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {}, token=token)
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INVALID_STAGE")
        status, data = self.request("POST", "/api/liushui_zhishang/battle/start", {
            "stageId": "stage_99",
        }, token=token)
        self.assertEqual(status, 404)
        self.assertEqual(data["code"], "STAGE_NOT_FOUND")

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
