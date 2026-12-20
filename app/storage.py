"""用户数据持久化：admin.json 的原子读写与排行榜计算。

admin.json 结构：
  {"users": [{
    "username": str,
    "password": str,
    "totalPoints": int,
    "learnedSkills": [str, ...],    # 可选；旧数据缺失时按默认初始技能处理
    "equippedSkills": [str, ...]    # 可选；最多携带 4 个技能
  }]}

本模块不感知 HTTP，也不感知任何子游戏规则；只提供线程安全的用户数据操作。
"""

import json
import os
import tempfile
import threading

from .errors import DataFileError


def empty_db():
    return {"users": []}


class AdminStore:
    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.lock = threading.RLock()

    # ---------- 文件读写 ----------
    def init_storage(self):
        """启动时确保数据文件存在且格式合法。"""
        with self.lock:
            if not os.path.exists(self.path):
                self.save(empty_db())
            else:
                self.load()

    def load(self):
        """读取并规范化 admin.json，保留约定的用户字段与可选技能字段。"""
        if not os.path.exists(self.path):
            return empty_db()
        try:
            with open(self.path, "r", encoding="utf-8") as f:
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
            normalized = {"username": username, "password": password, "totalPoints": total}
            for field in ("learnedSkills", "equippedSkills"):
                if field in item:
                    value = item.get(field)
                    if not isinstance(value, list) or any(
                        not isinstance(skill, str) or not skill for skill in value
                    ):
                        raise DataFileError("用户 {} 的 {} 应为字符串数组".format(username, field))
                    normalized[field] = list(value)
            users.append(normalized)
        return {"users": users}

    def save(self, db):
        """原子写入 admin.json，避免写入中途损坏数据。"""
        directory = os.path.dirname(self.path) or "."
        os.makedirs(directory, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(prefix=".admin-", suffix=".tmp", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(db, f, ensure_ascii=False, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp_path, 0o644)
            os.replace(tmp_path, self.path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    # ---------- 用户查询 ----------
    @staticmethod
    def find_user(db, username):
        for user in db["users"]:
            if user["username"] == username:
                return user
        return None

    @staticmethod
    def username_taken(db, username):
        """用户名不能重复：忽略大小写比较。"""
        key = username.casefold()
        return any(user["username"].casefold() == key for user in db["users"])

    @staticmethod
    def public_user(user):
        return {"username": user["username"], "totalPoints": user["totalPoints"]}

    # ---------- 积分与排行榜 ----------
    def award_points(self, username, amount):
        """给指定用户累加积分并返回最新总积分；用户不存在时返回 None。"""
        with self.lock:
            db = self.load()
            user = self.find_user(db, username)
            if not user:
                return None
            user["totalPoints"] += amount
            self.save(db)
            return user["totalPoints"]

    @staticmethod
    def leaderboard(db):
        """排行榜只返回名次与用户名，不返回任何积分字段；同分并列。"""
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
        return board
