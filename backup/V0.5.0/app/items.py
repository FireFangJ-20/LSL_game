"""道具系统：道具目录、玩家道具仓库、道具商店与战斗用药水辅助函数。

玩家道具保存在 admin.json 用户对象的 ``items`` 字段中（可选，旧账号缺失时按空仓库处理）：

  "items": {"pp_potion": 2}     # 道具 id -> 持有数量（非负整数）

规则：
  - 目前商店仅出售「PP药水」：5000 积分一个
  - PP药水在战斗中使用一次，回复当前场上囧哥所有携带技能各 10 PP（不超过技能 PP 上限）
  - 使用 PP 药水占用本回合行动：本回合不能再使用技能，BOSS / 对手仍会照常行动
  - 购买与使用都在 storage.lock 内完成，避免积分 / 库存被并发扣成负数

接口列表（全部需要登录 + 版本校验）：
  GET  /api/items       道具目录、玩家仓库数量与当前积分
  POST /api/items/buy   {"itemId": "pp_potion", "quantity": 1} 花费积分购买道具
"""

from .errors import ApiError
from .responses import ok
from .skills import SKILL_BY_ID

ITEM_PP_POTION = "pp_potion"
PP_RESTORE_AMOUNT = 10
PURCHASE_LIMIT = 99

ITEM_DOU_ER_DUN = "dou_er_dun_file"
DOU_ER_DUN_USES = 3
ITEM_ORDER = (ITEM_PP_POTION, ITEM_DOU_ER_DUN)

ITEM_CATALOG = {
    ITEM_PP_POTION: {
        "id": ITEM_PP_POTION,
        "name": "PP药水",
        "emoji": "🧪",
        "price": 5000,
        "ppRestore": PP_RESTORE_AMOUNT,
        "usage": "battle",
        "short": "回复场上精灵所有技能 10 PP",
        "description": "使用一次，回复场上精灵所有技能各 10 PP（不超过上限）；"
                       "使用药水占用本回合行动，本回合不能使用技能。",
    },
    ITEM_DOU_ER_DUN: {
        "id": ITEM_DOU_ER_DUN, "name": "窦尔墩文件", "emoji": "📘",
        "price": None, "ppRestore": 0, "usage": "stage_04", "purchasable": False,
        "short": "第四关专用 · 沉默大专军士长两回合",
        "description": "通关第三关后在LOL哥真胆大失败并完成特殊剧情获得。永久持有，每局最多使用三次；消耗一次行动，立即解除狂暴并沉默大专军士长两回合（含本回合）。",
    },
}
ITEM_IDS = ITEM_ORDER
ITEM_NAMES = {item_id: ITEM_CATALOG[item_id]["name"] for item_id in ITEM_ORDER}


def _copy_item(definition):
    return {
        "purchasable": definition.get("purchasable", True),
        "id": definition["id"],
        "name": definition["name"],
        "emoji": definition["emoji"],
        "price": definition["price"],
        "ppRestore": definition["ppRestore"],
        "usage": definition["usage"],
        "short": definition["short"],
        "description": definition["description"],
    }


def item_catalog():
    """按 ITEM_ORDER 返回完整道具目录。"""
    return [_copy_item(ITEM_CATALOG[item_id]) for item_id in ITEM_ORDER]


def public_item(item_id):
    definition = ITEM_CATALOG.get(item_id)
    return _copy_item(definition) if definition else None


def user_item_counts(user):
    """返回玩家持有的道具数量（仅包含数量大于 0 的合法道具）。"""
    raw = user.get("items") if isinstance(user, dict) else None
    counts = {}
    if isinstance(raw, dict):
        for item_id in ITEM_ORDER:
            value = raw.get(item_id, 0)
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                counts[item_id] = value
    return counts


def ensure_item_fields(user):
    """确保用户对象存在道具字段；返回 True 表示发生了初始化。"""
    if not isinstance(user.get("items"), dict):
        user["items"] = {}
        return True
    return False


def item_catalog_with_counts(user):
    counts = user_item_counts(user)
    rows = []
    for definition in item_catalog():
        definition["count"] = int(counts.get(definition["id"], 0))
        rows.append(definition)
    return rows


def item_state_payload(storage, user):
    """构造道具接口的公共响应字段。"""
    rows = item_catalog_with_counts(user)
    counts = user_item_counts(user)
    return {
        "items": rows,
        "inventory": {item_id: int(counts.get(item_id, 0)) for item_id in ITEM_ORDER},
        "totalCount": sum(counts.values()),
        "total": len(ITEM_ORDER),
        "user": storage.public_user(user),
    }


def add_item(user, item_id, quantity=1):
    if item_id not in ITEM_CATALOG:
        raise ValueError("unknown item: {}".format(item_id))
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        raise ValueError("quantity must be a positive integer")
    ensure_item_fields(user)
    user["items"][item_id] = int(user["items"].get(item_id, 0)) + quantity
    return user["items"][item_id]


def consume_item(user, item_id, quantity=1):
    """从用户道具仓库扣除数量；数量不足时抛出 409 NO_ITEM，不修改数据。"""
    definition = ITEM_CATALOG.get(item_id)
    if definition is None:
        raise ApiError(400, "INVALID_ITEM", "道具不存在")
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        raise ApiError(400, "INVALID_QUANTITY", "道具数量不合法")
    ensure_item_fields(user)
    current = user["items"].get(item_id, 0)
    if isinstance(current, bool) or not isinstance(current, int):
        current = 0
    if current < quantity:
        raise ApiError(409, "NO_ITEM", "道具仓库中没有足够的【{}】".format(definition["name"]))
    remaining = current - quantity
    if remaining > 0:
        user["items"][item_id] = remaining
    else:
        user["items"].pop(item_id, None)
    return remaining


def consume_item_from_storage(storage, username, item_id, quantity=1):
    """原子扣除用户道具并保存，返回剩余数量。"""
    with storage.lock:
        db = storage.load()
        user = storage.find_user(db, username)
        if not user:
            raise ApiError(401, "UNAUTHORIZED", "登录已过期，请重新登录")
        remaining = consume_item(user, item_id, quantity)
        storage.save(db)
        return remaining


def restore_active_pet_pp(pp_map, skill_ids, amount=PP_RESTORE_AMOUNT):
    """计算场上精灵所有技能回复 PP 后的新 PP 表。

    返回 (new_pp_map, restored_total)，不修改传入的 pp_map。
    每个技能最多回复到技能目录中的 PP 上限。
    """
    new_pp = dict(pp_map or {})
    restored_total = 0
    for skill_id in skill_ids or ():
        if skill_id not in new_pp:
            continue
        definition = SKILL_BY_ID.get(skill_id)
        if definition is None:
            continue
        max_pp = int(definition["pp"])
        before = new_pp.get(skill_id, 0)
        if isinstance(before, bool) or not isinstance(before, int):
            before = 0
        before = max(0, min(max_pp, before))
        after = min(max_pp, before + int(amount))
        new_pp[skill_id] = after
        restored_total += after - before
    return new_pp, restored_total


def register_item_routes(router, storage):
    """注册道具仓库与道具商店接口（全部需要登录 + 版本校验）。"""

    def _require_user(db, username):
        user = storage.find_user(db, username)
        if not user:
            raise ApiError(401, "UNAUTHORIZED", "登录已过期，请重新登录")
        return user

    def handle_items(ctx):
        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            if ensure_item_fields(user):
                storage.save(db)
            payload = item_state_payload(storage, user)
        return ok(**payload)

    def handle_buy(ctx):
        body = ctx.json()
        raw_item_id = body.get("itemId")
        item_id = raw_item_id.strip() if isinstance(raw_item_id, str) else ""
        definition = ITEM_CATALOG.get(item_id)
        if definition is None:
            raise ApiError(400, "INVALID_ITEM", "道具不存在")
        if not definition.get("purchasable", True):
            raise ApiError(403, "ITEM_NOT_FOR_SALE", "该道具只能通过特殊剧情获得")
        quantity = body.get("quantity", 1)
        if (isinstance(quantity, bool) or not isinstance(quantity, int)
                or quantity < 1 or quantity > PURCHASE_LIMIT):
            raise ApiError(400, "INVALID_QUANTITY", "购买数量应为 1–{} 的整数".format(PURCHASE_LIMIT))
        total_cost = int(definition["price"]) * quantity
        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            ensure_item_fields(user)
            points = int(user.get("totalPoints", 0))
            if points < total_cost:
                raise ApiError(
                    409, "INSUFFICIENT_POINTS",
                    "积分不足，购买【{}】需要 {} 积分".format(definition["name"], total_cost),
                )
            user["totalPoints"] = points - total_cost
            add_item(user, item_id, quantity)
            storage.save(db)
            payload = item_state_payload(storage, user)
        return ok(
            message="已花费 {} 积分购买【{}】×{}".format(total_cost, definition["name"], quantity),
            **payload
        )

    router.add("GET", "/api/items", handle_items, auth=True)
    router.add("POST", "/api/items/buy", handle_buy, auth=True)
