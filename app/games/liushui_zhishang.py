"""子游戏：流水之殇（类似赛尔号 SPT BOSS 挑战的关卡制玩法）。

当前版本实现完整的关卡选择与背景对话流程：
  1. 进入游戏后展示按顺序排列的 8 个关卡；
  2. 选择关卡后先播放背景对话；
  3. 对话结束后由玩家交互选择「进入战斗」或「暂不挑战」；
  4. 选择进入战斗时调用预留的战斗入口接口，当前返回 reserved 占位描述，
     实际 BOSS 战规则请继续在 app/games/liushui_zhishang_battle.py 中开发。

关卡与背景对话集中在 STAGES 中维护；后续调整关卡名、剧情或新增关卡只需修改这里。
接口列表（全部需要登录 + 版本校验）：
  GET  /api/liushui_zhishang/stages            按顺序返回全部关卡摘要
  GET  /api/liushui_zhishang/stage?stageId=... 返回单个关卡详情（含背景对话）
  POST /api/liushui_zhishang/battle/start      {"stageId": "..."} 预留的战斗入口（当前为占位响应）
"""

import time

from ..config import VERSION
from ..errors import ApiError
from ..pets import element_emoji, element_label
from ..responses import ok
from .base import BaseGame
from .liushui_zhishang_battle import build_battle_reservation

GAME_ID = "liushui_zhishang"

STAGES = (
    {
        "id": "stage_01",
        "order": 1,
        "name": "突破出租屋",
        "subtitle": "去找失联的火锅集",
        "emoji": "🏠",
        "difficulty": 1,
        "description": "火锅集失联多年，囧哥决定去找他，却被合租室友乐山哥堵在出租屋门口。",
        "bosses": (
            {
                "id": "leshan_ge",
                "name": "乐山哥",
                "emoji": "🛡️",
                "element": "water",
                "subtitle": "出租屋的拦路室友",
                "description": "把守着出租屋大门的合租室友，嘴上不饶人，却也有自己的软肋。",
                # 第一关平衡推演结论：4 只 1 级初始技能非克制系囧哥可勉强通关
                "stats": {
                    "hp": 1800,
                    "atk": 90,
                    "def": 90,
                    "spa": 90,
                    "spd": 90,
                    "spe": 90,
                },
                "skills": (
                    {
                        "id": "zhen_ting_ji_ta_yin",
                        "name": "侦听吉他音",
                        "emoji": "🎸",
                        "type": "status",
                        "typeLabel": "属性",
                        "power": None,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "减少对方防御等级 -1",
                        "effect": {
                            "kind": "stat_stage_change",
                            "target": "opponent",
                            "stat": "def",
                            "delta": -1,
                        },
                    },
                    {
                        "id": "tiao_zheng_liu_shui_xian",
                        "name": "调整流水线",
                        "emoji": "⚙️",
                        "type": "physical",
                        "typeLabel": "普通攻击",
                        "power": 1.6,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "普通攻击",
                        "effect": {"kind": "attack"},
                    },
                    {
                        "id": "xiu_jia",
                        "name": "休假",
                        "emoji": "🏖️",
                        "type": "status",
                        "typeLabel": "属性",
                        "power": None,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "使对方攻击技能伤害减半",
                        "effect": {
                            "kind": "damage_halved",
                            "target": "opponent",
                            "scope": "attack_skills",
                            "multiplier": 0.5,
                            "turns": 2,
                        },
                    },
                ),
            },
        ),
        "background": (
            "火锅集已经多年没回消息了。囧哥从最初的只看着，到疯狂刷新聊天界面，"
            "最后盯着那个头像，做了一个决定：去找他。\n"
            "然而，出租屋的大门，被合租室友乐山哥堵得严严实实。"
        ),
        "dialogues": (
            {"speaker": "乐山哥", "emoji": "🛡️", "role": "boss",
             "text": "站住。去哪儿？"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "……让开，乐山哥。火锅集失联了，我得去找他。"},
            {"speaker": "乐山哥", "emoji": "🛡️", "role": "boss",
             "text": "失联？我失联三年都没人找我。多大点事。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "他连消息都不回了。这不是他。"},
            {"speaker": "乐山哥", "emoji": "🛡️", "role": "boss",
             "text": "（沉默两秒）……那确实不太对。"},
            {"speaker": "乐山哥", "emoji": "🛡️", "role": "boss",
             "text": "但你出去也没用。外面现在乱得很，你这身板，出门就是送经验。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "你到底让不让？"},
            {"speaker": "乐山哥", "emoji": "🛡️", "role": "boss",
             "text": "不让。"},
        ),
        "choices": {
            "enter": {
                "label": "A. 「那对不起了。」（进入战斗）",
                "next": "battle",
                "dialogues": (
                    {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                     "text": "那对不起了。"},
                    {"speaker": "乐山哥", "emoji": "🛡️", "role": "boss",
                     "text": "哟？想动手？我住了这么多年，还怕你个……等等，你真上啊？！"},
                ),
            },
            "decline": {
                "label": "B. 「行，我听你的，不走了。」（不进入战斗）",
                "next": "return",
                "dialogues": (
                    {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                     "text": "……行，我听你的，不走了。"},
                    {"speaker": "乐山哥", "emoji": "🛡️", "role": "boss",
                     "text": "（愣了一下）这就对了嘛。"},
                ),
            },
        },
        "battleDialogues": {
            "win": (
                {"speaker": "乐山哥", "emoji": "🛡️", "role": "boss",
                 "text": "囧哥...好厉害..."},
                {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                 "text": "少废话，让开！"},
            ),
            "lose": (
                {"speaker": "乐山哥", "emoji": "🛡️", "role": "boss",
                 "text": "垃圾，你只能看着！"},
            ),
        },
    },
    {
        "id": "stage_02",
        "order": 2,
        "name": "新厂房之战",
        "subtitle": "轰鸣流水线间的较量",
        "emoji": "🏭",
        "difficulty": 2,
        "description": "深入刚落成的新厂房，在轰鸣的流水线间迎战拦路者。",
        "dialogues": (
            {"speaker": "旁白", "emoji": "🏭", "role": "narrator",
             "text": "隆昌新厂房刚刚落成，流水线上却传来不合时宜的轰鸣声。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "新厂房里藏着什么？机器后面好像有人在盯着我们。"},
            {"speaker": "旁白", "emoji": "⚙️", "role": "narrator",
             "text": "警报灯骤然亮起，想要查明真相，就必须先赢下新厂房之战。"},
        ),
    },
    {
        "id": "stage_03",
        "order": 3,
        "name": "测井之道",
        "subtitle": "异常曲线背后的考验",
        "emoji": "📈",
        "difficulty": 3,
        "description": "沿着异常曲线追查到底，走出属于自己的测井之道。",
        "dialogues": (
            {"speaker": "旁白", "emoji": "📈", "role": "narrator",
             "text": "测井场的仪表疯狂摆动，曲线里混进了一段从未见过的异常信号。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "想读懂测井之道，光靠数据可不够，得亲自下去走一趟。"},
            {"speaker": "旁白", "emoji": "🛠️", "role": "narrator",
             "text": "井架投下长长的影子，测井之道的第一道考验就在前方。"},
        ),
    },
    {
        "id": "stage_04",
        "order": 4,
        "name": "仙贝的试炼",
        "subtitle": "香气背后的守护者",
        "emoji": "🍘",
        "difficulty": 4,
        "description": "穿过香气四溢的仙贝摊，接受守护者的试炼。",
        "dialogues": (
            {"speaker": "旁白", "emoji": "🍘", "role": "narrator",
             "text": "香气四溢的仙贝摊后，藏着一处只有通过试炼才能进入的密室。"},
            {"speaker": "仙贝守护者", "emoji": "🍘", "role": "boss",
             "text": "想要带走仙贝，先过了我这一关再说！"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "为了仙贝……不对，为了证明自己，接受试炼吧！"},
        ),
    },
    {
        "id": "stage_05",
        "order": 5,
        "name": "再战水流音",
        "subtitle": "旧敌重逢的对决",
        "emoji": "💧",
        "difficulty": 5,
        "description": "旧敌重逢，与水流音再次交锋，分出真正的胜负。",
        "dialogues": (
            {"speaker": "旁白", "emoji": "💧", "role": "narrator",
             "text": "熟悉的水声再次响起，水流音的旋律在空荡的走廊里回荡。"},
            {"speaker": "水流音", "emoji": "🌊", "role": "boss",
             "text": "上一次的胜负还没有真正分出，这一次，我们做个了断。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "水流音又出现了！这次一定要赢！"},
        ),
    },
    {
        "id": "stage_06",
        "order": 6,
        "name": "科大双雄",
        "subtitle": "并肩而立的两道身影",
        "emoji": "🎓",
        "difficulty": 6,
        "description": "面对并肩作战的科大双雄，逐一击破他们的攻势。",
        "dialogues": (
            {"speaker": "旁白", "emoji": "🎓", "role": "narrator",
             "text": "科大深处，两道身影并肩而立，气势压得四周鸦雀无声。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "一个人面对双雄？没关系，一关一关打过去！"},
            {"speaker": "旁白", "emoji": "⚔️", "role": "narrator",
             "text": "科大双雄已经摆开阵势，这场对决考验的不只是实力。"},
        ),
    },
    {
        "id": "stage_07",
        "order": 7,
        "name": "冷战之剑",
        "subtitle": "寂静战场上的锋芒",
        "emoji": "🗡️",
        "difficulty": 7,
        "description": "在寂静无声的战场上，小心「冷战」的锋芒。",
        "dialogues": (
            {"speaker": "旁白", "emoji": "❄️", "role": "narrator",
             "text": "没有硝烟的战场上，一柄名为「冷战」的剑静静悬在半空。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "越是安静，越要提防身后的锋芒。"},
            {"speaker": "旁白", "emoji": "🗡️", "role": "narrator",
             "text": "剑意悄然落下，冷战之剑的试炼正式开始。"},
        ),
    },
    {
        "id": "stage_08",
        "order": 8,
        "name": "哈工谜团",
        "subtitle": "层层谜团的终点",
        "emoji": "🏛️",
        "difficulty": 8,
        "description": "揭开哈工深处的层层谜团，迎接最终挑战。",
        "dialogues": (
            {"speaker": "旁白", "emoji": "🏛️", "role": "narrator",
             "text": "哈工深处，层层谜团交织在一起，没有人知道尽头藏着什么。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "解开谜团之前，先击败眼前的守关者吧！"},
            {"speaker": "旁白", "emoji": "✨", "role": "narrator",
             "text": "最后的谜底就在前方，哈工谜团的挑战已经开启。"},
        ),
    },
)

STAGE_BY_ID = {stage["id"]: stage for stage in STAGES}

# 未单独配置 choices 的关卡使用默认选择项（直接进入战斗 / 返回关卡选择）
DEFAULT_CHOICES = {
    "enter": {
        "label": "⚔️ 进入战斗",
        "dialogues": (),
        "next": "battle",
    },
    "decline": {
        "label": "暂不挑战，返回关卡选择",
        "dialogues": (),
        "next": "return",
    },
}


def background_lines(stage):
    """把关卡背景拆成可逐句展示的旁白行。"""
    raw = stage.get("background")
    if isinstance(raw, str):
        return [part.strip() for part in raw.splitlines() if part.strip()]
    if isinstance(raw, (list, tuple)):
        return [str(part).strip() for part in raw if str(part).strip()]
    return []


def _public_lines(lines):
    return [dict(line) for line in (lines or ())]


def _public_choice(choice, default):
    source = choice if isinstance(choice, dict) else {}
    return {
        "label": source.get("label") or default["label"],
        "dialogues": _public_lines(source.get("dialogues")),
        "next": source.get("next") or default["next"],
    }


def public_stage_choices(stage):
    """返回进入/不进入战斗两个分支的标签与分支对话（未配置时使用默认值）。"""
    choices = stage.get("choices")
    if not isinstance(choices, dict):
        choices = {}
    return {
        "enter": _public_choice(choices.get("enter"), DEFAULT_CHOICES["enter"]),
        "decline": _public_choice(choices.get("decline"), DEFAULT_CHOICES["decline"]),
    }


def public_battle_dialogues(stage):
    """战斗胜利/失败后的对话脚本（预留，后续战斗结算时展示）。"""
    raw = stage.get("battleDialogues")
    if not isinstance(raw, dict):
        raw = {}
    return {
        "win": _public_lines(raw.get("win")),
        "lose": _public_lines(raw.get("lose")),
    }


BOSS_STAT_KEYS = ("hp", "atk", "def", "spa", "spd", "spe")


def _public_boss_skill(skill):
    effect = skill.get("effect")
    return {
        "id": skill.get("id", ""),
        "name": skill.get("name", ""),
        "emoji": skill.get("emoji", ""),
        "type": skill.get("type", "status"),
        "typeLabel": skill.get("typeLabel", ""),
        "power": skill.get("power"),
        "pp": skill.get("pp"),
        "ppInfinite": bool(skill.get("ppInfinite", False)),
        "description": skill.get("description", ""),
        "effect": dict(effect) if isinstance(effect, dict) else None,
    }


def public_boss(boss):
    """单个 BOSS 的公开数据；未填写的数值字段返回 None（表示待定）。"""
    stats = boss.get("stats")
    if not isinstance(stats, dict):
        stats = {}
    skills = boss.get("skills")
    if not isinstance(skills, (list, tuple)):
        skills = ()
    element = boss.get("element", "")
    return {
        "id": boss.get("id", ""),
        "name": boss.get("name", ""),
        "emoji": boss.get("emoji", "👹"),
        "element": element,
        "elementLabel": element_label(element) if element else "",
        "elementEmoji": element_emoji(element) if element else "",
        "subtitle": boss.get("subtitle", ""),
        "description": boss.get("description", ""),
        "stats": {key: stats.get(key) for key in BOSS_STAT_KEYS},
        "skills": [_public_boss_skill(skill) for skill in skills if isinstance(skill, dict)],
    }


def public_bosses(stage):
    """关卡 BOSS 列表（当前第一关为乐山哥；支持一个关卡配置多个 BOSS）。"""
    raw = stage.get("bosses")
    if not isinstance(raw, (list, tuple)):
        return []
    return [public_boss(boss) for boss in raw if isinstance(boss, dict)]


def public_stage_summary(stage):
    """关卡摘要（供关卡选择页面按顺序展示）。"""
    bosses = public_bosses(stage)
    return {
        "id": stage["id"],
        "order": stage["order"],
        "name": stage["name"],
        "subtitle": stage["subtitle"],
        "emoji": stage["emoji"],
        "difficulty": stage["difficulty"],
        "description": stage["description"],
        "dialogueCount": len(background_lines(stage)) + len(stage["dialogues"]),
        "bossCount": len(bosses),
        "bossNames": [boss["name"] for boss in bosses if boss.get("name")],
        "battleReserved": True,
    }


def public_stage_detail(stage):
    """关卡详情：包含关卡背景、对话、分支选择、BOSS 信息与战后对话脚本。"""
    data = public_stage_summary(stage)
    data["background"] = stage.get("background", "")
    data["dialogues"] = _public_lines(stage["dialogues"])
    data["choices"] = public_stage_choices(stage)
    data["bosses"] = public_bosses(stage)
    data["battleDialogues"] = public_battle_dialogues(stage)
    return data


def find_stage(stage_id):
    return STAGE_BY_ID.get(stage_id)


def require_stage_id(raw):
    stage_id = raw.strip() if isinstance(raw, str) else ""
    if not stage_id:
        raise ApiError(400, "INVALID_STAGE", "请选择一个关卡")
    stage = find_stage(stage_id)
    if stage is None:
        raise ApiError(404, "STAGE_NOT_FOUND", "关卡不存在")
    return stage


class LiuShuiZhiShangGame(BaseGame):
    id = GAME_ID
    meta = {
        "order": 3,
        "name": "流水之殇",
        "tag": "SPT BOSS 挑战",
        "emoji": "🌊",
        "description": "踏入流水之殇的 8 个关卡：先看背景剧情，再决定是否迎战守关 BOSS！",
        "chips": ["🗺️ 8 大关卡", "💬 背景对话", "👹 BOSS 挑战"],
        "footer_note": "🎬 关卡剧情推进 · 战斗系统预留开发中",
        "action_label": "进入流水之殇",
        "action_icon": "🌊",
        "status": "available",
        "theme": "violet",
    }

    def __init__(self, storage=None):
        # 预留注入：后续战斗奖励/进度等需要读写用户数据时复用该 storage
        self.storage = storage

    def register_routes(self, router):
        router.add("GET", "/api/liushui_zhishang/stages", self._handle_stages, auth=True)
        router.add("GET", "/api/liushui_zhishang/stage", self._handle_stage, auth=True)
        router.add("POST", "/api/liushui_zhishang/battle/start", self._handle_battle_start, auth=True)

    @staticmethod
    def _response(ctx, now, **data):
        payload = ok(
            version=VERSION,
            serverTime=now,
            me=ctx.username,
            gameId=GAME_ID,
            gameName="流水之殇",
        )
        payload.update(data)
        return 200, payload

    def _handle_stages(self, ctx):
        now = time.time()
        stages = [public_stage_summary(stage) for stage in STAGES]
        return self._response(ctx, now, stages=stages, total=len(stages), stageCount=len(stages))

    def _handle_stage(self, ctx):
        raw = ctx.query.get("stageId")
        if isinstance(raw, list):
            raw = raw[0] if raw else ""
        stage = require_stage_id(raw)
        now = time.time()
        return self._response(ctx, now, stage=public_stage_detail(stage))

    def _handle_battle_start(self, ctx):
        body = ctx.json()
        stage = require_stage_id(body.get("stageId"))
        now = time.time()
        battle = build_battle_reservation(stage)
        return self._response(
            ctx,
            now,
            stage=public_stage_detail(stage),
            battle=battle,
            message=battle["message"],
        )
