"""技能库：技能目录、已学习/未学习判断、携带选择与学习接口。

技能是跨子游戏共享的核心能力，随用户数据保存在 admin.json 的：
  learnedSkills   已学习的技能 id 列表（旧数据缺失时按默认初始技能处理）
  equippedSkills  当前携带的技能 id 列表（最多 MAX_EQUIPPED_SKILLS 个）

本模块不依赖任何具体子游戏；农贸市场等子游戏通过 effective_equipped_skills(user)
读取玩家携带的技能。
"""

from .errors import ApiError
from .responses import ok

SKILL_CATALOG = (
    {
        "id": "water",
        "name": "流水啦",
        "emoji": "💧",
        "short": "攻击 · 伤害 = 攻击×1.2 − 对方防御",
        "description": "发动攻击：伤害 = 我方攻击 × 1.2 − 对方防御（四舍五入，最低为 0）。",
        "cost": 0,
    },
    {
        "id": "refill",
        "name": "补水啦",
        "emoji": "🥤",
        "short": "强化 · 自身攻击、防御 +20%",
        "description": "自身攻击、防御各提升 20%（按当前值计算并四舍五入，可叠加）。",
        "cost": 0,
    },
    {
        "id": "instant",
        "name": "跟你没玩",
        "emoji": "🎲",
        "short": "豪赌 · 10% 概率直接秒杀",
        "description": "10% 概率直接秒杀对手，未触发则无事发生。",
        "cost": 0,
    },
    {
        "id": "shelter",
        "name": "水流庇护",
        "emoji": "🛡️",
        "short": "防御 · 自身防御 +20%",
        "description": "提升自身 20% 防御（按当前值计算并四舍五入，可叠加）。",
        "cost": 100000,
    },
)

SKILL_ORDER = tuple(item["id"] for item in SKILL_CATALOG)
SKILL_IDS = SKILL_ORDER
SKILL_BY_ID = {item["id"]: item for item in SKILL_CATALOG}
SKILL_NAMES = {item["id"]: item["name"] for item in SKILL_CATALOG}

DEFAULT_LEARNED_SKILLS = ("water", "refill", "instant")
DEFAULT_EQUIPPED_SKILLS = DEFAULT_LEARNED_SKILLS
MAX_EQUIPPED_SKILLS = 4


def effective_learned_skills(user):
    """返回用户已学习的技能 id（按目录顺序），兼容没有 learnedSkills 的旧数据。"""
    raw = user.get("learnedSkills")
    learned = set(DEFAULT_LEARNED_SKILLS)
    if isinstance(raw, list):
        for skill_id in raw:
            if isinstance(skill_id, str) and skill_id in SKILL_BY_ID:
                learned.add(skill_id)
    return [skill_id for skill_id in SKILL_ORDER if skill_id in learned]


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
    return {
        "id": item["id"],
        "name": item["name"],
        "emoji": item["emoji"],
        "short": item["short"],
        "description": item["description"],
        "cost": item["cost"],
        "learned": skill_id in learned,
        "equipped": skill_id in equipped,
    }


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
            storage.save(db)
            payload = _library_fields(storage, user)

        return ok(message="携带技能已更新", **payload)

    router.add("GET", "/api/skills/library", handle_library, auth=True)
    router.add("POST", "/api/skills/learn", handle_learn, auth=True)
    router.add("POST", "/api/skills/equip", handle_equip, auth=True)
