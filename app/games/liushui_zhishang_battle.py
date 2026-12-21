"""流水之殇 BOSS 战斗规则引擎（纯规则，不依赖 HTTP / 时间）。

第一关「突破出租屋」BOSS「乐山哥」的战斗规则与出招逻辑在此实现，作为后续
`/api/liushui_zhishang/battle/*` 接口与客户端对战界面的规则基础：

  - 玩家方：统领C16 背包中的囧哥队伍（最多 6 只，装配首发放第一位）；
    每只囧哥按自身等级计算体力上限，使用自己携带的技能（当前实现初始 4 技能）。
  - BOSS 方：单只 BOSS「乐山哥」（水系），技能 PP 无限，由出招逻辑决定每回合技能：
      1. 对方没有「攻击伤害减半」效果且「休假」冷却结束时，使用【休假】；
      2. 对方防御等级 > -2 且上一次不是【侦听吉他音】时，使用【侦听吉他音】；
      3. 否则使用【调整流水线】（普通攻击）。
    「休假」使对方接下来 2 次攻击技能伤害减半（冷却 3 回合）。
  - 战斗公式沿用农贸市场规则：物理伤害 = 威力 × 攻击 − 对方防御，
    特殊伤害 = 威力 × 特攻 − 对方特防（四舍五入，最低 0）；系别克制 ×1.4；
    致命一击概率 10%，伤害 ×1.8；能力等级 ±6 级，每级按初始值 ±20%；
    速度高者先出手（相同时玩家先手）。

后续开发真实 BOSS 战接口时，可在 `app/games/liushui_zhishang.py` 中创建
`LiuShuiZhiShangBattle` 实例并包装 `player_use_skill()` / `player_switch()`；
当前文件不直接读写 admin.json，也不处理玩家积分与掉落奖励。
"""

import math
import random

from ..errors import ApiError
from ..pets import effective_level, element_counters, pet_level_hp
from ..skills import SKILL_BY_ID

REGEN_HEAL = 30
DOT_DAMAGE = 50

BATTLE_STATUS_RESERVED = "reserved"

PLAYER_BASE_STATS = {
    "atk": 80,
    "def": 80,
    "spa": 100,
    "spd": 90,
    "spe": 100,
}
MAX_STAGE = 6
STAGE_STEP = 0.20
CRIT_CHANCE = 0.10
CRIT_MULTIPLIER = 1.8

BOSS_SKILL_LISTEN = "zhen_ting_ji_ta_yin"
BOSS_SKILL_ATTACK = "tiao_zheng_liu_shui_xian"
BOSS_SKILL_VACATION = "xiu_jia"
BOSS_SKILL_IDS = (BOSS_SKILL_LISTEN, BOSS_SKILL_ATTACK, BOSS_SKILL_VACATION)

# 出招逻辑参数（第一关平衡推演结论）
BOSS_AI_DEFENSE_TARGET = -2
VACATION_HALVE_USES = 2
VACATION_COOLDOWN_ROUNDS = 3


def _round_half_up(value):
    return int(math.floor(value + 0.5))


def _stage_value(base, stage):
    stage = max(-MAX_STAGE, min(MAX_STAGE, int(stage)))
    return max(1, _round_half_up(base * (1.0 + STAGE_STEP * stage)))


def _clamp_stage(stage, delta):
    return max(-MAX_STAGE, min(MAX_STAGE, stage + delta))


def _fresh_effects():
    return {
        "critFromRound": None,
        "critUntilRound": None,
        "specialHalfTurns": 0,
        "physicalHalfTurns": 0,
        "regenTurns": 0,
        "dotTurns": 0,
    }


def choose_boss_skill(player_def_stage, attack_halve_uses, vacation_cooldown, last_boss_skill):
    """第一关 BOSS「乐山哥」出招逻辑（纯函数，方便单测与后续复用）。

    参数：
      player_def_stage      当前出战囧哥的防御等级（-6 ～ +6）
      attack_halve_uses     当前出战囧哥剩余的攻击减半次数（休假效果）
      vacation_cooldown     【休假】剩余冷却回合数
      last_boss_skill       BOSS 上一次使用的技能 id（避免连续使用侦听吉他音）
    返回：
      BOSS 技能 id（侦听吉他音 / 调整流水线 / 休假）
    """
    if attack_halve_uses <= 0 and vacation_cooldown <= 0:
        return BOSS_SKILL_VACATION
    if player_def_stage > BOSS_AI_DEFENSE_TARGET and last_boss_skill != BOSS_SKILL_LISTEN:
        return BOSS_SKILL_LISTEN
    return BOSS_SKILL_ATTACK


def validate_stage_ready(stage):
    """进入战斗前的预检钩子。

    校验关卡定义与 BOSS 数值是否完整（后续可在这里追加解锁条件、队伍状态等检查）。
    """
    if not isinstance(stage, dict) or not stage.get("id"):
        raise ValueError("stage is required")
    bosses = stage.get("bosses") or ()
    required_stats = ("hp", "atk", "def", "spa", "spd", "spe")
    for boss in bosses:
        if not isinstance(boss, dict):
            continue
        stats = boss.get("stats")
        if not isinstance(stats, dict):
            raise ValueError("boss stats are required")
        for key in required_stats:
            value = stats.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                raise ValueError("boss stat {} must be a positive number".format(key))
    return True


def build_battle_reservation(stage):
    """返回预留的战斗入口描述；后续替换为真实战斗初始化结果。"""
    validate_stage_ready(stage)
    bosses = stage.get("bosses")
    if not isinstance(bosses, (list, tuple)):
        bosses = ()
    boss_names = [
        boss.get("name") for boss in bosses
        if isinstance(boss, dict) and isinstance(boss.get("name"), str) and boss.get("name")
    ]
    return {
        "stageId": stage["id"],
        "stageName": stage["name"],
        "status": BATTLE_STATUS_RESERVED,
        "ready": False,
        "battleId": None,
        "turn": None,
        "bossCount": len(boss_names),
        "bossNames": boss_names,
        "message": "「{}」的战斗系统正在开发中，关卡选择与背景对话流程已就绪".format(stage["name"]),
    }


class LiuShuiZhiShangBattle:
    """第一关 BOSS 战纯规则状态机（可注入随机源用于确定性测试）。"""

    def __init__(self, boss, player_pets, rng=None, crit_enabled=True):
        if not isinstance(boss, dict):
            raise ValueError("boss definition is required")
        stats = boss.get("stats")
        required_stats = ("hp", "atk", "def", "spa", "spd", "spe")
        if not isinstance(stats, dict):
            raise ValueError("boss stats are required")
        for key in required_stats:
            value = stats.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                raise ValueError("boss stat {} must be a positive number".format(key))
        self.boss = boss
        self.rng = rng or random.SystemRandom()
        self.crit_enabled = bool(crit_enabled)
        self.boss_skills = {}
        for skill in boss.get("skills") or ():
            if isinstance(skill, dict) and isinstance(skill.get("id"), str):
                self.boss_skills[skill["id"]] = skill

        max_hp = int(stats["hp"])
        self.boss_state = {
            "id": boss.get("id", ""),
            "name": boss.get("name", "BOSS"),
            "element": boss.get("element", ""),
            "hp": max_hp,
            "maxHp": max_hp,
            "stats": {key: stats[key] for key in required_stats},
            "stages": {"def": 0, "spd": 0, "spa": 0},
            "vacationCooldown": 0,
            "lastSkill": "",
        }

        self.pets = []
        for index, raw in enumerate(player_pets or ()):
            if not isinstance(raw, dict):
                continue
            level = effective_level(raw)
            pet_hp = pet_level_hp(level)
            skills = [sid for sid in (raw.get("skills") or ()) if sid in SKILL_BY_ID][:4]
            self.pets.append({
                "id": raw.get("id") or "pet_{:04d}".format(index + 1),
                "name": raw.get("name") or "囧哥",
                "element": raw.get("element") or "",
                "level": level,
                "maxHp": pet_hp,
                "hp": pet_hp,
                "skills": skills,
                "pp": {sid: int(SKILL_BY_ID[sid]["pp"]) for sid in skills},
                "stages": {"atk": 0, "def": 0, "spa": 0, "spd": 0, "spe": 0},
                "effects": _fresh_effects(),
                "attackHalveUses": 0,
            })
        if not self.pets:
            raise ValueError("at least one player pet is required")
        self.active_index = 0
        self.round = 0
        self.finished = False
        self.winner = None
        self.log = []

    # ============================================================
    # 查询
    # ============================================================
    @property
    def active_pet(self):
        return self.pets[self.active_index]

    def alive_pets(self):
        return [pet for pet in self.pets if pet["hp"] > 0]

    def choose_boss_skill(self):
        pet = self.active_pet
        return choose_boss_skill(
            pet["stages"]["def"],
            pet["attackHalveUses"],
            self.boss_state["vacationCooldown"],
            self.boss_state["lastSkill"],
        )

    def snapshot(self):
        """返回当前战斗快照（供接口/测试观察）。"""
        active_pet = self.active_pet
        return {
            "round": self.round,
            "finished": self.finished,
            "winner": self.winner,
            "activePetId": active_pet["id"],
            "boss": {
                "id": self.boss_state["id"],
                "name": self.boss_state["name"],
                "element": self.boss_state["element"],
                "hp": self.boss_state["hp"],
                "maxHp": self.boss_state["maxHp"],
                "stages": dict(self.boss_state["stages"]),
                "vacationCooldown": self.boss_state["vacationCooldown"],
                "lastSkill": self.boss_state["lastSkill"],
            },
            "team": [
                {
                    "id": pet["id"],
                    "name": pet["name"],
                    "element": pet["element"],
                    "level": pet["level"],
                    "hp": pet["hp"],
                    "maxHp": pet["maxHp"],
                    "alive": pet["hp"] > 0,
                    "active": pet is active_pet,
                    "skills": list(pet["skills"]),
                    "pp": dict(pet["pp"]),
                    "stages": dict(pet["stages"]),
                    "effects": dict(pet["effects"]),
                    "attackHalveUses": pet["attackHalveUses"],
                }
                for pet in self.pets
            ],
            "log": [dict(item) for item in self.log],
        }

    # ============================================================
    # 玩家操作
    # ============================================================
    def player_use_skill(self, skill_id):
        self._ensure_active()
        pet = self.active_pet
        if skill_id not in pet["skills"]:
            raise ApiError(400, "INVALID_SKILL", "这只囧哥没有携带该技能")
        if pet["pp"].get(skill_id, 0) <= 0:
            raise ApiError(409, "NO_PP", "该技能已经没有使用次数了")
        boss_skill = self.choose_boss_skill()
        self.round += 1
        pet["pp"][skill_id] -= 1
        player_speed = _stage_value(PLAYER_BASE_STATS["spe"], pet["stages"]["spe"])
        boss_speed = self.boss_state["stats"]["spe"]
        if player_speed >= boss_speed:
            self._apply_player_action(pet, skill_id)
            if self.boss_state["hp"] <= 0:
                self._finish("player")
            else:
                self._apply_boss_skill(boss_skill, pet)
                if pet["hp"] <= 0:
                    self._handle_active_faint()
        else:
            self._apply_boss_skill(boss_skill, pet)
            if pet["hp"] <= 0:
                self._handle_active_faint()
            if not self.finished and self.boss_state["hp"] > 0:
                self._apply_player_action(pet, skill_id)
                if self.boss_state["hp"] <= 0:
                    self._finish("player")
        self._end_round()
        return self.snapshot()

    def player_switch(self, pet_id):
        self._ensure_active()
        if not isinstance(pet_id, str) or not pet_id:
            raise ApiError(400, "INVALID_PET", "请选择要切换的囧哥")
        target_index = None
        for index, pet in enumerate(self.pets):
            if pet["id"] == pet_id:
                target_index = index
                break
        if target_index is None:
            raise ApiError(404, "PET_NOT_FOUND", "这只囧哥不在出战队伍中")
        if target_index == self.active_index:
            raise ApiError(409, "PET_ALREADY_ACTIVE", "这只囧哥已经在场上")
        if self.pets[target_index]["hp"] <= 0:
            raise ApiError(409, "PET_FAINTED", "这只囧哥已经倒下了，无法切换")
        boss_skill = self.choose_boss_skill()
        self.round += 1
        self._switch_active(target_index)
        self._apply_boss_skill(boss_skill, self.active_pet)
        if self.active_pet["hp"] <= 0:
            self._handle_active_faint()
        self._end_round()
        return self.snapshot()

    # ============================================================
    # 内部结算
    # ============================================================
    def _ensure_active(self):
        if self.finished:
            raise ApiError(409, "BATTLE_FINISHED", "战斗已经结束")

    def _finish(self, winner):
        self.finished = True
        self.winner = winner
        self._log(
            "boss" if winner == "player" else "player",
            "{} 获胜！".format("挑战者" if winner == "player" else self.boss_state["name"]),
            "finish",
        )

    def _log(self, actor, text, kind="system"):
        self.log.append({
            "id": len(self.log) + 1,
            "actor": actor,
            "text": text,
            "kind": kind,
        })

    def _end_round(self):
        pet = self.active_pet
        if not self.finished and pet["hp"] > 0:
            effects = pet["effects"]
            if effects.get("dotTurns", 0) > 0 and self.boss_state["hp"] > 0:
                self.boss_state["hp"] = max(0, self.boss_state["hp"] - DOT_DAMAGE)
                self._log(
                    "player",
                    "【逆风尿】效果使 {} 额外减少 {} 点体力（剩余 {}/{}）".format(
                        self.boss_state["name"], DOT_DAMAGE,
                        self.boss_state["hp"], self.boss_state["maxHp"]
                    ),
                    "effect",
                )
                if self.boss_state["hp"] <= 0:
                    self._finish("player")
            if not self.finished and effects.get("regenTurns", 0) > 0:
                before = pet["hp"]
                pet["hp"] = min(pet["maxHp"], pet["hp"] + REGEN_HEAL)
                healed = pet["hp"] - before
                if healed > 0:
                    self._log(
                        "player",
                        "{} 的【喘息】效果回复了 {} 点体力（当前 {}/{}）".format(
                            pet["name"], healed, pet["hp"], pet["maxHp"]
                        ),
                        "effect",
                    )
            for key in ("specialHalfTurns", "physicalHalfTurns", "regenTurns", "dotTurns"):
                if effects.get(key, 0) > 0:
                    effects[key] -= 1
        if self.boss_state["vacationCooldown"] > 0:
            self.boss_state["vacationCooldown"] -= 1

    @staticmethod
    def _reset_pet_temporary(pet):
        pet["stages"] = {key: 0 for key in ("atk", "def", "spa", "spd", "spe")}
        pet["effects"] = _fresh_effects()
        pet["attackHalveUses"] = 0

    def _handle_active_faint(self):
        pet = self.active_pet
        self._reset_pet_temporary(pet)
        self._log("player", "{} 倒下了！".format(pet["name"]), "faint")
        for index, other in enumerate(self.pets):
            if other["hp"] > 0:
                self._switch_active(index, clear_old=False)
                self._log("player", "自动切换为【{}】".format(self.active_pet["name"]), "switch")
                return
        self._finish("boss")

    def _switch_active(self, target_index, clear_old=True):
        if clear_old:
            self._reset_pet_temporary(self.active_pet)
        new_pet = self.pets[target_index]
        self._reset_pet_temporary(new_pet)
        self.active_index = target_index

    def _crit_roll(self):
        if not self.crit_enabled:
            return False
        return self.rng.random() < CRIT_CHANCE

    def _element_multiplier(self, attacker, defender):
        return 1.4 if element_counters(attacker, defender) else 1.0

    def _is_crit_guaranteed(self, pet):
        effects = pet["effects"]
        start = effects.get("critFromRound")
        until = effects.get("critUntilRound")
        return start is not None and until is not None and start <= self.round <= until

    def _apply_player_action(self, pet, skill_id):
        definition = SKILL_BY_ID[skill_id]
        if skill_id == "po_jie":
            self.boss_state["stages"]["def"] = _clamp_stage(self.boss_state["stages"]["def"], -1)
            self.boss_state["stages"]["spd"] = _clamp_stage(self.boss_state["stages"]["spd"], -1)
            self._log("player", "{} 使用【{}】，降低了 {} 的防御与特防等级".format(
                pet["name"], definition["name"], self.boss_state["name"]
            ), "status")
            return
        if skill_id == "bu_shui_la":
            for key in ("def", "spd"):
                pet["stages"][key] = _clamp_stage(pet["stages"][key], 1)
            self._log("player", "{} 使用【{}】，自身防御与特防等级提升".format(
                pet["name"], definition["name"]
            ), "status")
            return
        if skill_id == "ji_ta_tan_chang":
            for key in ("def", "spd", "spe"):
                pet["stages"][key] = _clamp_stage(pet["stages"][key], 2)
            self._log("player", "{} 使用【{}】，自身防御、特防、速度等级 +2".format(
                pet["name"], definition["name"]
            ), "status")
            return
        if skill_id == "ca_han":
            pet["effects"]["critFromRound"] = self.round + 1
            pet["effects"]["critUntilRound"] = self.round + 2
            self._log("player", "{} 使用【{}】，接下来 2 回合直接攻击必定致命一击".format(
                pet["name"], definition["name"]
            ), "status")
            return
        if skill_id == "tian_yuan_cui_ji_bao":
            pet["effects"]["specialHalfTurns"] = max(pet["effects"]["specialHalfTurns"], 5)
            self._log("player", "{} 使用【{}】，5 回合内受到的特殊攻击伤害减半".format(
                pet["name"], definition["name"]
            ), "status")
            return
        if skill_id == "xiao_niu":
            pet["effects"]["physicalHalfTurns"] = max(pet["effects"]["physicalHalfTurns"], 5)
            self._log("player", "{} 使用【{}】，5 回合内受到的物理攻击伤害减半".format(
                pet["name"], definition["name"]
            ), "status")
            return
        if definition["type"] in ("physical", "special"):
            is_physical = definition["type"] == "physical"
            if is_physical:
                attack_value = _stage_value(PLAYER_BASE_STATS["atk"], pet["stages"]["atk"])
                defense_value = _stage_value(
                    self.boss_state["stats"]["def"], self.boss_state["stages"]["def"]
                )
            else:
                attack_value = _stage_value(PLAYER_BASE_STATS["spa"], pet["stages"]["spa"])
                defense_value = _stage_value(
                    self.boss_state["stats"]["spd"], self.boss_state["stages"]["spd"]
                )
            damage = max(0, _round_half_up(definition["power"] * attack_value - defense_value))
            type_multiplier = self._element_multiplier(pet["element"], self.boss_state["element"])
            damage = _round_half_up(damage * type_multiplier)
            crit = self._is_crit_guaranteed(pet)
            if not crit and self.crit_enabled and self.rng.random() < CRIT_CHANCE:
                crit = True
            if crit:
                damage = _round_half_up(damage * CRIT_MULTIPLIER)
            halved = False
            if pet["attackHalveUses"] > 0:
                damage = _round_half_up(damage * 0.5)
                pet["attackHalveUses"] -= 1
                halved = True
            damage = max(0, damage)
            self.boss_state["hp"] = max(0, self.boss_state["hp"] - damage)
            text = "{} 使用【{}】，对 {} 造成 {} 点伤害".format(
                pet["name"], definition["name"], self.boss_state["name"], damage
            )
            if type_multiplier > 1:
                text += "（系别克制 ×{}）".format(type_multiplier)
            if crit:
                text += "（致命一击！）"
            if halved:
                text += "（休假减半）"
            self._log("player", text, "attack")

            if self.boss_state["hp"] <= 0:
                return

            # 造成伤害后的回复/附加效果
            if skill_id == "mo_hei":
                self._heal_player(pet, damage // 2, definition["name"])
            elif skill_id == "guai_dan_ke_ke_qiu":
                self._heal_player(pet, damage // 8, definition["name"])
            if skill_id == "pao_bu" and self.rng.random() < 0.15:
                self.boss_state["stages"]["spa"] = _clamp_stage(self.boss_state["stages"]["spa"], -1)
                self._log("player", "{} 的特攻等级下降".format(self.boss_state["name"]), "status")
            elif skill_id == "jian_mao" and self.rng.random() < 0.10:
                self.boss_state["stages"]["def"] = _clamp_stage(self.boss_state["stages"]["def"], -1)
                self._log("player", "{} 的防御等级下降".format(self.boss_state["name"]), "status")
            elif skill_id == "chuan_xi":
                pet["effects"]["regenTurns"] = max(pet["effects"]["regenTurns"], 3)
                self._log("player", "{} 进入喘息状态，3 回合内每回合回复 {} 点体力".format(
                    pet["name"], REGEN_HEAL
                ), "effect")
            elif skill_id == "ni_feng_niao":
                pet["effects"]["dotTurns"] = max(pet["effects"]["dotTurns"], 3)
                self._log("player", "{} 进入逆风尿状态，3 回合内每回合额外减少 {} 点体力".format(
                    self.boss_state["name"], DOT_DAMAGE
                ), "effect")
            return
        self._log("player", "{} 使用【{}】".format(pet["name"], definition["name"]), "status")

    def _heal_player(self, pet, amount, label):
        if amount <= 0 or pet["hp"] <= 0:
            return
        before = pet["hp"]
        pet["hp"] = min(pet["maxHp"], pet["hp"] + amount)
        healed = pet["hp"] - before
        if healed > 0:
            self._log("player", "{} 的【{}】回复了 {} 点体力（当前 {}/{}）".format(
                pet["name"], label, healed, pet["hp"], pet["maxHp"]
            ), "heal")

    def _apply_boss_skill(self, skill_id, pet):
        self.boss_state["lastSkill"] = skill_id
        definition = self.boss_skills.get(skill_id)
        if definition is None:
            raise ValueError("unknown boss skill: {}".format(skill_id))
        if skill_id == BOSS_SKILL_LISTEN:
            pet["stages"]["def"] = _clamp_stage(pet["stages"]["def"], -1)
            self._log("boss", "{} 使用【{}】，{} 的防御等级 -1".format(
                self.boss_state["name"], definition.get("name", "侦听吉他音"), pet["name"]
            ), "status")
            return
        if skill_id == BOSS_SKILL_VACATION:
            pet["attackHalveUses"] = max(pet["attackHalveUses"], VACATION_HALVE_USES)
            self.boss_state["vacationCooldown"] = VACATION_COOLDOWN_ROUNDS
            self._log("boss", "{} 使用【{}】，{} 接下来 {} 次攻击技能伤害减半".format(
                self.boss_state["name"], definition.get("name", "休假"),
                pet["name"], VACATION_HALVE_USES
            ), "status")
            return
        if skill_id == BOSS_SKILL_ATTACK:
            power = definition.get("power")
            if isinstance(power, bool) or not isinstance(power, (int, float)):
                raise ValueError("boss attack skill power is required")
            attack_value = self.boss_state["stats"]["atk"]
            defense_value = _stage_value(PLAYER_BASE_STATS["def"], pet["stages"]["def"])
            damage = max(0, _round_half_up(power * attack_value - defense_value))
            type_multiplier = self._element_multiplier(self.boss_state["element"], pet["element"])
            damage = _round_half_up(damage * type_multiplier)
            crit = self._crit_roll()
            if crit:
                damage = _round_half_up(damage * CRIT_MULTIPLIER)
            halved = False
            if pet["effects"].get("physicalHalfTurns", 0) > 0:
                damage = _round_half_up(damage * 0.5)
                halved = True
            damage = max(0, damage)
            pet["hp"] = max(0, pet["hp"] - damage)
            text = "{} 使用【{}】，对 {} 造成 {} 点伤害".format(
                self.boss_state["name"], definition.get("name", "调整流水线"), pet["name"], damage
            )
            if type_multiplier > 1:
                text += "（系别克制 ×{}）".format(type_multiplier)
            if crit:
                text += "（致命一击！）"
            if halved:
                text += "（物理伤害减半）"
            self._log("boss", text, "attack")
            return
        raise ValueError("unknown boss skill: {}".format(skill_id))
