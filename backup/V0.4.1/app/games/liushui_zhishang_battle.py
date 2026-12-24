"""流水之殇 BOSS 战斗规则引擎（纯规则，不依赖 HTTP / 时间）。

第一关「突破出租屋」BOSS「乐山哥」、第二关「新厂房之战」双 BOSS
（曾勇 → 周厂长）、第三关「测井之道」BOSS「老师傅我爱我家」与第四关「仙贝的试炼」BOSS「大专军士长」的战斗规则与
出招逻辑在此实现，作为 `/api/liushui_zhishang/battle/*` 接口与客户端对战
界面的规则基础：

  - 玩家方：统领C16 背包中的囧哥队伍（最多 6 只，装配首发放第一位）；
    每只囧哥按自身等级计算体力上限，使用自己携带的技能。
  - BOSS 方：技能 PP 无限，出招由 `choose_boss_skill` 决定。
    「乐山哥」按【休假】→【侦听吉他音】→【调整流水线】；
    第二关曾勇/周厂长按各自条件 AI 行动；
    第三关「老师傅我爱我家」（火系）按【商可耍起】→【测井车出击输】→
    【项目部栖息】→【有！】行动：
      - 【有！】必定后手，模仿玩家本回合使用的技能效果；
      - 【测井车出击输】50% 概率随机击杀一名场下存活囧哥；
      - 【商可耍起】必定先手，强制随机切换玩家场下囧哥登场，新囧哥本回合仍可行动；
      - 【项目部栖息】自身防御、特防等级 +1。
    第四关「大专军士长」根据借条、当前体力和玩家增益加权选招；
    外传一「囧哥的幻境」BOSS「可可的影子」（可可系）按【无丝足之乱耳】→
    【一毛不拔】→【个人隐私】行动，并在玩家有强化等级时使用【你只能看着】：
      - 被动【属性等级无法被减少到0以下】；
      - 【你只能看着】消除玩家所有囧哥的强化等级；
      - 【无丝足之乱耳】自身攻击、特攻、防御、特防、速度等级 +1；
      - 【一毛不拔】玩家接下来 5 个回合内一切属性技能无效；
      - 【个人隐私】特攻，并使玩家接下来 3 个回合内造成的伤害减半。
  - 战斗公式沿用农贸市场规则：物理伤害 = 威力 × 攻击 − 对方防御，
    特殊伤害 = 威力 × 特攻 − 对方特防（四舍五入，最低 0）；系别克制 ×1.4；
    致命一击概率 10%，伤害 ×1.8；能力等级 ±6 级，每级按初始值 ±20%；
    速度高者先出手（相同时玩家先手）；技能 `effect.priority` 可覆盖出手顺序
    （正数必定先手、负数必定后手）。

`app/games/liushui_zhishang.py` 创建 `LiuShuiZhiShangBattle` 实例并包装
`player_use_skill()` / `player_switch()`；当前文件不直接读写 admin.json，
也不处理玩家积分与掉落奖励。
"""

import math
import random

from ..errors import ApiError
from ..items import ITEM_CATALOG, ITEM_DOU_ER_DUN, DOU_ER_DUN_USES, restore_active_pet_pp
from ..pets import effective_level, element_counters, pet_level_hp
from ..skills import SKILL_BY_ID

REGEN_HEAL = 30
DOT_DAMAGE = 50

BATTLE_STATUS_RESERVED = "reserved"

PLAYER_BASE_STATS = {
    "atk": 80,
    "def": 80,
    "spa": 100,
    "spd": 90,
    "spe": 100,
}
MAX_STAGE = 6
STAGE_STEP = 0.20
CRIT_CHANCE = 0.10
CRIT_MULTIPLIER = 1.8

BOSS_SKILL_LISTEN = "zhen_ting_ji_ta_yin"
BOSS_SKILL_ATTACK = "tiao_zheng_liu_shui_xian"
BOSS_SKILL_VACATION = "xiu_jia"
BOSS_SKILL_IDS = (BOSS_SKILL_LISTEN, BOSS_SKILL_ATTACK, BOSS_SKILL_VACATION)

# 第二关「新厂房之战」双 BOSS 技能
BOSS_SKILL_LIU_SHUI_XIAN_HUN_LUAN = "liu_shui_xian_hun_luan"
BOSS_SKILL_DUN_RU_JING_GUAN_LOU = "dun_ru_jing_guan_lou"
BOSS_SKILL_QIAO_DONG_GANG_GAN = "qiao_dong_gang_gan"
BOSS_SKILL_XIE_REN = "xie_ren"
BOSS_SKILL_CHANG_ZHANG_XI_SHUI = "chang_zhang_xi_shui"
BOSS_SKILL_CHANG_GUI_WEI_YAN = "chang_gui_wei_yan"
BOSS_SKILL_LONG_CHANG_ZHI_XIN = "long_chang_zhi_xin"
BOSS_SKILL_QIANG_ZHI_JIA_BAN = "qiang_zhi_jia_ban"

# 第三关「测井之道」BOSS「老师傅我爱我家」技能
BOSS_SKILL_YOU = "you"
BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU = "ce_jing_che_chu_ji_shu"
BOSS_SKILL_SHANG_KE_SHUA_QI = "shang_ke_shua_qi"
BOSS_SKILL_XIANG_MU_BU_QI_XI = "xiang_mu_bu_qi_xi"
BENCH_KILL_CHANCE = 0.5

# 外传一「囧哥的幻境」BOSS「可可的影子」技能
BOSS_SKILL_KE_KE_ONLY_LOOK = "ni_zhi_neng_kan_zhe"
BOSS_SKILL_KE_KE_NO_SILK = "wu_si_zu_zhi_luan_er"
BOSS_SKILL_KE_KE_PLUCK = "yi_mao_bu_ba"
BOSS_SKILL_KE_KE_PRIVACY = "ge_ren_yin_si"
BOSS_PASSIVE_STAGE_FLOOR_ZERO = "stage_floor_zero"
STAT_KEYS = ("atk", "def", "spa", "spd", "spe")

# 出招逻辑参数（第一关平衡推演结论）
BOSS_AI_DEFENSE_TARGET = -2
VACATION_HALVE_USES = 2
VACATION_COOLDOWN_ROUNDS = 3


def _round_half_up(value):
    return int(math.floor(value + 0.5))


def _stage_value(base, stage):
    stage = max(-MAX_STAGE, min(MAX_STAGE, int(stage)))
    return max(1, _round_half_up(base * (1.0 + STAGE_STEP * stage)))


def _clamp_stage(stage, delta):
    return max(-MAX_STAGE, min(MAX_STAGE, stage + delta))


def _fresh_effects():
    return {
        "critFromRound": None,
        "critUntilRound": None,
        "specialHalfTurns": 0,
        "physicalHalfTurns": 0,
        "regenTurns": 0,
        "dotTurns": 0,
        "selfDotTurns": 0,
    }


def _fresh_boss_effects():
    return {
        "critFromRound": None,
        "critUntilRound": None,
        "specialHalfTurns": 0,
        "physicalHalfTurns": 0,
        "regenTurns": 0,
    }


def choose_boss_skill(player_def_stage, attack_halve_uses, vacation_cooldown, last_boss_skill):
    """第一关 BOSS「乐山哥」出招逻辑（纯函数，方便单测与后续复用）。

    参数：
      player_def_stage      当前出战囧哥的防御等级（-6 ～ +6）
      attack_halve_uses     当前出战囧哥剩余的攻击减半次数（休假效果）
      vacation_cooldown     【休假】剩余冷却回合数
      last_boss_skill       BOSS 上一次使用的技能 id（避免连续使用侦听吉他音）
    返回：
      BOSS 技能 id（侦听吉他音 / 调整流水线 / 休假）
    """
    if attack_halve_uses <= 0 and vacation_cooldown <= 0:
        return BOSS_SKILL_VACATION
    if player_def_stage > BOSS_AI_DEFENSE_TARGET and last_boss_skill != BOSS_SKILL_LISTEN:
        return BOSS_SKILL_LISTEN
    return BOSS_SKILL_ATTACK


def validate_stage_ready(stage):
    """进入战斗前的预检钩子。

    校验关卡定义与 BOSS 数值是否完整（后续可在这里追加解锁条件、队伍状态等检查）。
    """
    if not isinstance(stage, dict) or not stage.get("id"):
        raise ValueError("stage is required")
    bosses = stage.get("bosses") or ()
    required_stats = ("hp", "atk", "def", "spa", "spd", "spe")
    for boss in bosses:
        if not isinstance(boss, dict):
            continue
        stats = boss.get("stats")
        if not isinstance(stats, dict):
            raise ValueError("boss stats are required")
        for key in required_stats:
            value = stats.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                raise ValueError("boss stat {} must be a positive number".format(key))
    return True


def build_battle_reservation(stage):
    """返回预留的战斗入口描述；后续替换为真实战斗初始化结果。"""
    validate_stage_ready(stage)
    bosses = stage.get("bosses")
    if not isinstance(bosses, (list, tuple)):
        bosses = ()
    boss_names = [
        boss.get("name") for boss in bosses
        if isinstance(boss, dict) and isinstance(boss.get("name"), str) and boss.get("name")
    ]
    return {
        "stageId": stage["id"],
        "stageName": stage["name"],
        "status": BATTLE_STATUS_RESERVED,
        "ready": False,
        "battleId": None,
        "turn": None,
        "bossCount": len(boss_names),
        "bossNames": boss_names,
        "message": "「{}」的战斗系统正在开发中，关卡选择与背景对话流程已就绪".format(stage["name"]),
    }


class LiuShuiZhiShangBattle:
    """流水之殇 BOSS 战纯规则状态机（支持单 BOSS 与多 BOSS 连续出战）。

    ``boss`` 可以是单个 BOSS 定义 dict，也可以是按出场顺序排列的 BOSS dict 列表；
    可注入随机源用于确定性测试。
    """

    def __init__(self, boss, player_pets, rng=None, crit_enabled=True, dou_er_dun_owned=False):
        self.dou_er_dun_uses = DOU_ER_DUN_USES if dou_er_dun_owned else 0
        bosses = list(boss) if isinstance(boss, (list, tuple)) else [boss]
        if not bosses or any(not isinstance(item, dict) for item in bosses):
            raise ValueError("boss definition is required")
        required_stats = ("hp", "atk", "def", "spa", "spd", "spe")
        for boss_def in bosses:
            stats = boss_def.get("stats")
            if not isinstance(stats, dict):
                raise ValueError("boss stats are required")
            for key in required_stats:
                value = stats.get(key)
                if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                    raise ValueError("boss stat {} must be a positive number".format(key))
        self.boss_defs = bosses
        self.rng = rng or random.SystemRandom()
        self.crit_enabled = bool(crit_enabled)

        self.boss_states = []
        for boss_def in bosses:
            stats = boss_def["stats"]
            max_hp = int(stats["hp"])
            self.boss_states.append({
                "id": boss_def.get("id", ""),
                "name": boss_def.get("name", "BOSS"),
                "element": boss_def.get("element", ""),
                "hp": max_hp,
                "maxHp": max_hp,
                "stats": {key: stats[key] for key in required_stats},
                "stages": {"atk": 0, "def": 0, "spa": 0, "spd": 0, "spe": 0},
                "effects": _fresh_boss_effects(),
                "vacationCooldown": 0,
                "lastSkill": "",
                "skillCooldowns": {},
                "healUsed": False,
                "resignUsed": False,
                "reflectRound": None,
            })
            if boss_def.get("id") == "xian_bei_guard":
                self.boss_states[-1].update(debt=0, disguised=False, rageTurns=0, stunned=False, silenceTurns=0)
        self.boss_index = 0
        self.boss = self.boss_defs[0]
        self.boss_state = self.boss_states[0]
        self.boss_skills = {}
        self._load_boss_skills()
        self.next_boss_stages = None

        self.pets = []
        for index, raw in enumerate(player_pets or ()):
            if not isinstance(raw, dict):
                continue
            level = effective_level(raw)
            pet_hp = pet_level_hp(level)
            skills = [sid for sid in (raw.get("skills") or ()) if sid in SKILL_BY_ID][:4]
            self.pets.append({
                "id": raw.get("id") or "pet_{:04d}".format(index + 1),
                "name": raw.get("name") or "囧哥",
                "element": raw.get("element") or "",
                "level": level,
                "maxHp": pet_hp,
                "hp": pet_hp,
                "skills": skills,
                "pp": {sid: int(SKILL_BY_ID[sid]["pp"]) for sid in skills},
                "stages": {"atk": 0, "def": 0, "spa": 0, "spd": 0, "spe": 0},
                "effects": _fresh_effects(),
                "attackHalveUses": 0,
            })
        if not self.pets:
            raise ValueError("at least one player pet is required")
        self.active_index = 0
        self.round = 0
        self.finished = False
        self.winner = None
        self.pending_attack = False
        self.awaiting_switch = False
        self.log = []
        self.timeline = []
        self._timeline_log_cursor = 0
        # 玩家侧全局持续效果（不随切换囧哥清除，按回合区间生效）
        self.player_status_block_from = None
        self.player_status_block_until = None
        self.player_damage_half_from = None
        self.player_damage_half_until = None
        # 玩家侧强化封锁（BOSS【有！】模仿玩家技能【喷二四救世光】）
        self.player_buff_block_from = None
        self.player_buff_block_until = None
        # BOSS 侧强化封锁（玩家技能【喷二四救世光】）
        self.boss_buff_block_from = None
        self.boss_buff_block_until = None

    # ============================================================
    # 查询
    # ============================================================
    @property
    def active_pet(self):
        return self.pets[self.active_index]

    def alive_pets(self):
        return [pet for pet in self.pets if pet["hp"] > 0]

    def _load_boss_skills(self):
        self.boss_skills = {}
        for skill in self.boss.get("skills") or ():
            if isinstance(skill, dict) and isinstance(skill.get("id"), str):
                self.boss_skills[skill["id"]] = skill

    def _set_active_boss(self, index):
        self.boss_index = index
        self.boss = self.boss_defs[index]
        self.boss_state = self.boss_states[index]
        self._load_boss_skills()
        self.boss_buff_block_from = None
        self.boss_buff_block_until = None

    def _skill_effect(self, skill_id):
        definition = self.boss_skills.get(skill_id) or {}
        effect = definition.get("effect")
        return effect if isinstance(effect, dict) else {}

    def _set_skill_cooldown(self, skill_id, default=3):
        cooldown = self._skill_effect(skill_id).get("cooldown", default)
        if isinstance(cooldown, (int, float)) and not isinstance(cooldown, bool) and cooldown > 0:
            self.boss_state.setdefault("skillCooldowns", {})[skill_id] = int(cooldown)

    def _boss_skill_priority(self, skill_id):
        """返回 BOSS 技能的出手优先级：1=必定先手，-1=必定后手，0=按速度。"""
        value = self._skill_effect(skill_id).get("priority")
        if value is True:
            return 1
        if value is False or value is None:
            return 0
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return int(value)
        return 0

    def _boss_skill_has_priority(self, skill_id):
        return self._boss_skill_priority(skill_id) > 0

    def _guardian_skill(self):
        boss, pet = self.boss_state, self.active_pet
        if boss["stunned"] or boss["silenceTurns"]:
            return None
        if boss["rageTurns"]:
            return "xian_bei_wei_yan"
        last = boss["lastSkill"]
        # 借款后可穿插一招，随后必须亮证，不能覆盖未结清的借条。
        if boss["debt"] and not boss["disguised"] and last != "jie_qian_bu_huan":
            return "yin_man_xue_li"

        effects = pet["effects"]
        buffed = (any(value > 0 for value in pet["stages"].values())
                  or any(effects[key] for key in ("physicalHalfTurns", "specialHalfTurns", "regenTurns"))
                  or (effects["critUntilRound"] or 0) > self.round)
        weights = {"xian_bei_wei_yan": 1 if last == "xian_bei_wei_yan" else 4}
        if buffed and last != "duo_quan":
            weights["duo_quan"] = 8
        if not boss["debt"]:
            weights["jie_qian_bu_huan"] = 7 if boss["hp"] * 2 <= boss["maxHp"] else 4
        elif not boss["disguised"]:
            weights["yin_man_xue_li"] = 7
        roll = self.rng.random() * sum(weights.values())
        for skill, weight in weights.items():
            roll -= weight
            if roll < 0:
                return skill
        return next(reversed(weights))

    @staticmethod
    def _round_range_left(start, until, round_no):
        """返回指定回合仍在生效的剩余回合数（未开始或已结束返回 0）。"""
        if start is None or until is None or round_no < start or round_no > until:
            return 0
        return until - round_no + 1

    def _player_status_block_turns(self, round_no=None):
        return self._round_range_left(
            self.player_status_block_from, self.player_status_block_until,
            self.round if round_no is None else round_no,
        )

    def _player_damage_half_turns(self, round_no=None):
        return self._round_range_left(
            self.player_damage_half_from, self.player_damage_half_until,
            self.round if round_no is None else round_no,
        )

    def _player_buff_block_turns(self, round_no=None):
        return self._round_range_left(
            self.player_buff_block_from, self.player_buff_block_until,
            self.round if round_no is None else round_no,
        )

    def _boss_buff_block_turns(self, round_no=None):
        return self._round_range_left(
            self.boss_buff_block_from, self.boss_buff_block_until,
            self.round if round_no is None else round_no,
        )

    def _boss_has_stage_floor_zero(self):
        passive = self.boss.get("passive")
        return (
            isinstance(passive, dict)
            and passive.get("id") == BOSS_PASSIVE_STAGE_FLOOR_ZERO
        )

    def _change_boss_stage(self, key, delta):
        """修改 BOSS 能力等级；被动「属性等级无法被减少到0以下」会阻止降到负数，
        玩家【喷二四救世光】生效期间则阻止 BOSS 提升能力等级。"""
        if key not in self.boss_state["stages"]:
            return 0
        if delta > 0 and self._boss_buff_block_turns() > 0:
            return 0
        old = self.boss_state["stages"][key]
        new = _clamp_stage(old, delta)
        if self._boss_has_stage_floor_zero() and new < 0:
            new = 0
        self.boss_state["stages"][key] = new
        return new - old

    def choose_boss_skill(self):
        if self.boss_state["id"] == "xian_bei_guard":
            return self._guardian_skill()
        pet = self.active_pet
        state = self.boss_state
        ai = self.boss.get("ai")
        if ai == "ke_ke_shadow":
            if any(
                any(value > 0 for value in other["stages"].values())
                for other in self.pets if other["hp"] > 0
            ):
                return BOSS_SKILL_KE_KE_ONLY_LOOK
            if all(state["stages"].get(key, 0) <= 0 for key in STAT_KEYS):
                return BOSS_SKILL_KE_KE_NO_SILK
            if self._player_status_block_turns(self.round + 1) <= 0:
                return BOSS_SKILL_KE_KE_PLUCK
            return BOSS_SKILL_KE_KE_PRIVACY
        if ai == "lao_shi_fu":
            cooldowns = state["skillCooldowns"]
            has_bench = any(
                index != self.active_index and other["hp"] > 0
                for index, other in enumerate(self.pets)
            )
            if cooldowns.get(BOSS_SKILL_SHANG_KE_SHUA_QI, 0) <= 0 and has_bench:
                return BOSS_SKILL_SHANG_KE_SHUA_QI
            if cooldowns.get(BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU, 0) <= 0 and has_bench:
                return BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU
            if (cooldowns.get(BOSS_SKILL_XIANG_MU_BU_QI_XI, 0) <= 0
                    and state["stages"].get("def", 0) < 3
                    and state["stages"].get("spd", 0) < 3):
                return BOSS_SKILL_XIANG_MU_BU_QI_XI
            return BOSS_SKILL_YOU
        if ai == "zeng_yong":
            if not state.get("resignUsed") and state["hp"] * 4 <= state["maxHp"]:
                return BOSS_SKILL_XIE_REN
            if (not state.get("healUsed") and state["hp"] < state["maxHp"]
                    and state["hp"] * 100 <= state["maxHp"] * 55):
                return BOSS_SKILL_DUN_RU_JING_GUAN_LOU
            if state["skillCooldowns"].get(BOSS_SKILL_QIAO_DONG_GANG_GAN, 0) <= 0:
                return BOSS_SKILL_QIAO_DONG_GANG_GAN
            return BOSS_SKILL_LIU_SHUI_XIAN_HUN_LUAN
        if ai == "zhou_chang_zhang":
            cooldowns = state["skillCooldowns"]
            has_stage = any(
                any(value != 0 for value in other["stages"].values())
                for other in self.pets if other["hp"] > 0
            )
            if cooldowns.get(BOSS_SKILL_QIANG_ZHI_JIA_BAN, 0) <= 0 and has_stage:
                return BOSS_SKILL_QIANG_ZHI_JIA_BAN
            if (cooldowns.get(BOSS_SKILL_LONG_CHANG_ZHI_XIN, 0) <= 0
                    and any(pet["pp"].get(sid, 0) > 0 for sid in pet["skills"])):
                return BOSS_SKILL_LONG_CHANG_ZHI_XIN
            if cooldowns.get(BOSS_SKILL_CHANG_GUI_WEI_YAN, 0) <= 0:
                return BOSS_SKILL_CHANG_GUI_WEI_YAN
            return BOSS_SKILL_CHANG_ZHANG_XI_SHUI
        return choose_boss_skill(
            pet["stages"]["def"],
            pet["attackHalveUses"],
            state["vacationCooldown"],
            state["lastSkill"],
        )

    def _state_payload(self):
        """返回战斗状态快照（不含日志与时间线，供动画帧复用）。"""
        active_pet = self.active_pet
        return {
            "douErDunUses": self.dou_er_dun_uses,
            "round": self.round,
            "finished": self.finished,
            "winner": self.winner,
            "pendingAction": bool(self.pending_attack),
            "awaitingSwitch": bool(self.awaiting_switch),
            "playerEffects": {
                "statusBlockTurns": self._player_status_block_turns(),
                "damageHalfTurns": self._player_damage_half_turns(),
            },
            "bossEffects": {
                "buffBlockTurns": self._boss_buff_block_turns(),
            },
            "activePetId": active_pet["id"],
            "bossIndex": self.boss_index,
            "bossCount": len(self.boss_defs),
            "bosses": [
                {
                    "id": state["id"],
                    "name": state["name"],
                    "element": state["element"],
                    "hp": state["hp"],
                    "maxHp": state["maxHp"],
                    "defeated": state["hp"] <= 0,
                }
                for state in self.boss_states
            ],
            "boss": {
                "id": self.boss_state["id"],
                "name": self.boss_state["name"],
                "element": self.boss_state["element"],
                "hp": self.boss_state["hp"],
                "maxHp": self.boss_state["maxHp"],
                "stages": dict(self.boss_state["stages"]),
                "stats": {
                    key: _stage_value(
                        self.boss_state["stats"][key],
                        self.boss_state["stages"].get(key, 0),
                    )
                    for key in ("atk", "def", "spa", "spd", "spe")
                },
                "vacationCooldown": self.boss_state["vacationCooldown"],
                "lastSkill": self.boss_state["lastSkill"],
                "skillCooldowns": dict(self.boss_state.get("skillCooldowns") or {}),
                "effects": dict(self.boss_state.get("effects") or {}),
                "passive": dict(self.boss.get("passive")) if isinstance(self.boss.get("passive"), dict) else None,
                **{key: self.boss_state[key] for key in ("debt", "disguised", "rageTurns", "stunned", "silenceTurns") if key in self.boss_state},
                "reflectActive": self.boss_state.get("reflectRound") == self.round,
            },
            "team": [
                {
                    "id": pet["id"],
                    "name": pet["name"],
                    "element": pet["element"],
                    "level": pet["level"],
                    "hp": pet["hp"],
                    "maxHp": pet["maxHp"],
                    "alive": pet["hp"] > 0,
                    "active": pet is active_pet,
                    "skills": list(pet["skills"]),
                    "pp": dict(pet["pp"]),
                    "stages": dict(pet["stages"]),
                    "stats": {
                        key: _stage_value(PLAYER_BASE_STATS[key], pet["stages"].get(key, 0))
                        for key in ("atk", "def", "spa", "spd", "spe")
                    },
                    "effects": dict(pet["effects"]),
                    "attackHalveUses": pet["attackHalveUses"],
                }
                for pet in self.pets
            ],
        }

    def snapshot(self):
        """返回当前战斗快照（供接口/测试观察）。"""
        payload = self._state_payload()
        payload["log"] = [dict(item) for item in self.log]
        payload["timeline"] = [dict(frame) for frame in self.timeline]
        return payload

    def _begin_timeline(self):
        self.timeline = []
        self._timeline_log_cursor = len(self.log)

    def _record_timeline(self, actor, action, skill_id="", skill_name="", extra=None):
        """记录一个动画帧：actor 完成一次行动后的状态与新增日志。"""
        new_logs = [dict(item) for item in self.log[self._timeline_log_cursor:]]
        self._timeline_log_cursor = len(self.log)
        frame = {
            "seq": len(self.timeline) + 1,
            "actor": actor,
            "action": action,
            "skillId": skill_id or "",
            "skillName": skill_name or "",
            "logs": new_logs,
            "state": self._state_payload(),
        }
        if isinstance(extra, dict):
            frame.update(extra)
        self.timeline.append(frame)
        return frame

    def _hp_signature(self):
        return (
            self.boss_state["hp"],
            tuple(pet["hp"] for pet in self.pets),
            self.boss_index,
            self.finished,
            self.awaiting_switch,
        )

    def _record_round_end_if_changed(self, before_signature):
        if self._hp_signature() != before_signature or len(self.log) > self._timeline_log_cursor:
            self._record_timeline("system", "round_end", skill_name="回合结算")

    # ============================================================
    # 玩家操作
    # ============================================================
    def player_use_skill(self, skill_id):
        self._ensure_active()
        if self.awaiting_switch:
            raise ApiError(409, "SWITCH_REQUIRED", "当前囧哥已经倒下，请先选择下一只囧哥登场")
        pet = self.active_pet
        if skill_id not in pet["skills"]:
            raise ApiError(400, "INVALID_SKILL", "这只囧哥没有携带该技能")
        if pet["pp"].get(skill_id, 0) <= 0:
            raise ApiError(409, "NO_PP", "该技能已经没有使用次数了")
        self._begin_timeline()
        player_skill_name = SKILL_BY_ID.get(skill_id, {}).get("name", skill_id)
        # 【商可耍起】强制切换后，本回合尚未结束：新登场的囧哥可以直接行动
        if self.pending_attack:
            pet["pp"][skill_id] -= 1
            self._apply_player_action(pet, skill_id)
            if self.boss_state["hp"] <= 0:
                self._handle_boss_defeated()
            if pet["hp"] <= 0 and not self.finished:
                self._handle_active_faint()
            self.pending_attack = False
            self._record_timeline("player", "skill", skill_id, player_skill_name,
                                  {"target": "boss"})
            before = self._hp_signature()
            self._end_round()
            self._record_round_end_if_changed(before)
            return self.snapshot()
        boss_skill = self.choose_boss_skill()
        boss_skill_name = (self.boss_skills.get(boss_skill) or {}).get("name", boss_skill)
        self.round += 1
        boss_index_before = self.boss_index
        player_speed = _stage_value(PLAYER_BASE_STATS["spe"], pet["stages"]["spe"])
        boss_speed = _stage_value(
            self.boss_state["stats"]["spe"], self.boss_state["stages"].get("spe", 0)
        )
        boss_priority = self._boss_skill_priority(boss_skill)
        player_priority = int(SKILL_BY_ID.get(skill_id, {}).get("priority", 0) or 0)
        # 持盾时先结算玩家技能，避免军士长夺取速度后在破盾前已经行动。
        shielded = self.boss_state.get("disguised", False)
        if shielded or boss_skill is None:
            player_first = True
        elif player_priority > boss_priority:
            player_first = True
        elif boss_priority > player_priority:
            player_first = False
        else:
            player_first = player_speed >= boss_speed
        if player_first:
            pet["pp"][skill_id] -= 1
            self._apply_player_action(pet, skill_id)
            if self.boss_state["hp"] <= 0:
                self._handle_boss_defeated()
            if pet["hp"] <= 0 and not self.finished:
                self._handle_active_faint()
            self._record_timeline("player", "skill", skill_id, player_skill_name,
                                  {"target": "boss"})
            if not self.finished and (boss_skill is None or (shielded and not self.boss_state["disguised"])):
                self._skip_stunned_turn()
            elif (not self.finished and self.boss_index == boss_index_before
                  and self.boss_state["hp"] > 0 and pet["hp"] > 0):
                if boss_skill == BOSS_SKILL_YOU:
                    self._apply_boss_mimic(skill_id, pet)
                else:
                    self._apply_boss_skill(boss_skill, pet)
                if pet["hp"] <= 0 and not self.finished:
                    self._handle_active_faint()
                extra = {"target": "player"}
                if boss_skill == BOSS_SKILL_YOU:
                    extra["mimickedSkillId"] = skill_id
                    extra["mimickedSkillName"] = player_skill_name
                self._record_timeline(
                    "boss", "mimic" if boss_skill == BOSS_SKILL_YOU else "skill",
                    boss_skill, boss_skill_name, extra
                )
        else:
            if boss_skill == BOSS_SKILL_SHANG_KE_SHUA_QI:
                switched = self._apply_boss_skill(boss_skill, pet)
                if switched and not self.finished:
                    new_pet = self.active_pet
                    if (skill_id in new_pet["skills"]
                            and new_pet["pp"].get(skill_id, 0) > 0):
                        # 先记录 BOSS 强制换宠帧，再结算新登场囧哥的后续行动帧
                        self._record_timeline(
                            "boss", "skill", boss_skill, boss_skill_name,
                            {"target": "player", "forcedSwitch": True}
                        )
                        # 新登场的囧哥携带同一技能：本回合直接用它完成玩家选择的行动
                        new_pet["pp"][skill_id] -= 1
                        self._apply_player_action(new_pet, skill_id)
                        if self.boss_state["hp"] <= 0:
                            self._handle_boss_defeated()
                        if new_pet["hp"] <= 0 and not self.finished:
                            self._handle_active_faint()
                        self._record_timeline("player", "skill", skill_id, player_skill_name,
                                              {"target": "boss"})
                        before = self._hp_signature()
                        self._end_round()
                        self._record_round_end_if_changed(before)
                        return self.snapshot()
                    # 新囧哥没有该技能：本回合尚未结束，等待玩家为它选择行动
                    self.pending_attack = True
                    self._record_timeline(
                        "boss", "skill", boss_skill, boss_skill_name,
                        {"target": "player", "forcedSwitch": True}
                    )
                    return self.snapshot()
                self._record_timeline(
                    "boss", "skill", boss_skill, boss_skill_name,
                    {"target": "player", "forcedSwitch": bool(switched)}
                )
            else:
                self._apply_boss_skill(boss_skill, pet)
                self._record_timeline(
                    "boss", "mimic" if boss_skill == BOSS_SKILL_YOU else "skill",
                    boss_skill, boss_skill_name, {"target": "player"}
                )
            if pet["hp"] <= 0 and not self.finished:
                self._handle_active_faint()
            if (not self.finished and self.boss_state["hp"] > 0
                    and pet["hp"] > 0 and self.active_pet is pet):
                pet["pp"][skill_id] -= 1
                self._apply_player_action(pet, skill_id)
                if self.boss_state["hp"] <= 0:
                    self._handle_boss_defeated()
                if pet["hp"] <= 0 and not self.finished:
                    self._handle_active_faint()
                self._record_timeline("player", "skill", skill_id, player_skill_name,
                                      {"target": "boss"})
        before = self._hp_signature()
        self._end_round()
        self._record_round_end_if_changed(before)
        return self.snapshot()

    def validate_item_use(self, item_id):
        """校验当前是否可以主动使用道具，并返回道具定义。"""
        self._ensure_active()
        if self.awaiting_switch:
            raise ApiError(409, "SWITCH_REQUIRED", "当前囧哥已经倒下，请先选择下一只囧哥登场")
        definition = ITEM_CATALOG.get(item_id)
        if definition is None:
            raise ApiError(400, "INVALID_ITEM", "道具不存在")
        if item_id == ITEM_DOU_ER_DUN:
            if self.boss_state["id"] != "xian_bei_guard":
                raise ApiError(403, "ITEM_STAGE_ONLY", "窦尔墩文件仅能在第四关使用")
            if self.dou_er_dun_uses <= 0:
                raise ApiError(409, "NO_ITEM_USES", "未持有窦尔墩文件或本局使用次数已耗尽")
            return definition
        pet = self.active_pet
        _, restored = restore_active_pet_pp(pet["pp"], pet["skills"], definition["ppRestore"])
        if restored <= 0:
            raise ApiError(409, "PP_FULL", "场上囧哥所有技能的 PP 已经满了")
        return definition

    def _apply_item_effect(self, pet, definition):
        new_pp, restored = restore_active_pet_pp(
            pet["pp"], pet["skills"], definition["ppRestore"]
        )
        pet["pp"] = new_pp
        self._log(
            "player",
            "{} 使用了【{}】，所有技能回复了 {} 点 PP（消耗本回合行动）".format(
                pet["name"], definition["name"], restored
            ),
            "item",
        )
        return restored

    def player_use_item(self, item_id):
        """玩家使用道具：回复场上囧哥所有技能 PP，并消耗本回合行动。"""
        definition = self.validate_item_use(item_id)
        if item_id == ITEM_DOU_ER_DUN:
            self._begin_timeline()
            self.round += 1
            self.dou_er_dun_uses -= 1
            self.boss_state.update(rageTurns=0, stunned=False, silenceTurns=2)
            self._log("player", "使用【窦尔墩文件】：解除狂暴，沉默大专军士长两回合（消耗本回合行动）", "item")
            self._record_timeline("player", "item", item_id, definition["name"], {"itemId": item_id})
            self._skip_stunned_turn()
            before = self._hp_signature()
            self._end_round()
            self._record_round_end_if_changed(before)
            return self.snapshot()
        self._begin_timeline()
        item_name = definition["name"]
        pet = self.active_pet
        # 【商可耍起】强制切换后，本回合尚未结束：新登场的囧哥可用药水结束本回合
        if self.pending_attack:
            restored = self._apply_item_effect(pet, definition)
            self.pending_attack = False
            self._record_timeline(
                "player", "item", item_id, item_name,
                {"itemId": item_id, "restoredPp": restored}
            )
            before = self._hp_signature()
            self._end_round()
            self._record_round_end_if_changed(before)
            return self.snapshot()
        boss_skill = self.choose_boss_skill()
        boss_skill_name = (self.boss_skills.get(boss_skill) or {}).get("name", boss_skill)
        self.round += 1
        if boss_skill == BOSS_SKILL_SHANG_KE_SHUA_QI:
            # 必定先手：BOSS 先强制换宠，随后新登场的囧哥使用药水并结束本回合
            switched = self._apply_boss_skill(boss_skill, pet)
            self._record_timeline(
                "boss", "skill", boss_skill, boss_skill_name,
                {"target": "player", "forcedSwitch": bool(switched)}
            )
            restored = self._apply_item_effect(self.active_pet, definition)
            self._record_timeline(
                "player", "item", item_id, item_name,
                {"itemId": item_id, "restoredPp": restored}
            )
            before = self._hp_signature()
            self._end_round()
            self._record_round_end_if_changed(before)
            return self.snapshot()
        restored = self._apply_item_effect(pet, definition)
        self._record_timeline(
            "player", "item", item_id, item_name,
            {"itemId": item_id, "restoredPp": restored}
        )
        if boss_skill is None:
            self._skip_stunned_turn()
        else:
            self._apply_boss_skill(boss_skill, pet)
            if pet["hp"] <= 0 and not self.finished:
                self._handle_active_faint()
            self._record_timeline(
                "boss", "mimic" if boss_skill == BOSS_SKILL_YOU else "skill",
                boss_skill, boss_skill_name, {"target": "player"}
            )
        before = self._hp_signature()
        self._end_round()
        self._record_round_end_if_changed(before)
        return self.snapshot()

    def player_switch(self, pet_id):
        self._ensure_active()
        if not isinstance(pet_id, str) or not pet_id:
            raise ApiError(400, "INVALID_PET", "请选择要切换的囧哥")
        target_index = None
        for index, pet in enumerate(self.pets):
            if pet["id"] == pet_id:
                target_index = index
                break
        if target_index is None:
            raise ApiError(404, "PET_NOT_FOUND", "这只囧哥不在出战队伍中")
        if target_index == self.active_index:
            if self.awaiting_switch:
                raise ApiError(409, "PET_FAINTED", "当前囧哥已经倒下，请选择其他存活的囧哥")
            raise ApiError(409, "PET_ALREADY_ACTIVE", "这只囧哥已经在场上")
        if self.pets[target_index]["hp"] <= 0:
            raise ApiError(409, "PET_FAINTED", "这只囧哥已经倒下了，无法切换")
        self._begin_timeline()
        if self.awaiting_switch:
            # 囧哥倒下后由玩家自己选择替补登场，不消耗本回合（直接进入下一回合）
            old_name = self.active_pet["name"]
            self._switch_active(target_index)
            self.awaiting_switch = False
            self.pending_attack = False
            self._log("player", "{} 登场！".format(self.active_pet["name"]), "switch")
            self._record_timeline("player", "switch", "", "选择囧哥登场", {
                "petId": self.active_pet["id"],
                "petName": self.active_pet["name"],
                "fromPetName": old_name,
                "afterFaint": True,
            })
            return self.snapshot()
        if self.pending_attack:
            # 【商可耍起】后的本回合尚未结束；玩家选择切换会消耗本回合行动
            old_name = self.active_pet["name"]
            self._switch_active(target_index)
            self.pending_attack = False
            self._record_timeline("player", "switch", "", "切换囧哥", {
                "petId": self.active_pet["id"],
                "petName": self.active_pet["name"],
                "fromPetName": old_name,
            })
            before = self._hp_signature()
            self._end_round()
            self._record_round_end_if_changed(before)
            return self.snapshot()
        boss_skill = self.choose_boss_skill()
        boss_skill_name = (self.boss_skills.get(boss_skill) or {}).get("name", boss_skill)
        self.round += 1
        old_name = self.active_pet["name"]
        if boss_skill == BOSS_SKILL_SHANG_KE_SHUA_QI:
            # 必定先手：先记录强制换宠帧，再结算玩家主动切换（消耗本回合）
            switched = self._apply_boss_skill(boss_skill, self.active_pet)
            self._record_timeline(
                "boss", "skill", boss_skill, boss_skill_name,
                {"target": "player", "forcedSwitch": bool(switched)}
            )
            if self.active_index != target_index:
                self._switch_active(target_index)
            self._record_timeline("player", "switch", "", "切换囧哥", {
                "petId": self.active_pet["id"],
                "petName": self.active_pet["name"],
                "fromPetName": old_name,
            })
            before = self._hp_signature()
            self._end_round()
            self._record_round_end_if_changed(before)
            return self.snapshot()
        self._switch_active(target_index)
        self._record_timeline("player", "switch", "", "切换囧哥", {
            "petId": self.active_pet["id"],
            "petName": self.active_pet["name"],
            "fromPetName": old_name,
        })
        if boss_skill is None:
            self._skip_stunned_turn()
        else:
            self._apply_boss_skill(boss_skill, self.active_pet)
            if self.active_pet["hp"] <= 0:
                self._handle_active_faint()
            self._record_timeline(
                "boss", "mimic" if boss_skill == BOSS_SKILL_YOU else "skill",
                boss_skill, boss_skill_name, {"target": "player"}
            )
        before = self._hp_signature()
        self._end_round()
        self._record_round_end_if_changed(before)
        return self.snapshot()

    # ============================================================
    # 内部结算
    # ============================================================
    def _ensure_active(self):
        if self.finished:
            raise ApiError(409, "BATTLE_FINISHED", "战斗已经结束")

    def _finish(self, winner):
        self.finished = True
        self.winner = winner
        self.awaiting_switch = False
        self.pending_attack = False
        self._log(
            "boss" if winner == "player" else "player",
            "{} 获胜！".format("挑战者" if winner == "player" else self.boss_state["name"]),
            "finish",
        )

    def _log(self, actor, text, kind="system"):
        self.log.append({
            "id": len(self.log) + 1,
            "actor": actor,
            "text": text,
            "kind": kind,
        })

    def _end_round(self):
        pet = self.active_pet
        if not self.finished and pet["hp"] > 0:
            effects = pet["effects"]
            if effects.get("dotTurns", 0) > 0 and self.boss_state["hp"] > 0:
                self.boss_state["hp"] = max(0, self.boss_state["hp"] - DOT_DAMAGE)
                self._log(
                    "player",
                    "【逆风尿】效果使 {} 额外减少 {} 点体力（剩余 {}/{}）".format(
                        self.boss_state["name"], DOT_DAMAGE,
                        self.boss_state["hp"], self.boss_state["maxHp"]
                    ),
                    "effect",
                )
                if self.boss_state["hp"] <= 0:
                    self._handle_boss_defeated()
            if not self.finished and effects.get("selfDotTurns", 0) > 0:
                pet["hp"] = max(0, pet["hp"] - DOT_DAMAGE)
                self._log(
                    "boss",
                    "【逆风尿】的持续效果使 {} 额外减少 {} 点体力（剩余 {}/{}）".format(
                        pet["name"], DOT_DAMAGE, pet["hp"], pet["maxHp"]
                    ),
                    "effect",
                )
                if pet["hp"] <= 0:
                    self._handle_active_faint()
            if not self.finished and pet["hp"] > 0 and effects.get("regenTurns", 0) > 0:
                before = pet["hp"]
                pet["hp"] = min(pet["maxHp"], pet["hp"] + REGEN_HEAL)
                healed = pet["hp"] - before
                if healed > 0:
                    self._log(
                        "player",
                        "{} 的【喘息】效果回复了 {} 点体力（当前 {}/{}）".format(
                            pet["name"], healed, pet["hp"], pet["maxHp"]
                        ),
                        "effect",
                    )
            for key in ("specialHalfTurns", "physicalHalfTurns", "regenTurns",
                        "dotTurns", "selfDotTurns"):
                if effects.get(key, 0) > 0:
                    effects[key] -= 1
        if not self.finished and self.boss_state["hp"] > 0:
            boss_effects = self.boss_state.get("effects") or {}
            if boss_effects.get("regenTurns", 0) > 0:
                before = self.boss_state["hp"]
                self.boss_state["hp"] = min(self.boss_state["maxHp"], before + REGEN_HEAL)
                healed = self.boss_state["hp"] - before
                if healed > 0:
                    self._log(
                        "boss",
                        "{} 的【喘息】效果回复了 {} 点体力（当前 {}/{}）".format(
                            self.boss_state["name"], healed,
                            self.boss_state["hp"], self.boss_state["maxHp"]
                        ),
                        "effect",
                    )
            for key in ("specialHalfTurns", "physicalHalfTurns", "regenTurns"):
                if boss_effects.get(key, 0) > 0:
                    boss_effects[key] -= 1
        if self.boss_state.get("silenceTurns", 0):
            self.boss_state["silenceTurns"] -= 1
            if not self.boss_state["silenceTurns"]:
                self._log("boss", "窦尔墩文件的沉默效果结束。", "status")
        if self.boss_state["vacationCooldown"] > 0:
            self.boss_state["vacationCooldown"] -= 1
        for state in self.boss_states:
            cooldowns = state.get("skillCooldowns") or {}
            for key in list(cooldowns):
                if cooldowns[key] > 0:
                    cooldowns[key] -= 1

    @staticmethod
    def _reset_pet_temporary(pet):
        pet["stages"] = {key: 0 for key in ("atk", "def", "spa", "spd", "spe")}
        pet["effects"] = _fresh_effects()
        pet["attackHalveUses"] = 0

    def _handle_boss_defeated(self):
        """当前 BOSS 体力归零：切换到下一只 BOSS，全部击败后玩家获胜。"""
        if self.finished:
            return
        if self.boss_index + 1 >= len(self.boss_defs):
            self._finish("player")
            return
        old_state = self.boss_state
        self.boss_index += 1
        self._set_active_boss(self.boss_index)
        buff = self.next_boss_stages
        self.next_boss_stages = None
        if buff:
            for key, delta in buff.items():
                if key in self.boss_state["stages"]:
                    self._change_boss_stage(key, delta)
            self._log(
                "system",
                "{} 被击败后，{} 登场，防御与特防等级 +{}".format(
                    old_state["name"], self.boss_state["name"], buff.get("def", 0)
                ),
                "switch",
            )
        else:
            self._log(
                "system",
                "{} 被击败，{} 登场！".format(old_state["name"], self.boss_state["name"]),
                "switch",
            )

    def _handle_active_faint(self):
        pet = self.active_pet
        self._reset_pet_temporary(pet)
        self._log("player", "{} 倒下了！".format(pet["name"]), "faint")
        if any(other["hp"] > 0 for other in self.pets):
            self.awaiting_switch = True
            self.pending_attack = False
            self._log("player", "请选择下一只囧哥登场！", "switch")
            return
        self._finish("boss")

    def _switch_active(self, target_index, clear_old=True):
        if clear_old:
            self._reset_pet_temporary(self.active_pet)
        new_pet = self.pets[target_index]
        self._reset_pet_temporary(new_pet)
        self.active_index = target_index

    def _crit_roll(self):
        if not self.crit_enabled:
            return False
        return self.rng.random() < CRIT_CHANCE

    def _element_multiplier(self, attacker, defender):
        return 1.4 if element_counters(attacker, defender) else 1.0

    def _is_crit_guaranteed(self, pet):
        effects = pet["effects"]
        start = effects.get("critFromRound")
        until = effects.get("critUntilRound")
        return start is not None and until is not None and start <= self.round <= until

    def _boss_crit_guaranteed(self):
        effects = self.boss_state.get("effects") or {}
        start = effects.get("critFromRound")
        until = effects.get("critUntilRound")
        return start is not None and until is not None and start <= self.round <= until

    def _boss_crit_roll(self):
        if self._boss_crit_guaranteed():
            return True
        return self._crit_roll()

    def _active_reflect_multiplier(self):
        if self.boss_state.get("reflectRound") != self.round:
            return 0
        for skill in self.boss_skills.values():
            effect = skill.get("effect") if isinstance(skill, dict) else None
            if isinstance(effect, dict) and effect.get("kind") == "damage_reflect":
                value = effect.get("multiplier", 2.0)
                if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
                    return float(value)
        return 2.0

    def _skip_stunned_turn(self):
        self.boss_state["stunned"] = False
        if self.boss_state.get("silenceTurns", 0):
            self.boss_state["rageTurns"] = 0
            self._log("boss", "大专军士长被沉默，本回合无法行动。", "status")
            self._record_timeline("boss", "skip", extra={"reason": "沉默"})
        else:
            self._log("boss", "大专军士长陷入眩晕，本回合无法行动。", "status")
            self._record_timeline("boss", "skip", extra={"reason": "眩晕"})

    def _break_certificate(self):
        boss = self.boss_state
        boss.update(disguised=False, debt=0)
        if boss["hp"] > 0 and not boss.get("silenceTurns", 0):
            boss["rageTurns"] = 3
            self._log("boss", "证书碎裂！大专军士长化身怒熊，下回合起连续三次使用【仙贝的威严】，伤害 +10%！", "effect")

    def _apply_player_action(self, pet, skill_id):
        definition = SKILL_BY_ID[skill_id]
        boss = self.boss_state
        if definition["type"] == "status" and self._player_status_block_turns() > 0:
            self._log(
                "boss",
                "【一毛不拔】的效果仍在持续，{} 使用的属性技能【{}】没有产生效果".format(
                    pet["name"], definition["name"]
                ),
                "status",
            )
            return
        if (skill_id in ("bu_shui_la", "ji_ta_tan_chang", "bai_si_xian_jing")
                and self._player_buff_block_turns() > 0):
            self._log(
                "boss",
                "【喷二四救世光】的效果仍在持续，{} 使用的【{}】无法提升属性等级".format(
                    pet["name"], definition["name"]
                ),
                "status",
            )
            return
        if boss.get("disguised") and definition["type"] == "status":
            refund = min(boss["hp"], boss["debt"])
            boss["hp"] -= refund
            before = pet["hp"]
            pet["hp"] = min(pet["maxHp"], before + refund)
            self._log("player", "查验学籍：毕业证上的校名比那所 985 多了四个字！大专军士长退还 {} 点体力，{} 回复 {} 点。".format(
                refund, pet["name"], pet["hp"] - before), "effect")
            self._break_certificate()
            if not boss["hp"]:
                return
        if skill_id == "po_jie":
            def_delta = self._change_boss_stage("def", -1)
            spd_delta = self._change_boss_stage("spd", -1)
            if def_delta < 0 or spd_delta < 0:
                self._log("player", "{} 使用【{}】，降低了 {} 的防御与特防等级".format(
                    pet["name"], definition["name"], self.boss_state["name"]
                ), "status")
            else:
                self._log("player", "{} 使用【{}】，但 {} 的属性等级无法被减少到 0 以下".format(
                    pet["name"], definition["name"], self.boss_state["name"]
                ), "status")
            return
        if skill_id == "bu_shui_la":
            for key in ("def", "spd"):
                pet["stages"][key] = _clamp_stage(pet["stages"][key], 1)
            self._log("player", "{} 使用【{}】，自身防御与特防等级提升".format(
                pet["name"], definition["name"]
            ), "status")
            return
        if skill_id == "ji_ta_tan_chang":
            for key in ("def", "spd", "spe"):
                pet["stages"][key] = _clamp_stage(pet["stages"][key], 2)
            self._log("player", "{} 使用【{}】，自身防御、特防、速度等级 +2".format(
                pet["name"], definition["name"]
            ), "status")
            return
        if skill_id == "ca_han":
            pet["effects"]["critFromRound"] = self.round + 1
            pet["effects"]["critUntilRound"] = self.round + 2
            self._log("player", "{} 使用【{}】，接下来 2 回合直接攻击必定致命一击".format(
                pet["name"], definition["name"]
            ), "status")
            return
        if skill_id == "tian_yuan_cui_ji_bao":
            pet["effects"]["specialHalfTurns"] = max(pet["effects"]["specialHalfTurns"], 5)
            self._log("player", "{} 使用【{}】，5 回合内受到的特殊攻击伤害减半".format(
                pet["name"], definition["name"]
            ), "status")
            return
        if skill_id == "xiao_niu":
            pet["effects"]["physicalHalfTurns"] = max(pet["effects"]["physicalHalfTurns"], 5)
            self._log("player", "{} 使用【{}】，5 回合内受到的物理攻击伤害减半".format(
                pet["name"], definition["name"]
            ), "status")
            return
        if skill_id == "jin_yan":
            self.boss_state["stages"] = {key: 0 for key in STAT_KEYS}
            self._log("player", "{} 使用【{}】，消除了 {} 的所有强化等级".format(
                pet["name"], definition["name"], self.boss_state["name"]
            ), "status")
            return
        if skill_id == "bai_si_xian_jing":
            for key in STAT_KEYS:
                pet["stages"][key] = _clamp_stage(pet["stages"][key], 1)
            self._log("player", "{} 使用【{}】，自身攻击、特攻、防御、特防、速度等级 +1".format(
                pet["name"], definition["name"]
            ), "status")
            return
        if skill_id == "jue_ming_shuang_si":
            if self.rng.random() < 0.01:
                self.boss_state["hp"] = 0
                self._log("player", "{} 使用【{}】，触发 1% 概率秒杀，{} 倒下了！".format(
                    pet["name"], definition["name"], self.boss_state["name"]
                ), "attack")
            else:
                self._log("player", "{} 使用【{}】，但没有触发 1% 概率秒杀".format(
                    pet["name"], definition["name"]
                ), "status")
            return
        if skill_id == "duan_le_lian_xi":
            missing = max(0, pet["maxHp"] - pet["hp"])
            healed = self._heal_player(pet, missing // 3, definition["name"])
            if healed <= 0:
                self._log("player", "{} 使用【{}】，但已损失体力不足，没有回复体力".format(
                    pet["name"], definition["name"]
                ), "status")
            return
        if skill_id == "ma_le_ba_zi":
            changed = False
            for key in STAT_KEYS:
                if pet["stages"][key] < 0:
                    pet["stages"][key] = 0
                    changed = True
            if changed:
                self._log("player", "{} 使用【{}】，消除了自身所有属性负等级（不消除异常状态）".format(
                    pet["name"], definition["name"]
                ), "status")
            else:
                self._log("player", "{} 使用【{}】，但自身没有属性负等级".format(
                    pet["name"], definition["name"]
                ), "status")
            return
        if definition["type"] in ("physical", "special"):
            is_physical = definition["type"] == "physical"
            if is_physical:
                attack_value = _stage_value(PLAYER_BASE_STATS["atk"], pet["stages"]["atk"])
                defense_value = _stage_value(
                    self.boss_state["stats"]["def"], self.boss_state["stages"]["def"]
                )
            else:
                attack_value = _stage_value(PLAYER_BASE_STATS["spa"], pet["stages"]["spa"])
                defense_value = _stage_value(
                    self.boss_state["stats"]["spd"], self.boss_state["stages"]["spd"]
                )
            damage = max(0, _round_half_up(definition["power"] * attack_value - defense_value))
            type_multiplier = self._element_multiplier(pet["element"], self.boss_state["element"])
            damage = _round_half_up(damage * type_multiplier)
            crit = self._is_crit_guaranteed(pet)
            if not crit and self.crit_enabled and self.rng.random() < CRIT_CHANCE:
                crit = True
            if crit:
                damage = _round_half_up(damage * CRIT_MULTIPLIER)
            halved_notes = []
            if self._player_damage_half_turns() > 0:
                damage = _round_half_up(damage * 0.5)
                halved_notes.append("个人隐私减半")
            if pet["attackHalveUses"] > 0:
                damage = _round_half_up(damage * 0.5)
                pet["attackHalveUses"] -= 1
                halved_notes.append("休假减半")
            boss_effects = self.boss_state.get("effects") or {}
            half_key = "physicalHalfTurns" if is_physical else "specialHalfTurns"
            if boss_effects.get(half_key, 0) > 0:
                damage = _round_half_up(damage * 0.5)
                halved_notes.append("物理伤害减半" if is_physical else "特殊伤害减半")
            if boss.get("disguised"):
                damage = min(damage, 1)
                self._log("boss", "【隐瞒学历】本次直接伤害至多为 1 点，借条被撕毁！", "effect")
            damage = max(0, damage)
            self.boss_state["hp"] = max(0, self.boss_state["hp"] - damage)
            if boss.get("disguised"):
                self._break_certificate()
            text = "{} 使用【{}】，对 {} 造成 {} 点伤害".format(
                pet["name"], definition["name"], self.boss_state["name"], damage
            )
            if type_multiplier > 1:
                text += "（系别克制 ×{}）".format(type_multiplier)
            if crit:
                text += "（致命一击！）"
            if halved_notes:
                text += "（{}）".format("、".join(halved_notes))
            self._log("player", text, "attack")

            # 【撬动杠杆】：本回合内向曾勇造成伤害会被反弹 2 倍
            reflect_multiplier = self._active_reflect_multiplier()
            if reflect_multiplier > 0 and damage > 0:
                reflected = _round_half_up(damage * reflect_multiplier)
                pet["hp"] = max(0, pet["hp"] - reflected)
                self._log(
                    "boss",
                    "{} 的【撬动杠杆】将 {} 点伤害反弹 2 倍，{} 受到 {} 点伤害（剩余 {}/{}）".format(
                        self.boss_state["name"], damage, pet["name"], reflected,
                        pet["hp"], pet["maxHp"]
                    ),
                    "attack",
                )

            # 【周厂长是谁】：对对方造成伤害的 1/4 反弹给自己
            if skill_id == "zhou_chang_zhang_shi_shui" and damage > 0:
                recoil = damage // 4
                if recoil > 0:
                    pet["hp"] = max(0, pet["hp"] - recoil)
                    self._log(
                        "player",
                        "{} 的【{}】反伤 {} 点体力（剩余 {}/{}）".format(
                            pet["name"], definition["name"], recoil, pet["hp"], pet["maxHp"]
                        ),
                        "effect",
                    )

            if self.boss_state["hp"] <= 0:
                return

            if skill_id == "pen_er_si_jiu_shi_guang":
                self.boss_buff_block_from = self.round
                self.boss_buff_block_until = self.round + 2
                self._log(
                    "player",
                    "{} 使用【{}】，{} 在接下来 3 回合内无法进一步提升能力等级".format(
                        pet["name"], definition["name"], self.boss_state["name"]
                    ),
                    "effect",
                )

            # 造成伤害后的回复/附加效果
            if skill_id == "mo_hei":
                self._heal_player(pet, damage // 2, definition["name"])
            elif skill_id == "guai_dan_ke_ke_qiu":
                self._heal_player(pet, damage // 8, definition["name"])
            if skill_id == "pao_bu" and self.rng.random() < 0.15:
                if self._change_boss_stage("spa", -1) < 0:
                    self._log("player", "{} 的特攻等级下降".format(self.boss_state["name"]), "status")
            elif skill_id == "jian_mao" and self.rng.random() < 0.10:
                if self._change_boss_stage("def", -1) < 0:
                    self._log("player", "{} 的防御等级下降".format(self.boss_state["name"]), "status")
            elif skill_id == "chuan_xi":
                pet["effects"]["regenTurns"] = max(pet["effects"]["regenTurns"], 3)
                self._log("player", "{} 进入喘息状态，3 回合内每回合回复 {} 点体力".format(
                    pet["name"], REGEN_HEAL
                ), "effect")
            elif skill_id == "ni_feng_niao":
                pet["effects"]["dotTurns"] = max(pet["effects"]["dotTurns"], 3)
                self._log("player", "{} 进入逆风尿状态，3 回合内每回合额外减少 {} 点体力".format(
                    self.boss_state["name"], DOT_DAMAGE
                ), "effect")
            return
        self._log("player", "{} 使用【{}】".format(pet["name"], definition["name"]), "status")

    def _heal_player(self, pet, amount, label):
        if amount <= 0 or pet["hp"] <= 0:
            return 0
        before = pet["hp"]
        pet["hp"] = min(pet["maxHp"], pet["hp"] + amount)
        healed = pet["hp"] - before
        if healed > 0:
            self._log("player", "{} 的【{}】回复了 {} 点体力（当前 {}/{}）".format(
                pet["name"], label, healed, pet["hp"], pet["maxHp"]
            ), "heal")
        return healed

    def _heal_boss(self, amount, label):
        if amount <= 0 or self.boss_state["hp"] <= 0:
            return 0
        before = self.boss_state["hp"]
        self.boss_state["hp"] = min(self.boss_state["maxHp"], before + amount)
        healed = self.boss_state["hp"] - before
        if healed > 0:
            self._log("boss", "{} 的【{}】回复了 {} 点体力（当前 {}/{}）".format(
                self.boss_state["name"], label, healed,
                self.boss_state["hp"], self.boss_state["maxHp"]
            ), "heal")
        return healed

    def _random_pick(self, items):
        """用注入的随机源从列表中选择一项（兼容只有 random() 的测试随机源）。"""
        if not items:
            return None
        index = int(self.rng.random() * len(items))
        index = max(0, min(len(items) - 1, index))
        return items[index]

    def _boss_attack_damage(self, definition, pet, is_physical, default_name):
        power = definition.get("power")
        if isinstance(power, bool) or not isinstance(power, (int, float)):
            raise ValueError("boss attack skill power is required")
        if is_physical:
            attack_value = _stage_value(
                self.boss_state["stats"]["atk"], self.boss_state["stages"].get("atk", 0)
            )
            defense_value = _stage_value(PLAYER_BASE_STATS["def"], pet["stages"]["def"])
            half_key = "physicalHalfTurns"
            half_label = "物理伤害减半"
        else:
            attack_value = _stage_value(
                self.boss_state["stats"]["spa"], self.boss_state["stages"].get("spa", 0)
            )
            defense_value = _stage_value(PLAYER_BASE_STATS["spd"], pet["stages"]["spd"])
            half_key = "specialHalfTurns"
            half_label = "特殊伤害减半"
        damage = max(0, _round_half_up(power * attack_value - defense_value))
        type_multiplier = self._element_multiplier(self.boss_state["element"], pet["element"])
        damage = _round_half_up(damage * type_multiplier)
        crit = self._boss_crit_roll()
        if crit:
            damage = _round_half_up(damage * CRIT_MULTIPLIER)
        halved = False
        if pet["effects"].get(half_key, 0) > 0:
            damage = _round_half_up(damage * 0.5)
            halved = True
        raging = self.boss_state.get("rageTurns", 0) > 0
        if raging:
            damage = _round_half_up(damage * 1.10)
        damage = max(0, damage)
        pet["hp"] = max(0, pet["hp"] - damage)
        text = "{} 使用【{}】，对 {} 造成 {} 点伤害".format(
            self.boss_state["name"], definition.get("name", default_name), pet["name"], damage
        )
        if type_multiplier > 1:
            text += "（系别克制 ×{}）".format(type_multiplier)
        if crit:
            text += "（致命一击！）"
        if halved:
            text += "（{}）".format(half_label)
        if raging:
            text += "（狂暴伤害 +10%）"
        self._log("boss", text, "attack")
        return damage

    def _boss_physical_damage(self, definition, pet, default_name):
        return self._boss_attack_damage(definition, pet, True, default_name)

    def _boss_special_damage(self, definition, pet, default_name):
        return self._boss_attack_damage(definition, pet, False, default_name)

    def _apply_boss_mimic(self, player_skill_id, pet):
        """【有！】：模仿玩家本回合使用技能的效果（使用 BOSS 自身数值结算）。"""
        definition = SKILL_BY_ID.get(player_skill_id)
        mimic_name = (self.boss_skills.get(BOSS_SKILL_YOU) or {}).get("name", "有！")
        self.boss_state["lastSkill"] = BOSS_SKILL_YOU
        if definition is None:
            self._log("boss", "{} 使用【{}】，但没有可以模仿的技能".format(
                self.boss_state["name"], mimic_name
            ), "status")
            return
        self._log("boss", "{} 使用【{}】，模仿了【{}】的效果".format(
            self.boss_state["name"], mimic_name, definition["name"]
        ), "status")
        if player_skill_id == "po_jie":
            for key in ("def", "spd"):
                pet["stages"][key] = _clamp_stage(pet["stages"][key], -1)
            self._log("boss", "{} 的防御与特防等级下降".format(pet["name"]), "status")
            return
        if player_skill_id == "bu_shui_la":
            for key in ("def", "spd"):
                self._change_boss_stage(key, 1)
            self._log("boss", "{} 的防御与特防等级提升".format(self.boss_state["name"]), "status")
            return
        if player_skill_id == "ji_ta_tan_chang":
            for key in ("def", "spd", "spe"):
                self._change_boss_stage(key, 2)
            self._log("boss", "{} 的防御、特防、速度等级 +2".format(
                self.boss_state["name"]
            ), "status")
            return
        if player_skill_id == "ca_han":
            effects = self.boss_state.setdefault("effects", _fresh_boss_effects())
            effects["critFromRound"] = self.round + 1
            effects["critUntilRound"] = self.round + 2
            self._log("boss", "{} 接下来 2 回合直接攻击必定致命一击".format(
                self.boss_state["name"]
            ), "status")
            return
        if player_skill_id == "tian_yuan_cui_ji_bao":
            effects = self.boss_state.setdefault("effects", _fresh_boss_effects())
            effects["specialHalfTurns"] = max(effects.get("specialHalfTurns", 0), 5)
            self._log("boss", "{} 5 回合内受到的特殊攻击伤害减半".format(
                self.boss_state["name"]
            ), "status")
            return
        if player_skill_id == "xiao_niu":
            effects = self.boss_state.setdefault("effects", _fresh_boss_effects())
            effects["physicalHalfTurns"] = max(effects.get("physicalHalfTurns", 0), 5)
            self._log("boss", "{} 5 回合内受到的物理攻击伤害减半".format(
                self.boss_state["name"]
            ), "status")
            return
        if player_skill_id == "jin_yan":
            pet["stages"] = {key: 0 for key in STAT_KEYS}
            self._log("boss", "{} 使用【{}】，消除了 {} 的所有强化等级".format(
                self.boss_state["name"], mimic_name, pet["name"]
            ), "status")
            return
        if player_skill_id == "bai_si_xian_jing":
            deltas = [self._change_boss_stage(key, 1) for key in STAT_KEYS]
            if any(deltas):
                self._log("boss", "{} 使用【{}】，自身全能力等级 +1".format(
                    self.boss_state["name"], mimic_name
                ), "status")
            else:
                self._log("boss", "{} 使用【{}】，但无法进一步提升能力等级".format(
                    self.boss_state["name"], mimic_name
                ), "status")
            return
        if player_skill_id == "jue_ming_shuang_si":
            if self.rng.random() < 0.01:
                pet["hp"] = 0
                self._log("boss", "{} 使用【{}】，触发 1% 概率秒杀，{} 倒下了！".format(
                    self.boss_state["name"], mimic_name, pet["name"]
                ), "attack")
            else:
                self._log("boss", "{} 使用【{}】，但没有触发 1% 概率秒杀".format(
                    self.boss_state["name"], mimic_name
                ), "status")
            return
        if player_skill_id == "duan_le_lian_xi":
            missing = max(0, self.boss_state["maxHp"] - self.boss_state["hp"])
            healed = self._heal_boss(missing // 3, mimic_name)
            if healed <= 0:
                self._log("boss", "{} 使用【{}】，但已损失体力不足，没有回复体力".format(
                    self.boss_state["name"], mimic_name
                ), "status")
            return
        if player_skill_id == "ma_le_ba_zi":
            changed = False
            for key in STAT_KEYS:
                if self.boss_state["stages"][key] < 0:
                    self.boss_state["stages"][key] = 0
                    changed = True
            if changed:
                self._log("boss", "{} 使用【{}】，消除了自身所有属性负等级（不消除异常状态）".format(
                    self.boss_state["name"], mimic_name
                ), "status")
            else:
                self._log("boss", "{} 使用【{}】，但自身没有属性负等级".format(
                    self.boss_state["name"], mimic_name
                ), "status")
            return
        if definition["type"] in ("physical", "special"):
            is_physical = definition["type"] == "physical"
            if is_physical:
                damage = self._boss_physical_damage(definition, pet, definition["name"])
            else:
                damage = self._boss_special_damage(definition, pet, definition["name"])
            if pet["hp"] <= 0:
                return
            if player_skill_id == "mo_hei":
                self._heal_boss(damage // 2, definition["name"])
            elif player_skill_id == "guai_dan_ke_ke_qiu":
                self._heal_boss(damage // 8, definition["name"])
            if player_skill_id == "pao_bu" and self.rng.random() < 0.15:
                pet["stages"]["spa"] = _clamp_stage(pet["stages"]["spa"], -1)
                self._log("boss", "{} 的特攻等级下降".format(pet["name"]), "status")
            elif player_skill_id == "jian_mao" and self.rng.random() < 0.10:
                pet["stages"]["def"] = _clamp_stage(pet["stages"]["def"], -1)
                self._log("boss", "{} 的防御等级下降".format(pet["name"]), "status")
            elif player_skill_id == "chuan_xi":
                effects = self.boss_state.setdefault("effects", _fresh_boss_effects())
                effects["regenTurns"] = max(effects.get("regenTurns", 0), 3)
                self._log("boss", "{} 进入喘息状态，3 回合内每回合回复 {} 点体力".format(
                    self.boss_state["name"], REGEN_HEAL
                ), "effect")
            elif player_skill_id == "ni_feng_niao":
                pet["effects"]["selfDotTurns"] = max(pet["effects"].get("selfDotTurns", 0), 3)
                self._log("boss", "{} 进入逆风尿状态，3 回合内每回合额外减少 {} 点体力".format(
                    pet["name"], DOT_DAMAGE
                ), "effect")
            elif player_skill_id == "zhou_chang_zhang_shi_shui" and damage > 0:
                recoil = damage // 4
                if recoil > 0 and self.boss_state["hp"] > 0:
                    self.boss_state["hp"] = max(1, self.boss_state["hp"] - recoil)
                    self._log("boss", "{} 的【{}】反伤 {} 点体力（剩余 {}/{}）".format(
                        self.boss_state["name"], mimic_name, recoil,
                        self.boss_state["hp"], self.boss_state["maxHp"]
                    ), "effect")
            elif player_skill_id == "pen_er_si_jiu_shi_guang":
                # 【有！】必定后手，玩家本回合已行动完；封锁接下来 3 个玩家回合。
                self.player_buff_block_from = self.round + 1
                self.player_buff_block_until = self.round + 3
                self._log(
                    "boss",
                    "{} 使用【{}】，{} 在接下来 3 回合内无法进一步提升能力等级".format(
                        self.boss_state["name"], mimic_name, pet["name"]
                    ),
                    "effect",
                )
            return
        self._log("boss", "{} 使用【{}】，但没有产生效果".format(
            self.boss_state["name"], mimic_name
        ), "status")

    def _apply_boss_aoe(self, definition):
        power = definition.get("power")
        if isinstance(power, bool) or not isinstance(power, (int, float)):
            raise ValueError("boss aoe skill power is required")
        attack_value = _stage_value(
            self.boss_state["stats"]["spa"], self.boss_state["stages"].get("spa", 0)
        )
        crit = self._boss_crit_roll()
        parts = []
        for target in self.pets:
            if target["hp"] <= 0:
                continue
            defense_value = _stage_value(PLAYER_BASE_STATS["spd"], target["stages"]["spd"])
            damage = max(0, _round_half_up(power * attack_value - defense_value))
            type_multiplier = self._element_multiplier(
                self.boss_state["element"], target["element"]
            )
            damage = _round_half_up(damage * type_multiplier)
            if crit:
                damage = _round_half_up(damage * CRIT_MULTIPLIER)
            if target["effects"].get("specialHalfTurns", 0) > 0:
                damage = _round_half_up(damage * 0.5)
            damage = max(0, damage)
            target["hp"] = max(0, target["hp"] - damage)
            parts.append("{} -{}（剩余 {}/{}）".format(
                target["name"], damage, target["hp"], target["maxHp"]
            ))
        text = "{} 使用【{}】，对场上场下所有囧哥造成特殊伤害：{}".format(
            self.boss_state["name"], definition.get("name", "厂规威严"), "、".join(parts)
        )
        if crit:
            text += "（致命一击！）"
        self._log("boss", text, "attack")

    def _seize(self, pet):
        boss = self.boss_state
        stolen = []
        labels = {"atk": "攻击", "spa": "特攻", "def": "防御", "spd": "特防", "spe": "速度"}
        for key, value in pet["stages"].items():
            if value > 0:
                self._change_boss_stage(key, value)
                pet["stages"][key] = 0
                stolen.append(labels[key] + "+" + str(value))
        src, dst = pet["effects"], boss["effects"]
        # 逆风尿是施加给对手的持续伤害，不是自身增益。
        for key, label in (("physicalHalfTurns", "物理减伤"), ("specialHalfTurns", "特殊减伤"),
                           ("regenTurns", "回血")):
            if src[key]:
                dst[key] = max(src[key], dst[key])
                src[key] = 0
                stolen.append(label)
        if (src["critUntilRound"] or 0) >= self.round and src["critFromRound"] is not None:
            dst["critFromRound"] = src["critFromRound"]
            dst["critUntilRound"] = src["critUntilRound"]
            src["critFromRound"] = src["critUntilRound"] = None
            stolen.append("必暴")
        self._log("boss", "【夺权】" + ("夺走了" + "、".join(stolen) if stolen else "盖了个空章，没有增益可夺。"), "status")

    def _apply_boss_skill(self, skill_id, pet):
        self.boss_state["lastSkill"] = skill_id
        definition = self.boss_skills.get(skill_id)
        if definition is None:
            raise ValueError("unknown boss skill: {}".format(skill_id))
        boss = self.boss_state
        if skill_id == BOSS_SKILL_KE_KE_ONLY_LOOK:
            for other in self.pets:
                other["stages"] = {key: 0 for key in other["stages"]}
            self._log("boss", "{} 使用【{}】，消除了玩家所有囧哥的强化等级".format(
                self.boss_state["name"], definition.get("name", "你只能看着")
            ), "status")
            return
        if skill_id == BOSS_SKILL_KE_KE_NO_SILK:
            deltas = [self._change_boss_stage(key, 1) for key in STAT_KEYS]
            if any(deltas):
                self._log("boss", "{} 使用【{}】，自身攻击、特攻、防御、特防、速度等级 +1".format(
                    self.boss_state["name"], definition.get("name", "无丝足之乱耳")
                ), "status")
            else:
                self._log("boss", "{} 使用【{}】，但因【喷二四救世光】的效果无法提升能力等级".format(
                    self.boss_state["name"], definition.get("name", "无丝足之乱耳")
                ), "status")
            return
        if skill_id == BOSS_SKILL_KE_KE_PLUCK:
            turns = self._skill_effect(skill_id).get("turns", 5)
            if isinstance(turns, bool) or not isinstance(turns, (int, float)) or turns <= 0:
                turns = 5
            self.player_status_block_from = self.round
            self.player_status_block_until = self.round + int(turns) - 1
            self._log("boss", "{} 使用【{}】，玩家接下来 {} 个回合内一切属性技能无效".format(
                self.boss_state["name"], definition.get("name", "一毛不拔"), int(turns)
            ), "status")
            return
        if skill_id == BOSS_SKILL_KE_KE_PRIVACY:
            self._boss_special_damage(
                definition, pet, definition.get("name", "个人隐私")
            )
            turns = self._skill_effect(skill_id).get("turns", 3)
            if isinstance(turns, bool) or not isinstance(turns, (int, float)) or turns <= 0:
                turns = 3
            self.player_damage_half_from = self.round
            self.player_damage_half_until = self.round + int(turns) - 1
            self._log("boss", "{} 使用【{}】，玩家接下来 {} 个回合内造成的伤害减半".format(
                self.boss_state["name"], definition.get("name", "个人隐私"), int(turns)
            ), "status")
            return
        if skill_id == "duo_quan":
            self._seize(pet)
            return
        if skill_id == "jie_qian_bu_huan":
            amount = min(pet["hp"], definition["effect"]["amount"])
            pet["hp"] -= amount
            boss["debt"] = amount
            self._log("boss", "【借钱不还】借走 {} 点体力，留下一张借条。".format(amount), "attack")
            self._heal_boss(amount, definition["name"])
            return
        if skill_id == "yin_man_xue_li":
            boss["disguised"] = True
            self._log("boss", "【隐瞒学历】亮出“985”证书！用属性技能查假追债，直接攻击至多造成 1 点伤害，借条作废。", "status")
            return
        if skill_id == BOSS_SKILL_YOU:
            self._log("boss", "{} 使用【{}】，但没有可以模仿的技能".format(
                self.boss_state["name"], definition.get("name", "有！")
            ), "status")
            return False
        if skill_id == BOSS_SKILL_CE_JING_CHE_CHU_JI_SHU:
            self._set_skill_cooldown(skill_id, 3)
            bench = [
                other for index, other in enumerate(self.pets)
                if index != self.active_index and other["hp"] > 0
            ]
            if not bench:
                self._log("boss", "{} 使用【{}】，但玩家场下没有可击杀的囧哥".format(
                    self.boss_state["name"], definition.get("name", "测井车出击输")
                ), "status")
                return False
            chance = self._skill_effect(skill_id).get("chance", BENCH_KILL_CHANCE)
            if isinstance(chance, bool) or not isinstance(chance, (int, float)):
                chance = BENCH_KILL_CHANCE
            if self.rng.random() >= chance:
                self._log("boss", "{} 使用【{}】，但测井车没有命中目标".format(
                    self.boss_state["name"], definition.get("name", "测井车出击输")
                ), "status")
                return False
            target = self._random_pick(bench)
            target["hp"] = 0
            self._reset_pet_temporary(target)
            self._log("boss", "{} 使用【{}】，随机击杀了场下的【{}】！".format(
                self.boss_state["name"], definition.get("name", "测井车出击输"),
                target["name"]
            ), "attack")
            return False
        if skill_id == BOSS_SKILL_SHANG_KE_SHUA_QI:
            self._set_skill_cooldown(skill_id, 3)
            candidates = [
                index for index, other in enumerate(self.pets)
                if index != self.active_index and other["hp"] > 0
            ]
            if not candidates:
                self._log("boss", "{} 使用【{}】，但玩家场下没有可换上的囧哥".format(
                    self.boss_state["name"], definition.get("name", "商可耍起")
                ), "status")
                return False
            old_name = self.active_pet["name"]
            target_index = self._random_pick(candidates)
            new_name = self.pets[target_index]["name"]
            self._switch_active(target_index)
            self._log("boss", "{} 使用【{}】，强制将 {} 换下，{} 登场（本回合仍可行动）".format(
                self.boss_state["name"], definition.get("name", "商可耍起"),
                old_name, new_name
            ), "status")
            return True
        if skill_id == BOSS_SKILL_XIANG_MU_BU_QI_XI:
            changes = self._skill_effect(skill_id).get("stats")
            if not isinstance(changes, dict):
                changes = {"def": 1, "spd": 1}
            for key, delta in changes.items():
                if key not in self.boss_state["stages"]:
                    continue
                if isinstance(delta, bool) or not isinstance(delta, (int, float)):
                    continue
                self._change_boss_stage(key, int(delta))
            self._set_skill_cooldown(skill_id, 3)
            self._log("boss", "{} 使用【{}】，自身防御、特防等级 +1".format(
                self.boss_state["name"], definition.get("name", "项目部栖息")
            ), "status")
            return False
        if skill_id == BOSS_SKILL_LISTEN:
            pet["stages"]["def"] = _clamp_stage(pet["stages"]["def"], -1)
            self._log("boss", "{} 使用【{}】，{} 的防御等级 -1".format(
                self.boss_state["name"], definition.get("name", "侦听吉他音"), pet["name"]
            ), "status")
            return
        if skill_id == BOSS_SKILL_VACATION:
            pet["attackHalveUses"] = max(pet["attackHalveUses"], VACATION_HALVE_USES)
            self.boss_state["vacationCooldown"] = VACATION_COOLDOWN_ROUNDS
            self._log("boss", "{} 使用【{}】，{} 接下来 {} 次攻击技能伤害减半".format(
                self.boss_state["name"], definition.get("name", "休假"),
                pet["name"], VACATION_HALVE_USES
            ), "status")
            return
        if skill_id in (BOSS_SKILL_ATTACK, "xian_bei_wei_yan", BOSS_SKILL_LIU_SHUI_XIAN_HUN_LUAN,
                        BOSS_SKILL_CHANG_ZHANG_XI_SHUI):
            self._boss_physical_damage(definition, pet, definition.get("name", "普通攻击"))
            if boss.get("rageTurns"):
                boss["rageTurns"] -= 1
                if not boss["rageTurns"]:
                    boss["stunned"] = True
                    self._log("boss", "狂暴结束，大专军士长恢复原形，下回合眩晕！", "effect")
            return
        if skill_id == BOSS_SKILL_DUN_RU_JING_GUAN_LOU:
            fraction = self._skill_effect(skill_id).get("fraction", 0.2)
            amount = _round_half_up(self.boss_state["maxHp"] * fraction)
            before = self.boss_state["hp"]
            self.boss_state["hp"] = min(self.boss_state["maxHp"], self.boss_state["hp"] + amount)
            healed = self.boss_state["hp"] - before
            self.boss_state["healUsed"] = True
            self._set_skill_cooldown(skill_id, 4)
            self._log("boss", "{} 使用【{}】，回复了 {} 点体力（当前 {}/{}）".format(
                self.boss_state["name"], definition.get("name", "遁入经管楼"), healed,
                self.boss_state["hp"], self.boss_state["maxHp"]
            ), "heal")
            return
        if skill_id == BOSS_SKILL_QIAO_DONG_GANG_GAN:
            self.boss_state["reflectRound"] = self.round
            self._set_skill_cooldown(skill_id, 3)
            self._log("boss", "{} 使用【{}】，本回合将反弹受到的伤害的 2 倍".format(
                self.boss_state["name"], definition.get("name", "撬动杠杆")
            ), "status")
            return
        if skill_id == BOSS_SKILL_XIE_REN:
            self.boss_state["hp"] = 0
            self.boss_state["resignUsed"] = True
            buff = self._skill_effect(skill_id).get("buffNext")
            self.next_boss_stages = dict(buff) if isinstance(buff, dict) else {"def": 2, "spd": 2}
            self._log("boss", "{} 使用【{}】，清空自身体力；接下来登场的周厂长将获得防御、特防等级 +2".format(
                self.boss_state["name"], definition.get("name", "卸任")
            ), "status")
            self._handle_boss_defeated()
            return
        if skill_id == BOSS_SKILL_CHANG_GUI_WEI_YAN:
            self._apply_boss_aoe(definition)
            self._set_skill_cooldown(skill_id, 3)
            return
        if skill_id == BOSS_SKILL_LONG_CHANG_ZHI_XIN:
            fraction = self._skill_effect(skill_id).get("fraction", 0.2)
            drained = []
            for sid in pet["skills"]:
                max_pp = int(SKILL_BY_ID[sid]["pp"])
                loss = max(1, int(round(max_pp * fraction)))
                before = pet["pp"].get(sid, 0)
                pet["pp"][sid] = max(0, before - loss)
                drained.append("{}-{}".format(SKILL_BY_ID[sid]["name"], before - pet["pp"][sid]))
            self._set_skill_cooldown(skill_id, 3)
            self._log("boss", "{} 使用【{}】，减少了 {} 的各技能 PP：{}".format(
                self.boss_state["name"], definition.get("name", "隆昌之心"),
                pet["name"], "、".join(drained)
            ), "status")
            return
        if skill_id == BOSS_SKILL_QIANG_ZHI_JIA_BAN:
            for other in self.pets:
                other["stages"] = {key: 0 for key in other["stages"]}
            self._set_skill_cooldown(skill_id, 3)
            self._log("boss", "{} 使用【{}】，清除了玩家所有囧哥的强化等级".format(
                self.boss_state["name"], definition.get("name", "强制加班")
            ), "status")
            return
        raise ValueError("unknown boss skill: {}".format(skill_id))
