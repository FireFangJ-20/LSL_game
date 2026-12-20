"""子游戏：LOL哥真胆大（原版单机深夜潜行）。

玩法逻辑全部在客户端 client/js/games/lol_ge.js 中；
服务端只提供大厅元数据，积分通过核心接口 POST /api/score 上报。
"""

from .base import BaseGame


class LOLGeGame(BaseGame):
    id = "lol_ge"
    meta = {
        "order": 1,
        "name": "LOL哥真胆大",
        "tag": "单人挑战",
        "emoji": "🤫",
        "description": "经典深夜潜行！Q 喘气、W 抽纸、E 关耳机，撑到天亮别让阿强回头。",
        "chips": ["⏱ 60 秒", "👀 室友警觉", "🏅 得分计入累计积分"],
        "footer_note": "🏅 每局得分计入累计积分",
        "action_label": "开始游戏",
        "action_icon": "▶",
        "status": "available",
        "theme": "cool",
    }

    def register_routes(self, router):
        # 单机积分统一走核心接口 /api/score，无需额外路由
        return None
