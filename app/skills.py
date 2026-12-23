"""技能目录与每只囧哥独立技能的判断工具。

v0.2.5 起技能不再由账号级技能库统一管理，而是保存在每只囧哥的：
  learnedSkills   这只囧哥已学习的技能 id 列表（按目录顺序保存；新技能按分支前置/BOSS 条件解锁）
  equippedSkills  这只囧哥当前携带的技能 id 列表（最多 MAX_EQUIPPED_SKILLS 个）

规则：
  - 初始默认学习并携带前 4 个技能
  - 旧技能按目录顺序解锁，每个新技能学习花费 20000 积分；
    新技能按“前置技能 / 击败指定 BOSS”条件解锁
  - 对局中每个技能有各自的使用次数（PP）限制

本模块只提供技能目录与通用辅助函数，不提供 HTTP 接口；
囧哥技能接口在 app/pets.py，农贸市场通过 effective_equipped_skills(pet) 读取携带技能。
"""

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
    {
        "id": "jin_yan",
        "name": "禁言",
        "emoji": "🤐",
        "type": "status",
        "type_label": "属性",
        "power": None,
        "pp": 5,
        "cost": 0,
        "prerequisite": None,
        "required_stage": "stage_04",
        "required_boss": "xian_bei_guard",
        "unlock_hint": "击败大专军士长解锁",
        "short": "属性 · 消除对方所有强化等级",
        "description": "消除对方所有能力等级变化。",
    },
    {
        "id": "bai_si_xian_jing",
        "name": "白丝仙境",
        "emoji": "🎀",
        "type": "status",
        "type_label": "属性",
        "power": None,
        "pp": 5,
        "cost": UNLOCK_COST,
        "prerequisite": "gen_ni_mei_wan",
        "unlock_hint": "需先学会【跟你没完】",
        "short": "属性 · 自身全能力等级 +1",
        "description": "100% 改变自身攻击、特攻、防御、特防、速度等级各 +1。",
    },
    {
        "id": "jue_ming_shuang_si",
        "name": "绝命双丝",
        "emoji": "🕸️",
        "type": "status",
        "type_label": "属性",
        "power": None,
        "pp": 1,
        "cost": UNLOCK_COST,
        "prerequisite": "guai_dan_ke_ke_qiu",
        "unlock_hint": "需先学会【怪诞可可球】",
        "short": "属性 · 1% 概率秒杀对手",
        "description": "1% 的概率直接秒杀对手。",
    },
    {
        "id": "fa_qi_yue_fan",
        "name": "发起约饭",
        "emoji": "🍽️",
        "type": "special",
        "type_label": "特攻",
        "power": 2.0,
        "pp": 10,
        "cost": UNLOCK_COST,
        "prerequisite": "xiao_niu",
        "unlock_hint": "需先学会【小牛】",
        "priority": 1,
        "short": "特攻 · 威力 2.0 · 必定先手",
        "description": "特殊攻击：威力 2.0；必定先手。",
    },
    {
        "id": "pen_er_si_jiu_shi_guang",
        "name": "喷二四救世光",
        "emoji": "🌟",
        "type": "special",
        "type_label": "特攻",
        "power": 3.0,
        "pp": 5,
        "cost": UNLOCK_COST,
        "prerequisite": "jue_ming_shuang_si",
        "unlock_hint": "需先学会【绝命双丝】",
        "short": "特攻 · 威力 3.0 · 3 回合封锁对手强化",
        "description": "特殊攻击：威力 3.0；3 回合内对手无法进一步提升能力等级。",
    },
    {
        "id": "zhou_chang_zhang_shi_shui",
        "name": "周厂长是谁",
        "emoji": "🏭",
        "type": "physical",
        "type_label": "物攻",
        "power": 3.0,
        "pp": 10,
        "cost": 0,
        "prerequisite": None,
        "required_stage": "stage_02",
        "required_boss": "zhou_chang_zhang",
        "unlock_hint": "击败周厂长解锁",
        "short": "物攻 · 威力 3.0 · 1/4 反伤",
        "description": "物理攻击：威力 3.0；对对方造成伤害的 1/4 会反弹给自己。",
    },
    {
        "id": "duan_le_lian_xi",
        "name": "断了联系",
        "emoji": "📵",
        "type": "status",
        "type_label": "属性",
        "power": None,
        "pp": 10,
        "cost": UNLOCK_COST,
        "prerequisite": "gen_ni_mei_wan",
        "unlock_hint": "需先学会【跟你没完】",
        "short": "属性 · 回复已损失体力的 1/3",
        "description": "回复自身已损失体力的三分之一。",
    },
    {
        "id": "ma_le_ba_zi",
        "name": "马勒八字",
        "emoji": "🌀",
        "type": "status",
        "type_label": "属性",
        "power": None,
        "pp": 5,
        "cost": UNLOCK_COST,
        "prerequisite": "xiao_niu",
        "unlock_hint": "需先学会【小牛】",
        "short": "属性 · 对方全能力等级 -1",
        "description": "100% 改变对方攻击、特攻、防御、特防、速度等级各 -1。",
    },
)

SKILL_ORDER = tuple(item["id"] for item in SKILL_CATALOG)
SKILL_IDS = SKILL_ORDER
SKILL_BY_ID = {item["id"]: item for item in SKILL_CATALOG}
SKILL_NAMES = {item["id"]: item["name"] for item in SKILL_CATALOG}

DEFAULT_LEARNED_SKILLS = SKILL_ORDER[:4]
DEFAULT_EQUIPPED_SKILLS = DEFAULT_LEARNED_SKILLS
MAX_EQUIPPED_SKILLS = 4


def skill_prerequisite(skill_id):
    """返回技能的前置技能 id：新技能读取显式配置，旧技能沿用目录顺序前一个。"""
    item = SKILL_BY_ID.get(skill_id) or {}
    if "prerequisite" in item:
        return item["prerequisite"]
    if skill_id not in SKILL_ORDER:
        return None
    index = SKILL_ORDER.index(skill_id)
    return SKILL_ORDER[index - 1] if index > 0 else None


def skill_required_boss(skill_id):
    return (SKILL_BY_ID.get(skill_id) or {}).get("required_boss")


def skill_required_stage(skill_id):
    return (SKILL_BY_ID.get(skill_id) or {}).get("required_stage")


def user_has_defeated_boss(user, boss_id, stage_id=None):
    """用户是否已击败指定 BOSS（以新字段为准，并兼容旧 clearedStages 数据）。"""
    if not boss_id:
        return True
    if not isinstance(user, dict):
        return False
    defeated = user.get("liushuiDefeatedBosses")
    if isinstance(defeated, list) and boss_id in defeated:
        return True
    if stage_id:
        cleared = user.get("liushuiClearedStages")
        if isinstance(cleared, list) and stage_id in cleared:
            return True
    return False


def skill_unlocked_for_user(skill_id, user):
    """检查技能是否满足账号级 BOSS 击败条件。"""
    boss_id = skill_required_boss(skill_id)
    if not boss_id:
        return True
    return user_has_defeated_boss(user, boss_id, skill_required_stage(skill_id))


def effective_learned_skills(pet):
    """返回一只囧哥已学习的技能 id（按目录顺序），并校验前置技能链。

    兼容没有 learnedSkills 或保存了旧版本技能 id 的数据：始终包含默认前 4 个技能；
    新技能按前置技能/分支顺序保留，缺少前置技能时忽略该技能。
    """
    raw = pet.get("learnedSkills")
    known = set(DEFAULT_LEARNED_SKILLS)
    if isinstance(raw, list):
        for skill_id in raw:
            if isinstance(skill_id, str) and skill_id in SKILL_BY_ID:
                known.add(skill_id)
    learned = []
    for skill_id in SKILL_ORDER:
        if skill_id not in known:
            continue
        prerequisite = skill_prerequisite(skill_id)
        if prerequisite is None or prerequisite in learned:
            learned.append(skill_id)
    if len(learned) < len(DEFAULT_LEARNED_SKILLS):
        learned = list(DEFAULT_LEARNED_SKILLS)
    return learned


def effective_equipped_skills(pet):
    """返回一只囧哥当前携带的技能 id（最多 4 个），保证至少携带 1 个可用技能。"""
    learned = effective_learned_skills(pet)
    learned_set = set(learned)
    raw = pet.get("equippedSkills")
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


def _public_skill(skill_id, learned, equipped, user=None):
    item = SKILL_BY_ID[skill_id]
    previous_id = skill_prerequisite(skill_id)
    boss_ok = skill_unlocked_for_user(skill_id, user)
    unlockable = skill_id in learned or (
        (previous_id is None or previous_id in learned) and boss_ok
    )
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
        "prerequisiteId": previous_id,
        "prerequisiteName": SKILL_NAMES.get(previous_id) if previous_id else None,
        "requiredBoss": skill_required_boss(skill_id),
        "requiredStage": skill_required_stage(skill_id),
        "unlockHint": item.get("unlock_hint") or (
            "需先学会【{}】".format(SKILL_NAMES[previous_id]) if previous_id else ""
        ),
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


def public_skill_states(learned_ids, equipped_ids, user=None):
    """按技能目录顺序返回带学习/携带/解锁状态的技能列表（供囧哥详情复用）。"""
    learned_set = set(learned_ids or [])
    equipped_set = set(equipped_ids or [])
    return [
        _public_skill(skill_id, learned_set, equipped_set, user=user)
        for skill_id in SKILL_ORDER
    ]
