#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""流水啦！联网版 —— 用户系统服务端（仅使用 Python 标准库）。

默认监听 0.0.0.0:888，同时提供：
  * 客户端页面：GET /、/index.html、/LSL_V0.1.html 或 /LSL_V0.1
  * 用户系统接口：/api/register、/api/login、/api/change-password、/api/me、/api/score
  * 健康检查：/api/health

用户数据保存在同目录的 admin.json 中，每个用户只包含三个字段：
  username（用户名）、password（明文密码）、totalPoints（累计积分）。

环境变量：
  HOST        监听地址，默认 0.0.0.0
  PORT        监听端口，默认 888
  ADMIN_FILE  用户数据文件，默认同目录 admin.json
"""

import collections
import hmac
import json
import os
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
CLIENT_FILE = os.path.join(BASE_DIR, "LSL_V0.1.html")
CLIENT_PATHS = ("/", "/index.html", "/LSL_V0.1.html", "/LSL_V0.1")
ADMIN_FILE = os.path.abspath(os.environ.get("ADMIN_FILE") or os.path.join(BASE_DIR, "admin.json"))

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "888"))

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

DATA_LOCK = threading.RLock()       # 保护 admin.json 的读取与写入
SESSION_LOCK = threading.Lock()     # 保护内存中的登录会话与对局去重表

SESSIONS = {}                       # token -> {"username": str, "createdAt": float}
ROUNDS = collections.OrderedDict()  # (username, roundId) -> 记录时间


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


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


def public_user(user):
    return {"username": user["username"], "totalPoints": user["totalPoints"]}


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
# 业务校验与接口实现
# ============================================================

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
        if find_user(db, username):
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


def handle_health(_handler):
    return 200, {"ok": True, "service": "liushuila-user-server", "time": int(time.time())}


POST_ROUTES = {
    "/api/register": handle_register,
    "/api/login": handle_login,
    "/api/change-password": handle_change_password,
    "/api/score": handle_score,
}

GET_ROUTES = {
    "/api/health": handle_health,
    "/api/me": handle_me,
}


# ============================================================
# HTTP 服务
# ============================================================

class GameHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 128


class GameHandler(BaseHTTPRequestHandler):
    server_version = "LiuShuiLa/1.0"
    protocol_version = "HTTP/1.1"

    # ---------- 基础响应 ----------
    def _common_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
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
            raise ApiError(400, "EMPTY_BODY", "请求内容不能为空")
        if length > MAX_BODY_BYTES:
            self.close_connection = True
            raise ApiError(413, "TOO_LARGE", "请求内容过大")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ApiError(400, "BAD_JSON", "请求内容不是合法的 JSON")
        if not isinstance(data, dict):
            raise ApiError(400, "BAD_JSON", "请求内容格式不正确")
        return data

    def _api_error_payload(self, status, code, message):
        return status, {"ok": False, "code": code, "message": message}

    def _handle_api(self, func):
        try:
            status, payload = func(self)
        except ApiError as exc:
            status, payload = self._api_error_payload(exc.status, exc.code, exc.message)
        except DataFileError as exc:
            self.log_error("admin.json 数据异常: %s", exc)
            status, payload = self._api_error_payload(500, "DATA_ERROR", "服务器用户数据异常，请稍后再试")
        except Exception:
            self.close_connection = True
            self.log_error("未处理异常:\n%s", traceback.format_exc())
            status, payload = self._api_error_payload(500, "INTERNAL_ERROR", "服务器开小差了，请稍后再试")
        self.send_json(status, payload)

    # ---------- 静态页面 ----------
    def _serve_index(self, head_only=False):
        try:
            with open(CLIENT_FILE, "rb") as f:
                body = f.read()
        except OSError as exc:
            self.log_error("无法读取客户端页面: %s", exc)
            self.send_json(500, {"ok": False, "code": "CLIENT_MISSING", "message": "客户端页面 LSL_V0.1.html 不存在"})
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
        path = urlparse(self.path).path
        if path in CLIENT_PATHS:
            self._serve_index()
            return
        route = GET_ROUTES.get(path)
        if route:
            self._handle_api(route)
            return
        if path.startswith("/api/"):
            self.send_json(404, {"ok": False, "code": "NOT_FOUND", "message": "接口不存在"})
        else:
            # 只开放客户端页面，admin.json、server.py、日志等文件不会被静态暴露
            self.send_json(404, {"ok": False, "code": "NOT_FOUND", "message": "页面不存在"})

    def do_POST(self):
        path = urlparse(self.path).path
        route = POST_ROUTES.get(path)
        if not route:
            self.close_connection = True
            self.send_json(404, {"ok": False, "code": "NOT_FOUND", "message": "接口不存在"})
            return
        self._handle_api(route)

    def log_message(self, fmt, *args):
        sys.stderr.write("[{}] {} - {}\n".format(self.log_date_time_string(), self.address_string(), fmt % args))
        sys.stderr.flush()


def main():
    try:
        init_storage()
    except DataFileError as exc:
        sys.stderr.write("启动失败：admin.json 格式异常（{}）\n".format(exc))
        sys.exit(1)

    httpd = GameHTTPServer((HOST, PORT), GameHandler)
    print("流水啦！用户系统服务已启动：http://{}:{}/".format(HOST, PORT), flush=True)
    print("用户数据文件：{}".format(ADMIN_FILE), flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭服务……", flush=True)
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
