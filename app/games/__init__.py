"""子游戏注册表。

GameRegistry 负责：
  * 收集所有子游戏的元数据（供 /api/games 输出）
  * 让每个子游戏模块把自己的接口注册到 Router
  * 保证游戏 id 唯一、元数据字段完整、顺序稳定
"""

from .base import BaseGame, PlaceholderGame
from .liushui_zhishang import LiuShuiZhiShangGame
from .lol_ge import LOLGeGame
from .market import MarketGame
from .chat_runner import ChatRunnerGame
from .military_club_split import MilitaryClubSplitGame
from .liushui_night import LiuShuiNightGame

REQUIRED_META_FIELDS = (
    "order", "name", "tag", "emoji", "description", "chips",
    "footer_note", "action_label", "action_icon", "status", "theme",
)
VALID_STATUS = ("available", "coming_soon")


class GameRegistry:
    def __init__(self):
        self._games = {}

    def register(self, game):
        game_id = getattr(game, "id", "")
        if not isinstance(game_id, str) or not game_id:
            raise ValueError("game module must define a non-empty string id")
        if game_id in self._games:
            raise ValueError("duplicate game id: {}".format(game_id))
        meta = getattr(game, "meta", None)
        if not isinstance(meta, dict):
            raise ValueError("game {} meta must be a dict".format(game_id))
        missing = [field for field in REQUIRED_META_FIELDS if field not in meta]
        if missing:
            raise ValueError("game {} meta missing fields: {}".format(game_id, ", ".join(missing)))
        if meta["status"] not in VALID_STATUS:
            raise ValueError("game {} invalid status: {}".format(game_id, meta["status"]))
        self._games[game_id] = game

    def get(self, game_id):
        return self._games.get(game_id)

    def all(self):
        return sorted(self._games.values(), key=lambda g: (g.meta.get("order", 999), g.id))

    def public_games(self):
        return [game.public_meta() for game in self.all()]

    def register_routes(self, router):
        for game in self.all():
            game.register_routes(router)


def build_game_registry(storage, anti_cheat=None):
    """组装所有子游戏模块。新增子游戏时在这里 register 即可。"""
    registry = GameRegistry()
    registry.register(LOLGeGame(storage=storage))
    registry.register(MarketGame(storage, anti_cheat=anti_cheat))
    registry.register(LiuShuiZhiShangGame(storage))
    registry.register(ChatRunnerGame())
    # 第五槽：单人剧情谈判；第六槽：第一视角 3D 驾驶（开发测试，仅囧哥可进入）。
    registry.register(MilitaryClubSplitGame(storage))
    registry.register(LiuShuiNightGame(storage))
    return registry


__all__ = [
    "BaseGame", "PlaceholderGame", "GameRegistry", "build_game_registry",
    "LOLGeGame", "MarketGame", "LiuShuiZhiShangGame", "ChatRunnerGame",
    "MilitaryClubSplitGame", "LiuShuiNightGame",
]
