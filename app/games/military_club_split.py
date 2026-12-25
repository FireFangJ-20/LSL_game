"""回忆篇：军协的分裂。每位已登录玩家独立维护一局，统一路由鉴权。"""
import json
import threading
import time
import uuid

from ..config import VERSION
from ..errors import ApiError
from ..responses import ok
from ..titles import TITLE_MILITARY_CLUB_SPLIT_S, public_title, unlock_title
from .base import BaseGame
from .military_club_split_engine import (
    new_run, transition, public_snapshot, RuleError, TERMINAL,
)


RATING_POINTS = {"S": 50000, "A": 20000, "B": 10000, "BE": 1000}


class MilitaryClubSplitGame(BaseGame):
    id = "military_club_split"
    meta = {
        "order": 5, "name": "回忆篇：军协的分裂", "tag": "单人剧情谈判", "emoji": "🤝",
        "description": "回到2023年夏天的第一烤场，协调新旧派矛盾，在有限次数内达成协议。",
        "chips": ["隐藏底线", "对话博弈", "多结局"],
        "footer_note": "回忆篇 · 单局约10–15分钟",
        "action_label": "进入回忆", "action_icon": "▶", "status": "available", "theme": "violet",
    }

    def __init__(self, storage):
        self.storage = storage
        self._runs = {}
        self._requests = {}
        self._lock = threading.RLock()

    def validate_score(self, points, round_id, success, body):
        # 账号积分只能由服务端依据最终评级发放，拒绝客户端自行上报。
        raise ApiError(400, "NEGOTIATION_SERVER_SETTLED", "回忆篇积分由服务端结算，不能自行上报")

    def register_routes(self, router):
        base = "/api/" + self.id
        router.add("GET", base + "/state", self._state, auth=True)
        router.add("POST", base + "/start", self._start, auth=True)
        router.add("POST", base + "/action", self._act, auth=True)
        router.add("POST", base + "/abandon", self._abandon, auth=True)

    def _response(self, ctx, state, duplicate=False):
        user_data = None
        if state is not None and state.phase in TERMINAL:
            with self.storage.lock:
                user = self.storage.find_user(self.storage.load(), ctx.username)
                if user is not None:
                    user_data = self.storage.public_user(user)
        return ok(version=VERSION, serverTime=time.time(), me=ctx.username,
                  run=public_snapshot(state), duplicate=duplicate, user=user_data)

    def _state(self, ctx):
        with self._lock:
            return self._response(ctx, self._runs.get(ctx.username))

    def _start(self, ctx):
        data = ctx.json()
        with self._lock:
            state = self._runs.get(ctx.username)
            if state is None or (state.phase in TERMINAL and data.get("restart") is True):
                state = new_run(uuid.uuid4().hex)
                self._runs[ctx.username] = state
                self._requests[ctx.username] = {}
            return self._response(ctx, state)

    def _apply(self, ctx, data):
        if (not isinstance(data.get("actionId"), str) or not 1 <= len(data["actionId"]) <= 128
                or type(data.get("expectedRevision")) is not int
                or not isinstance(data.get("runId"), str)):
            raise ApiError(400, "NEGOTIATION_INVALID_REQUEST", "缺少有效的对局及操作标识")
        username = ctx.username
        with self._lock:
            state = self._runs.get(username)
            if state is None or state.run_id != data["runId"]:
                raise ApiError(409, "NEGOTIATION_NO_RUN", "对局不存在或已被替换，请刷新")
            request_id = data["actionId"]
            signature = json.dumps(data, sort_keys=True, ensure_ascii=False)
            requests = self._requests[username]
            if request_id in requests:
                if requests[request_id] != signature:
                    raise ApiError(409, "NEGOTIATION_ACTION_ID_REUSED", "操作标识已被使用")
                return self._response(ctx, state, duplicate=True)
            if data["expectedRevision"] != state.revision:
                raise ApiError(409, "NEGOTIATION_STALE_STATE", "对局状态已变化，请刷新")
            try:
                updated = transition(state, data)
            except RuleError as exc:
                raise ApiError(409, exc.code, str(exc)) from exc
            # 只在本局首次进入结算状态时发放积分。锁覆盖存储入账和状态提交，
            # 重试、并发请求、重复查询、刷新及返回大厅都不会再次入账。
            if updated.phase in TERMINAL:
                reward = RATING_POINTS[updated.outcome["grade"]] if updated.phase in ("WIN", "LOSS") else 0
                unlocked = []
                if reward:
                    # 积分和首次 S 级称号使用同一次原子存储，避免分开入账。
                    with self.storage.lock:
                        db = self.storage.load()
                        user = self.storage.find_user(db, username)
                        if user is None:
                            raise ApiError(401, "UNAUTHORIZED", "登录已过期，请重新登录")
                        user["totalPoints"] += reward
                        if updated.phase == "WIN" and updated.outcome["grade"] == "S":
                            if unlock_title(user, TITLE_MILITARY_CLUB_SPLIT_S):
                                unlocked.append(public_title(TITLE_MILITARY_CLUB_SPLIT_S))
                        self.storage.save(db)
                updated.outcome["pointsReward"] = reward
                updated.outcome["unlockedTitles"] = unlocked
            self._runs[username] = updated
            requests[request_id] = signature
            return self._response(ctx, updated)

    def _act(self, ctx):
        data = ctx.json()
        if data.get("type") == "abandon":
            raise ApiError(400, "NEGOTIATION_INVALID_ACTION", "请使用确认放弃操作")
        return self._apply(ctx, data)

    def _abandon(self, ctx):
        data = dict(ctx.json())
        if data.get("confirm") is not True:
            raise ApiError(400, "NEGOTIATION_CONFIRM_ABANDON", "请确认放弃当前对局")
        data["type"] = "abandon"
        return self._apply(ctx, data)
