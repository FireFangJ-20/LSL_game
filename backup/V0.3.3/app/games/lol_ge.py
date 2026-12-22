"""子游戏：LOL哥真胆大（原版单机深夜潜行）。

玩法逻辑全部在客户端 client/js/games/lol_ge.js 中；
服务端提供大厅元数据，并在 /api/score 记录通关积分后通过钩子处理囧哥掉落。

通关掉落规则：
  - 成功通关（success=true）基础有 20% 概率掉落一只囧哥，直接进入隆昌厂房（仓库）
  - 每天 23:00-23:30（本地时间，左闭右开）限时提升掉落概率至 80%
  - 掉落的囧哥系别概率：水系 30%、火系 30%、草系 30%、可可系 10%
  - 失败 / 未通关（success=false）不会掉落
"""

import random
import time

from ..errors import ApiError
from ..pets import add_pet, public_pet
from ..titles import TITLE_LIU_SHUI_LA, unlock_title
from .base import BaseGame

COMPLETION_DROP_CHANCE = 0.20
BOOSTED_DROP_CHANCE = 0.80
BOOST_START_HOUR = 23
BOOST_START_MINUTE = 0
BOOST_END_HOUR = 23
BOOST_END_MINUTE = 30
DROP_ELEMENT_TABLE = (
    ("water", 0.30),
    ("fire", 0.30),
    ("grass", 0.30),
    ("coco", 0.10),
)


def _minute_of_day(now):
    if callable(now):
        now = now()
    if now is None:
        now = time.localtime()
    if isinstance(now, (int, float)) and not isinstance(now, bool):
        now = time.localtime(now)
    if hasattr(now, "tm_hour"):
        hour, minute = now.tm_hour, now.tm_min
    elif hasattr(now, "hour") and hasattr(now, "minute"):
        hour, minute = now.hour, now.minute
    else:
        return None
    if not isinstance(hour, int) or not isinstance(minute, int):
        return None
    return hour * 60 + minute


def in_boost_window(now=None):
    """是否处于每日 23:00-23:30 的限时掉落提升时段。"""
    minute = _minute_of_day(now)
    if minute is None:
        return False
    start = BOOST_START_HOUR * 60 + BOOST_START_MINUTE
    end = BOOST_END_HOUR * 60 + BOOST_END_MINUTE
    return start <= minute < end


def current_drop_chance(now=None):
    """返回指定时间的通关掉落概率：平时 20%，限时时段 80%。"""
    return BOOSTED_DROP_CHANCE if in_boost_window(now) else COMPLETION_DROP_CHANCE


class LOLGeGame(BaseGame):
    id = "lol_ge"
    meta = {
        "order": 1,
        "name": "LOL哥真胆大",
        "tag": "单人挑战",
        "emoji": "🤫",
        "description": "经典深夜潜行！Q 喘气、W 抽纸、E 关耳机，撑到天亮别让阿强回头。成功通关有 20% 概率掉落囧哥，每日 23:00-23:30 限时提升至 80%。",
        "chips": ["⏱ 60 秒", "👀 室友警觉", "🎁 20% 掉落（23:00-23:30 80%）"],
        "footer_note": "🏅 得分计入累计积分 · 通关概率掉落囧哥（23:00-23:30 限时 80%）",
        "action_label": "开始游戏",
        "action_icon": "▶",
        "status": "available",
        "theme": "cool",
    }

    def __init__(self, rng=None, now=None):
        self._rng = rng or random.SystemRandom()
        self._now = now

    def _current_time(self):
        if self._now is None:
            return None
        return self._now() if callable(self._now) else self._now

    def in_boost_window(self, now=None):
        """当前（或指定时间）是否处于 23:00-23:30 掉落提升时段。"""
        return in_boost_window(self._current_time() if now is None else now)

    def current_drop_chance(self, now=None):
        """当前（或指定时间）的通关掉落概率。"""
        return current_drop_chance(self._current_time() if now is None else now)

    def drop_chance(self, now=None):
        return self.current_drop_chance(now)

    def register_routes(self, router):
        # 单机积分统一走核心接口 /api/score，通关掉落由 on_score_recorded 钩子处理
        return None

    def roll_drop_element(self, now=None):
        """按当前掉落概率决定是否掉落，并按 30/30/30/10 抽取系别；不掉落返回 None。"""
        if self._rng.random() >= self.current_drop_chance(now):
            return None
        roll = self._rng.random()
        acc = 0.0
        for element, weight in DROP_ELEMENT_TABLE:
            acc += weight
            if roll < acc:
                return element
        return DROP_ELEMENT_TABLE[-1][0]

    def on_score_recorded(self, user, db=None, now=None):
        """通关成功时发放称号，并概率将一只随机系别囧哥放入隆昌厂房。

        返回公开囧哥信息或 None；称号发放记录在 user["unlockedTitles"] 中。
        """
        unlock_title(user, TITLE_LIU_SHUI_LA)
        element = self.roll_drop_element(now=now)
        if element is None:
            return None
        try:
            pet = add_pet(user, element, location="warehouse")
        except ApiError:
            # 仓库已满（40 只）时不覆盖，也不报错，本次掉落视为未入库
            return None
        return public_pet(pet)
