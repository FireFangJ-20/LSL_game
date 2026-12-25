"""称号系统：称号目录、账号称号数据与装配接口。

账号数据保存在 admin.json 用户对象中（均可选，旧账号缺失时按未获得/未装配处理）：
  "unlockedTitles": ["liu_shui_la", ...]   # 已获得的称号 id 列表
  "equippedTitle": "liu_shui_la"           # 当前装配的称号 id，空字符串表示未装配

新增称号时：
  1. 在 TITLE_ORDER / TITLE_CATALOG 中追加一条目录定义；
  2. 在对应玩法/模块中调用 unlock_title(user, title_id) 发放（如 LOL 通关、获得新囧哥）；
  3. 客户端会通过 GET /api/titles 自动读取目录并区分已获得 / 未获得。

接口列表（全部需要登录 + 版本校验）：
  GET  /api/titles         称号目录与当前用户的获得/装配状态
  POST /api/titles/equip   {"titleId": "<称号 id>"} 装配已获得的称号
  POST /api/titles/unequip {} 卸下当前称号
"""

from .errors import ApiError
from .responses import ok

TITLE_LIU_SHUI_LA = "liu_shui_la"
TITLE_JIONG_GE_HE_NI_WAN = "jiong_ge_he_ni_wan"
TITLE_ZOU_CHU_CHU_ZU_WU = "zou_chu_chu_zu_wu"
TITLE_LONG_CHANG_DA_SHU = "long_chang_da_shu"
TITLE_CE_JING_CHE_SI_JI = "ce_jing_che_si_ji"
TITLE_UMEU_QUN_ZHU = "umeu_qun_zhu"
TITLE_CHONG_PO_MENG_JING = "chong_po_meng_jing"
TITLE_KE_KE_XI_LI_DE_JIONG = "ke_ke_xi_li_de_jiong"
TITLE_TONG_LING_KUAI_PAO = "tong_ling_kuai_pao"

TITLE_SHUI_FEI_ZU_A = "shui_fei_zu_a"
TITLE_MILITARY_CLUB_SPLIT_S = "military_club_split_s"

TITLE_ORDER = (
    TITLE_LIU_SHUI_LA,
    TITLE_JIONG_GE_HE_NI_WAN,
    TITLE_ZOU_CHU_CHU_ZU_WU,
    TITLE_LONG_CHANG_DA_SHU,
    TITLE_CE_JING_CHE_SI_JI,
    TITLE_UMEU_QUN_ZHU,
    TITLE_CHONG_PO_MENG_JING,
    TITLE_KE_KE_XI_LI_DE_JIONG,
    TITLE_TONG_LING_KUAI_PAO,
    TITLE_SHUI_FEI_ZU_A,
    TITLE_MILITARY_CLUB_SPLIT_S,
)

TITLE_CATALOG = {
    TITLE_MILITARY_CLUB_SPLIT_S: {
        "id": TITLE_MILITARY_CLUB_SPLIT_S,
        "name": "🥺",
        "emoji": "",
        "theme": "story",
        "description": "以 S 级通关回忆篇：军协的分裂",
    },
    TITLE_LIU_SHUI_LA: {
        "id": TITLE_LIU_SHUI_LA,
        "name": "流水啦！",
        "emoji": "💧",
        "theme": "water",
        "description": "成功进行一次 LOL哥真胆大游戏即可获得",
    },
    TITLE_JIONG_GE_HE_NI_WAN: {
        "id": TITLE_JIONG_GE_HE_NI_WAN,
        "name": "囧哥和你玩",
        "emoji": "🐣",
        "theme": "pet",
        "description": "成功获得一只新的囧哥即可获得",
    },
    TITLE_ZOU_CHU_CHU_ZU_WU: {
        "id": TITLE_ZOU_CHU_CHU_ZU_WU,
        "name": "走出出租屋",
        "emoji": "🚪",
        "theme": "story",
        "description": "通关流水之殇第一关「突破出租屋」即可获得",
    },
    TITLE_LONG_CHANG_DA_SHU: {
        "id": TITLE_LONG_CHANG_DA_SHU,
        "name": "隆昌大叔",
        "emoji": "🏭",
        "theme": "story",
        "description": "通关流水之殇第二关「新厂房之战」即可获得",
    },
    TITLE_CE_JING_CHE_SI_JI: {
        "id": TITLE_CE_JING_CHE_SI_JI,
        "name": "测井车司机",
        "emoji": "🚚",
        "theme": "story",
        "description": "通关流水之殇第三关「测井之道」即可获得",
    },
    TITLE_UMEU_QUN_ZHU: {
        "id": TITLE_UMEU_QUN_ZHU,
        "name": "UMEU群主",
        "emoji": "👑",
        "theme": "story",
        "description": "通关流水之殇第四关「仙贝的试炼」即可获得",
    },
    TITLE_CHONG_PO_MENG_JING: {
        "id": TITLE_CHONG_PO_MENG_JING,
        "name": "冲破梦境",
        "emoji": "🌅",
        "theme": "story",
        "description": "通关流水之殇外传第一关「囧哥的幻境」即可获得",
    },
    TITLE_KE_KE_XI_LI_DE_JIONG: {
        "id": TITLE_KE_KE_XI_LI_DE_JIONG,
        "name": "可可吸李的囧",
        "emoji": "🍫",
        "theme": "pet",
        "description": "得到一只可可系的囧哥即可获得",
    },
    TITLE_SHUI_FEI_ZU_A: {
        "id": TITLE_SHUI_FEI_ZU_A,
        "name": "水肥足啊",
        "emoji": "🌊",
        "theme": "water",
        "description": "在灵跑第五关击败心魔，完成第一大关",
    },
    TITLE_TONG_LING_KUAI_PAO: {
        "id": TITLE_TONG_LING_KUAI_PAO,
        "name": "统领快跑",
        "emoji": "🏃",
        "theme": "pet",
        "description": "背包里放满六只囧哥即可获得",
    },
}


def _copy_title(definition):
    return {
        "id": definition["id"],
        "name": definition["name"],
        "emoji": definition["emoji"],
        "theme": definition["theme"],
        "description": definition["description"],
    }


def title_catalog():
    """按 TITLE_ORDER 返回完整称号目录（公开字段，含获得条件）。"""
    return [_copy_title(TITLE_CATALOG[title_id]) for title_id in TITLE_ORDER]


def public_title(title_id):
    """返回用于排行榜/对战房间展示的公开称号对象；不存在或为空返回 None。"""
    definition = TITLE_CATALOG.get(title_id)
    if not definition:
        return None
    return _copy_title(definition)


def owned_title_ids(user):
    """返回用户已获得的称号 id（按目录顺序，忽略失效字段）。"""
    raw = user.get("unlockedTitles") if isinstance(user, dict) else None
    owned = set()
    if isinstance(raw, list):
        for title_id in raw:
            if isinstance(title_id, str) and title_id in TITLE_CATALOG:
                owned.add(title_id)
    return [title_id for title_id in TITLE_ORDER if title_id in owned]


def ensure_title_fields(user):
    """确保用户对象存在称号字段；返回 True 表示发生了初始化。"""
    changed = False
    if not isinstance(user.get("unlockedTitles"), list):
        user["unlockedTitles"] = []
        changed = True
    if not isinstance(user.get("equippedTitle"), str):
        user["equippedTitle"] = ""
        changed = True
    return changed


def unlock_title(user, title_id):
    """给用户发放称号；新获得返回 True，已拥有或称号不存在返回 False。"""
    if title_id not in TITLE_CATALOG:
        raise ValueError("unknown title: {}".format(title_id))
    ensure_title_fields(user)
    owned = owned_title_ids(user)
    if title_id in owned:
        return False
    owned.append(title_id)
    owned_set = set(owned)
    user["unlockedTitles"] = [item for item in TITLE_ORDER if item in owned_set]
    return True


def equipped_title_id(user):
    """返回用户当前装配且合法的称号 id；未装配返回空字符串。"""
    if not isinstance(user, dict):
        return ""
    raw = user.get("equippedTitle")
    if not isinstance(raw, str) or raw not in TITLE_CATALOG:
        return ""
    if raw not in owned_title_ids(user):
        return ""
    return raw


def public_title_for_user(user):
    """返回用户当前装配称号的公开对象；未装配返回 None。"""
    title_id = equipped_title_id(user)
    return public_title(title_id) if title_id else None


def title_state_payload(storage, user):
    """构造称号接口的公共响应字段。"""
    owned = owned_title_ids(user)
    owned_set = set(owned)
    equipped_id = equipped_title_id(user)
    titles = []
    for definition in title_catalog():
        title_id = definition["id"]
        obtained = title_id in owned_set
        definition["obtained"] = obtained
        definition["equipped"] = obtained and title_id == equipped_id
        titles.append(definition)
    return {
        "titles": titles,
        "unlockedTitles": owned,
        "equippedTitle": equipped_id,
        "equippedTitleInfo": public_title(equipped_id) if equipped_id else None,
        "obtainedCount": len(owned),
        "total": len(TITLE_ORDER),
        "user": storage.public_user(user),
    }


def register_title_routes(router, storage):
    """注册称号目录与装配接口（全部需要登录 + 版本校验）。"""

    def _require_user(db, username):
        user = storage.find_user(db, username)
        if not user:
            raise ApiError(401, "UNAUTHORIZED", "登录已过期，请重新登录")
        return user

    def handle_titles(ctx):
        from .pets import sync_pet_titles
        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            if sync_pet_titles(user):
                storage.save(db)
            payload = title_state_payload(storage, user)
        return ok(**payload)

    def handle_equip(ctx):
        body = ctx.json()
        raw = body.get("titleId")
        title_id = raw.strip() if isinstance(raw, str) else ""
        if not title_id or title_id not in TITLE_CATALOG:
            raise ApiError(400, "INVALID_TITLE", "称号不存在")
        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            ensure_title_fields(user)
            if title_id not in owned_title_ids(user):
                name = TITLE_CATALOG[title_id]["name"]
                raise ApiError(409, "TITLE_NOT_OWNED", "尚未获得称号【{}】".format(name))
            user["equippedTitle"] = title_id
            storage.save(db)
            payload = title_state_payload(storage, user)
        name = TITLE_CATALOG[title_id]["name"]
        return ok(message="已装配称号【{}】".format(name), **payload)

    def handle_unequip(ctx):
        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            ensure_title_fields(user)
            user["equippedTitle"] = ""
            storage.save(db)
            payload = title_state_payload(storage, user)
        return ok(message="已卸下称号", **payload)

    router.add("GET", "/api/titles", handle_titles, auth=True)
    router.add("POST", "/api/titles/equip", handle_equip, auth=True)
    router.add("POST", "/api/titles/unequip", handle_unequip, auth=True)
