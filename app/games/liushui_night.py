"""流水夜行：第六槽第一视角 3D 驾驶游戏（开发测试阶段）。

当前仅测试账号「囧哥」可以进入游玩；其他玩家在大厅点击卡片后只会看到
「游戏开发中，敬请期待」，客户端也不会加载 3D 资源。
"""

from ..responses import ok
from .base import BaseGame

TESTER_USERNAME = "囧哥"
COMING_SOON_MESSAGE = "游戏开发中，敬请期待"


class LiuShuiNightGame(BaseGame):
    id = "liushui_night"
    meta = {
        "order": 6,
        "name": "流水夜行",
        "tag": "第一视角驾驶",
        "emoji": "🌃",
        "description": "蒙扎赛道全长 5.793 km，雨夜霓虹下的第一视角驾驶，直道重刹、弯心给油，刷新最快圈。",
        "chips": ["🏁 蒙扎赛道", "📏 5.793 km", "⏱️ 最快圈"],
        "footer_note": "开发测试中 · 暂不计分",
        "action_label": "开始夜行",
        "action_icon": "🏎️",
        "status": "available",
        "theme": "cool",
    }

    @staticmethod
    def is_tester(username):
        return username == TESTER_USERNAME

    def register_routes(self, router):
        router.add("GET", "/api/liushui_night/access", self._handle_access, auth=True)

    def _handle_access(self, ctx):
        allowed = self.is_tester(ctx.username)
        return ok(
            gameId=self.id,
            name=self.meta["name"],
            allowed=allowed,
            message="" if allowed else COMING_SOON_MESSAGE,
        )
