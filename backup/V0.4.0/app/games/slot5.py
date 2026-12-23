"""预留游戏席位五（空位，等待新游戏模块接入）。

接入真实子游戏时，可删除本文件，或保留并在 build_game_registry() 中替换为新模块。
"""

from .base import PlaceholderGame


class Slot5Game(PlaceholderGame):
    def __init__(self):
        super().__init__("slot_5", {
            "order": 5,
            "name": "新游戏席位 · 五",
            "tag": "预留位置",
            "emoji": "🧩",
            "description": "第 5 个子游戏席位虚位以待，可独立接入服务端规则与客户端界面。",
            "chips": ["✨ 自由创意", "🔌 模块接入"],
            "footer_note": "即将开放",
            "action_label": "敬请期待",
            "action_icon": "🚧",
            "status": "coming_soon",
            "theme": "violet",
        })
