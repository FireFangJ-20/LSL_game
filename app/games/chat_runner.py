"""灵跑，通关计分并抽取囧哥。"""

import random

from ..errors import ApiError
from ..titles import TITLE_SHUI_FEI_ZU_A, unlock_title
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
        "footer_note": "通关最高 5 万分 · 20% 掉落囧哥",
        "action_label": "选择关卡",
        "action_icon": "▶",
        "status": "available",
        "theme": "forest",
    }

    def __init__(self, rng=None):
        self._rng = rng or random.SystemRandom()

    def validate_score(self, points, round_id, success, body):
        if not round_id:
            raise ApiError(400, "INVALID_ROUND", "灵跑结算需要对局标识")
        stage, tired = body.get("stage"), body.get("tired")
        if type(stage) is not int or stage not in (1, 2, 3, 4, 5):
            raise ApiError(400, "INVALID_STAGE", "灵跑关卡无效")
        if stage == 5 and (type(body.get("bossHp")) is not int or body["bossHp"] != 0):
            raise ApiError(400, "INVALID_BOSS", "心魔仍未被击败")
        # 第三关起能升级厌烦上限，减伤技能四舍五入后也可能产生奇数。
        limit = body.get("tiredMax", 100)
        if type(limit) is not int or limit not in (range(100, 201, 20) if stage >= 3 else (100,)):
            raise ApiError(400, "INVALID_POINTS", "灵跑厌烦上限无效")
        if type(tired) is not int or not 0 <= tired < limit or (stage < 3 and tired % 2):
            raise ApiError(400, "INVALID_POINTS", "灵跑厌烦值无效")
        base = stage * 5000
        remaining = 100 * (limit - tired) // limit
        if not success or points != base + remaining * (base // 100):
            raise ApiError(400, "INVALID_POINTS", "灵跑仅结算有效通关得分")

    def on_stage_cleared(self, user, stage):
        if stage == 5:
            unlock_title(user, TITLE_SHUI_FEI_ZU_A)

    def on_score_recorded(self, user, db=None):
        return store_pet_drop(user, roll_pet_element(self._rng, DROP_CHANCE))
