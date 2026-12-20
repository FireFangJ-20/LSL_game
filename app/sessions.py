"""内存会话与单机游戏积分对局去重。

只负责 token 生命周期和 roundId 去重，不涉及 HTTP 与用户数据文件。
"""

import collections
import secrets
import threading
import time

SESSION_TTL = 7 * 24 * 3600
ROUND_TTL = 6 * 3600
MAX_ROUND_RECORDS = 20_000


class SessionStore:
    def __init__(self, session_ttl=SESSION_TTL, round_ttl=ROUND_TTL, max_rounds=MAX_ROUND_RECORDS):
        self.session_ttl = session_ttl
        self.round_ttl = round_ttl
        self.max_rounds = max_rounds
        self._lock = threading.Lock()
        self._sessions = {}                       # token -> {"username": str, "createdAt": float}
        self._rounds = collections.OrderedDict()  # (username, roundId) -> 记录时间

    # ---------- 登录会话 ----------
    def create(self, username):
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self._lock:
            expired = [t for t, info in self._sessions.items() if now - info["createdAt"] > self.session_ttl]
            for t in expired:
                self._sessions.pop(t, None)
            self._sessions[token] = {"username": username, "createdAt": now}
        return token

    def username_for(self, token):
        if not token:
            return None
        now = time.time()
        with self._lock:
            info = self._sessions.get(token)
            if not info:
                return None
            if now - info["createdAt"] > self.session_ttl:
                self._sessions.pop(token, None)
                return None
            return info["username"]

    def drop_user(self, username):
        with self._lock:
            for token in [t for t, info in self._sessions.items() if info["username"] == username]:
                self._sessions.pop(token, None)

    def drop_token(self, token):
        if not token:
            return
        with self._lock:
            self._sessions.pop(token, None)

    def has_active(self, username):
        """该用户是否存在未过期的登录会话。"""
        if not username:
            return False
        now = time.time()
        with self._lock:
            active = False
            expired = []
            for token, info in self._sessions.items():
                if now - info["createdAt"] > self.session_ttl:
                    expired.append(token)
                elif info["username"] == username:
                    active = True
            for token in expired:
                self._sessions.pop(token, None)
            return active

    # ---------- 积分对局去重 ----------
    def round_counted(self, username, round_id):
        if not round_id:
            return False
        key = (username, round_id)
        now = time.time()
        with self._lock:
            while self._rounds:
                _, recorded_at = next(iter(self._rounds.items()))
                if now - recorded_at <= self.round_ttl and len(self._rounds) < self.max_rounds:
                    break
                self._rounds.popitem(last=False)
            return key in self._rounds

    def mark_round(self, username, round_id):
        if not round_id:
            return
        key = (username, round_id)
        with self._lock:
            self._rounds[key] = time.time()
            self._rounds.move_to_end(key)
