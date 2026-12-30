"""子游戏：八圣农贸市场大战（在线 1V1 回合制）。

本文件只做两件事：
  1. 提供大厅卡片元数据（meta）
  2. 把 HTTP 接口适配到纯规则引擎 MarketEngine（app/games/market_engine.py）

接口列表（全部需要登录 + 版本校验）：
  GET  /api/market/state       轮询/心跳，返回农贸市场与对局快照
  GET  /api/market/leaderboard 农贸市场排行榜（获胜场数、胜率）
  POST /api/market/enter   进入农贸市场（满员返回 409 MARKET_FULL）
  POST /api/market/leave   离开农贸市场（对战中离开判负）
  POST /api/market/ready   {"ready": bool} 准备/取消准备/结算后再来一局
  POST /api/market/action      {"skill": "<技能 id>"} 当前回合释放携带技能
                              或 {"action": "switch", "petId": "<囧哥 id>"} 主动切换囧哥（消耗回合）
                              或 {"action": "item", "itemId": "pp_potion"} 使用道具（消耗回合）
  POST /api/market/switch      {"petId": "<囧哥 id>"} 主动切换囧哥（等价于 action=switch）
"""

import time

from ..config import VERSION
from ..errors import ApiError
from ..items import ITEM_CATALOG, consume_item_from_storage, item_catalog_with_counts
from ..pets import backpack_battle_pets, ensure_pets, public_element_meta
from ..responses import ok
from ..skills import public_skill_catalog
from ..titles import public_title_for_user
from .base import BaseGame
from .market_engine import MarketEngine, SKILL_IDS


class MarketGame(BaseGame):
    id = "market"
    meta = {
        "order": 2,
        "name": "八圣农贸市场大战",
        "tag": "在线 1V1",
        "emoji": "⚔️",
        "description": "六项属性、能力等级与 24 个技能！15 秒内选择技能，强化自己、预判对手，胜者独享 10000 积分。",
        "chips": ["❤️ 体力 150~500", "✨ 特攻 100", "💨 速度 100", "🏆 胜者 +10000"],
        "footer_note": "🏆 全服同时仅开放一场对局",
        "action_label": "进入农贸市场",
        "action_icon": "⚔️",
        "status": "available",
        "theme": "warm",
    }

    def __init__(self, storage, rng=None, anti_cheat=None):
        # 通过构造函数显式注入依赖：积分入账 + 随机源 + 技能库读取 + 对局结果记录
        self.storage = storage

        def pets_for(username):
            with storage.lock:
                db = storage.load()
                user = storage.find_user(db, username)
                if not user:
                    return []
                if ensure_pets(user):
                    storage.save(db)
                return backpack_battle_pets(user)

        def title_for(username):
            with storage.lock:
                db = storage.load()
                user = storage.find_user(db, username)
            return public_title_for_user(user) if user else None

        def consume_item(username, item_id):
            consume_item_from_storage(storage, username, item_id)

        self.engine = MarketEngine(
            award_points=storage.award_points,
            rng=rng,
            pets_for=pets_for,
            record_result=storage.record_market_result,
            title_for=title_for,
            reward_guard=anti_cheat.allow_market_reward if anti_cheat is not None else None,
            consume_item=consume_item,
        )

    def register_routes(self, router):
        router.add("GET", "/api/market/leaderboard", self._handle_leaderboard, auth=True)
        router.add("GET", "/api/market/state", self._handle_state, auth=True)
        router.add("POST", "/api/market/enter", self._handle_enter, auth=True)
        router.add("POST", "/api/market/leave", self._handle_leave, auth=True)
        router.add("POST", "/api/market/ready", self._handle_ready, auth=True)
        router.add("POST", "/api/market/action", self._handle_action, auth=True)
        router.add("POST", "/api/market/switch", self._handle_switch, auth=True)

    # ---------- 统一响应包装 ----------
    @staticmethod
    def _response(username, now, data):
        payload = ok(
            version=VERSION,
            serverTime=now,
            me=username,
            skillMeta=public_skill_catalog(),
            elementMeta=public_element_meta(),
        )
        payload.update(data)
        return 200, payload

    # ---------- 接口处理 ----------
    def _handle_leaderboard(self, ctx):
        with self.storage.lock:
            db = self.storage.load()
        board = self.storage.market_leaderboard(db)
        return ok(leaderboard=board, total=len(board))

    def _handle_state(self, ctx):
        now = time.time()
        data = self.engine.state(ctx.username, now)
        return self._response(ctx.username, now, data)

    def _handle_enter(self, ctx):
        now = time.time()
        data = self.engine.enter(ctx.username, now)
        return self._response(ctx.username, now, data)

    def _handle_leave(self, ctx):
        now = time.time()
        data = self.engine.leave(ctx.username, now)
        return self._response(ctx.username, now, data)

    def _handle_ready(self, ctx):
        body = ctx.json()
        ready = body.get("ready")
        if not isinstance(ready, bool):
            raise ApiError(400, "INVALID_READY", "准备状态不合法")
        now = time.time()
        data = self.engine.set_ready(ctx.username, ready, now)
        return self._response(ctx.username, now, data)

    @staticmethod
    def _switch_pet_id(body):
        for key in ("petId", "switchPetId", "pet"):
            value = body.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return ""

    @staticmethod
    def _item_id(body):
        for key in ("itemId", "item"):
            value = body.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return ""

    def _items_for(self, username):
        with self.storage.lock:
            db = self.storage.load()
            user = self.storage.find_user(db, username)
        return item_catalog_with_counts(user) if user else []

    def _handle_action(self, ctx):
        body = ctx.json()
        action = body.get("action") or body.get("type")
        pet_id = self._switch_pet_id(body)
        item_id = self._item_id(body)
        is_item = action in ("item", "use_item") or (
            not body.get("skill") and not pet_id and bool(item_id)
        )
        is_switch = action in ("switch", "switch_pet", "change_pet") or (
            not body.get("skill") and bool(pet_id) and not is_item
        )
        now = time.time()
        if is_item:
            if item_id not in ITEM_CATALOG:
                raise ApiError(400, "INVALID_ITEM", "道具不存在")
            data = self.engine.use_item(ctx.username, item_id, now)
            status, payload = self._response(ctx.username, now, data)
            payload["items"] = self._items_for(ctx.username)
            return status, payload
        if is_switch:
            if not pet_id:
                raise ApiError(400, "INVALID_PET", "请选择要切换的囧哥")
            data = self.engine.switch_pet(ctx.username, pet_id, now)
        else:
            skill = body.get("skill")
            if skill not in SKILL_IDS:
                raise ApiError(400, "INVALID_SKILL", "技能不存在")
            data = self.engine.act(ctx.username, skill, now)
        return self._response(ctx.username, now, data)

    def _handle_switch(self, ctx):
        body = ctx.json()
        pet_id = self._switch_pet_id(body)
        if not pet_id:
            raise ApiError(400, "INVALID_PET", "请选择要切换的囧哥")
        now = time.time()
        data = self.engine.switch_pet(ctx.username, pet_id, now)
        return self._response(ctx.username, now, data)
