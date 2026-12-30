"""流水夜行：第六槽第一视角 3D 驾驶游戏（开发测试阶段）。

当前仅测试账号「囧哥」可以进入游玩；其他玩家在大厅点击卡片后只会看到
「游戏开发中，敬请期待」，客户端也不会加载 3D 资源。
"""

import math

from ..errors import ApiError
from ..responses import ok
from .base import BaseGame

TESTER_USERNAME = "囧哥"
COMING_SOON_MESSAGE = "游戏开发中，敬请期待"
# 蒙扎赛道 5.793 km，最高速度 86 m/s，理论最快约 67.4 秒；保留合理下限防止明显作弊数据。
MIN_LAP_TIME = 65.0
MAX_LAP_TIME = 3600.0


class LiuShuiNightGame(BaseGame):
    id = "liushui_night"
    meta = {
        "order": 6,
        "name": "流水夜行",
        "tag": "第一视角驾驶",
        "emoji": "🌃",
        "description": "蒙扎赛道全长 5.793 km，夜色霓虹下的第一视角驾驶，直道重刹、弯心给油，刷新最快圈。",
        "chips": ["🏁 蒙扎赛道", "📏 5.793 km", "🏆 圈速榜"],
        "footer_note": "开发测试中 · 暂不计分",
        "action_label": "开始夜行",
        "action_icon": "🏎️",
        "status": "available",
        "theme": "cool",
    }

    def __init__(self, storage=None):
        self.storage = storage

    @staticmethod
    def is_tester(username):
        return username == TESTER_USERNAME

    def register_routes(self, router):
        router.add("GET", "/api/liushui_night/access", self._handle_access, auth=True)
        router.add("GET", "/api/liushui_night/leaderboard", self._handle_leaderboard, auth=True)
        router.add("POST", "/api/liushui_night/lap", self._handle_lap, auth=True)

    def _handle_access(self, ctx):
        allowed = self.is_tester(ctx.username)
        return ok(
            gameId=self.id,
            name=self.meta["name"],
            allowed=allowed,
            message="" if allowed else COMING_SOON_MESSAGE,
        )

    def _handle_leaderboard(self, ctx):
        if self.storage is None:
            raise ApiError(500, "STORAGE_UNAVAILABLE", "排行榜存储不可用")
        with self.storage.lock:
            db = self.storage.load()
        board = self.storage.liushui_night_leaderboard(db)
        return ok(gameId=self.id, leaderboard=board, total=len(board))

    def _handle_lap(self, ctx):
        if not self.is_tester(ctx.username):
            raise ApiError(403, "FORBIDDEN", "仅测试账号可提交圈速")
        body = ctx.json()
        value = body.get("lapTime")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ApiError(400, "INVALID_LAP_TIME", "圈速数据不合法")
        try:
            value = float(value)
        except (OverflowError, ValueError):
            raise ApiError(400, "INVALID_LAP_TIME", "圈速数据不合法")
        if not math.isfinite(value) or value < MIN_LAP_TIME or value > MAX_LAP_TIME:
            raise ApiError(400, "INVALID_LAP_TIME", "圈速数据不合法")
        if self.storage is None:
            raise ApiError(500, "STORAGE_UNAVAILABLE", "排行榜存储不可用")
        result = self.storage.record_liushui_night_lap(ctx.username, value)
        if result is None:
            raise ApiError(401, "UNAUTHORIZED", "登录已过期，请重新登录")
        with self.storage.lock:
            db = self.storage.load()
        board = self.storage.liushui_night_leaderboard(db)
        return ok(
            gameId=self.id,
            bestLap=result["bestLap"],
            isPersonalBest=result["updated"],
            leaderboard=board,
            total=len(board),
        )
