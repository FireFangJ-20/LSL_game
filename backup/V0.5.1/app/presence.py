"""在线状态与当前游戏活动追踪（内存态）。

每个已登录用户最近一次通过登录/鉴权请求/心跳活跃的时间会被记录：
  - 超过 online_ttl 秒无活动视为离线
  - 在线且上报了正在玩的游戏时视为「游戏中」
  - 客户端退出登录或页面关闭时可主动标记离线

本模块不依赖 HTTP；接口适配见 app/presence_routes.py。
"""

import threading
import time

ONLINE_TTL_SECONDS = 60.0


class PresenceTracker:
    def __init__(self, online_ttl=ONLINE_TTL_SECONDS):
        self.online_ttl = float(online_ttl)
        self._lock = threading.Lock()
        self._presence = {}  # username -> {"lastSeen": float, "gameId": str}

    @staticmethod
    def _now(now):
        return time.time() if now is None else now

    def touch(self, username, now=None):
        """刷新用户最近活跃时间，不改变当前游戏。"""
        if not username:
            return
        now = self._now(now)
        with self._lock:
            entry = self._presence.get(username)
            if entry is None:
                self._presence[username] = {"lastSeen": now, "gameId": ""}
            else:
                entry["lastSeen"] = now

    def set_game(self, username, game_id, now=None):
        """设置或清除用户正在玩的游戏（空字符串表示回到在线空闲）。"""
        if not username:
            return
        now = self._now(now)
        with self._lock:
            entry = self._presence.get(username)
            if entry is None:
                entry = {"lastSeen": now, "gameId": ""}
                self._presence[username] = entry
            entry["lastSeen"] = now
            entry["gameId"] = game_id or ""
            # 清理过期记录，避免用户名长期累积
            stale = [name for name, info in self._presence.items() if now - info["lastSeen"] > self.online_ttl]
            for name in stale:
                if name != username:
                    self._presence.pop(name, None)

    def clear(self, username):
        if not username:
            return
        with self._lock:
            self._presence.pop(username, None)

    def status(self, username, now=None):
        """返回 {"status": "online"|"offline"|"ingame", "gameId": str|None}。"""
        now = self._now(now)
        with self._lock:
            entry = self._presence.get(username)
            if not entry:
                return {"status": "offline", "gameId": None}
            if now - entry["lastSeen"] > self.online_ttl:
                self._presence.pop(username, None)
                return {"status": "offline", "gameId": None}
            game_id = entry.get("gameId") or None
            if game_id:
                return {"status": "ingame", "gameId": game_id}
            return {"status": "online", "gameId": None}
