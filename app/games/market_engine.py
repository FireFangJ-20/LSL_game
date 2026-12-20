"""八圣农贸市场大战 —— 纯规则状态机（不依赖 HTTP / 数据库 / 全局状态）。

全局只创建一个 MarketEngine 实例，对应"全服同时仅一场对局"。
依赖通过构造函数注入：
  award_points(username, amount) -> int | None   胜者加分回调（由 AdminStore.award_points 提供）
  rng                                            随机源（默认 SystemRandom，测试可传固定 RNG）
  skills_for(username) -> list[str]              玩家携带技能读取回调（默认回退初始技能）
  record_result(winner, loser)                   对局结果记录回调（用于农贸市场排行榜）

v0.2.3 战斗规则：
  - 六项属性：体力、攻击、防御、特攻、特防、速度
  - 初始数值：体力 500、攻击 80、防御 80、特攻 100、特防 90、速度 100
  - 物理伤害 = 威力系数 × 攻击 − 对方防御；特殊伤害 = 威力系数 × 特攻 − 对方特防
  - 能力等级每 ±1 级按初始值的 20% 增减，最多 ±6 级
  - 致命一击概率 10%，伤害 ×1.8（擦汗可使接下来 2 回合直接攻击必定致命一击）
  - 速度高者每回合先出手
  - 每个技能有独立使用次数（PP）

时间由调用方传入 now（秒），方便编写确定性单元测试。
"""

import math
import random
import threading
import traceback

from ..errors import ApiError
from ..skills import (
    DEFAULT_EQUIPPED_SKILLS,
    MAX_EQUIPPED_SKILLS,
    SKILL_BY_ID,
    SKILL_IDS,
    SKILL_NAMES,
)

CAPACITY = 2
TURN_SECONDS = 15
STALE_SECONDS = 30
WIN_POINTS = 2000

BASE_HP = 500
BASE_ATK = 80
BASE_DEF = 80
BASE_SPA = 100
BASE_SPD = 90
BASE_SPE = 100
BASE_STATS = {
    "atk": BASE_ATK,
    "def": BASE_DEF,
    "spa": BASE_SPA,
    "spd": BASE_SPD,
    "spe": BASE_SPE,
}
STAT_KEYS = ("atk", "def", "spa", "spd", "spe")
MAX_STAGE = 6
STAGE_STEP = 0.20
CRIT_CHANCE = 0.10
CRIT_MULTIPLIER = 1.8
REGEN_HEAL = 30
DOT_DAMAGE = 50

DEFAULT_SKILLS = tuple(DEFAULT_EQUIPPED_SKILLS)


def _round_half_up(value):
    return int(math.floor(value + 0.5))


def effective_stat(key, stage):
    """按能力等级计算实际属性值：每级按初始值增减 20%，最多 ±6 级。"""
    stage = max(-MAX_STAGE, min(MAX_STAGE, int(stage)))
    value = _round_half_up(BASE_STATS[key] * (1.0 + STAGE_STEP * stage))
    return max(1, value)


def _stage_text(stage):
    if stage > 0:
        return "+{}".format(stage)
    return str(stage)


def _base_stats(skills):
    return {
        "hp": BASE_HP,
        "maxHp": BASE_HP,
        "stages": {key: 0 for key in STAT_KEYS},
        "effects": {
            "critFromRound": None,
            "critUntilRound": None,
            "specialHalfTurns": 0,
            "physicalHalfTurns": 0,
            "regenTurns": 0,
            "dotTurns": 0,
        },
        "pp": {skill_id: SKILL_BY_ID[skill_id]["pp"] for skill_id in skills},
    }


class MarketEngine:
    def __init__(self, award_points=None, rng=None, skills_for=None, record_result=None):
        self._award_points = award_points
        self._rng = rng or random.SystemRandom()
        # skills_for(username) -> 该玩家在技能库中携带的技能 id 列表
        self._skills_for = skills_for
        # record_result(winner, loser) -> 记录农贸市场胜负场数
        self._record_result = record_result
        self._lock = threading.RLock()
        self._players = []   # [{"username", "ready", "lastSeen"}]
        self._match = None   # 当前对局（battle / finished）或 None

    # ============================================================
    # 对外操作（全部线程安全）
    # ============================================================
    def state(self, username, now):
        """轮询/心跳：刷新调用者活跃时间并返回快照。"""
        with self._lock:
            player = self._find_player(username)
            if player is not None:
                player["lastSeen"] = now
            return self._snapshot(username, now)

    def enter(self, username, now):
        with self._lock:
            self._housekeeping(now)
            player = self._find_player(username)
            if player is not None:
                player["lastSeen"] = now
            else:
                if len(self._players) >= CAPACITY:
                    raise ApiError(409, "MARKET_FULL", "人满了，你只能看着")
                if self._match is not None:
                    self._match = None
                    for other in self._players:
                        other["ready"] = False
                self._players.append({"username": username, "ready": False, "lastSeen": now})
            return self._snapshot(username, now)

    def leave(self, username, now):
        with self._lock:
            self._housekeeping(now)
            player = self._find_player(username)
            if player is not None:
                self._players.remove(player)
                match = self._match
                if match is not None:
                    if match["phase"] == "battle":
                        if self._players:
                            self._finish_match(match, self._players[0]["username"], "对手离开了农贸市场，自动判胜", now)
                        else:
                            self._match = None
                    elif match["phase"] == "finished":
                        self._match = None
                        for other in self._players:
                            other["ready"] = False
                if not self._players:
                    self._match = None
            return self._snapshot(username, now)

    def set_ready(self, username, ready, now):
        with self._lock:
            self._housekeeping(now)
            player = self._find_player(username)
            if player is None:
                raise ApiError(409, "NOT_IN_MARKET", "请先进入农贸市场")
            player["lastSeen"] = now
            match = self._match
            if match is not None:
                if match["phase"] == "battle":
                    raise ApiError(409, "BATTLE_IN_PROGRESS", "对战中不能更改准备状态")
                if match["phase"] == "finished":
                    self._match = None
                    for other in self._players:
                        other["ready"] = False
            player["ready"] = bool(ready)
            if len(self._players) == CAPACITY and all(p["ready"] for p in self._players) and self._match is None:
                self._start_match(self._players[0]["username"], self._players[1]["username"], now)
            return self._snapshot(username, now)

    def act(self, username, skill, now):
        with self._lock:
            self._housekeeping(now)
            player = self._find_player(username)
            if player is None:
                raise ApiError(409, "NOT_IN_MARKET", "你已不在农贸市场")
            player["lastSeen"] = now
            match = self._match
            if match is None or match["phase"] != "battle":
                raise ApiError(409, "NO_BATTLE", "当前没有进行中的对局")
            if match["turn"] != username:
                raise ApiError(409, "NOT_YOUR_TURN", "还没轮到你出手（超时会自动随机使用技能）")
            if skill not in SKILL_IDS:
                raise ApiError(400, "INVALID_SKILL", "技能不存在")
            equipped = match.get("skills", {}).get(username) or list(DEFAULT_SKILLS)
            if skill not in equipped:
                raise ApiError(409, "SKILL_NOT_EQUIPPED", "你没有携带这个技能，请先在技能库中携带")
            state = match["stats"][username]
            if state["pp"].get(skill, 0) <= 0:
                raise ApiError(409, "NO_PP", "【{}】的使用次数已用完".format(SKILL_NAMES[skill]))
            self._apply_skill(match, username, skill, now, auto=False)
            return self._snapshot(username, now)

    # ============================================================
    # 内部状态机（调用方必须持有 self._lock）
    # ============================================================
    def _find_player(self, username):
        for player in self._players:
            if player["username"] == username:
                return player
        return None

    def _player_skills(self, username):
        """读取玩家携带的技能（限制在技能目录与携带上限内），异常时回退默认技能。"""
        raw = None
        if self._skills_for is not None:
            try:
                raw = self._skills_for(username)
            except Exception:
                traceback.print_exc()
                raw = None
        result = []
        if isinstance(raw, (list, tuple)):
            for skill_id in raw:
                if isinstance(skill_id, str) and skill_id in SKILL_IDS and skill_id not in result:
                    result.append(skill_id)
                    if len(result) >= MAX_EQUIPPED_SKILLS:
                        break
        if not result:
            result = list(DEFAULT_SKILLS)
        return result

    @staticmethod
    def _log(match, text, kind="system"):
        match["logSeq"] = match.get("logSeq", 0) + 1
        match["log"].append({"id": match["logSeq"], "text": text, "kind": kind})
        if len(match["log"]) > 80:
            del match["log"][:-80]

    def _finish_match(self, match, winner, reason, now):
        if match.get("phase") != "battle":
            return
        match["phase"] = "finished"
        match["winner"] = winner
        match["reason"] = reason
        match["turn"] = None
        match["turnStartedAt"] = None
        match["endedAt"] = now
        awarded = False
        if winner and self._award_points is not None:
            try:
                awarded = self._award_points(winner, WIN_POINTS) is not None
            except Exception:
                traceback.print_exc()
                awarded = False
        match["awarded"] = awarded
        if winner and self._record_result is not None:
            loser = next((name for name in match.get("order", []) if name != winner), None)
            try:
                self._record_result(winner, loser)
            except Exception:
                traceback.print_exc()
        if winner and awarded:
            self._log(match, "{} 获胜，获得 {} 积分！（{}）".format(winner, WIN_POINTS, reason), "finish")
        elif winner:
            self._log(match, "{} 获胜！（{}）".format(winner, reason), "finish")

    def _first_actor(self, match):
        """速度高者先出手；速度相同按 order 顺序决定。"""
        p1, p2 = match["order"]
        spe1 = effective_stat("spe", match["stats"][p1]["stages"]["spe"])
        spe2 = effective_stat("spe", match["stats"][p2]["stages"]["spe"])
        return p1 if spe1 >= spe2 else p2

    def _is_crit_guaranteed(self, match, name):
        effects = match["stats"][name]["effects"]
        start = effects.get("critFromRound")
        until = effects.get("critUntilRound")
        return start is not None and until is not None and start <= match["round"] <= until

    def _change_stage(self, match, name, stat_key, delta):
        state = match["stats"][name]
        old = state["stages"][stat_key]
        new = max(-MAX_STAGE, min(MAX_STAGE, old + delta))
        state["stages"][stat_key] = new
        return new - old

    def _heal(self, match, name, amount, label):
        if amount <= 0:
            return 0
        state = match["stats"][name]
        before = state["hp"]
        state["hp"] = min(state["maxHp"], before + amount)
        healed = state["hp"] - before
        if healed > 0:
            self._log(
                match,
                "{} 的【{}】效果回复了 {} 点体力（当前 {}/{}）！".format(
                    name, label, healed, state["hp"], state["maxHp"]
                ),
                "heal",
            )
        return healed

    def _start_match(self, p1, p2, now):
        skills = {p1: self._player_skills(p1), p2: self._player_skills(p2)}
        match = {
            "phase": "battle",
            "order": [p1, p2],
            "round": 1,
            "acted": [],
            "turn": None,
            "turnStartedAt": now,
            "stats": {p1: _base_stats(skills[p1]), p2: _base_stats(skills[p2])},
            "skills": skills,
            "winner": None,
            "reason": "",
            "awarded": False,
            "logSeq": 0,
            "log": [],
        }
        first = self._first_actor(match)
        match["turn"] = first
        self._match = match
        for player in self._players:
            player["ready"] = False
        self._log(
            match,
            "对战开始！{} 速度更快，先手出手！双方体力 {}、攻击 {}、防御 {}、特攻 {}、特防 {}、速度 {}。".format(
                first, BASE_HP, BASE_ATK, BASE_DEF, BASE_SPA, BASE_SPD, BASE_SPE
            ),
            "system",
        )
        return match

    def _apply_skill(self, match, actor_name, skill, now, auto=False):
        if skill not in SKILL_IDS:
            raise ApiError(400, "INVALID_SKILL", "技能不存在")
        definition = SKILL_BY_ID[skill]
        order = match["order"]
        target_name = order[1] if order[0] == actor_name else order[0]
        actor = match["stats"][actor_name]
        target = match["stats"][target_name]

        if auto:
            self._log(
                match,
                "⏰ {} 15 秒内没有选择技能，自动随机释放【{}】".format(actor_name, SKILL_NAMES[skill]),
                "system",
            )

        actor["pp"][skill] = max(0, actor["pp"].get(skill, 0) - 1)
        category = definition["type"]

        if category in ("physical", "special"):
            is_physical = category == "physical"
            atk_key = "atk" if is_physical else "spa"
            def_key = "def" if is_physical else "spd"
            atk_value = effective_stat(atk_key, actor["stages"][atk_key])
            def_value = effective_stat(def_key, target["stages"][def_key])
            damage = max(0, _round_half_up(definition["power"] * atk_value - def_value))

            guaranteed_crit = self._is_crit_guaranteed(match, actor_name)
            crit = guaranteed_crit
            if not crit and self._rng.random() < CRIT_CHANCE:
                crit = True
            if crit:
                damage = _round_half_up(damage * CRIT_MULTIPLIER)

            special_halved = category == "special" and target["effects"]["specialHalfTurns"] > 0
            physical_halved = category == "physical" and target["effects"]["physicalHalfTurns"] > 0
            if special_halved or physical_halved:
                damage = _round_half_up(damage * 0.5)
            damage = max(0, damage)

            target["hp"] = max(0, target["hp"] - damage)
            text = "{} 使用【{}】，对 {} 造成 {} 点伤害".format(
                actor_name, definition["name"], target_name, damage
            )
            if crit:
                text += "（致命一击 ×1.8）"
            if special_halved:
                text += "（特攻伤害减半）"
            elif physical_halved:
                text += "（物理伤害减半）"
            text += "！"
            self._log(match, text, "attack")

            # 造成伤害后的回复类效果
            if skill == "mo_hei":
                self._heal(match, actor_name, damage // 2, definition["name"])
            elif skill == "guai_dan_ke_ke_qiu":
                self._heal(match, actor_name, damage // 8, definition["name"])

            if target["hp"] <= 0:
                self._finish_match(match, actor_name, "击败了对手", now)
                return

            # 附带概率/持续效果
            if skill == "pao_bu":
                if self._rng.random() < 0.15:
                    changed = self._change_stage(match, target_name, "spa", -1)
                    if changed:
                        self._log(
                            match,
                            "{} 的【跑步】使 {} 的特攻等级 {}（当前 {}）！".format(
                                actor_name, target_name, _stage_text(changed), _stage_text(target["stages"]["spa"])
                            ),
                            "status",
                        )
            elif skill == "jian_mao":
                if self._rng.random() < 0.10:
                    changed = self._change_stage(match, target_name, "def", -1)
                    if changed:
                        self._log(
                            match,
                            "{} 的【捡毛】使 {} 的防御等级 {}（当前 {}）！".format(
                                actor_name, target_name, _stage_text(changed), _stage_text(target["stages"]["def"])
                            ),
                            "status",
                        )
            elif skill == "chuan_xi":
                actor["effects"]["regenTurns"] = max(actor["effects"]["regenTurns"], 3)
                self._log(
                    match,
                    "{} 使用【喘息】，3 回合内每回合回复 {} 点固定体力值！".format(actor_name, REGEN_HEAL),
                    "effect",
                )
            elif skill == "ni_feng_niao":
                actor["effects"]["dotTurns"] = max(actor["effects"]["dotTurns"], 3)
                self._log(
                    match,
                    "{} 使用【逆风尿】，3 回合内每回合额外减少 {} 的 {} 点体力！".format(
                        actor_name, target_name, DOT_DAMAGE
                    ),
                    "effect",
                )
        else:
            # 属性技能
            if skill == "po_jie":
                self._change_stage(match, target_name, "def", -1)
                self._change_stage(match, target_name, "spd", -1)
                self._log(
                    match,
                    "{} 使用【破解】，{} 的防御、特防等级下降！（防御 {}，特防 {}）".format(
                        actor_name,
                        target_name,
                        _stage_text(target["stages"]["def"]),
                        _stage_text(target["stages"]["spd"]),
                    ),
                    "status",
                )
            elif skill == "bu_shui_la":
                self._change_stage(match, actor_name, "def", 1)
                self._change_stage(match, actor_name, "spd", 1)
                self._log(
                    match,
                    "{} 使用【补水啦】，自身防御、特防等级提升！（防御 {}，特防 {}）".format(
                        actor_name,
                        _stage_text(actor["stages"]["def"]),
                        _stage_text(actor["stages"]["spd"]),
                    ),
                    "status",
                )
            elif skill == "ji_ta_tan_chang":
                self._change_stage(match, actor_name, "def", 2)
                self._change_stage(match, actor_name, "spd", 2)
                self._change_stage(match, actor_name, "spe", 2)
                self._log(
                    match,
                    "{} 使用【吉他弹唱】，自身防御、特防、速度等级提升！（防御 {}，特防 {}，速度 {}）".format(
                        actor_name,
                        _stage_text(actor["stages"]["def"]),
                        _stage_text(actor["stages"]["spd"]),
                        _stage_text(actor["stages"]["spe"]),
                    ),
                    "status",
                )
            elif skill == "ca_han":
                actor["effects"]["critFromRound"] = match["round"] + 1
                actor["effects"]["critUntilRound"] = match["round"] + 2
                self._log(
                    match,
                    "{} 使用【擦汗】，接下来的 2 回合内每次直接攻击必定致命一击！".format(actor_name),
                    "status",
                )
            elif skill == "tian_yuan_cui_ji_bao":
                actor["effects"]["specialHalfTurns"] = max(actor["effects"]["specialHalfTurns"], 5)
                self._log(
                    match,
                    "{} 使用【{}】，5 回合内自身受到的特殊攻击伤害减半！".format(
                        actor_name, definition["name"]
                    ),
                    "status",
                )
            elif skill == "xiao_niu":
                actor["effects"]["physicalHalfTurns"] = max(actor["effects"]["physicalHalfTurns"], 5)
                self._log(
                    match,
                    "{} 使用【{}】，5 回合内自身受到的物理攻击伤害减半！".format(actor_name, definition["name"]),
                    "status",
                )
            else:
                self._log(match, "{} 使用【{}】".format(actor_name, definition["name"]), "status")

        self._advance_turn(match, actor_name, now)

    def _advance_turn(self, match, actor_name, now):
        if match.get("phase") != "battle":
            return
        if actor_name not in match["acted"]:
            match["acted"].append(actor_name)
        if len(match["acted"]) >= len(match["order"]):
            self._end_round(match, now)
            if match.get("phase") != "battle":
                return
            match["round"] += 1
            match["acted"] = []
            match["turn"] = self._first_actor(match)
            match["turnStartedAt"] = now
            return
        other = match["order"][1] if match["order"][0] == actor_name else match["order"][0]
        match["turn"] = other
        match["turnStartedAt"] = now

    def _end_round(self, match, now):
        """回合结束：结算持续伤害与回复，并递减持续效果回合数。"""
        order = match["order"]

        # 逆风尿：每回合额外减少对方 50 点固定体力值
        for name in order:
            state = match["stats"][name]
            effects = state["effects"]
            if state["hp"] > 0 and effects.get("dotTurns", 0) > 0:
                other = order[1] if order[0] == name else order[0]
                target = match["stats"][other]
                if target["hp"] > 0:
                    target["hp"] = max(0, target["hp"] - DOT_DAMAGE)
                    self._log(
                        match,
                        "{} 的【逆风尿】效果使 {} 额外减少 {} 点体力（剩余 {}/{}）！".format(
                            name, other, DOT_DAMAGE, target["hp"], target["maxHp"]
                        ),
                        "effect",
                    )
                    if target["hp"] <= 0:
                        self._finish_match(match, name, "【逆风尿】的持续伤害击败了对手", now)
                        return

        for name in order:
            effects = match["stats"][name]["effects"]
            if effects.get("dotTurns", 0) > 0:
                effects["dotTurns"] -= 1

        # 喘息：每回合回复 30 点固定体力值
        for name in order:
            state = match["stats"][name]
            effects = state["effects"]
            if state["hp"] > 0 and effects.get("regenTurns", 0) > 0:
                before = state["hp"]
                state["hp"] = min(state["maxHp"], state["hp"] + REGEN_HEAL)
                healed = state["hp"] - before
                if healed > 0:
                    self._log(
                        match,
                        "{} 的【喘息】效果回复了 {} 点体力（当前 {}/{}）！".format(
                            name, healed, state["hp"], state["maxHp"]
                        ),
                        "heal",
                    )
                effects["regenTurns"] -= 1

        # 田园脆鸡堡（特攻伤害减半）/ 小牛（物理伤害减半）回合数
        for name in order:
            effects = match["stats"][name]["effects"]
            if effects.get("specialHalfTurns", 0) > 0:
                effects["specialHalfTurns"] -= 1
            if effects.get("physicalHalfTurns", 0) > 0:
                effects["physicalHalfTurns"] -= 1

    def _housekeeping(self, now):
        """清理超时掉线玩家，并处理 15 秒超时自动随机技能。"""
        stale_names = {p["username"] for p in self._players if now - p["lastSeen"] > STALE_SECONDS}
        if stale_names:
            if len(stale_names) >= len(self._players):
                self._players = []
                self._match = None
            else:
                staying = [p for p in self._players if p["username"] not in stale_names]
                self._players = staying
                match = self._match
                if match is not None:
                    if match["phase"] == "battle":
                        self._finish_match(match, staying[0]["username"], "对手掉线，自动判胜", now)
                    elif match["phase"] == "finished":
                        self._match = None
                        for player in staying:
                            player["ready"] = False

        if self._match is not None and not self._players:
            self._match = None

        match = self._match
        if match is None or match["phase"] != "battle":
            return
        if not match.get("turnStartedAt"):
            match["turnStartedAt"] = now
            return
        if now - match["turnStartedAt"] >= TURN_SECONDS:
            actor = match.get("turn")
            active_names = [p["username"] for p in self._players]
            if actor in match["stats"] and actor in active_names:
                state = match["stats"][actor]
                choices = [
                    skill_id
                    for skill_id in (match.get("skills", {}).get(actor) or DEFAULT_SKILLS)
                    if state["pp"].get(skill_id, 0) > 0
                ]
                if choices:
                    skill = self._rng.choice(choices)
                    self._apply_skill(match, actor, skill, now, auto=True)
                else:
                    self._log(match, "⏰ {} 已没有可用技能，跳过本回合".format(actor), "system")
                    self._advance_turn(match, actor, now)
            else:
                self._match = None

    def _snapshot(self, username, now):
        self._housekeeping(now)
        in_market = any(p["username"] == username for p in self._players)
        match = self._match
        match_view = None
        phase = "waiting"
        if match is not None:
            phase = match["phase"]
            time_left = 0.0
            if match["phase"] == "battle" and match.get("turnStartedAt"):
                time_left = max(0.0, min(float(TURN_SECONDS), TURN_SECONDS - (now - match["turnStartedAt"])))
            stats_view = {}
            for name, state in match["stats"].items():
                stages = state["stages"]
                effects = state["effects"]
                stats_view[name] = {
                    "hp": state["hp"],
                    "maxHp": state["maxHp"],
                    "atk": effective_stat("atk", stages["atk"]),
                    "def": effective_stat("def", stages["def"]),
                    "spa": effective_stat("spa", stages["spa"]),
                    "spd": effective_stat("spd", stages["spd"]),
                    "spe": effective_stat("spe", stages["spe"]),
                    "stages": dict(stages),
                    "pp": dict(state["pp"]),
                    "effects": {
                        "guaranteedCrit": self._is_crit_guaranteed(match, name),
                        "specialHalfTurns": effects["specialHalfTurns"],
                        "physicalHalfTurns": effects["physicalHalfTurns"],
                        "regenTurns": effects["regenTurns"],
                        "dotTurns": effects["dotTurns"],
                    },
                    "alive": state["hp"] > 0,
                }
            match_view = {
                "phase": match["phase"],
                "order": list(match["order"]),
                "round": match["round"],
                "turn": match["turn"],
                "turnSeconds": TURN_SECONDS,
                "turnTimeLeft": round(time_left, 2),
                "winner": match["winner"],
                "reason": match["reason"],
                "reward": WIN_POINTS,
                "awarded": bool(match.get("awarded")),
                "stats": stats_view,
                "skills": {
                    name: list(match.get("skills", {}).get(name, DEFAULT_SKILLS))
                    for name in match["order"]
                },
                "log": [dict(item) for item in match["log"][-40:]],
            }
        return {
            "inMarket": in_market,
            "market": {
                "capacity": CAPACITY,
                "count": len(self._players),
                "isFull": len(self._players) >= CAPACITY,
                "canEnter": (not in_market) and len(self._players) < CAPACITY,
                "players": [{"username": p["username"], "ready": bool(p["ready"])} for p in self._players],
                "phase": phase,
                "match": match_view,
            },
        }
