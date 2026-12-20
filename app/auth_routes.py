"""用户系统接口：创建用户、登录、修改密码、获取当前用户。

所有接口只依赖 AdminStore 与 SessionStore，不依赖任何子游戏模块。
"""

import hmac
import re

from .errors import ApiError
from .responses import ok
from .pets import default_pets
from .skills import DEFAULT_EQUIPPED_SKILLS, DEFAULT_LEARNED_SKILLS

USERNAME_RE = re.compile(r"^[A-Za-z0-9_\u4e00-\u9fff-]{2,20}$")
USERNAME_RULE = "用户名需为 2–20 位中文、字母、数字、下划线或短横线"
PASSWORD_MIN = 6
PASSWORD_MAX = 64


def _field(body, key):
    value = body.get(key)
    return value if isinstance(value, str) else ""


def _password_matches(stored, provided):
    """admin.json 中密码按需求以明文保存，这里用常量时间比较。"""
    return hmac.compare_digest(stored.encode("utf-8"), provided.encode("utf-8"))


def _validate_username(username):
    if not username:
        raise ApiError(400, "USERNAME_REQUIRED", "请输入用户名")
    if not USERNAME_RE.match(username):
        raise ApiError(400, "INVALID_USERNAME", USERNAME_RULE)


def _validate_password(password, label="密码"):
    if len(password) < PASSWORD_MIN or len(password) > PASSWORD_MAX:
        raise ApiError(400, "INVALID_PASSWORD", "{}长度需为 {}–{} 位".format(label, PASSWORD_MIN, PASSWORD_MAX))
    if not password.strip():
        raise ApiError(400, "INVALID_PASSWORD", "{}不能全是空格".format(label))


def register_auth_routes(router, storage, sessions, presence=None):
    """把用户系统接口注册到 Router。"""

    def handle_register(ctx):
        body = ctx.json()
        username = _field(body, "username").strip()
        password = _field(body, "password")
        confirm = _field(body, "confirmPassword")

        _validate_username(username)
        if not password:
            raise ApiError(400, "PASSWORD_REQUIRED", "请输入密码")
        _validate_password(password)
        if not confirm:
            raise ApiError(400, "CONFIRM_REQUIRED", "请再次输入密码")
        if password != confirm:
            raise ApiError(400, "PASSWORD_MISMATCH", "两次输入的密码不一致，请重新确认")

        with storage.lock:
            db = storage.load()
            # 用户名不能重复：忽略大小写比较
            if storage.username_taken(db, username):
                raise ApiError(409, "USERNAME_TAKEN", "用户名已存在，换一个试试")
            db["users"].append({
                "username": username,
                "password": password,
                "totalPoints": 0,
                "learnedSkills": list(DEFAULT_LEARNED_SKILLS),
                "equippedSkills": list(DEFAULT_EQUIPPED_SKILLS),
                "marketWins": 0,
                "marketGames": 0,
                "pets": default_pets(),
            })
            storage.save(db)

        token = sessions.create(username)
        if presence is not None:
            presence.touch(username)
        return 201, ok(message="用户创建成功", token=token, user={"username": username, "totalPoints": 0})

    def handle_login(ctx):
        body = ctx.json()
        username = _field(body, "username").strip()
        password = _field(body, "password")
        if not username:
            raise ApiError(400, "USERNAME_REQUIRED", "请输入用户名")
        if not password:
            raise ApiError(400, "PASSWORD_REQUIRED", "请输入密码")

        with storage.lock:
            user = storage.find_user(storage.load(), username)
            passed = bool(user) and _password_matches(user["password"], password)
            if not user or not passed:
                raise ApiError(401, "INVALID_CREDENTIALS", "用户名或密码错误")
            user_data = storage.public_user(user)

        token = sessions.create(username)
        if presence is not None:
            presence.touch(username)
        return ok(message="登录成功", token=token, user=user_data)

    def handle_change_password(ctx):
        body = ctx.json()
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
        _validate_password(new_password, "新密码")
        if not confirm:
            raise ApiError(400, "CONFIRM_REQUIRED", "请再次输入新密码")
        if new_password != confirm:
            raise ApiError(400, "PASSWORD_MISMATCH", "两次输入的新密码不一致，请重新确认")

        with storage.lock:
            db = storage.load()
            user = storage.find_user(db, username)
            passed = bool(user) and _password_matches(user["password"], old_password)
            if not user or not passed:
                raise ApiError(401, "INVALID_OLD_PASSWORD", "用户名或旧密码不正确")
            user["password"] = new_password
            storage.save(db)

        # 密码变更后让该用户所有已登录会话立即失效
        sessions.drop_user(username)
        if presence is not None:
            presence.clear(username)
        return ok(message="密码修改成功，请使用新密码登录")

    def handle_me(ctx):
        with storage.lock:
            user = storage.find_user(storage.load(), ctx.username)
        if not user:
            raise ApiError(401, "UNAUTHORIZED", "登录已过期，请重新登录")
        return ok(user=storage.public_user(user))

    router.add("POST", "/api/register", handle_register)
    router.add("POST", "/api/login", handle_login)
    router.add("POST", "/api/change-password", handle_change_password)
    router.add("GET", "/api/me", handle_me, auth=True)
