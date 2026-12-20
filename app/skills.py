"""技能库：技能目录、已学习/未学习判断、携带选择与学习接口。

技能是跨子游戏共享的核心能力，随用户数据保存在 admin.json 的：
  learnedSkills   已学习的技能 id 列表（旧数据缺失或为旧版技能 id 时按默认初始技能处理）
  equippedSkills  当前携带的技能 id 列表（最多 MAX_EQUIPPED_SKILLS 个）

v0.2.3 技能规则：
  - 初始默认学习并携带前 4 个技能
  - 之后每个新技能学习花费 20000 积分，且必须按目录顺序依次解锁
  - 对局中每个技能有各自的使用次数（PP）限制

本模块不依赖任何具体子游戏；农贸市场等子游戏通过 effective_equipped_skills(user)
读取玩家携带的技能。
"""

from .errors import ApiError
from .responses import ok

UNLOCK_COST = 20000

SKILL_CATALOG = (
    {
        "id": "ai_dui_le",
        "name": "诶对了",
        "emoji": "💬",
        "type": "physical",
        "type_label": "物攻",
        "power": 1.6,
        "pp": 40,
        "cost": 0,
        "short": "物攻 · 威力 1.6 · PP 40",
        "description": "物理攻击：伤害 = 1.6 × 攻击 − 对方防御。",
    },
    {
        "id": "po_jie",
        "name": "破解",
        "emoji": "🔓",
        "type": "status",
        "type_label": "属性",
        "power": None,
        "pp": 15,
        "cost": 0,
        "short": "属性 · 对方防御、特防等级 -1",
        "description": "100% 改变对方防御、特防等级各 -1。",
    },
    {
        "id": "pao_bu",
        "name": "跑步",
        "emoji": "🏃",
        "type": "special",
        "type_label": "特攻",
        "power": 1.6,
        "pp": 30,
        "cost": 0,
        "short": "特攻 · 威力 1.6 · 15% 对方特攻 -1",
        "description": "特殊攻击：威力 1.6；15% 概率改变对方特攻等级 -1。",
    },
    {
        "id": "bu_shui_la",
        "name": "补水啦",
        "emoji": "💧",
        "type": "status",
        "type_label": "属性",
        "power": None,
        "pp": 20,
        "cost": 0,
        "short": "属性 · 自身防御、特防等级 +1",
        "description": "100% 改变自身防御、特防等级各 +1。",
    },
    {
        "id": "tu_ran_hao_qi",
        "name": "突然好奇",
        "emoji": "❓",
        "type": "physical",
        "type_label": "物攻",
        "power": 1.7,
        "pp": 25,
        "cost": UNLOCK_COST,
        "short": "物攻 · 威力 1.7",
        "description": "物理攻击：伤害 = 1.7 × 攻击 − 对方防御。",
    },
    {
        "id": "mo_hei",
        "name": "抹黑",
        "emoji": "🌑",
        "type": "special",
        "type_label": "特攻",
        "power": 1.5,
        "pp": 15,
        "cost": UNLOCK_COST,
        "short": "特攻 · 威力 1.5 · 吸血 1/2",
        "description": "特殊攻击：威力 1.5；回复造成伤害一半的体力。",
    },
    {
        "id": "ca_han",
        "name": "擦汗",
        "emoji": "😅",
        "type": "status",
        "type_label": "属性",
        "power": None,
        "pp": 10,
        "cost": UNLOCK_COST,
        "short": "属性 · 2 回合内直接攻击必定致命一击",
        "description": "使自身在接下来的 2 回合中每次直接攻击必定致命一击。",
    },
    {
        "id": "yao_yan",
        "name": "谣言",
        "emoji": "🗣️",
        "type": "special",
        "type_label": "特攻",
        "power": 1.9,
        "pp": 10,
        "cost": UNLOCK_COST,
        "short": "特攻 · 威力 1.9",
        "description": "特殊攻击：伤害 = 1.9 × 特攻 − 对方特防。",
    },
    {
        "id": "tian_yuan_cui_ji_bao",
        "name": "田园脆鸡堡",
        "emoji": "🍔",
        "type": "status",
        "type_label": "属性",
        "power": None,
        "pp": 10,
        "cost": UNLOCK_COST,
        "short": "属性 · 5 回合内特攻伤害减半",
        "description": "5 回合内自身受到的特殊攻击伤害减半。",
    },
    {
        "id": "chuan_xi",
        "name": "喘息",
        "emoji": "😮‍💨",
        "type": "special",
        "type_label": "特攻",
        "power": 1.9,
        "pp": 10,
        "cost": UNLOCK_COST,
        "short": "特攻 · 威力 1.9 · 3 回合内每回合回复 30",
        "description": "特殊攻击：威力 1.9；3 回合内每回合回复 30 点固定体力值。",
    },
    {
        "id": "xiao_niu",
        "name": "小牛",
        "emoji": "🐮",
        "type": "status",
        "type_label": "属性",
        "power": None,
        "pp": 10,
        "cost": UNLOCK_COST,
        "short": "属性 · 5 回合内物理伤害减半",
        "description": "5 回合内自身受到的物理攻击伤害减半。",
    },
    {
        "id": "jian_mao",
        "name": "捡毛",
        "emoji": "🪶",
        "type": "physical",
        "type_label": "物攻",
        "power": 2.9,
        "pp": 10,
        "cost": UNLOCK_COST,
        "short": "物攻 · 威力 2.9 · 10% 对方防御 -1",
        "description": "物理攻击：威力 2.9；10% 概率改变对方防御等级 -1。",
    },
    {
        "id": "ni_feng_niao",
        "name": "逆风尿",
        "emoji": "🌬️",
        "type": "special",
        "type_label": "特攻",
        "power": 2.6,
        "pp": 5,
        "cost": UNLOCK_COST,
        "short": "特攻 · 威力 2.6 · 3 回合内每回合额外 -50",
        "description": "特殊攻击：威力 2.6；3 回合内每回合额外减少对方 50 点固定体力值。",
    },
    {
        "id": "ji_ta_tan_chang",
        "name": "吉他弹唱",
        "emoji": "🎸",
        "type": "status",
        "type_label": "属性",
        "power": None,
        "pp": 10,
        "cost": UNLOCK_COST,
        "short": "属性 · 自身防御、特防、速度等级 +2",
        "description": "100% 改变自身防御、特防、速度等级各 +2。",
    },
    {
        "id": "gen_ni_mei_wan",
        "name": "跟你没完",
        "emoji": "⚔️",
        "type": "physical",
        "type_label": "物攻",
        "power": 3.5,
        "pp": 5,
        "cost": UNLOCK_COST,
        "short": "物攻 · 威力 3.5",
        "description": "物理攻击：伤害 = 3.5 × 攻击 − 对方防御。",
    },
    {
        "id": "guai_dan_ke_ke_qiu",
        "name": "怪诞可可球",
        "emoji": "🍬",
        "type": "special",
        "type_label": "特攻",
        "power": 3.5,
        "pp": 5,
        "cost": UNLOCK_COST,
        "short": "特攻 · 威力 3.5 · 吸血 1/8",
        "description": "特殊攻击：威力 3.5；回复造成伤害 1/8 的体力。",
    },
)

SKILL_ORDER = tuple(item["id"] for item in SKILL_CATALOG)
SKILL_IDS = SKILL_ORDER
SKILL_BY_ID = {item["id"]: item for item in SKILL_CATALOG}
SKILL_NAMES = {item["id"]: item["name"] for item in SKILL_CATALOG}

DEFAULT_LEARNED_SKILLS = SKILL_ORDER[:4]
DEFAULT_EQUIPPED_SKILLS = DEFAULT_LEARNED_SKILLS
MAX_EQUIPPED_SKILLS = 4


def effective_learned_skills(user):
    """返回用户已学习的技能 id（按目录顺序），只保留连续的解锁前缀。

    兼容没有 learnedSkills 或保存了旧版本技能 id 的数据：始终包含默认前 4 个技能；
    新技能必须按目录顺序依次学习，出现断层时忽略断层之后的技能。
    """
    raw = user.get("learnedSkills")
    known = set(DEFAULT_LEARNED_SKILLS)
    if isinstance(raw, list):
        for skill_id in raw:
            if isinstance(skill_id, str) and skill_id in SKILL_BY_ID:
                known.add(skill_id)
    learned = []
    for skill_id in SKILL_ORDER:
        if skill_id not in known:
            break
        learned.append(skill_id)
    if len(learned) < len(DEFAULT_LEARNED_SKILLS):
        learned = list(DEFAULT_LEARNED_SKILLS)
    return learned


def effective_equipped_skills(user):
    """返回用户当前携带的技能 id（最多 4 个），保证至少携带 1 个可用技能。"""
    learned = effective_learned_skills(user)
    learned_set = set(learned)
    raw = user.get("equippedSkills")
    equipped = []
    if isinstance(raw, list):
        for skill_id in raw:
            if isinstance(skill_id, str) and skill_id in learned_set and skill_id not in equipped:
                equipped.append(skill_id)
                if len(equipped) >= MAX_EQUIPPED_SKILLS:
                    break
    if not equipped:
        equipped = [skill_id for skill_id in DEFAULT_EQUIPPED_SKILLS if skill_id in learned_set]
    return equipped[:MAX_EQUIPPED_SKILLS]


def _public_skill(skill_id, learned, equipped):
    item = SKILL_BY_ID[skill_id]
    index = SKILL_ORDER.index(skill_id)
    previous_id = SKILL_ORDER[index - 1] if index > 0 else None
    unlockable = skill_id in learned or previous_id is None or previous_id in learned
    return {
        "id": item["id"],
        "name": item["name"],
        "emoji": item["emoji"],
        "type": item["type"],
        "typeLabel": item["type_label"],
        "power": item["power"],
        "pp": item["pp"],
        "short": item["short"],
        "description": item["description"],
        "cost": item["cost"],
        "learned": skill_id in learned,
        "equipped": skill_id in equipped,
        "unlockable": unlockable,
        "previousId": previous_id,
        "previousName": SKILL_NAMES.get(previous_id) if previous_id else None,
    }


def public_skill_catalog():
    """给子游戏客户端使用的技能基础信息表（不包含玩家个人学习/携带状态）。"""
    catalog = {}
    for item in SKILL_CATALOG:
        catalog[item["id"]] = {
            "id": item["id"],
            "name": item["name"],
            "emoji": item["emoji"],
            "type": item["type"],
            "typeLabel": item["type_label"],
            "power": item["power"],
            "pp": item["pp"],
            "short": item["short"],
            "description": item["description"],
        }
    return catalog


def public_skill_states(learned_ids, equipped_ids):
    """按技能目录顺序返回带学习/携带/解锁状态的技能列表（供囧哥详情复用）。"""
    learned_set = set(learned_ids or [])
    equipped_set = set(equipped_ids or [])
    return [_public_skill(skill_id, learned_set, equipped_set) for skill_id in SKILL_ORDER]


def _library_fields(storage, user):
    learned_ids = effective_learned_skills(user)
    equipped_ids = effective_equipped_skills(user)
    learned_set = set(learned_ids)
    equipped_set = set(equipped_ids)
    skills = [_public_skill(skill_id, learned_set, equipped_set) for skill_id in SKILL_ORDER]
    return {
        "limit": MAX_EQUIPPED_SKILLS,
        "equipped": equipped_ids,
        "learned": [skill for skill in skills if skill["learned"]],
        "unlearned": [skill for skill in skills if not skill["learned"]],
        "skills": skills,
        "user": storage.public_user(user),
    }


def register_skill_routes(router, storage):
    """注册技能库接口（全部需要登录 + 版本校验）。"""

    def _require_user(db, username):
        user = storage.find_user(db, username)
        if not user:
            raise ApiError(401, "UNAUTHORIZED", "登录已过期，请重新登录")
        return user

    def handle_library(ctx):
        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            return ok(**_library_fields(storage, user))

    def handle_learn(ctx):
        body = ctx.json()
        skill_id = body.get("skillId")
        if not isinstance(skill_id, str):
            raise ApiError(400, "INVALID_SKILL", "技能不存在")
        skill_id = skill_id.strip()
        definition = SKILL_BY_ID.get(skill_id)
        if not definition:
            raise ApiError(400, "INVALID_SKILL", "技能不存在")

        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            learned = effective_learned_skills(user)
            if skill_id in learned:
                raise ApiError(409, "SKILL_ALREADY_LEARNED", "你已经学会了【{}】".format(definition["name"]))
            index = SKILL_ORDER.index(skill_id)
            if index > 0:
                previous_id = SKILL_ORDER[index - 1]
                if previous_id not in learned:
                    raise ApiError(
                        409,
                        "SKILL_LOCKED",
                        "需要先学习【{}】才能学习【{}】".format(SKILL_NAMES[previous_id], definition["name"]),
                    )
            cost = int(definition["cost"])
            if user["totalPoints"] < cost:
                raise ApiError(
                    400,
                    "INSUFFICIENT_POINTS",
                    "积分不足，学习【{}】需要 {} 积分".format(definition["name"], cost),
                )
            user["totalPoints"] -= cost
            learned_set = set(learned)
            learned_set.add(skill_id)
            user["learnedSkills"] = [sid for sid in SKILL_ORDER if sid in learned_set]
            user["equippedSkills"] = effective_equipped_skills(user)
            # v0.2.5：旧技能库接口同步作用于当前装配的囧哥，保持与宠物技能独立存储兼容
            from .pets import sync_legacy_skills_to_assembled_pet
            sync_legacy_skills_to_assembled_pet(user, learned=True)
            storage.save(db)
            payload = _library_fields(storage, user)

        return ok(message="学习成功！已学会【{}】".format(definition["name"]), **payload)

    def handle_equip(ctx):
        body = ctx.json()
        skills = body.get("skills")
        if not isinstance(skills, list) or any(not isinstance(item, str) or not item.strip() for item in skills):
            raise ApiError(400, "INVALID_SKILLS", "携带技能列表格式不正确")
        normalized = [item.strip() for item in skills]
        if not normalized:
            raise ApiError(400, "MIN_EQUIPPED", "至少需要携带 1 个技能")
        if len(normalized) > MAX_EQUIPPED_SKILLS:
            raise ApiError(400, "TOO_MANY_SKILLS", "最多只能携带 {} 个技能".format(MAX_EQUIPPED_SKILLS))
        if len(set(normalized)) != len(normalized):
            raise ApiError(400, "DUPLICATE_SKILLS", "携带技能不能重复")
        for skill_id in normalized:
            if skill_id not in SKILL_BY_ID:
                raise ApiError(400, "INVALID_SKILL", "技能不存在")

        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            learned = effective_learned_skills(user)
            learned_set = set(learned)
            for skill_id in normalized:
                if skill_id not in learned_set:
                    raise ApiError(
                        409,
                        "SKILL_NOT_LEARNED",
                        "尚未学习【{}】，无法携带".format(SKILL_NAMES[skill_id]),
                    )
            user["learnedSkills"] = learned
            user["equippedSkills"] = normalized
            from .pets import sync_legacy_skills_to_assembled_pet
            sync_legacy_skills_to_assembled_pet(user, equipped=True)
            storage.save(db)
            payload = _library_fields(storage, user)

        return ok(message="携带技能已更新", **payload)

    router.add("GET", "/api/skills/library", handle_library, auth=True)
    router.add("POST", "/api/skills/learn", handle_learn, auth=True)
    router.add("POST", "/api/skills/equip", handle_equip, auth=True)
