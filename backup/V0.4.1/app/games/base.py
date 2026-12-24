"""子游戏模块基类与元数据规范。

新增子游戏时：
  1. 在 app/games/ 下新建 <game_id>.py
  2. 继承 BaseGame，填写 id / meta
  3. 如需要专属接口，实现 register_routes(self, router)
  4. 在 app/games/__init__.py 的 build_game_registry() 中注册该模块

meta 会被 /api/games 原样返回给大厅用于渲染卡片，字段约定：
  order         排序（数字越小越靠前）
  name          游戏名称
  tag           卡片左上角标签，如 "单人挑战" / "在线 1V1"
  emoji         卡片右上角图标
  description   一句话介绍
  chips         标签列表（字符串数组，建议 2~4 个）
  footer_note   按钮左侧提示文案
  action_label  进入按钮文案
  action_icon   进入按钮图标
  status        "available"（可进入）或 "coming_soon"（敬请期待）
  theme         卡片配色："cool" / "warm" / "violet" / "forest"
"""


class BaseGame:
    id = ""
    meta = {}

    def public_meta(self):
        data = {"id": self.id}
        data.update(self.meta)
        return data

    def register_routes(self, router):
        """可选：注册该子游戏的专属接口。默认无专属接口。"""
        return None

    def on_score_recorded(self, user, db=None):
        """可选：单机积分成功入账后由 /api/score 回调（duplicate 不会触发）。

        user 为当前用户字典；如需额外奖励可直接修改 user / db。
        返回值会原样放在 /api/score 响应的 droppedPet 字段中。
        """
        return None


class PlaceholderGame(BaseGame):
    """预留子游戏席位的通用占位模块。"""

    def __init__(self, game_id, meta):
        self.id = game_id
        self.meta = dict(meta)
