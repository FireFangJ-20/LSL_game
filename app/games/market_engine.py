"""八圣农贸市场大战 —— 纯规则状态机（不依赖 HTTP / 数据库 / 全局状态）。

全局只创建一个 MarketEngine 实例，对应"全服同时仅一场对局"。
依赖通过构造函数注入：
  award_points(username, amount) -> int | None   胜者加分回调（由 AdminStore.award_points 提供）
  rng                                            随机源（默认 SystemRandom，测试可传固定 RNG）

时间由调用方传入 now（秒），方便编写确定性单元测试。
"""

import math
import random
import threading
import time
import traceback

from ..errors import ApiError
from ..skills import DEFAULT_EQUIPPED_SKILLS, MAX_EQUIPPED_SKILLS, SKILL_IDS, SKILL_NAMES

CAPACITY = 2
TURN_SECONDS = 15
STALE_SECONDS = 30
WIN_POINTS = 2000
BASE_HP = 100
BASE_ATK = 40
BASE_DEF = 20
INSTANT_KILL_CHANCE = 0.05
DEFAULT_SKILLS = tuple(DEFAULT_EQUIPPED_SKILLS)


def _base_stats():
    return {"hp": BASE_HP, "maxHp": BASE_HP, "atk": BASE_ATK, "def": BASE_DEF}


class MarketEngine:
    def __init__(self, award_points=None, rng=None, skills_for=None):
        self._award_points = award_points
        self._rng = rng or random.SystemRandom()
        # skills_for(username) -> 该玩家在技能库中携带的技能 id 列表
        self._skills_for = skills_for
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
                # 若场内只剩一人且残留上局结果，新人进入时清空旧结果，回到准备阶段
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
                            # 对战中离开视为认输，对手获胜并获得 2000 积分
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
                    # 结算后点击"再来一局"：清空上局结果，回到准备阶段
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
        if len(match["log"]) > 60:
            del match["log"][:-60]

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
        if winner and awarded:
            self._log(match, "{} 获胜，获得 {} 积分！（{}）".format(winner, WIN_POINTS, reason), "finish")
        elif winner:
            self._log(match, "{} 获胜！（{}）".format(winner, reason), "finish")

    def _start_match(self, p1, p2, now):
        first = self._rng.choice((p1, p2))
        match = {
            "phase": "battle",
            "order": [p1, p2],
            "turn": first,
            "turnStartedAt": now,
            "round": 1,
            "stats": {p1: _base_stats(), p2: _base_stats()},
            "skills": {p1: self._player_skills(p1), p2: self._player_skills(p2)},
            "winner": None,
            "reason": "",
            "awarded": False,
            "logSeq": 0,
            "log": [],
        }
        self._match = match
        for player in self._players:
            player["ready"] = False
        self._log(
            match,
            "对战开始！{} 先手，双方 HP {}、攻击 {}、防御 {}。".format(first, BASE_HP, BASE_ATK, BASE_DEF),
            "system",
        )
        return match

    def _apply_skill(self, match, actor_name, skill, now, auto=False):
        if skill not in SKILL_IDS:
            raise ApiError(400, "INVALID_SKILL", "技能不存在")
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

        finished = False
        if skill == "water":
            # 伤害 = 我方攻击 × 1.2 − 敌人防御（四舍五入，最低 0）
            damage = max(0, int(math.floor(actor["atk"] * 1.2 - target["def"] + 0.5)))
            target["hp"] = max(0, target["hp"] - damage)
            if damage > 0:
                text = "{} 使用【流水啦】，对 {} 造成 {} 点伤害！".format(actor_name, target_name, damage)
            else:
                text = "{} 使用【流水啦】，未能破防，对 {} 造成 0 点伤害。".format(actor_name, target_name)
            self._log(match, text, "water")
            if target["hp"] <= 0:
                finished = True
                self._finish_match(match, actor_name, "击败了对手", now)
        elif skill == "refill":
            # 自身攻击、防御各提升 20%（按当前值叠加，四舍五入）
            actor["atk"] = int(math.floor(actor["atk"] * 1.2 + 0.5))
            actor["def"] = int(math.floor(actor["def"] * 1.2 + 0.5))
            self._log(
                match,
                "{} 使用【补水啦】，攻击和防御提升 20%（攻击 {} / 防御 {}）！".format(
                    actor_name, actor["atk"], actor["def"]
                ),
                "refill",
            )
        elif skill == "instant":
            if self._rng.random() < INSTANT_KILL_CHANCE:
                target["hp"] = 0
                self._log(
                    match,
                    "{} 使用【跟你没玩】，触发 {}% 秒杀！{} 当场倒下！".format(
                        actor_name, int(round(INSTANT_KILL_CHANCE * 100)), target_name
                    ),
                    "instant",
                )
                finished = True
                self._finish_match(match, actor_name, "触发「跟你没玩」秒杀", now)
            else:
                self._log(match, "{} 使用【跟你没玩】，可惜没有触发秒杀……".format(actor_name), "instant")
        elif skill == "shelter":
            # 水流庇护：自身防御提升 20%（按当前值计算，四舍五入，可叠加）
            actor["def"] = int(math.floor(actor["def"] * 1.2 + 0.5))
            self._log(
                match,
                "{} 使用【水流庇护】，防御提升 20%（防御 {}）！".format(actor_name, actor["def"]),
                "shelter",
            )

        match["round"] += 1
        if not finished:
            match["turn"] = target_name
            match["turnStartedAt"] = now

    def _housekeeping(self, now):
        """清理超时掉线玩家，并处理 15 秒超时自动随机技能。"""
        stale_names = {p["username"] for p in self._players if now - p["lastSeen"] > STALE_SECONDS}
        if stale_names:
            if len(stale_names) >= len(self._players):
                # 场内玩家全部掉线：取消对局，不结算积分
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
                choices = match.get("skills", {}).get(actor) or list(DEFAULT_SKILLS)
                skill = self._rng.choice(choices)
                self._apply_skill(match, actor, skill, now, auto=True)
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
                "stats": {
                    name: {
                        "hp": stat["hp"],
                        "maxHp": stat["maxHp"],
                        "atk": stat["atk"],
                        "def": stat["def"],
                        "alive": stat["hp"] > 0,
                    }
                    for name, stat in match["stats"].items()
                },
                "skills": {
                    name: list(match.get("skills", {}).get(name, DEFAULT_SKILLS))
                    for name in match["order"]
                },
                "log": [dict(item) for item in match["log"][-30:]],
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
