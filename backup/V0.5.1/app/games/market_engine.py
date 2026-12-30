"""八圣农贸市场大战 —— 纯规则状态机（不依赖 HTTP / 数据库 / 全局状态）。

全局只创建一个 MarketEngine 实例，对应"全服同时仅一场对局"。
依赖通过构造函数注入：
  award_points(username, amount) -> int | None   胜者加分回调（由 AdminStore.award_points 提供）
  rng                                            随机源（默认 SystemRandom，测试可传固定 RNG）
  skills_for(username) -> list[str]              玩家携带技能读取回调（默认回退初始技能）
  record_result(winner, loser)                   对局结果记录回调（用于农贸市场排行榜）
  title_for(username) -> dict | None             玩家当前装配称号读取回调（用于房间/对战展示）
  reward_guard(winner, loser, now) -> bool       胜利奖励风控回调（返回 False 时本局不结算奖励）

v0.2.3 战斗规则：
  - 六项属性：体力、攻击、防御、特攻、特防、速度
  - 固定属性：攻击 80、防御 80、特攻 100、特防 90、速度 100；
    体力按囧哥等级 1–4 级分别为 150 / 200 / 300 / 500（等级只改变体力）
  - 物理伤害 = 威力系数 × 攻击 − 对方防御；特殊伤害 = 威力系数 × 特攻 − 对方特防
  - 能力等级每 ±1 级按初始值的 20% 增减，最多 ±6 级
  - 致命一击概率 10%，伤害 ×1.8（擦汗可使接下来 2 回合直接攻击必定致命一击）
  - 速度高者每回合先出手
  - 每个技能有独立使用次数（PP）
  - v0.2.5：每名玩家从统领C16的囧哥队伍中选首发出战，对战中可以主动切换囧哥
  - v0.3.0：每只囧哥有独立等级（1–4 级），等级只改变体力上限
    （1级 150、2级 200、3级 300、4级 500），其余五项属性不变
    （消耗本回合行动）；当前囧哥倒下时自动被动切换（不消耗回合）；
    系别克制时伤害 ×1.4（水克火、火克草、草克水，可可系克制其他所有系）

时间由调用方传入 now（秒），方便编写确定性单元测试。
"""

import math
import random
import threading
import traceback

from ..errors import ApiError
from ..items import ITEM_CATALOG, restore_active_pet_pp
from ..pets import (
    COUNTER_MULTIPLIER,
    PET_LEVEL_HP,
    PET_LEVEL_MAX,
    PET_LEVEL_MIN,
    element_counters,
    pet_level_hp,
)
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
WIN_POINTS = 10000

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


def _fresh_effects():
    return {
        "critFromRound": None,
        "critUntilRound": None,
        "specialHalfTurns": 0,
        "physicalHalfTurns": 0,
        "regenTurns": 0,
        "dotTurns": 0,
        "buffBlockFromRound": None,
        "buffBlockUntilRound": None,
    }


def _base_stats(skills, max_hp=BASE_HP):
    return {
        "hp": max_hp,
        "maxHp": max_hp,
        "stages": {key: 0 for key in STAT_KEYS},
        "effects": _fresh_effects(),
        "pp": {skill_id: SKILL_BY_ID[skill_id]["pp"] for skill_id in skills},
    }


class MarketEngine:
    def __init__(self, award_points=None, rng=None, skills_for=None, record_result=None, pets_for=None,
                 title_for=None, reward_guard=None, consume_item=None):
        self._award_points = award_points
        self._reward_guard = reward_guard
        self._rng = rng or random.SystemRandom()
        # skills_for(username) -> 旧版单宠模式的技能列表（未提供 pets_for 时使用）
        self._skills_for = skills_for
        # pets_for(username) -> 统领C16 的囧哥队伍列表（含 id / element / skills）
        self._pets_for = pets_for
        # record_result(winner, loser) -> 记录农贸市场胜负场数
        self._record_result = record_result
        # title_for(username) -> 玩家当前装配称号公开信息（无称号返回 None）
        self._title_for = title_for
        # consume_item(username, item_id) 原子扣除玩家道具库存（数量不足时抛出 ApiError）
        self._consume_item = consume_item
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
            if ready and not self._player_team(username):
                raise ApiError(409, "NO_PETS", "统领C16里没有可出战的囧哥，请先从隆昌厂房带进背包")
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
            awaiting = match.get("awaitingSwitch") or []
            if username in awaiting:
                raise ApiError(409, "SWITCH_REQUIRED", "当前囧哥已经倒下，请先选择下一只囧哥登场")
            if awaiting:
                raise ApiError(409, "SWITCH_REQUIRED", "等待对手选择下一只囧哥登场")
            if match["turn"] != username:
                raise ApiError(409, "NOT_YOUR_TURN", "还没轮到你出手（超时会自动随机使用技能）")
            if skill not in SKILL_IDS:
                raise ApiError(400, "INVALID_SKILL", "技能不存在")
            equipped = match.get("skills", {}).get(username) or list(DEFAULT_SKILLS)
            if skill not in equipped:
                raise ApiError(409, "SKILL_NOT_EQUIPPED", "这只囧哥没有携带这个技能，请在统领C16中调整携带技能")
            state = match["stats"][username]
            if state["pp"].get(skill, 0) <= 0:
                raise ApiError(409, "NO_PP", "【{}】的使用次数已用完".format(SKILL_NAMES[skill]))
            self._apply_skill(match, username, skill, now, auto=False)
            return self._snapshot(username, now)

    def use_item(self, username, item_id, now):
        """使用道具：回复场上囧哥所有技能 PP，消耗本回合行动（随后轮到对手）。"""
        with self._lock:
            self._housekeeping(now)
            player = self._find_player(username)
            if player is None:
                raise ApiError(409, "NOT_IN_MARKET", "你已不在农贸市场")
            player["lastSeen"] = now
            match = self._match
            if match is None or match["phase"] != "battle":
                raise ApiError(409, "NO_BATTLE", "当前没有进行中的对局")
            awaiting = match.get("awaitingSwitch") or []
            if username in awaiting:
                raise ApiError(409, "SWITCH_REQUIRED", "当前囧哥已经倒下，请先选择下一只囧哥登场")
            if awaiting:
                raise ApiError(409, "SWITCH_REQUIRED", "等待对手选择下一只囧哥登场")
            if match["turn"] != username:
                raise ApiError(409, "NOT_YOUR_TURN", "还没轮到你出手（超时会自动随机使用技能）")
            if not isinstance(item_id, str) or item_id not in ITEM_CATALOG:
                raise ApiError(400, "INVALID_ITEM", "道具不存在")
            definition = ITEM_CATALOG[item_id]
            if definition["usage"] != "battle":
                raise ApiError(403, "ITEM_STAGE_ONLY", "该道具不能在农贸市场使用")
            state = match["stats"][username]
            equipped = match.get("skills", {}).get(username) or list(DEFAULT_SKILLS)
            new_pp, restored = restore_active_pet_pp(
                state["pp"], equipped, definition["ppRestore"]
            )
            if restored <= 0:
                raise ApiError(409, "PP_FULL", "场上囧哥所有技能的 PP 已经满了")
            if self._consume_item is not None:
                self._consume_item(username, item_id)
            state["pp"] = new_pp
            log_start = len(match["log"])
            pet_name = state.get("petName") or "囧哥"
            self._log(
                match,
                "🧪 {} 对【{}】使用了【{}】，所有技能回复了 {} 点 PP（消耗本回合行动）".format(
                    username, pet_name, definition["name"], restored
                ),
                "item",
            )
            self._advance_turn(match, username, now)
            self._record_animation(
                match, username, "item", item_id, definition["name"], log_start,
                {"itemId": item_id, "restoredPp": restored},
            )
            return self._snapshot(username, now)

    def switch_pet(self, username, pet_id, now):
        """主动切换当前出战的囧哥：消耗本回合行动，随后轮到对手。"""
        with self._lock:
            self._housekeeping(now)
            player = self._find_player(username)
            if player is None:
                raise ApiError(409, "NOT_IN_MARKET", "你已不在农贸市场")
            player["lastSeen"] = now
            match = self._match
            if match is None or match["phase"] != "battle":
                raise ApiError(409, "NO_BATTLE", "当前没有进行中的对局")
            awaiting = match.get("awaitingSwitch") or []
            is_awaiting = username in awaiting
            if match["turn"] != username and not is_awaiting:
                raise ApiError(409, "NOT_YOUR_TURN", "还没轮到你出手，不能切换囧哥")
            if not isinstance(pet_id, str) or not pet_id:
                raise ApiError(400, "INVALID_PET", "请选择要切换的囧哥")
            team = match.get("teams", {}).get(username) or []
            target = next((pet for pet in team if pet["id"] == pet_id), None)
            if target is None:
                raise ApiError(409, "PET_NOT_IN_TEAM", "这只囧哥不在你的出战队伍中")
            active_id = match["activePet"][username]
            if active_id == pet_id:
                if is_awaiting:
                    raise ApiError(409, "PET_FAINTED", "当前囧哥已经倒下，请选择其他存活的囧哥")
                raise ApiError(409, "PET_ALREADY_ACTIVE", "这只囧哥已经在场上")
            state = match["petStates"][username][pet_id]
            if state["hp"] <= 0:
                raise ApiError(409, "PET_FAINTED", "这只囧哥已经倒下了，无法切换")
            if is_awaiting:
                return self._complete_awaiting_switch(match, username, target, now)
            old_desc = next((pet for pet in team if pet["id"] == active_id), None)
            self._switch_active(match, username, pet_id)
            old_name = old_desc["name"] if old_desc else active_id
            log_start = len(match["log"])
            self._log(
                match,
                "🔄 {} 主动切换囧哥：【{}】→【{}】（消耗本回合行动）".format(
                    username, old_name, target["name"]
                ),
                "switch",
            )
            self._advance_turn(match, username, now)
            self._record_animation(
                match, username, "switch", "", "切换囧哥", log_start,
                {"petId": pet_id, "petName": target["name"], "fromPetName": old_name},
            )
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
        """旧版单宠模式：读取玩家携带的技能（限制在技能目录与携带上限内），异常时回退默认技能。"""
        raw = None
        if self._skills_for is not None:
            try:
                raw = self._skills_for(username)
            except Exception:
                traceback.print_exc()
                raw = None
        return self._normalize_skills(raw)

    @staticmethod
    def _normalize_skills(raw):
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

    def _player_team(self, username):
        """读取玩家的出战队伍。

        未注入 pets_for 时退化为单只无系别囧哥（兼容旧版账号技能与旧测试，按 4 级 500 体力）；
        注入 pets_for 时读取统领C16背包中的囧哥队伍，每只囧哥使用自己的携带技能与等级体力。
        """
        if self._pets_for is None:
            return [{
                "id": "default",
                "name": "囧哥",
                "element": None,
                "level": PET_LEVEL_MAX,
                "maxHp": pet_level_hp(PET_LEVEL_MAX),
                "skills": self._player_skills(username),
                "assembled": True,
            }]
        raw = None
        try:
            raw = self._pets_for(username)
        except Exception:
            traceback.print_exc()
            raw = None
        team = []
        seen = set()
        if isinstance(raw, (list, tuple)):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                pet_id = item.get("id")
                if not isinstance(pet_id, str) or not pet_id or pet_id in seen:
                    continue
                seen.add(pet_id)
                element = item.get("element")
                if element not in ("water", "fire", "grass", "coco"):
                    element = None
                name = item.get("name")
                if not isinstance(name, str) or not name:
                    name = "囧哥"
                level = item.get("level")
                if isinstance(level, bool) or not isinstance(level, int) or level not in PET_LEVEL_HP:
                    level = PET_LEVEL_MIN
                team.append({
                    "id": pet_id,
                    "name": name,
                    "element": element,
                    "level": level,
                    "maxHp": pet_level_hp(level),
                    "skills": self._normalize_skills(item.get("skills")),
                    "assembled": bool(item.get("assembled")),
                })
                if len(team) >= 6:
                    break
        return team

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
        match["awaitingSwitch"] = []
        match["roundStartPending"] = False
        loser = next((name for name in match.get("order", []) if name != winner), None) if winner else None
        reward_allowed = True
        if winner and loser and self._reward_guard is not None:
            try:
                reward_allowed = bool(self._reward_guard(winner, loser, now))
            except Exception:
                traceback.print_exc()
                reward_allowed = True
        awarded = False
        if winner and reward_allowed and self._award_points is not None:
            try:
                awarded = self._award_points(winner, WIN_POINTS) is not None
            except Exception:
                traceback.print_exc()
                awarded = False
        match["awarded"] = awarded
        match["rewardBlocked"] = not reward_allowed
        if winner and reward_allowed and self._record_result is not None:
            try:
                self._record_result(winner, loser)
            except Exception:
                traceback.print_exc()
        if winner and awarded:
            self._log(match, "{} 获胜，获得 {} 积分！（{}）".format(winner, WIN_POINTS, reason), "finish")
        elif winner and not reward_allowed:
            self._log(match, "{} 获胜（同一对手短时间内奖励次数已达上限，本局不结算奖励）".format(winner), "finish")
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

    @staticmethod
    def _buff_block_turns(state, round_no):
        effects = state.get("effects") or {}
        start = effects.get("buffBlockFromRound")
        until = effects.get("buffBlockUntilRound")
        if start is None or until is None or round_no < start or round_no > until:
            return 0
        return until - round_no + 1

    def _change_stage(self, match, name, stat_key, delta):
        state = match["stats"][name]
        if delta > 0 and self._buff_block_turns(state, match["round"]) > 0:
            return 0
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

    @staticmethod
    def _pet_state(pet):
        max_hp = pet.get("maxHp")
        if isinstance(max_hp, bool) or not isinstance(max_hp, int) or max_hp <= 0:
            max_hp = pet_level_hp(pet.get("level"))
        state = _base_stats(pet["skills"], max_hp)
        state["level"] = pet.get("level", PET_LEVEL_MIN)
        return state

    @staticmethod
    def _clear_battle_effects(state):
        state["stages"] = {key: 0 for key in STAT_KEYS}
        state["effects"] = _fresh_effects()

    def _switch_active(self, match, username, pet_id):
        """把玩家的当前出战囧哥切换为 pet_id（PVP 状态中 PP/HP 保留，能力等级与持续效果重置）。"""
        old_id = match["activePet"][username]
        if old_id != pet_id:
            old_state = match["petStates"][username].get(old_id)
            if old_state is not None:
                self._clear_battle_effects(old_state)
        new_state = match["petStates"][username][pet_id]
        self._clear_battle_effects(new_state)
        match["activePet"][username] = pet_id
        match["stats"][username] = new_state
        match["skills"][username] = list(new_state["skills"])
        return new_state

    def _complete_awaiting_switch(self, match, username, target, now, auto=False):
        """玩家主动选择替补囧哥登场：不消耗本回合行动。"""
        active_id = match["activePet"][username]
        team = match.get("teams", {}).get(username) or []
        old_desc = next((pet for pet in team if pet["id"] == active_id), None)
        old_name = old_desc["name"] if old_desc else active_id
        self._switch_active(match, username, target["id"])
        awaiting = match.setdefault("awaitingSwitch", [])
        if username in awaiting:
            awaiting.remove(username)
        log_start = len(match["log"])
        if auto:
            self._log(
                match,
                "⏰ {} 超时未选择，自动选择【{}】登场！".format(username, target["name"]),
                "system",
            )
        else:
            self._log(
                match,
                "🔄 {} 选择【{}】登场！".format(username, target["name"]),
                "switch",
            )
        if awaiting:
            match["turn"] = awaiting[0]
            match["turnStartedAt"] = now
        elif match.get("roundStartPending"):
            match["roundStartPending"] = False
            match["turn"] = self._first_actor(match)
            match["turnStartedAt"] = now
        else:
            acted = match.get("acted") or []
            order = match.get("order") or [username]
            other = order[1] if order and order[0] == username else order[0]
            # 因反伤在自己回合倒下时，原使用者已行动过，替补登场后应轮到对手；
            # 对手尚未行动时会补完本回合剩余行动权。
            if username in acted and other not in acted:
                match["turn"] = other
            else:
                match["turn"] = username
            match["turnStartedAt"] = now
        self._record_animation(
            match, username, "switch", "", "选择囧哥登场", log_start,
            {
                "petId": target["id"],
                "petName": target["name"],
                "fromPetName": old_name,
                "afterFaint": True,
                "auto": bool(auto),
            },
        )
        return self._snapshot(username, now)

    def _handle_faint(self, match, player, attacker, now):
        """当前囧哥倒下：不自动换宠，等待玩家自己选择下一只存活囧哥。

        返回 True 表示还有存活囧哥、等待玩家选择替补；
        返回 False 表示没有存活囧哥，对局已结束。
        """
        active_id = match["activePet"][player]
        team = match.get("teams", {}).get(player) or []
        old_desc = next((pet for pet in team if pet["id"] == active_id), None)
        has_alive = any(
            pet["id"] != active_id and match["petStates"][player][pet["id"]]["hp"] > 0
            for pet in team
        )
        if not has_alive:
            reason = "击败了对手" if len(team) <= 1 else "击败了对手的全部囧哥"
            self._finish_match(match, attacker, reason, now)
            return False
        old_state = match["petStates"][player].get(active_id)
        if old_state is not None:
            self._clear_battle_effects(old_state)
        old_name = old_desc["name"] if old_desc else active_id
        self._log(
            match,
            "💀 {} 的【{}】倒下了！请选择下一只囧哥登场。".format(player, old_name),
            "switch",
        )
        awaiting = match.setdefault("awaitingSwitch", [])
        if player not in awaiting:
            awaiting.append(player)
        return True

    def _start_match(self, p1, p2, now):
        teams = {p1: self._player_team(p1), p2: self._player_team(p2)}
        if not teams[p1] or not teams[p2]:
            raise ApiError(409, "NO_PETS", "统领C16里没有可出战的囧哥，请先从隆昌厂房带进背包")
        pet_states = {}
        active_pet = {}
        stats = {}
        skills = {}
        for name in (p1, p2):
            states = {}
            for pet in teams[name]:
                state = self._pet_state(pet)
                state["petId"] = pet["id"]
                state["petName"] = pet["name"]
                state["element"] = pet["element"]
                state["skills"] = list(pet["skills"])
                states[pet["id"]] = state
            pet_states[name] = states
            lead = next((pet for pet in teams[name] if pet.get("assembled")), teams[name][0])
            active_pet[name] = lead["id"]
            stats[name] = states[lead["id"]]
            skills[name] = list(lead["skills"])
        match = {
            "phase": "battle",
            "order": [p1, p2],
            "round": 1,
            "acted": [],
            "turn": None,
            "turnStartedAt": now,
            "teams": teams,
            "petStates": pet_states,
            "activePet": active_pet,
            "stats": stats,
            "skills": skills,
            "winner": None,
            "reason": "",
            "awarded": False,
            "logSeq": 0,
            "log": [],
            "animSeq": 0,
            "animations": [],
            "awaitingSwitch": [],
            "roundStartPending": False,
        }
        first = self._first_actor(match)
        match["turn"] = first
        self._match = match
        for player in self._players:
            player["ready"] = False
        lead_info = []
        for name in (p1, p2):
            lead_pet = next(pet for pet in teams[name] if pet["id"] == active_pet[name])
            lead_info.append("{} 首发【{}】（{}级，体力 {}）".format(
                name, lead_pet["name"], lead_pet.get("level", PET_LEVEL_MIN),
                stats[name]["maxHp"],
            ))
        self._log(
            match,
            "对战开始！{}，{} 速度更快，先手出手！双方攻击 {}、防御 {}、特攻 {}、特防 {}、速度 {}。".format(
                "，".join(lead_info), first, BASE_ATK, BASE_DEF, BASE_SPA, BASE_SPD, BASE_SPE
            ),
            "system",
        )
        return match

    def _apply_skill(self, match, actor_name, skill, now, auto=False):
        if skill not in SKILL_IDS:
            raise ApiError(400, "INVALID_SKILL", "技能不存在")
        definition = SKILL_BY_ID[skill]
        log_start = len(match["log"])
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
            element_countered = element_counters(actor.get("element"), target.get("element"))
            if element_countered:
                damage = _round_half_up(damage * COUNTER_MULTIPLIER)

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
            if element_countered:
                text += "（系别克制 ×{}）".format(COUNTER_MULTIPLIER)
            if crit:
                text += "（致命一击 ×1.8）"
            if special_halved:
                text += "（特攻伤害减半）"
            elif physical_halved:
                text += "（物理伤害减半）"
            text += "！"
            self._log(match, text, "attack")

            # 周厂长是谁：对对方造成伤害的 1/4 反弹给自己
            if skill == "zhou_chang_zhang_shi_shui" and damage > 0:
                recoil = damage // 4
                if recoil > 0:
                    actor["hp"] = max(0, actor["hp"] - recoil)
                    self._log(
                        match,
                        "{} 的【{}】反伤 {} 点体力（剩余 {}/{}）！".format(
                            actor_name, definition["name"], recoil,
                            actor["hp"], actor["maxHp"]
                        ),
                        "effect",
                    )

            # 造成伤害后的回复类效果
            if skill == "mo_hei":
                self._heal(match, actor_name, damage // 2, definition["name"])
            elif skill == "guai_dan_ke_ke_qiu":
                self._heal(match, actor_name, damage // 8, definition["name"])

            target_dead = target["hp"] <= 0
            actor_dead = actor["hp"] <= 0
            if target_dead:
                target_continues = self._handle_faint(match, target_name, actor_name, now)
                if target_continues and actor_dead:
                    actor_continues = self._handle_faint(match, actor_name, target_name, now)
                    if actor_continues:
                        self._advance_turn(match, actor_name, now)
                elif target_continues:
                    # 对手仍有替补，本次技能不再对刚上场的替补囧哥追加效果
                    self._advance_turn(match, actor_name, now)
                self._record_animation(
                    match, actor_name, "skill", skill, definition["name"], log_start,
                    {"target": target_name, "auto": bool(auto)},
                )
                return
            if actor_dead:
                if self._handle_faint(match, actor_name, target_name, now):
                    self._advance_turn(match, actor_name, now)
                self._record_animation(
                    match, actor_name, "skill", skill, definition["name"], log_start,
                    {"target": target_name, "auto": bool(auto)},
                )
                return

            if skill == "pen_er_si_jiu_shi_guang":
                target["effects"]["buffBlockFromRound"] = match["round"]
                target["effects"]["buffBlockUntilRound"] = match["round"] + 2
                self._log(
                    match,
                    "{} 的【{}】使 {} 在接下来 3 回合内无法进一步提升能力等级！".format(
                        actor_name, definition["name"], target_name
                    ),
                    "effect",
                )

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
                deltas = [
                    self._change_stage(match, actor_name, "def", 1),
                    self._change_stage(match, actor_name, "spd", 1),
                ]
                if any(deltas):
                    self._log(
                        match,
                        "{} 使用【补水啦】，自身防御、特防等级提升！（防御 {}，特防 {}）".format(
                            actor_name,
                            _stage_text(actor["stages"]["def"]),
                            _stage_text(actor["stages"]["spd"]),
                        ),
                        "status",
                    )
                else:
                    self._log(
                        match,
                        "{} 使用【补水啦】，但{}无法进一步提升能力等级！".format(
                            actor_name, actor_name
                        ),
                        "status",
                    )
            elif skill == "ji_ta_tan_chang":
                deltas = [
                    self._change_stage(match, actor_name, "def", 2),
                    self._change_stage(match, actor_name, "spd", 2),
                    self._change_stage(match, actor_name, "spe", 2),
                ]
                if any(deltas):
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
                else:
                    self._log(
                        match,
                        "{} 使用【吉他弹唱】，但{}无法进一步提升能力等级！".format(
                            actor_name, actor_name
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
            elif skill == "jin_yan":
                for key in STAT_KEYS:
                    target["stages"][key] = 0
                self._log(
                    match,
                    "{} 使用【{}】，消除了 {} 的所有强化等级！".format(
                        actor_name, definition["name"], target_name
                    ),
                    "status",
                )
            elif skill == "bai_si_xian_jing":
                deltas = [
                    self._change_stage(match, actor_name, key, 1) for key in STAT_KEYS
                ]
                if any(deltas):
                    self._log(
                        match,
                        "{} 使用【{}】，自身攻击、特攻、防御、特防、速度等级各 +1！".format(
                            actor_name, definition["name"]
                        ),
                        "status",
                    )
                else:
                    self._log(
                        match,
                        "{} 使用【{}】，但{}无法进一步提升能力等级！".format(
                            actor_name, definition["name"], actor_name
                        ),
                        "status",
                    )
            elif skill == "jue_ming_shuang_si":
                if self._rng.random() < 0.01:
                    target["hp"] = 0
                    self._log(
                        match,
                        "{} 使用【{}】，触发 1% 概率秒杀，{} 倒下了！".format(
                            actor_name, definition["name"], target_name
                        ),
                        "attack",
                    )
                    if self._handle_faint(match, target_name, actor_name, now):
                        self._advance_turn(match, actor_name, now)
                    self._record_animation(
                        match, actor_name, "skill", skill, definition["name"], log_start,
                        {"target": target_name, "auto": bool(auto)},
                    )
                    return
                self._log(
                    match,
                    "{} 使用【{}】，但没有触发 1% 概率秒杀！".format(
                        actor_name, definition["name"]
                    ),
                    "status",
                )
            elif skill == "duan_le_lian_xi":
                missing = max(0, actor["maxHp"] - actor["hp"])
                healed = self._heal(match, actor_name, missing // 3, definition["name"])
                if healed <= 0:
                    self._log(
                        match,
                        "{} 使用【{}】，但已损失体力不足，没有回复体力！".format(
                            actor_name, definition["name"]
                        ),
                        "status",
                    )
            elif skill == "ma_le_ba_zi":
                changed = False
                for key in STAT_KEYS:
                    if actor["stages"][key] < 0:
                        actor["stages"][key] = 0
                        changed = True
                if changed:
                    self._log(
                        match,
                        "{} 使用【{}】，消除了自身所有属性负等级（不消除异常状态）！".format(
                            actor_name, definition["name"]
                        ),
                        "status",
                    )
                else:
                    self._log(
                        match,
                        "{} 使用【{}】，但自身没有属性负等级！".format(
                            actor_name, definition["name"]
                        ),
                        "status",
                    )
            else:
                self._log(match, "{} 使用【{}】".format(actor_name, definition["name"]), "status")

        self._advance_turn(match, actor_name, now)
        self._record_animation(
            match, actor_name, "skill", skill, definition["name"], log_start,
            {"target": target_name, "auto": bool(auto)},
        )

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
            awaiting = match.get("awaitingSwitch") or []
            if awaiting:
                # 等待倒下玩家选择替补后再决定下一回合先手
                match["roundStartPending"] = True
                match["turn"] = awaiting[0]
                match["turnStartedAt"] = now
                return
            match["turn"] = self._first_actor(match)
            match["turnStartedAt"] = now
            return
        other = match["order"][1] if match["order"][0] == actor_name else match["order"][0]
        match["turn"] = other
        match["turnStartedAt"] = now
        awaiting = match.get("awaitingSwitch") or []
        if awaiting and match["turn"] not in awaiting:
            match["turn"] = awaiting[0]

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
                        if not self._handle_faint(match, other, name, now):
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
            awaiting = match.get("awaitingSwitch") or []
            if actor in match["stats"] and actor in active_names:
                if awaiting:
                    if actor in awaiting:
                        team = match.get("teams", {}).get(actor) or []
                        next_desc = next(
                            (
                                pet for pet in team
                                if pet["id"] != match["activePet"].get(actor)
                                and match["petStates"][actor][pet["id"]]["hp"] > 0
                            ),
                            None,
                        )
                        if next_desc is not None:
                            self._complete_awaiting_switch(match, actor, next_desc, now, auto=True)
                    return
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
                    log_start = len(match["log"])
                    self._log(match, "⏰ {} 已没有可用技能，跳过本回合".format(actor), "system")
                    self._advance_turn(match, actor, now)
                    self._record_animation(
                        match, actor, "skip", "", "跳过行动", log_start
                    )
            else:
                self._match = None

    def _title_map(self, names):
        """批量读取玩家当前装配称号；读取失败时退化为无称号，不影响对局。"""
        result = {}
        for name in names:
            result[name] = None
            if self._title_for is None:
                continue
            try:
                value = self._title_for(name)
            except Exception:
                traceback.print_exc()
                value = None
            if isinstance(value, dict) and isinstance(value.get("id"), str):
                result[name] = dict(value)
        return result

    def _build_stats_view(self, match):
        stats_view = {}
        for name, state in match["stats"].items():
            stages = state["stages"]
            effects = state["effects"]
            stats_view[name] = {
                "hp": state["hp"],
                "maxHp": state["maxHp"],
                "level": state.get("level", PET_LEVEL_MIN),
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
                    "buffBlockTurns": self._buff_block_turns(state, match["round"]),
                },
                "alive": state["hp"] > 0,
                "petId": state.get("petId"),
                "petName": state.get("petName", "囧哥"),
                "element": state.get("element"),
                "skills": list(state.get("skills", [])),
            }
        return stats_view

    def _build_team_view(self, match):
        team_view = {}
        for name in match["order"]:
            active_id = match["activePet"].get(name)
            rows = []
            for pet in match.get("teams", {}).get(name, []):
                pet_state = match["petStates"][name][pet["id"]]
                rows.append({
                    "id": pet["id"],
                    "name": pet["name"],
                    "element": pet.get("element"),
                    "level": pet.get("level", PET_LEVEL_MIN),
                    "assembled": bool(pet.get("assembled")),
                    "active": pet["id"] == active_id,
                    "hp": pet_state["hp"],
                    "maxHp": pet_state["maxHp"],
                    "alive": pet_state["hp"] > 0,
                    "skills": list(pet.get("skills", [])),
                    "pp": dict(pet_state.get("pp", {})),
                })
            team_view[name] = rows
        return team_view

    def _animation_state(self, match):
        return {
            "phase": match["phase"],
            "order": list(match["order"]),
            "round": match["round"],
            "turn": match["turn"],
            "winner": match["winner"],
            "reason": match["reason"],
            "awaitingSwitch": list(match.get("awaitingSwitch") or []),
            "activePet": dict(match.get("activePet", {})),
            "stats": self._build_stats_view(match),
            "team": self._build_team_view(match),
            "skills": {
                name: list(match.get("skills", {}).get(name, DEFAULT_SKILLS))
                for name in match["order"]
            },
        }

    def _record_animation(self, match, actor, action, skill_id, skill_name, log_start,
                          extra=None):
        new_logs = [dict(item) for item in match["log"][log_start:]]
        match["animSeq"] = int(match.get("animSeq", 0)) + 1
        frame = {
            "seq": match["animSeq"],
            "actor": actor,
            "action": action,
            "skillId": skill_id or "",
            "skillName": skill_name or "",
            "logs": new_logs,
            "state": self._animation_state(match),
        }
        if isinstance(extra, dict):
            frame.update(extra)
        animations = match.setdefault("animations", [])
        animations.append(frame)
        if len(animations) > 16:
            del animations[:-16]
        return frame

    def _snapshot(self, username, now):
        self._housekeeping(now)
        in_market = any(p["username"] == username for p in self._players)
        match = self._match
        title_names = [p["username"] for p in self._players]
        if match is not None:
            for name in match.get("order", []):
                if name not in title_names:
                    title_names.append(name)
        title_map = self._title_map(title_names)
        match_view = None
        phase = "waiting"
        if match is not None:
            phase = match["phase"]
            time_left = 0.0
            if match["phase"] == "battle" and match.get("turnStartedAt"):
                time_left = max(0.0, min(float(TURN_SECONDS), TURN_SECONDS - (now - match["turnStartedAt"])))
            stats_view = self._build_stats_view(match)
            team_view = self._build_team_view(match)
            match_view = {
                "phase": match["phase"],
                "order": list(match["order"]),
                "titles": {name: title_map.get(name) for name in match["order"]},
                "round": match["round"],
                "turn": match["turn"],
                "turnSeconds": TURN_SECONDS,
                "turnTimeLeft": round(time_left, 2),
                "winner": match["winner"],
                "reason": match["reason"],
                "reward": WIN_POINTS,
                "awarded": bool(match.get("awarded")),
                "rewardBlocked": bool(match.get("rewardBlocked")),
                "awaitingSwitch": list(match.get("awaitingSwitch") or []),
                "activePet": dict(match.get("activePet", {})),
                "team": team_view,
                "stats": stats_view,
                "skills": {
                    name: list(match.get("skills", {}).get(name, DEFAULT_SKILLS))
                    for name in match["order"]
                },
                "log": [dict(item) for item in match["log"][-40:]],
                "animSeq": int(match.get("animSeq", 0)),
                "animations": [
                    dict(frame) for frame in match.get("animations", [])[-16:]
                ],
            }
        return {
            "inMarket": in_market,
            "market": {
                "capacity": CAPACITY,
                "count": len(self._players),
                "isFull": len(self._players) >= CAPACITY,
                "canEnter": (not in_market) and len(self._players) < CAPACITY,
                "players": [
                    {"username": p["username"], "ready": bool(p["ready"]), "title": title_map.get(p["username"])}
                    for p in self._players
                ],
                "phase": phase,
                "match": match_view,
            },
        }
