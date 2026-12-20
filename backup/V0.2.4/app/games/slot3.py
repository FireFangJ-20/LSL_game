"""预留子游戏席位 3（空位，等待新游戏模块接入）。

接入真实子游戏时，可删除本文件，或保留并在 build_game_registry() 中替换为新模块。
"""

from .base import PlaceholderGame


class Slot3Game(PlaceholderGame):
    def __init__(self):
        super().__init__("slot_3", {
            "order": 3,
            "name": "虚位以待",
            "tag": "预留位置",
            "emoji": "🧩",
            "description": "第 3 个子游戏席位虚位以待，欢迎按开发指南接入你的全新玩法。",
            "chips": ["🧩 独立模块", "📚 即插即用"],
            "footer_note": "即将开放",
            "action_label": "敬请期待",
            "action_icon": "🚧",
            "status": "coming_soon",
            "theme": "violet",
        })
