"""回忆篇：军协的分裂。每位已登录玩家独立维护一局，统一路由鉴权。"""
import json
import threading
import time
import uuid

from ..config import VERSION
from ..errors import ApiError
from ..responses import ok
from .base import BaseGame
from .military_club_split_engine import (
    new_run, transition, public_snapshot, RuleError, TERMINAL,
)


class MilitaryClubSplitGame(BaseGame):
    id = "military_club_split"
    meta = {
        "order": 5, "name": "回忆篇：军协的分裂", "tag": "单人剧情谈判", "emoji": "🤝",
        "description": "回到2023年夏天的第一烤场，协调新旧派矛盾，在有限次数内达成协议。",
        "chips": ["隐藏底线", "对话博弈", "多结局"],
        "footer_note": "回忆篇 · 单局约10–15分钟",
        "action_label": "进入回忆", "action_icon": "▶", "status": "available", "theme": "violet",
    }

    def __init__(self):
        self._runs = {}
        self._requests = {}
        self._lock = threading.RLock()

    def validate_score(self, points, round_id, success, body):
        # 本关评级不是积分；拒绝通过旧客户端积分接口冒充本关结算。
        raise ApiError(400, "NEGOTIATION_NO_POINTS", "回忆篇关卡评价不计入账号积分")

    def register_routes(self, router):
        base = "/api/" + self.id
        router.add("GET", base + "/state", self._state, auth=True)
        router.add("POST", base + "/start", self._start, auth=True)
        router.add("POST", base + "/action", self._act, auth=True)
        router.add("POST", base + "/abandon", self._abandon, auth=True)

    @staticmethod
    def _response(ctx, state, duplicate=False):
        return ok(version=VERSION, serverTime=time.time(), me=ctx.username,
                  run=public_snapshot(state), duplicate=duplicate)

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
