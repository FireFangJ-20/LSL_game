"""子游戏：LOL哥真胆大（原版单机深夜潜行）。

玩法逻辑全部在客户端 client/js/games/lol_ge.js 中；
服务端提供大厅元数据，并在 /api/score 记录通关积分后通过钩子处理囧哥掉落。

v0.2.5 通关掉落规则：
  - 成功通关（success=true）有 20% 概率掉落一只囧哥，直接进入隆昌厂房（仓库）
  - 掉落的囧哥系别概率：水系 30%、火系 30%、草系 30%、可可系 10%
  - 失败 / 未通关（success=false）不会掉落
"""

import random

from ..errors import ApiError
from ..pets import add_pet, public_pet
from ..titles import TITLE_LIU_SHUI_LA, unlock_title
from .base import BaseGame

COMPLETION_DROP_CHANCE = 0.20
DROP_ELEMENT_TABLE = (
    ("water", 0.30),
    ("fire", 0.30),
    ("grass", 0.30),
    ("coco", 0.10),
)


class LOLGeGame(BaseGame):
    id = "lol_ge"
    meta = {
        "order": 1,
        "name": "LOL哥真胆大",
        "tag": "单人挑战",
        "emoji": "🤫",
        "description": "经典深夜潜行！Q 喘气、W 抽纸、E 关耳机，撑到天亮别让阿强回头。成功通关有 20% 概率掉落囧哥。",
        "chips": ["⏱ 60 秒", "👀 室友警觉", "🎁 20% 掉落囧哥"],
        "footer_note": "🏅 得分计入累计积分 · 通关概率掉落囧哥",
        "action_label": "开始游戏",
        "action_icon": "▶",
        "status": "available",
        "theme": "cool",
    }

    def __init__(self, rng=None):
        self._rng = rng or random.SystemRandom()

    def register_routes(self, router):
        # 单机积分统一走核心接口 /api/score，通关掉落由 on_score_recorded 钩子处理
        return None

    def roll_drop_element(self):
        """按 20% 总概率决定是否掉落，并按 30/30/30/10 抽取系别；不掉落返回 None。"""
        if self._rng.random() >= COMPLETION_DROP_CHANCE:
            return None
        roll = self._rng.random()
        acc = 0.0
        for element, weight in DROP_ELEMENT_TABLE:
            acc += weight
            if roll < acc:
                return element
        return DROP_ELEMENT_TABLE[-1][0]

    def on_score_recorded(self, user, db=None):
        """通关成功时发放称号，并概率将一只随机系别囧哥放入隆昌厂房。

        返回公开囧哥信息或 None；称号发放记录在 user["unlockedTitles"] 中。
        """
        unlock_title(user, TITLE_LIU_SHUI_LA)
        element = self.roll_drop_element()
        if element is None:
            return None
        try:
            pet = add_pet(user, element, location="warehouse")
        except ApiError:
            # 仓库已满（40 只）时不覆盖，也不报错，本次掉落视为未入库
            return None
        return public_pet(pet)
