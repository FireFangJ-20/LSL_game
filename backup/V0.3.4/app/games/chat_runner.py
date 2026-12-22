"""灵跑第一关，通关计分并抽取囧哥。"""

import random

from ..errors import ApiError
from ..pets import roll_pet_element, store_pet_drop
from .base import BaseGame

DROP_CHANCE = 0.20


class ChatRunnerGame(BaseGame):
    id = "chat_runner"
    meta = {
        "order": 4,
        "name": "灵跑",
        "tag": "单人跑酷",
        "emoji": "💬",
        "description": "兰州姐回消息了！快替囧哥接住她喜欢的话题，别又聊起火车路径。",
        "chips": ["诶对了", "突然好奇", "hello"],
        "footer_note": "通关最高 1500 分 · 20% 掉落囧哥",
        "action_label": "选择关卡",
        "action_icon": "▶",
        "status": "available",
        "theme": "forest",
    }

    def __init__(self, rng=None):
        self._rng = rng or random.SystemRandom()

    def validate_score(self, points, round_id, success):
        # 厌烦只会按偶数增长，达到 100 时已经失败。
        if not round_id:
            raise ApiError(400, "INVALID_ROUND", "灵跑结算需要对局标识")
        if not success or not 1000 < points <= 1500 or points % 10:
            raise ApiError(400, "INVALID_POINTS", "灵跑第一关仅结算有效通关得分")

    def on_score_recorded(self, user, db=None):
        return store_pet_drop(user, roll_pet_element(self._rng, DROP_CHANCE))
