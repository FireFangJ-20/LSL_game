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

from ..items import ITEM_DOU_ER_DUN, add_item, item_state_payload, user_item_counts
from ..errors import ApiError
from ..responses import ok
from ..pets import DROP_ELEMENT_TABLE, roll_pet_element, store_pet_drop
from ..titles import TITLE_LIU_SHUI_LA, unlock_title
from .base import BaseGame

DOU_ER_DUN_STORY = (
    'LOL哥在发现辣件事情之后没有做声，而是偷偷的找到了他的朋友小马哥。',
    '听完LOL哥的描述， 小马哥笑的直不起身，直言：',
    '“这囧哥扎啤吧， 流水这么大声， 耳机还不关， 等下回寝室有的笑了”',
    '小马哥回到寝室，发现室友正好准备睡觉',
    '“那个， 你是不是认识***啊”',
    '“对啊，我和他一个协会的，这人怎么了”',
    '“我有个好笑的你听不听”',
    '“来来来，讲一下”',
    '……于是乎，囧哥的故事开始流传，最开始是两三个人，然后扩大到了十几二十个人，这是后话',
    '小马哥的室友在这之后，往军协大群直球发送了一个文件，引起了轩然大波，然而数年之后的今天，这个文件早已失传',
    '不知为何如今的你的面前，出现了一个奇特的蓝色脸谱',
)

COMPLETION_DROP_CHANCE = 0.20
BOOSTED_DROP_CHANCE = 0.80
BOOST_START_HOUR = 23
BOOST_START_MINUTE = 0
BOOST_END_HOUR = 23
BOOST_END_MINUTE = 30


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

    def __init__(self, rng=None, now=None, storage=None):
        self.storage = storage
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
        if self.storage is not None:
            router.add("GET", "/api/lol_ge/special_story", self._story_get, auth=True)
            router.add("POST", "/api/lol_ge/special_story/advance", self._story_advance, auth=True)

    def on_failure_recorded(self, user, db=None):
        if ("stage_03" in user.get("liushuiClearedStages", [])
                and not user_item_counts(user).get(ITEM_DOU_ER_DUN)):
            user.setdefault("douErDunStoryIndex", 0)

    def pending_story(self, user):
        if user_item_counts(user).get(ITEM_DOU_ER_DUN):
            return None
        index = user.get("douErDunStoryIndex")
        if index is None or not 0 <= index < len(DOU_ER_DUN_STORY):
            return None
        return {"index": index, "total": len(DOU_ER_DUN_STORY),
                "text": DOU_ER_DUN_STORY[index]}

    def _story_get(self, ctx):
        with self.storage.lock:
            user = self.storage.find_user(self.storage.load(), ctx.username)
            if user is None:
                raise ApiError(401, "UNAUTHORIZED", "登录已过期")
            return ok(story=self.pending_story(user))

    def _story_advance(self, ctx):
        index = ctx.json().get("index")
        if isinstance(index, bool) or not isinstance(index, int):
            raise ApiError(400, "INVALID_STORY_INDEX", "剧情进度不合法")
        with self.storage.lock:
            db = self.storage.load()
            user = self.storage.find_user(db, ctx.username)
            if user is None:
                raise ApiError(401, "UNAUTHORIZED", "登录已过期")
            story = self.pending_story(user)
            if story is None:
                if not user_item_counts(user).get(ITEM_DOU_ER_DUN):
                    raise ApiError(403, "STORY_LOCKED", "尚未解锁特殊剧情")
            elif index == story["index"]:
                if index == story["total"] - 1:
                    add_item(user, ITEM_DOU_ER_DUN)
                    user.pop("douErDunStoryIndex", None)
                else:
                    user["douErDunStoryIndex"] = index + 1
                self.storage.save(db)
            return ok(story=self.pending_story(user), **item_state_payload(self.storage, user))

    def roll_drop_element(self, now=None):
        """按当前掉落概率决定是否掉落，并按 30/30/30/10 抽取系别；不掉落返回 None。"""
        return roll_pet_element(self._rng, self.current_drop_chance(now))

    def on_score_recorded(self, user, db=None, now=None):
        """通关成功时发放称号，并概率将一只随机系别囧哥放入隆昌厂房。

        返回公开囧哥信息或 None；称号发放记录在 user["unlockedTitles"] 中。
        """
        unlock_title(user, TITLE_LIU_SHUI_LA)
        return store_pet_drop(user, self.roll_drop_element(now=now))
