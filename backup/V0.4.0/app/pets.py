"""囧哥系统：系别克制、隆昌厂房（仓库）、统领C16（背包）与每只囧哥独立技能。

数据随用户保存在 admin.json 的 ``pets`` 字段中（数组，允许大量同系别囧哥）：

  {
    "id": "pet_0001",                     # 每只囧哥独立唯一的 id
    "element": "water|fire|grass|coco",   # 系别
    "location": "backpack|warehouse",     # 统领C16 / 隆昌厂房
    "assembled": true,                    # 是否背包中的当前装配首发
    "level": 1,                           # 等级 1–4，只影响体力
    "learnedSkills": [...],               # 这只囧哥单独学会的技能（有序前缀）
    "equippedSkills": [...]               # 这只囧哥当前携带的技能（最多 4 个）
  }

规则：
  - 所有用户初始在统领C16（背包）中有 3 只囧哥：水系、火系、草系，初始 1 级，默认学会/携带前 4 个技能
  - 统领C16 最多存放 6 只，隆昌厂房最多存放 40 只
  - 每只囧哥独立保存等级（1–4 级），等级只改变体力：1级 150、2级 200、3级 300、4级 500；
    每升一级消耗 50000 积分，最高 4 级
  - 每只囧哥的技能互相独立：旧技能按目录顺序解锁并花费积分；
    新技能按前置技能或击败指定 BOSS 解锁，具体条件由 app/skills.py 定义
  - 水火草循环克制（水克火、火克草、草克水），可可系克制水火草全部其他系，克制伤害 ×1.4
  - 每只囧哥的 id 独立，因此同系别囧哥不会互相覆盖信息
"""

from .errors import ApiError
from .responses import ok
from .titles import (
    TITLE_JIONG_GE_HE_NI_WAN,
    TITLE_KE_KE_XI_LI_DE_JIONG,
    TITLE_TONG_LING_KUAI_PAO,
    unlock_title,
)
from .skills import (
    DEFAULT_EQUIPPED_SKILLS,
    DEFAULT_LEARNED_SKILLS,
    MAX_EQUIPPED_SKILLS,
    SKILL_BY_ID,
    SKILL_NAMES,
    SKILL_ORDER,
    effective_equipped_skills,
    effective_learned_skills,
    public_skill_catalog,
    public_skill_states,
    skill_prerequisite,
    skill_required_boss,
    skill_unlocked_for_user,
)

ELEMENT_ORDER = ("water", "fire", "grass", "coco")
DROP_ELEMENT_TABLE = (
    ("water", 0.30), ("fire", 0.30), ("grass", 0.30), ("coco", 0.10),
)


def roll_pet_element(rng, chance):
    """各游戏决定通关掉率，掉落后的系别分布统一。"""
    if rng.random() >= chance:
        return None
    roll = rng.random()
    acc = 0.0
    for element, weight in DROP_ELEMENT_TABLE:
        acc += weight
        if roll < acc:
            return element
    return DROP_ELEMENT_TABLE[-1][0]


def store_pet_drop(user, element):
    if element is None:
        return None
    try:
        return public_pet(add_pet(user, element, location="warehouse"))
    except ApiError as exc:
        if exc.code != "WAREHOUSE_FULL":
            raise
        return None


ELEMENT_INFO = {
    "water": {
        "id": "water",
        "label": "水系",
        "emoji": "💧",
        "counters": ("fire",),
        "description": "克制火系，被草系与可可系克制",
    },
    "fire": {
        "id": "fire",
        "label": "火系",
        "emoji": "🔥",
        "counters": ("grass",),
        "description": "克制草系，被水系与可可系克制",
    },
    "grass": {
        "id": "grass",
        "label": "草系",
        "emoji": "🌿",
        "counters": ("water",),
        "description": "克制水系，被火系与可可系克制",
    },
    "coco": {
        "id": "coco",
        "label": "可可系",
        "emoji": "🍫",
        "counters": ("water", "fire", "grass"),
        "description": "克制水系、火系、草系全部其他系别",
    },
}
COUNTER_MULTIPLIER = 1.4
PET_NAME = "囧哥"
DEFAULT_PET_ELEMENTS = ("water", "fire", "grass")
BACKPACK_LOCATION = "backpack"
WAREHOUSE_LOCATION = "warehouse"
LOCATIONS = (BACKPACK_LOCATION, WAREHOUSE_LOCATION)
LOCATION_LABELS = {
    BACKPACK_LOCATION: "统领C16",
    WAREHOUSE_LOCATION: "隆昌厂房",
}
BACKPACK_CAPACITY = 6
WAREHOUSE_CAPACITY = 40

# 精灵等级系统：1–4 级，只改变体力；每升一级消耗 50000 积分
PET_LEVEL_MIN = 1
PET_LEVEL_MAX = 4
PET_LEVEL_HP = {
    1: 150,
    2: 200,
    3: 300,
    4: 500,
}
PET_LEVEL_UP_COST = 50000


def effective_level(pet):
    """返回囧哥等级；旧数据缺失或非法时按 1 级处理。"""
    raw = pet.get("level") if isinstance(pet, dict) else None
    if isinstance(raw, bool) or not isinstance(raw, int) or raw not in PET_LEVEL_HP:
        return PET_LEVEL_MIN
    return raw


def pet_level_hp(level):
    """返回指定等级对应的体力上限。"""
    if isinstance(level, bool) or not isinstance(level, int):
        try:
            level = int(level)
        except (TypeError, ValueError):
            level = PET_LEVEL_MIN
    return PET_LEVEL_HP.get(level, PET_LEVEL_HP[PET_LEVEL_MIN])


def public_level_meta():
    """等级规则元数据（客户端展示与校验使用）。"""
    return {
        "minLevel": PET_LEVEL_MIN,
        "maxLevel": PET_LEVEL_MAX,
        "levelUpCost": PET_LEVEL_UP_COST,
        "levels": [
            {"level": level, "hp": PET_LEVEL_HP[level]}
            for level in sorted(PET_LEVEL_HP)
        ],
    }


def element_info(element):
    return ELEMENT_INFO.get(element)


def element_label(element):
    info = ELEMENT_INFO.get(element)
    return info["label"] if info else "无系别"


def element_emoji(element):
    info = ELEMENT_INFO.get(element)
    return info["emoji"] if info else "❓"


def element_counters(attacker, defender):
    """攻击方系别是否克制防守方系别（可可系不与可可系互相克制）。"""
    if not attacker or not defender or attacker == defender:
        return False
    info = ELEMENT_INFO.get(attacker)
    return bool(info and defender in info["counters"])


def element_multiplier(attacker, defender):
    """系别克制伤害倍率：克制时 ×1.4，否则 ×1.0。"""
    return COUNTER_MULTIPLIER if element_counters(attacker, defender) else 1.0


def public_element_meta():
    elements = []
    for element in ELEMENT_ORDER:
        info = ELEMENT_INFO[element]
        counters = list(info["counters"])
        weak_to = [
            other for other in ELEMENT_ORDER
            if other != element and element_counters(other, element)
        ]
        elements.append({
            "id": element,
            "label": info["label"],
            "emoji": info["emoji"],
            "counters": counters,
            "counterLabels": [ELEMENT_INFO[item]["label"] for item in counters],
            "weakTo": weak_to,
            "weakToLabels": [ELEMENT_INFO[item]["label"] for item in weak_to],
            "description": info["description"],
        })
    return {"multiplier": COUNTER_MULTIPLIER, "elements": elements}


# ============================================================
# 数据构造与迁移
# ============================================================
def make_pet(pet_id, element, location=BACKPACK_LOCATION, assembled=False,
             learned=None, equipped=None, level=PET_LEVEL_MIN):
    if isinstance(level, bool) or not isinstance(level, int) or level not in PET_LEVEL_HP:
        level = PET_LEVEL_MIN
    learned_skills = list(learned) if learned is not None else list(DEFAULT_LEARNED_SKILLS)
    if equipped is None:
        equipped_skills = list(learned_skills[:MAX_EQUIPPED_SKILLS])
    else:
        equipped_skills = list(equipped)
    return {
        "id": pet_id,
        "element": element,
        "location": location,
        "assembled": bool(assembled),
        "level": level,
        "learnedSkills": learned_skills,
        "equippedSkills": equipped_skills,
    }


def default_pets():
    """新用户 / 旧数据迁移时的初始 3 只囧哥：水、火、草，全部在统领C16。"""
    pets = []
    for index, element in enumerate(DEFAULT_PET_ELEMENTS, start=1):
        pets.append(make_pet(
            "pet_{:04d}".format(index),
            element,
            location=BACKPACK_LOCATION,
            assembled=(index == 1),
        ))
    return pets


def ensure_pets(user):
    """确保用户存在 pets 字段；旧账号首次访问时初始化为背包中的水火草三只。

    返回 True 表示发生了初始化（调用方可以保存回 admin.json）。
    """
    if not isinstance(user.get("pets"), list):
        user["pets"] = default_pets()
        return True
    return False


def _allocate_pet_id(user):
    used = set()
    max_seq = 0
    for pet in user.get("pets") or []:
        pet_id = pet.get("id")
        if not isinstance(pet_id, str):
            continue
        used.add(pet_id)
        if pet_id.startswith("pet_") and pet_id[4:].isdigit():
            max_seq = max(max_seq, int(pet_id[4:]))
    seq = max_seq + 1
    while "pet_{:04d}".format(seq) in used:
        seq += 1
    return "pet_{:04d}".format(seq)


def normalize_pet(pet):
    """把单只囧哥的等级与学习/携带技能规范为合法值。"""
    learned = effective_learned_skills(pet)
    equipped = effective_equipped_skills(pet)
    pet["level"] = effective_level(pet)
    pet["learnedSkills"] = list(learned)
    pet["equippedSkills"] = list(equipped)
    pet["assembled"] = bool(pet.get("assembled"))
    return pet


def effective_assembled_id(user):
    """当前首发的囧哥（只可能在背包中）：优先显式标记，否则取背包第一只。"""
    backpack = [p for p in (user.get("pets") or []) if p.get("location") == BACKPACK_LOCATION]
    for pet in backpack:
        if pet.get("assembled"):
            return pet["id"]
    return backpack[0]["id"] if backpack else None


def normalize_assembly(user):
    """保证背包中恰好有一只装配（首发）囧哥；空背包则全部取消装配。"""
    assembled_id = effective_assembled_id(user)
    for pet in user.get("pets") or []:
        pet["assembled"] = bool(
            pet.get("location") == BACKPACK_LOCATION and pet.get("id") == assembled_id
        )
    return assembled_id


def find_pet(user, pet_id):
    for pet in user.get("pets") or []:
        if pet.get("id") == pet_id:
            return pet
    return None


def count_location(user, location):
    return sum(1 for pet in (user.get("pets") or []) if pet.get("location") == location)


def sync_pet_titles(user):
    """按当前囧哥状态补发条件型称号；返回 True 表示有新称号发放。"""
    if not isinstance(user, dict) or not isinstance(user.get("pets"), list):
        return False
    changed = False
    if any(isinstance(pet, dict) and pet.get("element") == "coco" for pet in user["pets"]):
        if unlock_title(user, TITLE_KE_KE_XI_LI_DE_JIONG):
            changed = True
    if count_location(user, BACKPACK_LOCATION) >= BACKPACK_CAPACITY:
        if unlock_title(user, TITLE_TONG_LING_KUAI_PAO):
            changed = True
    return changed


def add_pet(user, element, location=WAREHOUSE_LOCATION, level=PET_LEVEL_MIN):
    """服务端内部/测试用：为用户新增一只囧哥并返回它（校验系别、容量与等级）。"""
    if element not in ELEMENT_INFO:
        raise ApiError(400, "INVALID_ELEMENT", "系别不合法")
    if location not in LOCATIONS:
        raise ApiError(400, "INVALID_LOCATION", "存放位置不合法")
    ensure_pets(user)
    capacity = BACKPACK_CAPACITY if location == BACKPACK_LOCATION else WAREHOUSE_CAPACITY
    if count_location(user, location) >= capacity:
        code = "BACKPACK_FULL" if location == BACKPACK_LOCATION else "WAREHOUSE_FULL"
        raise ApiError(409, code, "{}已满（{}/{}）".format(LOCATION_LABELS[location], capacity, capacity))
    pet = make_pet(_allocate_pet_id(user), element, location=location, level=level)
    user["pets"].append(pet)
    unlock_title(user, TITLE_JIONG_GE_HE_NI_WAN)
    sync_pet_titles(user)
    normalize_assembly(user)
    return pet


# ============================================================
# 对外展示
# ============================================================
def public_pet(pet, assembled_id=None, detail=False, user=None):
    learned = effective_learned_skills(pet)
    equipped = effective_equipped_skills(pet)
    element = pet.get("element")
    info = ELEMENT_INFO.get(element, {})
    location = pet.get("location", BACKPACK_LOCATION)
    if location == BACKPACK_LOCATION:
        assembled = bool(pet.get("id") == assembled_id) if assembled_id is not None else bool(pet.get("assembled"))
    else:
        assembled = False
    label = info.get("label", "无系别")
    level = effective_level(pet)
    max_hp = pet_level_hp(level)
    next_level = level + 1 if level < PET_LEVEL_MAX else None
    data = {
        "id": pet.get("id", ""),
        "name": PET_NAME,
        "fullName": "{}{}".format(label, PET_NAME),
        "element": element,
        "elementLabel": label,
        "elementEmoji": info.get("emoji", "❓"),
        "location": location,
        "locationLabel": LOCATION_LABELS.get(location, location),
        "assembled": assembled,
        "level": level,
        "levelLabel": "{}级".format(level),
        "maxHp": max_hp,
        "nextLevel": next_level,
        "nextLevelHp": pet_level_hp(next_level) if next_level is not None else None,
        "levelUpCost": PET_LEVEL_UP_COST if next_level is not None else 0,
        "canLevelUp": next_level is not None,
        "learnedSkills": list(learned),
        "equippedSkills": list(equipped),
        "learnedCount": len(learned),
        "equippedCount": len(equipped),
    }
    if detail:
        data["skills"] = public_skill_states(learned, equipped, user=user)
    return data


def overview_fields(storage, user):
    pets = user.get("pets") or []
    assembled_id = effective_assembled_id(user)
    backpack = [p for p in pets if p.get("location") == BACKPACK_LOCATION]
    warehouse = [p for p in pets if p.get("location") == WAREHOUSE_LOCATION]
    return {
        "backpack": [public_pet(pet, assembled_id) for pet in backpack],
        "warehouse": [public_pet(pet, assembled_id) for pet in warehouse],
        "pets": [public_pet(pet, assembled_id) for pet in pets],
        "backpackCount": len(backpack),
        "backpackCapacity": BACKPACK_CAPACITY,
        "warehouseCount": len(warehouse),
        "warehouseCapacity": WAREHOUSE_CAPACITY,
        "assembledPetId": assembled_id,
        "elements": public_element_meta()["elements"],
        "counterMultiplier": COUNTER_MULTIPLIER,
        "skillCatalog": public_skill_catalog(),
        "levelMeta": public_level_meta(),
        "user": storage.public_user(user),
    }


def detail_payload(storage, user, pet, message=None):
    assembled_id = effective_assembled_id(user)
    fields = overview_fields(storage, user)
    fields["pet"] = public_pet(pet, assembled_id, detail=True, user=user)
    if message:
        fields["message"] = message
    return fields


def backpack_battle_pets(user):
    """供对战引擎读取：统领C16 中的囧哥队伍（装配首发放第一位）。"""
    pets = user.get("pets") or []
    assembled_id = effective_assembled_id(user)
    backpack = [p for p in pets if p.get("location") == BACKPACK_LOCATION]
    # 稳定的首发优先排序：只在前面插入首发，其余保持原有顺序
    ordered = []
    lead = next((p for p in backpack if p.get("id") == assembled_id), None)
    if lead is not None:
        ordered.append(lead)
    ordered.extend(p for p in backpack if p.get("id") != assembled_id)
    result = []
    for pet in ordered[:BACKPACK_CAPACITY]:
        element = pet.get("element")
        result.append({
            "id": pet.get("id"),
            "name": "{}{}".format(element_label(element), PET_NAME),
            "element": element,
            "level": effective_level(pet),
            "skills": list(effective_equipped_skills(pet)),
            "assembled": pet.get("id") == assembled_id,
        })
    return result


# ============================================================
# HTTP 接口
# ============================================================
def register_pet_routes(router, storage):
    """注册囧哥仓库/背包/装配/放生/学习/携带技能/升级接口（全部需要登录 + 版本校验）。"""

    def _require_user(db, username):
        user = storage.find_user(db, username)
        if not user:
            raise ApiError(401, "UNAUTHORIZED", "登录已过期，请重新登录")
        return user

    def _string_field(body, key):
        value = body.get(key)
        return value.strip() if isinstance(value, str) else ""

    def _overview_response(message=None):
        def handler(ctx):
            with storage.lock:
                db = storage.load()
                user = _require_user(db, ctx.username)
                changed = ensure_pets(user)
                normalize_assembly(user)
                if sync_pet_titles(user):
                    changed = True
                if changed:
                    storage.save(db)
                fields = overview_fields(storage, user)
            if message:
                fields["message"] = message
            return ok(**fields)
        return handler

    def _require_pet(user, body):
        pet_id = _string_field(body, "petId")
        if not pet_id:
            raise ApiError(400, "INVALID_PET", "请选择一只囧哥")
        pet = find_pet(user, pet_id)
        if pet is None:
            raise ApiError(404, "PET_NOT_FOUND", "这只囧哥不存在")
        return pet

    def handle_detail(ctx):
        raw = ctx.query.get("petId")
        if isinstance(raw, list):
            raw = raw[0] if raw else ""
        pet_id = raw.strip() if isinstance(raw, str) else ""
        if not pet_id:
            raise ApiError(400, "INVALID_PET", "请选择一只囧哥")
        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            changed = ensure_pets(user)
            normalize_assembly(user)
            if sync_pet_titles(user):
                changed = True
            if changed:
                storage.save(db)
            pet = find_pet(user, pet_id)
            if pet is None:
                raise ApiError(404, "PET_NOT_FOUND", "这只囧哥不存在")
            assembled_id = effective_assembled_id(user)
            payload = ok(
                pet=public_pet(pet, assembled_id, detail=True, user=user),
                user=storage.public_user(user),
                elements=public_element_meta()["elements"],
                counterMultiplier=COUNTER_MULTIPLIER,
                skillCatalog=public_skill_catalog(),
                levelMeta=public_level_meta(),
            )
        return payload

    def handle_move(ctx):
        body = ctx.json()
        target = body.get("to") or body.get("location") or body.get("target")
        if target in ("背包", "统领C16"):
            target = BACKPACK_LOCATION
        elif target in ("仓库", "隆昌厂房"):
            target = WAREHOUSE_LOCATION
        if target not in LOCATIONS:
            raise ApiError(400, "INVALID_LOCATION", "存放位置不合法")
        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            ensure_pets(user)
            pet = _require_pet(user, body)
            current = pet.get("location", BACKPACK_LOCATION)
            if current == target:
                raise ApiError(409, "PET_ALREADY_THERE", "这只囧哥已经在{}了".format(LOCATION_LABELS[target]))
            if target == BACKPACK_LOCATION:
                capacity = BACKPACK_CAPACITY
                if count_location(user, BACKPACK_LOCATION) >= capacity:
                    raise ApiError(409, "BACKPACK_FULL", "统领C16已满（{}/{}），无法再带入囧哥".format(capacity, capacity))
            else:
                capacity = WAREHOUSE_CAPACITY
                if count_location(user, WAREHOUSE_LOCATION) >= capacity:
                    raise ApiError(409, "WAREHOUSE_FULL", "隆昌厂房已满（{}/{}），无法再放回囧哥".format(capacity, capacity))
            pet["location"] = target
            if target == WAREHOUSE_LOCATION:
                pet["assembled"] = False
            normalize_pet(pet)
            normalize_assembly(user)
            sync_pet_titles(user)
            storage.save(db)
            message = "已带进统领C16" if target == BACKPACK_LOCATION else "已放回隆昌厂房"
            payload = detail_payload(storage, user, pet, message=message)
        return ok(**payload)

    def handle_assemble(ctx):
        body = ctx.json()
        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            ensure_pets(user)
            pet = _require_pet(user, body)
            if pet.get("location") != BACKPACK_LOCATION:
                raise ApiError(409, "PET_NOT_IN_BACKPACK", "请先将囧哥带进统领C16再装配")
            # 先清除其它囧哥的装配标记，避免 normalize_assembly 仍选中排在前面旧首发
            for other in user.get("pets") or []:
                other["assembled"] = other is pet
            normalize_pet(pet)
            normalize_assembly(user)
            sync_pet_titles(user)
            storage.save(db)
            payload = detail_payload(storage, user, pet, message="已装配为当前首发囧哥")
        return ok(**payload)

    def handle_release(ctx):
        body = ctx.json()
        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            ensure_pets(user)
            pet = _require_pet(user, body)
            if pet.get("location") != WAREHOUSE_LOCATION:
                raise ApiError(409, "PET_NOT_IN_WAREHOUSE", "只能放生隆昌厂房里的囧哥，请先放回仓库")
            released_id = pet["id"]
            user["pets"].remove(pet)
            normalize_assembly(user)
            sync_pet_titles(user)
            storage.save(db)
            fields = overview_fields(storage, user)
            fields["releasedPetId"] = released_id
            fields["message"] = "已放生囧哥"
        return ok(**fields)

    def handle_learn(ctx):
        body = ctx.json()
        pet_id = _string_field(body, "petId")
        skill_id = _string_field(body, "skillId")
        definition = SKILL_BY_ID.get(skill_id)
        if not definition:
            raise ApiError(400, "INVALID_SKILL", "技能不存在")
        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            ensure_pets(user)
            pet = _require_pet(user, {"petId": pet_id})
            if pet.get("location") != BACKPACK_LOCATION:
                raise ApiError(409, "PET_NOT_IN_BACKPACK", "请先将囧哥带进统领C16再学习技能")
            learned = effective_learned_skills(pet)
            if skill_id in learned:
                raise ApiError(409, "SKILL_ALREADY_LEARNED", "这只囧哥已经学会【{}】".format(definition["name"]))
            required_boss = skill_required_boss(skill_id)
            if required_boss and not skill_unlocked_for_user(skill_id, user):
                raise ApiError(
                    409,
                    "SKILL_LOCKED",
                    "这只囧哥需要先{}才能学习【{}】".format(
                        definition.get("unlock_hint") or "击败指定 BOSS", definition["name"]
                    ),
                )
            previous_id = skill_prerequisite(skill_id)
            if previous_id and previous_id not in learned:
                raise ApiError(
                    409,
                    "SKILL_LOCKED",
                    "这只囧哥需要先学习【{}】才能学习【{}】".format(
                        SKILL_NAMES[previous_id], definition["name"]
                    ),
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
            pet["learnedSkills"] = [sid for sid in SKILL_ORDER if sid in learned_set]
            pet["equippedSkills"] = effective_equipped_skills(pet)
            normalize_pet(pet)
            sync_pet_titles(user)
            storage.save(db)
            payload = detail_payload(
                storage, user, pet,
                message="学习成功！这只囧哥已学会【{}】".format(definition["name"]),
            )
        return ok(**payload)

    def handle_equip(ctx):
        body = ctx.json()
        pet_id = _string_field(body, "petId")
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
            ensure_pets(user)
            pet = _require_pet(user, {"petId": pet_id})
            if pet.get("location") != BACKPACK_LOCATION:
                raise ApiError(409, "PET_NOT_IN_BACKPACK", "请先将囧哥带进统领C16再调整携带技能")
            learned = effective_learned_skills(pet)
            learned_set = set(learned)
            for skill_id in normalized:
                if skill_id not in learned_set:
                    raise ApiError(
                        409,
                        "SKILL_NOT_LEARNED",
                        "这只囧哥尚未学习【{}】，无法携带".format(SKILL_NAMES[skill_id]),
                    )
            pet["learnedSkills"] = learned
            pet["equippedSkills"] = normalized
            normalize_pet(pet)
            sync_pet_titles(user)
            storage.save(db)
            payload = detail_payload(storage, user, pet, message="这只囧哥的携带技能已更新")
        return ok(**payload)

    def handle_level_up(ctx):
        body = ctx.json()
        pet_id = _string_field(body, "petId")
        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            ensure_pets(user)
            pet = _require_pet(user, {"petId": pet_id})
            level = effective_level(pet)
            if level >= PET_LEVEL_MAX:
                raise ApiError(409, "PET_MAX_LEVEL", "这只囧哥已经是 {} 级（最高等级）".format(PET_LEVEL_MAX))
            cost = PET_LEVEL_UP_COST
            if user["totalPoints"] < cost:
                raise ApiError(
                    400,
                    "INSUFFICIENT_POINTS",
                    "积分不足，升级需要 {} 积分".format(cost),
                )
            user["totalPoints"] -= cost
            pet["level"] = level + 1
            normalize_pet(pet)
            sync_pet_titles(user)
            storage.save(db)
            payload = detail_payload(
                storage, user, pet,
                message="升级成功！这只囧哥已升到 {} 级（体力 {}）".format(
                    pet["level"], pet_level_hp(pet["level"])
                ),
            )
        return ok(**payload)

    def handle_backpack(ctx):
        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            changed = ensure_pets(user)
            normalize_assembly(user)
            if sync_pet_titles(user):
                changed = True
            if changed:
                storage.save(db)
            fields = overview_fields(storage, user)
        return ok(
            backpack=fields["backpack"],
            backpackCount=fields["backpackCount"],
            backpackCapacity=fields["backpackCapacity"],
            assembledPetId=fields["assembledPetId"],
            elements=fields["elements"],
            counterMultiplier=fields["counterMultiplier"],
            user=fields["user"],
        )

    def handle_warehouse(ctx):
        with storage.lock:
            db = storage.load()
            user = _require_user(db, ctx.username)
            changed = ensure_pets(user)
            normalize_assembly(user)
            if sync_pet_titles(user):
                changed = True
            if changed:
                storage.save(db)
            fields = overview_fields(storage, user)
        return ok(
            warehouse=fields["warehouse"],
            warehouseCount=fields["warehouseCount"],
            warehouseCapacity=fields["warehouseCapacity"],
            elements=fields["elements"],
            counterMultiplier=fields["counterMultiplier"],
            user=fields["user"],
        )

    overview_handler = _overview_response()

    router.add("GET", "/api/pets", overview_handler, auth=True)
    router.add("GET", "/api/pets/state", overview_handler, auth=True)
    router.add("GET", "/api/pets/backpack", handle_backpack, auth=True)
    router.add("GET", "/api/pets/warehouse", handle_warehouse, auth=True)
    router.add("GET", "/api/pets/detail", handle_detail, auth=True)
    router.add("POST", "/api/pets/move", handle_move, auth=True)
    router.add("POST", "/api/pets/assemble", handle_assemble, auth=True)
    router.add("POST", "/api/pets/release", handle_release, auth=True)
    router.add("POST", "/api/pets/learn", handle_learn, auth=True)
    router.add("POST", "/api/pets/equip", handle_equip, auth=True)
    router.add("POST", "/api/pets/level-up", handle_level_up, auth=True)
