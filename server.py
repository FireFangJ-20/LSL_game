#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""流水啦！LSL_V0.2 —— 用户系统 + 游戏大厅 + 八圣农贸市场大战 服务端。

默认监听 0.0.0.0:888，同时提供：
  * 客户端页面：GET /、/index.html、/LSL_V0.2.html 或 /LSL_V0.2
  * 用户接口：/api/register、/api/login、/api/change-password、/api/me、/api/score
  * 大厅接口：/api/leaderboard
  * 农贸市场对战接口：/api/market/state、/api/market/enter、/api/market/leave、
    /api/market/ready、/api/market/action
  * 版本校验：/api/version（除 /api/health 外，所有接口都要求正确的版本校验头）
  * 健康检查：/api/health

用户数据保存在同目录的 admin.json 中，每个用户只包含三个字段：
  username（用户名）、password（明文密码）、totalPoints（累计积分）。

版本校验请求头：
  X-LSL-Version: 客户端版本名（如 LSL_V0.2）
  X-LSL-Code:    该版本专属的 16 位校验码

环境变量：
  HOST        监听地址，默认 0.0.0.0
  PORT        监听端口，默认 888
  ADMIN_FILE  用户数据文件，默认同目录 admin.json
"""

import collections
import hmac
import json
import math
import os
import random
import re
import secrets
import sys
import tempfile
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CLIENT_FILE = os.path.join(BASE_DIR, "LSL_V0.2.html")
CLIENT_PATHS = ("/", "/index.html", "/LSL_V0.2.html", "/LSL_V0.2")
ADMIN_FILE = os.path.abspath(os.environ.get("ADMIN_FILE") or os.path.join(BASE_DIR, "admin.json"))

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "888"))

# ============================================================
# 版本校验：每个版本使用不同的 16 位字符串
# ============================================================
VERSION = "LSL_V0.2"
VERSION_CODE = "V02K7M9Q4X8B3N6C"   # 16 位，仅当前版本有效

USERNAME_RE = re.compile(r"^[A-Za-z0-9_\u4e00-\u9fff-]{2,20}$")
ROUND_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
USERNAME_RULE = "用户名需为 2–20 位中文、字母、数字、下划线或短横线"
PASSWORD_MIN = 6
PASSWORD_MAX = 64

MAX_BODY_BYTES = 16 * 1024
MAX_SCORE_PER_ROUND = 1_000_000
SESSION_TTL = 7 * 24 * 3600
ROUND_TTL = 6 * 3600
MAX_ROUND_RECORDS = 20_000

# ============================================================
# 八圣农贸市场大战规则常量
# ============================================================
MARKET_CAPACITY = 2
TURN_SECONDS = 15
STALE_SECONDS = 30
WIN_POINTS = 2000
BASE_HP = 100
BASE_ATK = 40
BASE_DEF = 20
SKILL_IDS = ("water", "refill", "instant")
SKILL_NAMES = {"water": "流水啦", "refill": "补水啦", "instant": "跟你没玩"}
_RNG = random.SystemRandom()

DATA_LOCK = threading.RLock()       # 保护 admin.json 的读取与写入
SESSION_LOCK = threading.Lock()     # 保护内存中的登录会话与对局去重表
MARKET_LOCK = threading.RLock()     # 保护农贸市场（全局只允许一场对局）

SESSIONS = {}                       # token -> {"username": str, "createdAt": float}
ROUNDS = collections.OrderedDict()  # (username, roundId) -> 记录时间
MARKET = {
    "players": [],                  # [{"username", "ready", "lastSeen"}]，最多 2 人
    "match": None,                  # 当前对局（battle / finished）或 None
}


class ApiError(Exception):
    def __init__(self, status, code, message, extra=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.extra = extra or {}


class DataFileError(Exception):
    """admin.json 不存在预期结构时抛出。"""


# ============================================================
# 数据文件
# ============================================================

def password_matches(stored, provided):
    """admin.json 中密码按需求以明文保存，这里用常量时间比较。"""
    return hmac.compare_digest(stored.encode("utf-8"), provided.encode("utf-8"))


def _empty_db():
    return {"users": []}


def load_db():
    """读取并规范化 admin.json；只保留约定的三个用户字段。"""
    if not os.path.exists(ADMIN_FILE):
        return _empty_db()
    try:
        with open(ADMIN_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        raise DataFileError("无法读取 admin.json: {}".format(exc))
    if not isinstance(data, dict) or not isinstance(data.get("users"), list):
        raise DataFileError("admin.json 顶层应为包含 users 数组的对象")
    users = []
    for item in data["users"]:
        if not isinstance(item, dict):
            raise DataFileError("users 数组中的每一项都应为对象")
        username = item.get("username")
        password = item.get("password")
        total = item.get("totalPoints", 0)
        if not isinstance(username, str) or not username:
            raise DataFileError("用户缺少合法的 username")
        if not isinstance(password, str) or not password:
            raise DataFileError("用户 {} 缺少合法的 password".format(username))
        if isinstance(total, bool) or not isinstance(total, int) or total < 0:
            raise DataFileError("用户 {} 的 totalPoints 应为非负整数".format(username))
        users.append({"username": username, "password": password, "totalPoints": total})
    return {"users": users}


def save_db(db):
    """原子写入 admin.json，避免写入中途损坏数据。"""
    directory = os.path.dirname(ADMIN_FILE) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".admin-", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(db, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, ADMIN_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def init_storage():
    with DATA_LOCK:
        if not os.path.exists(ADMIN_FILE):
            save_db(_empty_db())
        else:
            load_db()  # 启动时提前发现格式问题


def find_user(db, username):
    for user in db["users"]:
        if user["username"] == username:
            return user
    return None


def username_taken(db, username):
    """用户名不能重复：忽略大小写进行比较（注册前会去掉首尾空白）。"""
    key = username.casefold()
    return any(user["username"].casefold() == key for user in db["users"])


def public_user(user):
    return {"username": user["username"], "totalPoints": user["totalPoints"]}


def award_points(username, amount):
    """给指定用户累加积分并返回最新总积分；用户不存在时返回 None。"""
    with DATA_LOCK:
        db = load_db()
        user = find_user(db, username)
        if not user:
            return None
        user["totalPoints"] += amount
        save_db(db)
        return user["totalPoints"]


# ============================================================
# 登录会话与对局去重
# ============================================================

def _purge_sessions_locked(now):
    expired = [token for token, info in SESSIONS.items() if now - info["createdAt"] > SESSION_TTL]
    for token in expired:
        SESSIONS.pop(token, None)


def create_session(username):
    token = secrets.token_urlsafe(32)
    now = time.time()
    with SESSION_LOCK:
        _purge_sessions_locked(now)
        SESSIONS[token] = {"username": username, "createdAt": now}
    return token


def session_username(token):
    if not token:
        return None
    now = time.time()
    with SESSION_LOCK:
        info = SESSIONS.get(token)
        if not info:
            return None
        if now - info["createdAt"] > SESSION_TTL:
            SESSIONS.pop(token, None)
            return None
        return info["username"]


def drop_sessions(username):
    with SESSION_LOCK:
        for token in [t for t, info in SESSIONS.items() if info["username"] == username]:
            SESSIONS.pop(token, None)


def round_already_counted(username, round_id):
    if not round_id:
        return False
    key = (username, round_id)
    now = time.time()
    with SESSION_LOCK:
        while ROUNDS:
            oldest_key, recorded_at = next(iter(ROUNDS.items()))
            if now - recorded_at <= ROUND_TTL and len(ROUNDS) < MAX_ROUND_RECORDS:
                break
            ROUNDS.popitem(last=False)
        return key in ROUNDS


def mark_round_counted(username, round_id):
    if not round_id:
        return
    key = (username, round_id)
    with SESSION_LOCK:
        ROUNDS[key] = time.time()
        ROUNDS.move_to_end(key)


# ============================================================
# 通用校验
# ============================================================

def require_version(handler):
    """校验客户端版本名与 16 位版本校验码，不匹配时返回 426。"""
    version = (handler.headers.get("X-LSL-Version") or "").strip()
    code = (handler.headers.get("X-LSL-Code") or "").strip()
    ok = version == VERSION and hmac.compare_digest(code.encode("utf-8"), VERSION_CODE.encode("utf-8"))
    if not ok:
        raise ApiError(
            426,
            "VERSION_OUTDATED",
            "客户端版本校验失败，请更新到 {} 后重新进入".format(VERSION),
            extra={"requiredVersion": VERSION, "clientVersion": version},
        )


def _field(body, key):
    value = body.get(key)
    return value if isinstance(value, str) else ""


def validate_username(username):
    if not username:
        raise ApiError(400, "USERNAME_REQUIRED", "请输入用户名")
    if not USERNAME_RE.match(username):
        raise ApiError(400, "INVALID_USERNAME", USERNAME_RULE)


def validate_password(password, label="密码"):
    if len(password) < PASSWORD_MIN or len(password) > PASSWORD_MAX:
        raise ApiError(400, "INVALID_PASSWORD", "{}长度需为 {}–{} 位".format(label, PASSWORD_MIN, PASSWORD_MAX))
    if not password.strip():
        raise ApiError(400, "INVALID_PASSWORD", "{}不能全是空格".format(label))


def _bearer_token(handler):
    header = handler.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return ""
    return header[7:].strip()


def _require_login(handler):
    token = _bearer_token(handler)
    username = session_username(token)
    if not username:
        raise ApiError(401, "UNAUTHORIZED", "登录已过期，请重新登录")
    return username


# ============================================================
# 用户系统接口
# ============================================================

def handle_version(_handler):
    return 200, {"ok": True, "version": VERSION, "message": "版本校验通过"}


def handle_register(handler):
    body = handler.read_json()
    username = _field(body, "username").strip()
    password = _field(body, "password")
    confirm = _field(body, "confirmPassword")

    validate_username(username)
    if not password:
        raise ApiError(400, "PASSWORD_REQUIRED", "请输入密码")
    validate_password(password)
    if not confirm:
        raise ApiError(400, "CONFIRM_REQUIRED", "请再次输入密码")
    if password != confirm:
        raise ApiError(400, "PASSWORD_MISMATCH", "两次输入的密码不一致，请重新确认")

    with DATA_LOCK:
        db = load_db()
        # 用户名不能重复：忽略大小写，避免 Alice / alice 同时存在
        if username_taken(db, username):
            raise ApiError(409, "USERNAME_TAKEN", "用户名已存在，换一个试试")
        db["users"].append({
            "username": username,
            "password": password,
            "totalPoints": 0,
        })
        save_db(db)

    token = create_session(username)
    return 201, {
        "ok": True,
        "message": "用户创建成功",
        "token": token,
        "user": {"username": username, "totalPoints": 0},
    }


def handle_login(handler):
    body = handler.read_json()
    username = _field(body, "username").strip()
    password = _field(body, "password")
    if not username:
        raise ApiError(400, "USERNAME_REQUIRED", "请输入用户名")
    if not password:
        raise ApiError(400, "PASSWORD_REQUIRED", "请输入密码")

    with DATA_LOCK:
        user = find_user(load_db(), username)
        ok = bool(user) and password_matches(user["password"], password)
        if not user or not ok:
            raise ApiError(401, "INVALID_CREDENTIALS", "用户名或密码错误")
        user_data = public_user(user)

    token = create_session(username)
    return 200, {"ok": True, "message": "登录成功", "token": token, "user": user_data}


def handle_change_password(handler):
    body = handler.read_json()
    username = _field(body, "username").strip()
    old_password = _field(body, "oldPassword")
    new_password = _field(body, "newPassword")
    confirm = _field(body, "confirmPassword")

    if not username:
        raise ApiError(400, "USERNAME_REQUIRED", "请输入用户名")
    if not old_password:
        raise ApiError(400, "OLD_PASSWORD_REQUIRED", "请输入旧密码")
    if not new_password:
        raise ApiError(400, "NEW_PASSWORD_REQUIRED", "请输入新密码")
    validate_password(new_password, "新密码")
    if not confirm:
        raise ApiError(400, "CONFIRM_REQUIRED", "请再次输入新密码")
    if new_password != confirm:
        raise ApiError(400, "PASSWORD_MISMATCH", "两次输入的新密码不一致，请重新确认")

    with DATA_LOCK:
        db = load_db()
        user = find_user(db, username)
        ok = bool(user) and password_matches(user["password"], old_password)
        if not user or not ok:
            raise ApiError(401, "INVALID_OLD_PASSWORD", "用户名或旧密码不正确")
        user["password"] = new_password
        save_db(db)

    # 密码变更后让该用户所有已登录会话立即失效
    drop_sessions(username)
    return 200, {"ok": True, "message": "密码修改成功，请使用新密码登录"}


def handle_me(handler):
    username = _require_login(handler)
    with DATA_LOCK:
        user = find_user(load_db(), username)
    if not user:
        raise ApiError(401, "UNAUTHORIZED", "登录已过期，请重新登录")
    return 200, {"ok": True, "user": public_user(user)}


def handle_score(handler):
    username = _require_login(handler)
    body = handler.read_json()

    points = body.get("points")
    if isinstance(points, bool) or not isinstance(points, int) or points < 0 or points > MAX_SCORE_PER_ROUND:
        raise ApiError(400, "INVALID_POINTS", "积分数据不合法")

    round_id = body.get("roundId", "")
    if not isinstance(round_id, str):
        raise ApiError(400, "INVALID_ROUND", "对局标识不合法")
    round_id = round_id.strip()
    if round_id and not ROUND_ID_RE.match(round_id):
        raise ApiError(400, "INVALID_ROUND", "对局标识不合法")

    duplicate = False
    with DATA_LOCK:
        db = load_db()
        user = find_user(db, username)
        if not user:
            raise ApiError(401, "UNAUTHORIZED", "登录已过期，请重新登录")
        if round_id and round_already_counted(username, round_id):
            duplicate = True
        else:
            user["totalPoints"] += points
            save_db(db)
            if round_id:
                mark_round_counted(username, round_id)
        user_data = public_user(user)

    return 200, {
        "ok": True,
        "duplicate": duplicate,
        "added": 0 if duplicate else points,
        "user": user_data,
    }


def handle_leaderboard(handler):
    """排行榜只返回名次和用户名，不返回、不泄露具体积分。"""
    _require_login(handler)
    with DATA_LOCK:
        db = load_db()
    users = sorted(db["users"], key=lambda u: (-u["totalPoints"], u["username"].casefold()))
    board = []
    last_points = None
    last_rank = 0
    for index, user in enumerate(users, start=1):
        points = user["totalPoints"]
        if last_points is not None and points == last_points:
            rank = last_rank
        else:
            rank = index
            last_points = points
            last_rank = rank
        board.append({"rank": rank, "username": user["username"]})
    return 200, {"ok": True, "leaderboard": board, "total": len(board)}


# ============================================================
# 八圣农贸市场大战：状态机
# ============================================================

def _base_stats():
    return {"hp": BASE_HP, "maxHp": BASE_HP, "atk": BASE_ATK, "def": BASE_DEF}


def _find_market_player_locked(username):
    for player in MARKET["players"]:
        if player["username"] == username:
            return player
    return None


def _match_log(match, text, kind="system"):
    match["logSeq"] = match.get("logSeq", 0) + 1
    match["log"].append({"id": match["logSeq"], "text": text, "kind": kind})
    if len(match["log"]) > 60:
        del match["log"][:-60]


def _finish_match(match, winner, reason, now):
    """结束对局并给胜者加 2000 积分。调用方必须持有 MARKET_LOCK。"""
    if match.get("phase") != "battle":
        return
    match["phase"] = "finished"
    match["winner"] = winner
    match["reason"] = reason
    match["turn"] = None
    match["turnStartedAt"] = None
    match["endedAt"] = now
    awarded = False
    if winner:
        try:
            awarded = award_points(winner, WIN_POINTS) is not None
        except Exception:
            traceback.print_exc()
            awarded = False
    match["awarded"] = awarded
    if winner and awarded:
        _match_log(match, "{} 获胜，获得 {} 积分！（{}）".format(winner, WIN_POINTS, reason), "finish")
    elif winner:
        _match_log(match, "{} 获胜！（{}）".format(winner, reason), "finish")


def _start_match_locked(p1, p2, now):
    first = _RNG.choice((p1, p2))
    match = {
        "phase": "battle",
        "order": [p1, p2],
        "turn": first,
        "turnStartedAt": now,
        "round": 1,
        "stats": {p1: _base_stats(), p2: _base_stats()},
        "winner": None,
        "reason": "",
        "awarded": False,
        "logSeq": 0,
        "log": [],
    }
    MARKET["match"] = match
    for player in MARKET["players"]:
        player["ready"] = False
    _match_log(
        match,
        "对战开始！{} 先手，双方 HP {}、攻击 {}、防御 {}。".format(first, BASE_HP, BASE_ATK, BASE_DEF),
        "system",
    )
    return match


def _apply_skill_locked(match, actor_name, skill, now, auto=False):
    """结算一次技能释放。调用方必须持有 MARKET_LOCK，且当前回合属于 actor_name。"""
    if skill not in SKILL_IDS:
        raise ApiError(400, "INVALID_SKILL", "技能不存在")
    order = match["order"]
    target_name = order[1] if order[0] == actor_name else order[0]
    actor = match["stats"][actor_name]
    target = match["stats"][target_name]

    if auto:
        _match_log(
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
        _match_log(match, text, "water")
        if target["hp"] <= 0:
            finished = True
            _finish_match(match, actor_name, "击败了对手", now)
    elif skill == "refill":
        # 自身攻击、防御各提升 20%（四舍五入）
        actor["atk"] = int(math.floor(actor["atk"] * 1.2 + 0.5))
        actor["def"] = int(math.floor(actor["def"] * 1.2 + 0.5))
        _match_log(
            match,
            "{} 使用【补水啦】，攻击和防御提升 20%（攻击 {} / 防御 {}）！".format(
                actor_name, actor["atk"], actor["def"]
            ),
            "refill",
        )
    elif skill == "instant":
        if _RNG.random() < 0.10:
            target["hp"] = 0
            _match_log(
                match,
                "{} 使用【跟你没玩】，触发 10% 秒杀！{} 当场倒下！".format(actor_name, target_name),
                "instant",
            )
            finished = True
            _finish_match(match, actor_name, "触发「跟你没玩」秒杀", now)
        else:
            _match_log(match, "{} 使用【跟你没玩】，可惜没有触发秒杀……".format(actor_name), "instant")

    match["round"] += 1
    if not finished:
        match["turn"] = target_name
        match["turnStartedAt"] = now


def _housekeeping_locked(now):
    """清理掉线玩家、处理超时自动随机技能。调用方必须持有 MARKET_LOCK。"""
    players = MARKET["players"]
    stale_names = {p["username"] for p in players if now - p["lastSeen"] > STALE_SECONDS}

    if stale_names:
        if len(stale_names) >= len(players):
            # 场内玩家全部掉线：取消对局，不结算积分
            MARKET["players"] = []
            MARKET["match"] = None
        else:
            staying = [p for p in players if p["username"] not in stale_names]
            MARKET["players"] = staying
            match = MARKET["match"]
            if match is not None:
                if match["phase"] == "battle":
                    # 对战中一方掉线：另一方判胜并加 2000 积分
                    _finish_match(match, staying[0]["username"], "对手掉线，自动判胜", now)
                elif match["phase"] == "finished":
                    MARKET["match"] = None
                    for player in staying:
                        player["ready"] = False

    if MARKET["match"] is not None and not MARKET["players"]:
        MARKET["match"] = None

    match = MARKET["match"]
    if match is None or match["phase"] != "battle":
        return

    if not match.get("turnStartedAt"):
        match["turnStartedAt"] = now
        return

    if now - match["turnStartedAt"] >= TURN_SECONDS:
        actor = match.get("turn")
        active_names = [p["username"] for p in MARKET["players"]]
        if actor in match["stats"] and actor in active_names:
            skill = _RNG.choice(SKILL_IDS)
            _apply_skill_locked(match, actor, skill, now, auto=True)
        else:
            MARKET["match"] = None


def _snapshot_locked(username, now):
    _housekeeping_locked(now)
    players = MARKET["players"]
    match = MARKET["match"]
    in_market = any(p["username"] == username for p in players)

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
            "log": [dict(item) for item in match["log"][-30:]],
        }

    return {
        "ok": True,
        "version": VERSION,
        "serverTime": now,
        "me": username,
        "inMarket": in_market,
        "market": {
            "capacity": MARKET_CAPACITY,
            "count": len(players),
            "isFull": len(players) >= MARKET_CAPACITY,
            "canEnter": (not in_market) and len(players) < MARKET_CAPACITY,
            "players": [{"username": p["username"], "ready": bool(p["ready"])} for p in players],
            "phase": phase,
            "match": match_view,
        },
    }


def handle_market_state(handler):
    username = _require_login(handler)
    now = time.time()
    with MARKET_LOCK:
        player = _find_market_player_locked(username)
        if player is not None:
            player["lastSeen"] = now
        return 200, _snapshot_locked(username, now)


def handle_market_enter(handler):
    username = _require_login(handler)
    now = time.time()
    with MARKET_LOCK:
        _housekeeping_locked(now)
        players = MARKET["players"]
        player = _find_market_player_locked(username)
        if player is not None:
            player["lastSeen"] = now
        else:
            if len(players) >= MARKET_CAPACITY:
                raise ApiError(409, "MARKET_FULL", "人满了，你只能看着")
            # 若场内只剩一名玩家且残留着上一局结果，新人进入时清空旧结果，回到准备阶段
            if MARKET["match"] is not None:
                MARKET["match"] = None
                for other in players:
                    other["ready"] = False
            players.append({"username": username, "ready": False, "lastSeen": now})
        return 200, _snapshot_locked(username, now)


def handle_market_leave(handler):
    username = _require_login(handler)
    now = time.time()
    with MARKET_LOCK:
        _housekeeping_locked(now)
        players = MARKET["players"]
        player = _find_market_player_locked(username)
        if player is not None:
            players.remove(player)
            match = MARKET["match"]
            if match is not None:
                if match["phase"] == "battle":
                    if players:
                        # 对战中离开视为认输，对手获胜并获得 2000 积分
                        _finish_match(match, players[0]["username"], "对手离开了农贸市场，自动判胜", now)
                    else:
                        MARKET["match"] = None
                elif match["phase"] == "finished":
                    MARKET["match"] = None
                    for other in players:
                        other["ready"] = False
            if not players:
                MARKET["match"] = None
        return 200, _snapshot_locked(username, now)


def handle_market_ready(handler):
    username = _require_login(handler)
    body = handler.read_json()
    ready = body.get("ready")
    if not isinstance(ready, bool):
        raise ApiError(400, "INVALID_READY", "准备状态不合法")
    now = time.time()
    with MARKET_LOCK:
        _housekeeping_locked(now)
        player = _find_market_player_locked(username)
        if player is None:
            raise ApiError(409, "NOT_IN_MARKET", "请先进入农贸市场")
        player["lastSeen"] = now
        match = MARKET["match"]
        if match is not None:
            if match["phase"] == "battle":
                raise ApiError(409, "BATTLE_IN_PROGRESS", "对战中不能更改准备状态")
            if match["phase"] == "finished":
                # 结算后点击“再来一局”：清空上局结果，回到准备阶段
                MARKET["match"] = None
                for other in MARKET["players"]:
                    other["ready"] = False
        player["ready"] = ready
        players = MARKET["players"]
        if len(players) == MARKET_CAPACITY and all(p["ready"] for p in players) and MARKET["match"] is None:
            _start_match_locked(players[0]["username"], players[1]["username"], now)
        return 200, _snapshot_locked(username, now)


def handle_market_action(handler):
    username = _require_login(handler)
    body = handler.read_json()
    skill = body.get("skill")
    if skill not in SKILL_IDS:
        raise ApiError(400, "INVALID_SKILL", "技能不存在")
    now = time.time()
    with MARKET_LOCK:
        _housekeeping_locked(now)
        player = _find_market_player_locked(username)
        if player is None:
            raise ApiError(409, "NOT_IN_MARKET", "你已不在农贸市场")
        player["lastSeen"] = now
        match = MARKET["match"]
        if match is None or match["phase"] != "battle":
            raise ApiError(409, "NO_BATTLE", "当前没有进行中的对局")
        if match["turn"] != username:
            raise ApiError(409, "NOT_YOUR_TURN", "还没轮到你出手（超时会自动随机使用技能）")
        _apply_skill_locked(match, username, skill, now, auto=False)
        return 200, _snapshot_locked(username, now)


def handle_health(_handler):
    return 200, {"ok": True, "service": "liushuila-user-server", "version": VERSION, "time": int(time.time())}


POST_ROUTES = {
    "/api/register": handle_register,
    "/api/login": handle_login,
    "/api/change-password": handle_change_password,
    "/api/score": handle_score,
    "/api/market/enter": handle_market_enter,
    "/api/market/leave": handle_market_leave,
    "/api/market/ready": handle_market_ready,
    "/api/market/action": handle_market_action,
}

GET_ROUTES = {
    "/api/health": handle_health,
    "/api/version": handle_version,
    "/api/me": handle_me,
    "/api/leaderboard": handle_leaderboard,
    "/api/market/state": handle_market_state,
}


# ============================================================
# HTTP 服务
# ============================================================

class GameHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 128

    def handle_error(self, request, client_address):
        # 浏览器关闭页面 / 刷新时的正常断连不需要打印整段堆栈
        exc = sys.exc_info()[1]
        if isinstance(exc, (BrokenPipeError, ConnectionResetError)):
            return
        super().handle_error(request, client_address)


class GameHandler(BaseHTTPRequestHandler):
    server_version = "LiuShuiLa/0.2"
    protocol_version = "HTTP/1.1"

    # ---------- 基础响应 ----------
    def _common_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-LSL-Version, X-LSL-Code")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Max-Age", "86400")

    def send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._common_headers()
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def read_json(self):
        length_header = self.headers.get("Content-Length")
        try:
            length = int(length_header or "0")
        except ValueError:
            self.close_connection = True
            raise ApiError(400, "BAD_REQUEST", "请求格式不正确")
        if length <= 0:
            self._body_consumed = True
            raise ApiError(400, "EMPTY_BODY", "请求内容不能为空")
        if length > MAX_BODY_BYTES:
            self.close_connection = True
            raise ApiError(413, "TOO_LARGE", "请求内容过大")
        raw = self.rfile.read(length)
        self._body_consumed = True
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ApiError(400, "BAD_JSON", "请求内容不是合法的 JSON")
        if not isinstance(data, dict):
            raise ApiError(400, "BAD_JSON", "请求内容格式不正确")
        return data

    def _drain_request_body(self):
        """确保 POST 请求体在复用长连接前已被完整读取，避免污染下一个请求。"""
        if getattr(self, "_body_consumed", False):
            return
        self._body_consumed = True
        if self.close_connection:
            return
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            self.close_connection = True
            return
        if length <= 0:
            return
        if length > MAX_BODY_BYTES:
            self.close_connection = True
            return
        try:
            remaining = length
            while remaining > 0:
                chunk = self.rfile.read(remaining)
                if not chunk:
                    self.close_connection = True
                    break
                remaining -= len(chunk)
        except OSError:
            self.close_connection = True

    def _handle_api(self, func, check_version=False):
        try:
            if check_version:
                require_version(self)
            status, payload = func(self)
        except ApiError as exc:
            payload = {"ok": False, "code": exc.code, "message": exc.message}
            payload.update(exc.extra)
            status = exc.status
        except DataFileError as exc:
            self.log_error("admin.json 数据异常: %s", exc)
            status, payload = 500, {"ok": False, "code": "DATA_ERROR", "message": "服务器用户数据异常，请稍后再试"}
        except Exception:
            self.close_connection = True
            self.log_error("未处理异常:\n%s", traceback.format_exc())
            status, payload = 500, {"ok": False, "code": "INTERNAL_ERROR", "message": "服务器开小差了，请稍后再试"}
        if self.command == "POST":
            self._drain_request_body()
        self.send_json(status, payload)

    # ---------- 静态页面 ----------
    def _serve_index(self, head_only=False):
        try:
            with open(CLIENT_FILE, "rb") as f:
                body = f.read()
        except OSError as exc:
            self.log_error("无法读取客户端页面: %s", exc)
            self.send_json(500, {"ok": False, "code": "CLIENT_MISSING", "message": "客户端页面 LSL_V0.2.html 不存在"})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if head_only:
            return
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    # ---------- 请求入口 ----------
    def do_OPTIONS(self):
        self.send_response(204)
        self._common_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self):
        path = urlparse(self.path).path
        if path in CLIENT_PATHS:
            self._serve_index(head_only=True)
            return
        self.send_response(404)
        self._common_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        self._body_consumed = True
        path = urlparse(self.path).path
        if path in CLIENT_PATHS:
            self._serve_index()
            return
        route = GET_ROUTES.get(path)
        if route:
            # 健康检查供运维使用，不要求版本头；其余接口全部校验版本
            self._handle_api(route, check_version=(path != "/api/health"))
            return
        if path.startswith("/api/"):
            self.send_json(404, {"ok": False, "code": "NOT_FOUND", "message": "接口不存在"})
        else:
            # 只开放客户端页面，admin.json、server.py、备份、日志等文件不会被静态暴露
            self.send_json(404, {"ok": False, "code": "NOT_FOUND", "message": "页面不存在"})

    def do_POST(self):
        self._body_consumed = False
        path = urlparse(self.path).path
        route = POST_ROUTES.get(path)
        if not route:
            self.close_connection = True
            self.send_json(404, {"ok": False, "code": "NOT_FOUND", "message": "接口不存在"})
            return
        self._handle_api(route, check_version=True)

    def log_message(self, fmt, *args):
        sys.stderr.write("[{}] {} - {}\n".format(self.log_date_time_string(), self.address_string(), fmt % args))
        sys.stderr.flush()


def main():
    if len(VERSION_CODE) != 16:
        sys.stderr.write("启动失败：VERSION_CODE 必须是 16 位字符串（当前 {} 位）\n".format(len(VERSION_CODE)))
        sys.exit(1)
    try:
        init_storage()
    except DataFileError as exc:
        sys.stderr.write("启动失败：admin.json 格式异常（{}）\n".format(exc))
        sys.exit(1)

    httpd = GameHTTPServer((HOST, PORT), GameHandler)
    print("流水啦！{} 服务已启动：http://{}:{}/".format(VERSION, HOST, PORT), flush=True)
    print("用户数据文件：{}".format(ADMIN_FILE), flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭服务……", flush=True)
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
