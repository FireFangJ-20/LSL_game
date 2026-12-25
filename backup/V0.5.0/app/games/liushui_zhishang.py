"""子游戏：流水之殇（类似赛尔号 SPT BOSS 挑战的关卡制玩法）。

当前版本流程：
  1. 进入游戏后展示 8 个按顺序排列的关卡；关卡依次解锁（通关上一关才能查看下一关）；
  2. 前四关「突破出租屋」「新厂房之战」「测井之道」「仙贝的试炼」已开发战斗，后续关卡点开只显示「敬请期待」；
  3. 第一关：BOSS 战（乐山哥）→ 通关获得称号「走出出租屋」；
     第二关：双 BOSS 连战（曾勇 → 周厂长）→ 通关获得称号「隆昌大叔」；
     第三关：称号检测（需装配「隆昌大叔」）→ BOSS 战（老师傅我爱我家）；
     第四关：仙贝的试炼（大专军士长）；
  4. 通关进度保存在用户数据的 ``liushuiClearedStages`` 字段中。

关卡与背景对话集中在 STAGES 中维护；后续调整关卡名、剧情或新增关卡只需修改这里。
接口列表（全部需要登录 + 版本校验）：
  GET  /api/liushui_zhishang/stages             按顺序返回全部关卡摘要与解锁/通关进度
  GET  /api/liushui_zhishang/stage?stageId=...  返回单个关卡详情（需已解锁）
  POST /api/liushui_zhishang/battle/start       {"stageId": "..."} 开始已开放关卡的第一场战斗
  POST /api/liushui_zhishang/battle/action      玩家释放技能、切换囧哥或使用道具，推进一回合
"""

import random
import threading
import time

from ..config import VERSION
from ..errors import ApiError
from ..items import (
    ITEM_CATALOG,
    ITEM_DOU_ER_DUN,
    consume_item_from_storage,
    item_catalog_with_counts,
    user_item_counts,
)
from ..pets import (
    backpack_battle_pets,
    element_emoji,
    element_label,
    ensure_pets,
)
from ..responses import ok
from ..skills import public_skill_catalog
from ..titles import (
    TITLE_CE_JING_CHE_SI_JI,
    TITLE_CHONG_PO_MENG_JING,
    TITLE_LONG_CHANG_DA_SHU,
    TITLE_UMEU_QUN_ZHU,
    TITLE_ZOU_CHU_CHU_ZU_WU,
    equipped_title_id,
    owned_title_ids,
    public_title,
    unlock_title,
)
from .base import BaseGame
from .liushui_zhishang_battle import LiuShuiZhiShangBattle

GAME_ID = "liushui_zhishang"

STAGES = (
    {
        "id": "stage_01",
        "order": 1,
        "name": "突破出租屋",
        "subtitle": "去找失联的火锅集",
        "emoji": "🏠",
        "difficulty": 1,
        "implemented": True,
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
        "implemented": True,
        "description": "深入刚落成的新厂房，在轰鸣的流水线间迎战曾勇与周厂长。",
        "background": (
            "囧哥走出出租屋。楼下街道的尽头，是一个老县城。可偏偏有一处不太一样——"
            "新厂房，铁门崭新，灯火通明，门口还挂着“闲人免进”的牌子。\n"
            "而厂房的窗户里，囧哥瞥见一个熟悉的侧影。"
        ),
        "dialogues": (
            {"speaker": "旁白", "emoji": "🏭", "role": "narrator",
             "text": "囧哥刚走到门卫室，一双手就从后面搭上了他的肩膀。"},
            {"speaker": "周厂长", "emoji": "👔", "role": "boss",
             "text": "小囧啊，这是去哪儿？还没到下班时间呢。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "……厂长，我不干了。工资我不要了，让我走就行。"},
            {"speaker": "曾勇", "emoji": "👷", "role": "boss",
             "text": "想走？可以。先看看厂规第三十七条——员工离职，须提前三十天书面申请，并由厂长、副厂长双人签字批准。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "我写了。三天前就写了，压在你桌上了。"},
            {"speaker": "曾勇", "emoji": "👷", "role": "boss",
             "text": "（一顿）……我没看见。"},
            {"speaker": "周厂长", "emoji": "👔", "role": "boss",
             "text": "小囧，你听我说。厂里现在正是用人之际，你这一走，产线谁来盯？"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "我入职两个月，一直在搬货。产线我连门都没进过。"},
            {"speaker": "周厂长", "emoji": "👔", "role": "boss",
             "text": "那更说明你重要——搬货都搬得这么好，以后肯定能盯产线。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "……"},
            {"speaker": "旁白", "emoji": "🏭", "role": "narrator",
             "text": "囧哥深吸一口气，往前迈了一步。曾勇立刻抄起一根棍子横在身前，周厂长慢条斯理地摘下眼镜，擦了擦。"},
            {"speaker": "周厂长", "emoji": "👔", "role": "boss",
             "text": "最后问一句——你是自己回工位，还是我们送你回工位？"},
        ),
        "choices": {
            "enter": {
                "label": "A. 「我自己走——走出这个门。」（进入战斗）",
                "next": "battle",
                "dialogues": (
                    {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                     "text": "我自己走——走出这个门。"},
                    {"speaker": "周厂长", "emoji": "👔", "role": "boss",
                     "text": "（把眼镜重新戴上，叹了口气）现在的年轻人，怎么都听不懂人话呢。"},
                    {"speaker": "曾勇", "emoji": "👷", "role": "boss",
                     "text": "厂长，我来！这种人就得按厂规办！让他知道什么叫规章制度！"},
                    {"speaker": "周厂长", "emoji": "👔", "role": "boss",
                     "text": "曾勇，退后。……上吧，一起上。"},
                ),
            },
            "decline": {
                "label": "B. 「……行，我回去。」（不进入战斗）",
                "next": "return",
                "dialogues": (
                    {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                     "text": "……行，我回去。"},
                    {"speaker": "曾勇", "emoji": "👷", "role": "boss",
                     "text": "（愣住）啊？这就回去了？你真胆小！"},
                    {"speaker": "周厂长", "emoji": "👔", "role": "boss",
                     "text": "（眯起眼，笑了）识相。"},
                ),
            },
        },
        "battleDialogues": {
            "win": (
                {"speaker": "旁白", "emoji": "🏭", "role": "narrator",
                 "text": "曾勇瘫坐在地上。周厂长揉着手腕，靠在门卫室的墙上，喘着粗气，忽然笑了。"},
                {"speaker": "周厂长", "emoji": "👔", "role": "boss",
                 "text": "……行啊小囧。有点东西。"},
                {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                 "text": "让开。"},
                {"speaker": "周厂长", "emoji": "👔", "role": "boss",
                 "text": "让，让。不过我得提醒你一句——"},
                {"speaker": "旁白", "emoji": "🏭", "role": "narrator",
                 "text": "周厂长侧过身，压低了声音。"},
                {"speaker": "周厂长", "emoji": "👔", "role": "boss",
                 "text": "出了这个门，你可就不是我们厂的人了。出了事，没人给你兜着。"},
                {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                 "text": "我在厂里两个月，也没见谁兜着我。"},
                {"speaker": "周厂长", "emoji": "👔", "role": "boss",
                 "text": "（沉默两秒，摆摆手）……走吧走吧。"},
                {"speaker": "旁白", "emoji": "🏭", "role": "narrator",
                 "text": "铁门缓缓打开。门外的光有点刺眼，囧哥眯了眯眼。"},
                {"speaker": "旁白", "emoji": "🏭", "role": "narrator",
                 "text": "周厂长从抽屉深处摸出一部手机，拨了一个不在通讯录里的号码。响了很久才接通。"},
                {"speaker": "周厂长", "emoji": "👔", "role": "boss",
                 "text": "测井总部吗？我是新厂房，周。"},
                {"speaker": "周厂长", "emoji": "👔", "role": "boss",
                 "text": "……对，是我。"},
                {"speaker": "周厂长", "emoji": "👔", "role": "boss",
                 "text": "跑了一个。刚入职两个月，搬货的。"},
                {"speaker": "周厂长", "emoji": "👔", "role": "boss",
                 "text": "不，不是翻墙。他打赢了我和曾勇。"},
                {"speaker": "周厂长", "emoji": "👔", "role": "boss",
                 "text": "……对，两个人一起。"},
                {"speaker": "旁白", "emoji": "🏭", "role": "narrator",
                 "text": "电话那头沉默了很久。久到曾勇以为断线了。"},
                {"speaker": "周厂长", "emoji": "👔", "role": "boss",
                 "text": "……明白。"},
                {"speaker": "周厂长", "emoji": "👔", "role": "boss",
                 "text": "那就启动吧。"},
                {"speaker": "旁白", "emoji": "🏭", "role": "narrator",
                 "text": "电话挂断。周厂长把听筒放回去，抬头看向窗外——囧哥的背影已经消失在街道尽头。"},
            ),
            "lose": (
                {"speaker": "曾勇", "emoji": "👷", "role": "boss",
                 "text": "（叉腰狂笑）就这？就这？？厂长你看到了吗，我还以为多能打呢！"},
                {"speaker": "周厂长", "emoji": "👔", "role": "boss",
                 "text": "（蹲下来，拍了拍囧哥的脸）小囧啊，不是我说你。你还是税费交的太少了啊！"},
                {"speaker": "旁白", "emoji": "🏭", "role": "narrator",
                 "text": "囧哥被架起来，抬回了车间隔间。"},
            ),
        },
        "bosses": (
            {
                "id": "zeng_yong",
                "name": "曾勇",
                "emoji": "👷",
                "element": "water",
                "ai": "zeng_yong",
                "subtitle": "新厂房副厂长",
                "description": "把厂规挂在嘴边的副厂长，先一步挡在新厂房门口。",
                "stats": {
                    "hp": 1600,
                    "atk": 90,
                    "def": 90,
                    "spa": 90,
                    "spd": 90,
                    "spe": 90,
                },
                "skills": (
                    {
                        "id": "dun_ru_jing_guan_lou",
                        "name": "遁入经管楼",
                        "emoji": "🏢",
                        "type": "status",
                        "typeLabel": "属性",
                        "power": None,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "回复自身最大体力的五分之一（每场战斗一次）",
                        "effect": {
                            "kind": "self_heal",
                            "target": "self",
                            "fraction": 0.2,
                            "maxUses": 1,
                            "triggerHpRatio": 0.55,
                            "cooldown": 4,
                        },
                    },
                    {
                        "id": "xie_ren",
                        "name": "卸任",
                        "emoji": "🚪",
                        "type": "status",
                        "typeLabel": "属性",
                        "power": None,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "清空自身体力，使接下来登场的周厂长获得防御、特防等级 +2",
                        "effect": {
                            "kind": "resign",
                            "target": "self",
                            "buffNext": {"def": 2, "spd": 2},
                            "triggerHpRatio": 0.25,
                        },
                    },
                    {
                        "id": "qiao_dong_gang_gan",
                        "name": "撬动杠杆",
                        "emoji": "⚖️",
                        "type": "status",
                        "typeLabel": "属性",
                        "power": None,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "必定先手，反弹本回合受到伤害的 2 倍",
                        "effect": {
                            "kind": "damage_reflect",
                            "target": "self",
                            "multiplier": 2.0,
                            "priority": True,
                            "cooldown": 3,
                        },
                    },
                    {
                        "id": "liu_shui_xian_hun_luan",
                        "name": "流水线混乱",
                        "emoji": "🌀",
                        "type": "physical",
                        "typeLabel": "普通攻击",
                        "power": 1.6,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "普通攻击",
                        "effect": {"kind": "attack"},
                    },
                ),
            },
            {
                "id": "zhou_chang_zhang",
                "name": "周厂长",
                "emoji": "👔",
                "element": "grass",
                "ai": "zhou_chang_zhang",
                "subtitle": "新厂房厂长",
                "description": "慢条斯理的新厂房厂长，手握隆昌之心，深谙加班与厂规之道。",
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
                        "id": "long_chang_zhi_xin",
                        "name": "隆昌之心",
                        "emoji": "💗",
                        "type": "status",
                        "typeLabel": "属性",
                        "power": None,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "使当前出战囧哥各技能 PP 减少上限的五分之一",
                        "effect": {
                            "kind": "pp_drain",
                            "target": "opponent",
                            "fraction": 0.2,
                            "scope": "active_pet",
                            "cooldown": 3,
                        },
                    },
                    {
                        "id": "chang_gui_wei_yan",
                        "name": "厂规威严",
                        "emoji": "📜",
                        "type": "special",
                        "typeLabel": "特殊攻击",
                        "power": 1.2,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "对玩家场上、场下所有囧哥造成特殊伤害",
                        "effect": {
                            "kind": "aoe_special",
                            "target": "all_player_pets",
                            "power": 1.2,
                            "cooldown": 3,
                        },
                    },
                    {
                        "id": "qiang_zhi_jia_ban",
                        "name": "强制加班",
                        "emoji": "🕒",
                        "type": "status",
                        "typeLabel": "属性",
                        "power": None,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "使玩家所有囧哥的强化等级清零",
                        "effect": {
                            "kind": "clear_stat_stages",
                            "target": "all_player_pets",
                            "cooldown": 3,
                        },
                    },
                    {
                        "id": "chang_zhang_xi_shui",
                        "name": "厂长吸水",
                        "emoji": "🚰",
                        "type": "physical",
                        "typeLabel": "普通攻击",
                        "power": 1.6,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "普通攻击",
                        "effect": {"kind": "attack"},
                    },
                ),
            },
        ),
    },
    {
        "id": "stage_03",
        "order": 3,
        "name": "测井之道",
        "subtitle": "异常曲线背后的考验",
        "emoji": "📈",
        "difficulty": 3,
        "implemented": True,
        "description": "老县城的街灯下，一声点名，牵出通往测井总部的道路。",
        "background": (
            "铁门在身后合上。\n"
            "囧哥走出新厂房，站在老县城的街道上。天还没黑透，路边的小卖部亮着灯，老板正在收摊。\n"
            "他刚走出十几步，身后忽然传来一个声音——不大，但穿透力极强，像是喊惯了工地的人。\n"
            "「有隆昌大叔吗？」"
        ),
        "dialogues": (
            {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
             "text": "囧哥停下脚步。声音是从街对面传来的——一个穿着旧工装的中老，正站在路灯下，手里捏着一张皱巴巴的纸条。"},
            {"speaker": "老师傅", "emoji": "👴", "role": "boss",
             "text": "（又喊了一遍）有隆昌大叔吗？"},
            {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
             "text": "他喊得很认真，像是点名，又像是接头。"},
            {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
             "text": "囧哥站在原地，没有动。"},
        ),
        # 系统检测：当前装配称号是否为「隆昌大叔」，决定进入通过 / 未通过分支
        "titleGate": {
            "titleId": TITLE_LONG_CHANG_DA_SHU,
            "titleName": "隆昌大叔",
            "pass": (
                {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
                 "text": "囧哥张了张嘴，声音不大，但很清楚。"},
                {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                 "text": "有"},
                {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
                 "text": "街对面安静了两秒。"},
                {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
                 "text": "然后那个老头转过身来，脸上慢慢裂开一个笑——笑得很和气，和气得让人后背发凉。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "哎哟，真有啊。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "我还以为早就跑了呢。"},
                {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                 "text": "……你是谁？"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "我？我是老师傅。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "也叫我爱我家。"},
                {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                 "text": "这是什么名字？"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "干我们这行的，讲究一个包工包料、终身售后。你住的房子，从头到脚，哪一样不是我给弄的？我爱我家，不爱不行啊。"},
                {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
                 "text": "他一边说，一边慢条斯理地卷起袖子，小臂上全是旧疤。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "新厂房那个周，给你打了电话。"},
                {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                 "text": "……你认识他？"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "认识三十年了。他刚进厂的时候，连扳手都拿反。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "他跟我说——有个搬货的，打赢了他和曾勇两个人。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "我说，那不可能。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "他说，你来看看就知道了。"},
                {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
                 "text": "老师傅抬起头，路灯的光正好落在他脸上。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "我一看，果然。你这不叫打赢，你这叫还没被人好好教过。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "来，隆昌大叔。我这个人有个毛病——见不得人装修到一半就跑。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "你这身本事，毛坯都算不上，得从头改。"},
            ),
            "fail": (
                {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
                 "text": "老师傅的目光扫过整条街，在囧哥身上停了半秒，又移开了。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "（把纸条折好，塞回口袋，嘟囔）……不是啊。"},
                {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
                 "text": "他转过身，慢悠悠地往街尾走，工具包在腰上一晃一晃的。走出去十几米，忽然又停下来，回头补了一句——"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "小伙子，你要是哪天成了隆昌大叔，记得回来一趟。我就在这儿等着。"},
                {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
                 "text": "路灯“滋”地闪了一下。人已经不见了。"},
            ),
        },
        "battleDialogues": {
            "win": (
                {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
                 "text": "老师傅一屁股坐在马路牙子上，倒在一边，就那么坐着，喘了半天。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "……三十年了。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "上一个把我打成这样的，现在还在测井总部坐着呢。"},
                {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                 "text": "测井总部。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "（抬眼看他）哟，你知道啊。"},
                {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                 "text": "周厂长打过电话。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "那你就该知道——你走出那个门，只是第一件事。"},
                {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
                 "text": "老师傅弯腰，忽然笑了一下。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "对了，隆昌大叔。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "你这身本事，我给你改到这儿了。剩下的，得你自己砌。"},
                {"speaker": "老师傅", "emoji": "👴", "role": "boss",
                 "text": "记住一句话——房子是给人住的，不是给人看的。"},
                {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
                 "text": "路灯又“滋”地闪了一下。人不见了。"},
            ),
            "lose": (
                {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
                 "text": "囧哥醒来的时候，闻到一股熟悉的食堂剩饭味。"},
                {"speaker": "旁白", "emoji": "🌆", "role": "narrator",
                 "text": "车间隔间。床头放着他的塑料袋，摆得整整齐齐。"},
                {"speaker": "老师傅（画外音）", "emoji": "👴", "role": "boss",
                 "text": "醒了？醒了就搬货吧。"},
                {"speaker": "老师傅（画外音）", "emoji": "👴", "role": "boss",
                 "text": "放心，包工包料，送回原厂，这一单我给你免了运费。"},
                {"speaker": "周厂长（画外音）", "emoji": "👔", "role": "boss",
                 "text": "……师傅，您这话说得，我心里怪不落忍的。"},
                {"speaker": "老师傅（画外音）", "emoji": "👴", "role": "boss",
                 "text": "你少来。下回他自己能走出来，你别再打电话了。"},
            ),
        },
        "bosses": (
            {
                "id": "lao_shi_fu_wo_ai_wo_jia",
                "name": "老师傅我爱我家",
                "emoji": "👴",
                "element": "fire",
                "ai": "lao_shi_fu",
                "subtitle": "测井总部的老前辈",
                "description": "把「有！」看得比什么都重的测井老前辈，测井车与项目部都是他的拿手好戏。",
                "stats": {
                    "hp": 2640,
                    "atk": 90,
                    "def": 90,
                    "spa": 90,
                    "spd": 90,
                    "spe": 90,
                },
                "skills": (
                    {
                        "id": "you",
                        "name": "有！",
                        "emoji": "🙋",
                        "type": "status",
                        "typeLabel": "属性",
                        "power": None,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "必定后手，模仿囧哥本回合使用的技能效果",
                        "effect": {
                            "kind": "mimic_player_skill",
                            "target": "opponent",
                            "priority": -1,
                        },
                    },
                    {
                        "id": "ce_jing_che_chu_ji_shu",
                        "name": "测井车出击输",
                        "emoji": "🚚",
                        "type": "status",
                        "typeLabel": "属性",
                        "power": None,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "50% 概率随机击杀一名玩家场下的囧哥",
                        "effect": {
                            "kind": "bench_kill",
                            "target": "random_benched_pet",
                            "chance": 0.5,
                            "cooldown": 6,
                        },
                    },
                    {
                        "id": "shang_ke_shua_qi",
                        "name": "商可耍起",
                        "emoji": "🌀",
                        "type": "status",
                        "typeLabel": "属性",
                        "power": None,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "必定先手，强制随机切换一只玩家囧哥登场，新登场的囧哥本回合仍可攻击",
                        "effect": {
                            "kind": "force_random_switch",
                            "target": "random_player_pet",
                            "priority": 1,
                            "allowAttack": True,
                            "cooldown": 6,
                        },
                    },
                    {
                        "id": "xiang_mu_bu_qi_xi",
                        "name": "项目部栖息",
                        "emoji": "🏕️",
                        "type": "status",
                        "typeLabel": "属性",
                        "power": None,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "增加自身防御、特防等级 +1",
                        "effect": {
                            "kind": "stat_stage_change",
                            "target": "self",
                            "stats": {"def": 1, "spd": 1},
                            "cooldown": 6,
                        },
                    },
                ),
            },
        ),
    },
    {
        "id": "stage_04",
        "order": 4,
        "name": "仙贝的试炼",
        "subtitle": "UMEU背后的阴影",
        "emoji": "🍘",
        "difficulty": 4,
        "implemented": True,
        "bosses": ({
            "id": "xian_bei_guard", "name": "大专军士长", "emoji": "🍘",
            "element": "fire", "subtitle": "自称 UMEU 创始人之一",
            "description": "他把自己的名字写进了 UMEU 创始人一栏。旧档案室里，还留着改名之前的那一页。",
            "stats": {"hp": 2600, "atk": 100, "def": 95, "spa": 90, "spd": 95, "spe": 95},
            "skills": (
                {"id": "duo_quan", "name": "夺权", "emoji": "🔑", "type": "status",
                 "typeLabel": "属性技能", "ppInfinite": True,
                 "description": "夺走当前囧哥的全部正向能力等级以及减伤、回血和必暴效果，保留剩余时长。"},
                {"id": "jie_qian_bu_huan", "name": "借钱不还", "emoji": "💸", "type": "status",
                 "typeLabel": "属性技能", "ppInfinite": True,
                 "description": "扣除当前囧哥最多 80 点体力，按实际扣除量回复自身体力。",
                 "effect": {"kind": "drain", "amount": 80}},
                {"id": "xian_bei_wei_yan", "name": "仙贝的威严", "emoji": "⚔️", "type": "physical",
                 "typeLabel": "普通攻击", "power": 2.3, "ppInfinite": True,
                 "description": "重击当前囧哥，造成高额物理伤害。狂暴期间伤害提高 10%。", "effect": {"kind": "attack"}},
                {"id": "yin_man_xue_li", "name": "隐瞒学历", "emoji": "🎓", "type": "status",
                 "typeLabel": "属性技能", "ppInfinite": True,
                 "effect": {"priority": -1},
                 "description": "亮出假证。用属性技能可查假追回本轮借款。若直接攻击，本次伤害至多为 1 点，借条作废。破盾当回合大专军士长眩晕，无法行动。随后连续三回合使用「仙贝的威严」，伤害提高 10%。狂暴结束后再眩晕一回合。"},
            ),
        },),
        "description": "追查火锅集的下落时，囧哥在 UMEU 的旧档案室门前，遇到了当年带他入会的那个人……",
        "dialogues": (
            {"speaker": "旁白", "emoji": "📂", "role": "narrator",
             "text": "UMEU 旧档案室门外，囧哥拨通了通讯录里的“仙贝”。门里响起一声军号，接着是碎纸机的轰鸣。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "先辈，火锅集失联前托我找您要笔钱。他说，借条就夹在您的入会申请里。"},
            {"speaker": "旁白", "emoji": "📂", "role": "narrator",
             "text": "碎纸机突然卡住了。囧哥抽出一只牛皮纸袋，借条、毕业证和入会申请散了一地。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "“借用六人返程路费，明早派车接回。”这都多少个明早了？您派的车呢？"},
            {"speaker": "大专军士长", "emoji": "🍘", "role": "boss",
             "text": "先欠着。等他们回来，我当面还。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "您不派车，他们怎么回来？……等等，您毕业证上的校名，怎么比您在履历里填的那所 985 多了四个字？"},
            {"speaker": "大专军士长", "emoji": "🍘", "role": "boss",
             "text": "小点声！我那二本跟它名字像，念快点谁听得出来？当时我要照实填，连 UMEU 的门都进不了。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "进不了门？您带我入会那天，明明说 UMEU 是您创办的。"},
            {"speaker": "旁白", "emoji": "📂", "role": "narrator",
             "text": "申请表背面贴着一张授权书：“本人外出期间，由大专军士长暂管公章。”落款是 UMEU 的创始人。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "创始人让您代管公章，您拿它盖的第一份文件，居然是他的免职书？"},
            {"speaker": "大专军士长", "emoji": "🍘", "role": "boss",
             "text": "公章在我手里，命令从我这儿出。你说，谁才是社长？"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "等等，明早社长选举的投票名单……您划掉的这六个人，正好是借您路费的那六个！"},
            {"speaker": "大专军士长", "emoji": "🍘", "role": "boss",
             "text": "人不到场就没票。囧哥，明早你只管把票投给我。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "难怪您一直不派车。您怕他们回来投票！大专军士长，让开，我去接人！"},
        ),
        "choices": {
            "enter": {"label": "⚔️ 护住记录，迎战先辈", "next": "battle"},
            "decline": {"label": "暂时撤退，返回关卡选择", "next": "return"},
        },
        "battleDialogues": {
            "win": (
                {"speaker": "大专军士长", "emoji": "🍘", "role": "boss",
                 "text": "……公章给你。赶不上明早的社长选举，他们照样没票。"},
                {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                 "text": "那就推迟投票。等火锅集他们六个回来，咱们再选社长。"},
                {"speaker": "旁白", "emoji": "📻", "role": "narrator",
                 "text": "档案柜里，一台贴着“火锅集”字条的录音机还在转。囧哥按下回放，听见了熟悉的水流声。"},
            ),
            "lose": (
                {"speaker": "大专军士长", "emoji": "🍘", "role": "boss",
                 "text": "明早的社长选举，少了他们六票，结果还用猜吗？"},
                {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                 "text": "您先别急着庆功。投票前，我倒想让大家看看您的入会申请。"},
            ),
        },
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
    {
        "id": "stage_extra_01",
        "order": 9,
        "name": "囧哥的幻境",
        "subtitle": "外传一 · 梦境里的影子",
        "emoji": "🌌",
        "difficulty": 8,
        "implemented": True,
        "extra": True,
        "extraLabel": "外传一",
        "description": "流水线停了，囧哥在隔间里给可可发去一条消息，却坠入一片白得发亮的幻境。",
        "bosses": (
            {
                "id": "ke_ke_ying_zi",
                "name": "可可的影子",
                "emoji": "🌙",
                "element": "coco",
                "ai": "ke_ke_shadow",
                "subtitle": "幻境里不肯散去的影子",
                "description": "长着可可模样的影子，安静地看着囧哥，像在看一间已经搬走的房子。",
                "passive": {
                    "id": "stage_floor_zero",
                    "name": "属性等级无法被减少到0以下",
                    "description": "被动：属性等级无法被减少到 0 以下。",
                },
                "stats": {
                    "hp": 3000,
                    "atk": 100,
                    "def": 95,
                    "spa": 105,
                    "spd": 90,
                    "spe": 90,
                },
                "skills": (
                    {
                        "id": "ni_zhi_neng_kan_zhe",
                        "name": "你只能看着",
                        "emoji": "👀",
                        "type": "status",
                        "typeLabel": "属性",
                        "power": None,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "消除玩家所有强化等级",
                        "effect": {"kind": "clear_player_stages"},
                    },
                    {
                        "id": "wu_si_zu_zhi_luan_er",
                        "name": "无丝足之乱耳",
                        "emoji": "🧶",
                        "type": "status",
                        "typeLabel": "属性",
                        "power": None,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "使自身攻击、特攻、防御、特防、速度等级 +1",
                        "effect": {
                            "kind": "stat_stage_change",
                            "target": "self",
                            "stats": {"atk": 1, "spa": 1, "def": 1, "spd": 1, "spe": 1},
                        },
                    },
                    {
                        "id": "yi_mao_bu_ba",
                        "name": "一毛不拔",
                        "emoji": "🪶",
                        "type": "status",
                        "typeLabel": "属性",
                        "power": None,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "使玩家接下来 5 个回合内一切属性技能无效",
                        "effect": {"kind": "block_player_status", "turns": 5},
                    },
                    {
                        "id": "ge_ren_yin_si",
                        "name": "个人隐私",
                        "emoji": "🔒",
                        "type": "special",
                        "typeLabel": "特攻",
                        "power": 1.6,
                        "pp": None,
                        "ppInfinite": True,
                        "description": "特攻，并且使玩家接下来 3 个回合内造成的伤害减半",
                        "effect": {"kind": "attack_and_halve_damage", "turns": 3},
                    },
                ),
            },
        ),
        "background": (
            "流水线的轰鸣停了。\n"
            "囧哥是被自己的手抖醒的——手里还攥着那个塑料袋，袋口打了三个结，结打得比出厂标准还紧。\n"
            "车间隔间。灯管在头顶嗡嗡响，像一只不肯死的蚊子。\n"
            "他在床沿坐了大概有十分钟，什么也没干。然后他从口袋里摸出手机，屏幕亮起来，刺得他眯了一下眼。\n"
            "QQ 的对话框还停在那里。\n"
            "头像没变，还是辣个。"
        ),
        "dialogues": (
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "他的拇指在键盘上敲了四个字。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "（自言自语）诶对，突然好奇。"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "发送键按下去，什么也没发生。"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "他又敲了一行，正准备按下第二条——"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "屏幕忽然白了一下。不是亮，是白。像有人把他脑子里的灯“啪”地一声全关了，只留了一盏。"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "囧哥睁开眼的时候，已经不在隔间了。"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "这地方说不上是哪里。没有墙，没有地，也没有天——只有一片白，白得很均匀，像一张还没来得及画线的图纸。"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "他站了一会儿，低头看自己的脚。脚下面什么也没有，但他站着。"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "然后他听见了打字的声音。"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "“嗒、嗒、嗒”——不是键盘，是有人在用指甲敲一块玻璃。"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "他抬起头。"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "白的地方，站着一个人。背对着他，穿着他记忆里那件衣服，头发也是那个长度。"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "只有一个人。可是他总觉得，那是两个人。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "……可可？"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "那个人没有转身。"},
            {"speaker": "影子", "emoji": "🌑", "role": "boss",
             "text": "（声音很轻，像从很远的地方传过来）诶对，突然好奇。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "……你 heard 了？"},
            {"speaker": "影子", "emoji": "🌑", "role": "boss",
             "text": "（还是没转身）heard 了。你按发送键的时候，我就听见了。"},
            {"speaker": "影子", "emoji": "🌑", "role": "boss",
             "text": "一条。两条。三条。"},
            {"speaker": "影子", "emoji": "🌑", "role": "boss",
             "text": "（停了一下）你每次都是这样。先发一句“诶对”，好像后面真的有什么了不得的事。"},
            {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
             "text": "我……"},
            {"speaker": "影子", "emoji": "🌑", "role": "boss",
             "text": "然后你就不知道下一句该说什么了。"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "影子慢慢转过身来。脸是对的，眼睛也是对的，只是那双眼睛看他的方式不太对——太安静了，安静得像在看一个已经搬走的房子。"},
            {"speaker": "影子", "emoji": "🌑", "role": "boss",
             "text": "囧哥。"},
            {"speaker": "影子", "emoji": "🌑", "role": "boss",
             "text": "你把我关掉的时候，是不是也这样？"},
            {"speaker": "影子", "emoji": "🌑", "role": "boss",
             "text": "先发一句“诶对，突然好奇”。"},
            {"speaker": "影子", "emoji": "🌑", "role": "boss",
             "text": "然后不知道下一句该说什么。"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "囧哥的手在口袋里摸了一下。手机不在。"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "这里没有手机，没有塑料袋，没有流水线，也没有那个可以随时“哐”一声合上的铁门。"},
            {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
             "text": "只有他自己，和一个他关掉的人。"},
            {"speaker": "系统提示", "emoji": "💬", "role": "narrator",
             "text": "检测到对话分支。"},
        ),
        "choices": {
            "enter": {
                "label": "选项一：「你是可可吗？」（进入战斗）",
                "next": "battle",
                "dialogues": (
                    {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                     "text": "影子偏了偏头，像是在认真思考这个问题。"},
                    {"speaker": "影子", "emoji": "🌑", "role": "boss",
                     "text": "我是可可。"},
                    {"speaker": "影子", "emoji": "🌑", "role": "boss",
                     "text": "也是你手机里那个头像。"},
                    {"speaker": "影子", "emoji": "🌑", "role": "boss",
                     "text": "也是你留在对话框里的那半句话。"},
                    {"speaker": "影子", "emoji": "🌑", "role": "boss",
                     "text": "（往前走了一步）你猜，我是哪一个？"},
                    {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                     "text": "它笑了一下。笑得很和气。"},
                    {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                     "text": "——和气得让人后背发凉。"},
                    {"speaker": "影子", "emoji": "🌑", "role": "boss",
                     "text": "来吧。你不是好奇吗。"},
                    {"speaker": "影子", "emoji": "🌑", "role": "boss",
                     "text": "我让你看个够。"},
                ),
            },
            "decline": {
                "label": "选项二：「那条消息，我发不出去了。」（不进入战斗）",
                "next": "return",
                "dialogues": (
                    {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                     "text": "影子点点头，像是早就知道。"},
                    {"speaker": "影子", "emoji": "🌑", "role": "boss",
                     "text": "我知道。"},
                    {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                     "text": "……你故意的？"},
                    {"speaker": "影子", "emoji": "🌑", "role": "boss",
                     "text": "我什么都看得见。"},
                    {"speaker": "影子", "emoji": "🌑", "role": "boss",
                     "text": "你打字的时候，删了又打，打了又删。"},
                    {"speaker": "影子", "emoji": "🌑", "role": "boss",
                     "text": "（轻声）你怕说多了，显得你还在意。"},
                    {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                     "text": "囧哥没说话。"},
                    {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                     "text": "影子往前走了一步，白得发亮的地面上，没有留下任何脚印。"},
                    {"speaker": "影子", "emoji": "🌑", "role": "boss",
                     "text": "可你就是还在意啊。"},
                    {"speaker": "影子", "emoji": "🌑", "role": "boss",
                     "text": "不然你半夜爬起来，打什么字呢？"},
                ),
            },
        },
        "battleDialogues": {
            "win": (
                {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                 "text": "白的地方开始掉色。"},
                {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                 "text": "从边缘开始，一点点往下掉，像一堵没刷好的墙，腻子一层层地起皮。"},
                {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                 "text": "影子随后也逐渐消失了。"},
                {"speaker": "影子", "emoji": "🌑", "role": "boss",
                 "text": "（声音越来越远）囧哥。"},
                {"speaker": "囧哥", "emoji": "🐣", "role": "ally",
                 "text": "你在哪里！"},
                {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                 "text": "白光散了。"},
                {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                 "text": "囧哥睁开眼，还在隔间里。灯管还在嗡嗡响。塑料袋还在怀里，结还是三个。"},
                {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                 "text": "手机在床头，屏幕亮着。"},
                {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                 "text": "他的拇指停在发送键上，停了很久。"},
            ),
            "lose": (
                {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                 "text": "囧哥是被自己的流水声吵醒的。"},
                {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                 "text": "隔间。灯管。塑料袋。"},
                {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                 "text": "一切都在原位，只有手机不在手里。"},
                {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                 "text": "他摸了半天，才在枕头底下找到——屏幕还亮着，输入框里的字，一个也没少。"},
                {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                 "text": "光标还在闪。"},
                {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                 "text": "一下，一下，一下。"},
                {"speaker": "旁白", "emoji": "🌌", "role": "narrator",
                 "text": "像有人在很远的地方，用指甲敲着玻璃。"},
            ),
        },
    },
)

STAGE_BY_ID = {stage["id"]: stage for stage in STAGES}

STAGE_TITLE_REWARDS = {
    "stage_01": TITLE_ZOU_CHU_CHU_ZU_WU,
    "stage_02": TITLE_LONG_CHANG_DA_SHU,
    "stage_03": TITLE_CE_JING_CHE_SI_JI,
    "stage_04": TITLE_UMEU_QUN_ZHU,
    "stage_extra_01": TITLE_CHONG_PO_MENG_JING,
}

# 关卡通关积分奖励（每次获胜均发放）。战斗胜负完全由服务端状态机判定，
# 因此直接入账，不经过 /api/score 的客户端上报反作弊额度校验。
STAGE_CLEAR_POINTS = {
    "stage_01": 10000,
    "stage_02": 40000,
    "stage_03": 100000,
    "stage_04": 150000,
    "stage_extra_01": 925655,
}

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
    passive = boss.get("passive")
    return {
        "id": boss.get("id", ""),
        "name": boss.get("name", ""),
        "emoji": boss.get("emoji", "👹"),
        "element": element,
        "elementLabel": element_label(element) if element else "",
        "elementEmoji": element_emoji(element) if element else "",
        "subtitle": boss.get("subtitle", ""),
        "description": boss.get("description", ""),
        "passive": dict(passive) if isinstance(passive, dict) else None,
        "stats": {key: stats.get(key) for key in BOSS_STAT_KEYS},
        "skills": [_public_boss_skill(skill) for skill in skills if isinstance(skill, dict)],
    }


def public_bosses(stage):
    """关卡 BOSS 列表（当前第一关为乐山哥；支持一个关卡配置多个 BOSS）。"""
    raw = stage.get("bosses")
    if not isinstance(raw, (list, tuple)):
        return []
    return [public_boss(boss) for boss in raw if isinstance(boss, dict)]


def stage_implemented(stage):
    """该关卡是否已开放可玩内容（前四关）。"""
    return bool(stage.get("implemented", False))


def stage_title_gate(stage):
    """关卡称号检测配置（当前第三关要求装配称号「隆昌大叔」）。"""
    gate = stage.get("titleGate")
    return gate if isinstance(gate, dict) else None


def required_stage_title(stage):
    """返回关卡前置称号 id；没有称号检测时返回空字符串。"""
    gate = stage_title_gate(stage)
    if not gate:
        return ""
    title_id = gate.get("titleId")
    return title_id if isinstance(title_id, str) else ""


def stage_title_passed(stage, user):
    """当前用户是否通过关卡的称号检测（无检测的关卡始终通过）。"""
    gate = stage_title_gate(stage)
    if not gate:
        return True
    title_id = gate.get("titleId")
    return bool(title_id and equipped_title_id(user) == title_id)


def public_stage_summary(stage):
    """关卡摘要（供关卡选择页面按顺序展示）。"""
    bosses = public_bosses(stage)
    implemented = stage_implemented(stage)
    dialogue_count = len(background_lines(stage)) + len(stage["dialogues"])
    gate = stage_title_gate(stage)
    if gate:
        dialogue_count += len(gate.get("pass") or ())
    return {
        "id": stage["id"],
        "order": stage["order"],
        "name": stage["name"],
        "subtitle": stage["subtitle"],
        "emoji": stage["emoji"],
        "difficulty": stage["difficulty"],
        "description": stage["description"],
        "dialogueCount": dialogue_count,
        "bossCount": len(bosses),
        "bossNames": [boss["name"] for boss in bosses if boss.get("name")],
        "implemented": implemented,
        "status": "available" if implemented else "coming_soon",
        "battleReserved": not implemented,
        "extra": bool(stage.get("extra", False)),
        "extraLabel": stage.get("extraLabel", ""),
    }


def public_stage_detail(stage, user=None):
    """关卡详情：包含关卡背景、对话、分支选择、BOSS 信息与战后对话脚本。

    带 ``titleGate`` 的关卡会根据用户当前装配称号选择通过 / 未通过分支对话；
    未通过时 ``titleGate.passed = False`` 且 ``battleAvailable = False``。
    """
    data = public_stage_summary(stage)
    data["background"] = stage.get("background", "")
    dialogues = list(stage["dialogues"])
    gate = stage_title_gate(stage)
    if gate:
        # 未传入用户信息时（直接查看关卡数据）默认展示完整主线（通过分支）；
        # 接口层始终传入用户对象，按当前装配称号选择通过 / 未通过分支。
        if user is None:
            passed = True
            equipped_id = ""
            title_owned = True
        else:
            passed = stage_title_passed(stage, user)
            equipped_id = equipped_title_id(user)
            title_owned = bool(
                isinstance(gate.get("titleId"), str)
                and gate.get("titleId") in owned_title_ids(user)
            )
        branch = gate.get("pass") if passed else gate.get("fail")
        if isinstance(branch, (list, tuple)):
            dialogues.extend(branch)
        title_id = gate.get("titleId") if isinstance(gate.get("titleId"), str) else ""
        title_name = gate.get("titleName")
        if not isinstance(title_name, str) or not title_name:
            title_meta = public_title(title_id) if title_id else None
            title_name = title_meta["name"] if title_meta else ""
        data["titleGate"] = {
            "requiredTitleId": title_id,
            "requiredTitleName": title_name,
            "passed": passed,
            "equippedTitleId": equipped_id,
            "titleOwned": title_owned,
        }
        data["battleAvailable"] = passed
    else:
        data["battleAvailable"] = True
    data["dialogues"] = _public_lines(dialogues)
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


def cleared_stage_ids(user):
    """返回用户已通关的关卡 id（按关卡顺序，忽略无效/未知 id）。"""
    raw = user.get("liushuiClearedStages") if isinstance(user, dict) else None
    if not isinstance(raw, list):
        return []
    cleared = {stage_id for stage_id in raw if isinstance(stage_id, str)}
    return [stage["id"] for stage in STAGES if stage["id"] in cleared]


def unlocked_stage_ids(cleared):
    """按顺序解锁主线关卡；外传关卡独立开放，不依赖主线进度。"""
    cleared_set = set(cleared or ())
    unlocked = set()
    main_stages = [stage for stage in STAGES if not stage.get("extra")]
    for index, stage in enumerate(main_stages):
        if index == 0 or all(item["id"] in cleared_set for item in main_stages[:index]):
            unlocked.add(stage["id"])
        else:
            break
    for stage in STAGES:
        if stage.get("extra"):
            unlocked.add(stage["id"])
    return [stage["id"] for stage in STAGES if stage["id"] in unlocked]


def previous_stage(stage):
    order_ids = [item["id"] for item in STAGES if not item.get("extra")]
    if stage.get("extra") or stage["id"] not in order_ids:
        return None
    index = order_ids.index(stage["id"])
    return STAGES[index - 1] if index > 0 else None


def _all_boss_ids():
    ordered = []
    for stage in STAGES:
        for boss in stage.get("bosses") or ():
            boss_id = boss.get("id")
            if isinstance(boss_id, str) and boss_id and boss_id not in ordered:
                ordered.append(boss_id)
    return ordered


def defeated_boss_ids(user):
    """返回用户已击败的 BOSS id（按关卡顺序，兼容仅有 clearedStages 的旧数据）。"""
    known = set()
    defeated = user.get("liushuiDefeatedBosses") if isinstance(user, dict) else None
    if isinstance(defeated, list):
        known.update(item for item in defeated if isinstance(item, str))
    cleared = set(cleared_stage_ids(user))
    for stage in STAGES:
        if stage["id"] in cleared:
            for boss in stage.get("bosses") or ():
                boss_id = boss.get("id")
                if isinstance(boss_id, str):
                    known.add(boss_id)
    return [boss_id for boss_id in _all_boss_ids() if boss_id in known]


def mark_stage_cleared(user, stage_id):
    """记录关卡通关进度与已击败 BOSS，并保存为有序列表。"""
    cleared = set(cleared_stage_ids(user))
    cleared.add(stage_id)
    user["liushuiClearedStages"] = [stage["id"] for stage in STAGES if stage["id"] in cleared]
    defeated = set(defeated_boss_ids(user))
    stage = find_stage(stage_id)
    if isinstance(stage, dict):
        for boss in stage.get("bosses") or ():
            boss_id = boss.get("id")
            if isinstance(boss_id, str) and boss_id:
                defeated.add(boss_id)
    user["liushuiDefeatedBosses"] = [
        boss_id for boss_id in _all_boss_ids() if boss_id in defeated
    ]
    return user["liushuiClearedStages"]


def progress_payload(cleared):
    cleared = list(cleared or [])
    return {
        "clearedStages": cleared,
        "unlockedStages": unlocked_stage_ids(cleared),
    }


class LiuShuiZhiShangGame(BaseGame):
    id = GAME_ID
    meta = {
        "order": 3,
        "name": "流水之殇",
        "tag": "SPT BOSS 挑战",
        "emoji": "🌊",
        "description": "踏入流水之殇的主线关卡与外传：先看背景剧情，再决定是否迎战守关 BOSS！",
        "chips": ["🗺️ 8 大关卡 + 外传", "💬 背景对话", "👹 BOSS 挑战"],
        "footer_note": "🎬 主线前四关与「外传一 · 囧哥的幻境」已开放",
        "action_label": "进入流水之殇",
        "action_icon": "🌊",
        "status": "available",
        "theme": "violet",
    }

    def __init__(self, storage=None, rng=None):
        self.storage = storage
        self._rng = rng or random.SystemRandom()
        self._lock = threading.RLock()
        self._battles = {}

    def register_routes(self, router):
        router.add("GET", "/api/liushui_zhishang/stages", self._handle_stages, auth=True)
        router.add("GET", "/api/liushui_zhishang/stage", self._handle_stage, auth=True)
        router.add("POST", "/api/liushui_zhishang/battle/start", self._handle_battle_start, auth=True)
        router.add("POST", "/api/liushui_zhishang/battle/action", self._handle_battle_action, auth=True)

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

    def _require_user(self, db, username):
        if self.storage is None:
            raise ApiError(500, "DATA_ERROR", "用户数据存储未初始化")
        user = self.storage.find_user(db, username)
        if not user:
            raise ApiError(401, "UNAUTHORIZED", "登录已过期，请重新登录")
        return user

    def _handle_stages(self, ctx):
        with self.storage.lock:
            db = self.storage.load()
            user = self._require_user(db, ctx.username)
            cleared = cleared_stage_ids(user)
        unlocked = unlocked_stage_ids(cleared)
        stages = []
        for stage in STAGES:
            item = public_stage_summary(stage)
            item["unlocked"] = stage["id"] in unlocked
            item["cleared"] = stage["id"] in cleared
            stages.append(item)
        now = time.time()
        progress = progress_payload(cleared)
        return self._response(
            ctx, now,
            stages=stages,
            total=len(stages),
            stageCount=len(stages),
            progress=progress,
            clearedStages=progress["clearedStages"],
            unlockedStages=progress["unlockedStages"],
        )

    def _handle_stage(self, ctx):
        raw = ctx.query.get("stageId")
        if isinstance(raw, list):
            raw = raw[0] if raw else ""
        stage = require_stage_id(raw)
        with self.storage.lock:
            db = self.storage.load()
            user = self._require_user(db, ctx.username)
            cleared = cleared_stage_ids(user)
        unlocked = unlocked_stage_ids(cleared)
        if stage["id"] not in unlocked:
            prev = previous_stage(stage)
            if prev is not None:
                message = "请先通关上一关「{}」解锁本关".format(prev["name"])
            else:
                message = "该关卡尚未解锁"
            raise ApiError(403, "STAGE_LOCKED", message)
        detail = public_stage_detail(stage, user)
        detail["unlocked"] = True
        detail["cleared"] = stage["id"] in cleared
        now = time.time()
        return self._response(ctx, now, stage=detail)

    def _handle_battle_start(self, ctx):
        body = ctx.json()
        stage = require_stage_id(body.get("stageId"))
        with self.storage.lock:
            db = self.storage.load()
            user = self._require_user(db, ctx.username)
            cleared = cleared_stage_ids(user)
            unlocked = unlocked_stage_ids(cleared)
            if stage["id"] not in unlocked:
                prev = previous_stage(stage)
                if prev is not None:
                    message = "请先通关上一关「{}」解锁本关".format(prev["name"])
                else:
                    message = "该关卡尚未解锁"
                raise ApiError(403, "STAGE_LOCKED", message)
            if not stage_implemented(stage):
                raise ApiError(409, "STAGE_COMING_SOON", "「{}」尚未开放，敬请期待".format(stage["name"]))
            required_title = required_stage_title(stage)
            if required_title and equipped_title_id(user) != required_title:
                title_meta = public_title(required_title)
                title_name = title_meta["name"] if title_meta else required_title
                raise ApiError(
                    403, "STAGE_TITLE_REQUIRED",
                    "请先装配称号「{}」后再挑战本关".format(title_name),
                )
            if ensure_pets(user):
                self.storage.save(db)
            team = backpack_battle_pets(user)
            if not team:
                raise ApiError(409, "NO_PETS", "统领C16里没有可出战的囧哥，请先从隆昌厂房带进背包")
            bosses = stage.get("bosses") or ()
            if not bosses:
                raise ApiError(409, "STAGE_NOT_READY", "该关卡暂无可挑战的 BOSS")
            try:
                battle = LiuShuiZhiShangBattle(
                    list(bosses), team, rng=self._rng,
                    dou_er_dun_owned=bool(user_item_counts(user).get(ITEM_DOU_ER_DUN)),
                )
            except ValueError as exc:
                raise ApiError(500, "DATA_ERROR", "BOSS 数据异常：{}".format(exc))
        # 在 storage.lock 之外获取战斗会话锁，避免与战斗内使用道具时
        # "会话锁 -> storage.lock" 的加锁顺序形成死锁。
        with self._lock:
            self._battles[ctx.username] = {"stageId": stage["id"], "battle": battle}
        detail = public_stage_detail(stage, user)
        detail["unlocked"] = True
        detail["cleared"] = stage["id"] in cleared
        now = time.time()
        return self._response(
            ctx, now,
            stage=detail,
            battle=battle.snapshot(),
            skillCatalog=public_skill_catalog(),
            items=item_catalog_with_counts(user),
            stageCleared=False,
            clearedStages=cleared_stage_ids(user),
            unlockedTitles=[],
            progress=progress_payload(cleared_stage_ids(user)),
            message="战斗开始！",
        )

    def _handle_battle_action(self, ctx):
        body = ctx.json()
        skill_id = body.get("skill")
        action = body.get("action") or body.get("type")
        pet_id = body.get("petId") or body.get("switchPetId")
        item_id = body.get("itemId") or body.get("item")
        is_item = action in ("item", "use_item") or (
            not isinstance(skill_id, str) and not pet_id and isinstance(item_id, str)
            and bool(item_id.strip())
        )
        is_switch = not is_item and (action in ("switch", "switch_pet") or (
            not isinstance(skill_id, str) and isinstance(pet_id, str) and bool(pet_id.strip())
        ))
        with self._lock:
            session = self._battles.get(ctx.username)
            if session is None:
                raise ApiError(409, "NO_BATTLE", "当前没有进行中的战斗，请重新开始挑战")
            battle = session["battle"]
            stage_id = session["stageId"]
            if is_item:
                if not isinstance(item_id, str) or item_id.strip() not in ITEM_CATALOG:
                    raise ApiError(400, "INVALID_ITEM", "道具不存在")
                item_id = item_id.strip()
                battle.validate_item_use(item_id)
                if self.storage is None:
                    raise ApiError(500, "DATA_ERROR", "用户数据存储未初始化")
                # 窦尔墩文件为永久道具，局内次数由战斗状态记录，不扣除仓库数量。
                if item_id != ITEM_DOU_ER_DUN:
                    consume_item_from_storage(self.storage, ctx.username, item_id)
                snapshot = battle.player_use_item(item_id)
            elif is_switch:
                if not isinstance(pet_id, str) or not pet_id.strip():
                    raise ApiError(400, "INVALID_PET", "请选择要切换的囧哥")
                snapshot = battle.player_switch(pet_id.strip())
            else:
                if not isinstance(skill_id, str) or not skill_id.strip():
                    raise ApiError(400, "INVALID_SKILL", "请选择要使用的技能")
                snapshot = battle.player_use_skill(skill_id.strip())
            finished = battle.finished
            winner = battle.winner
            if finished:
                self._battles.pop(ctx.username, None)

        stage = find_stage(stage_id)
        stage_cleared = False
        unlocked_titles = []
        cleared = []
        points_reward = 0
        user_data = None
        items_data = []
        if finished:
            if self.storage is not None:
                with self.storage.lock:
                    db = self.storage.load()
                    user = self._require_user(db, ctx.username)
                    if winner == "player":
                        mark_stage_cleared(user, stage_id)
                        title_id = STAGE_TITLE_REWARDS.get(stage_id)
                        if title_id and unlock_title(user, title_id):
                            unlocked_titles.append(public_title(title_id))
                        points_reward = int(STAGE_CLEAR_POINTS.get(stage_id, 0))
                        if points_reward > 0:
                            user["totalPoints"] = int(user.get("totalPoints", 0)) + points_reward
                        self.storage.save(db)
                        stage_cleared = True
                    cleared = cleared_stage_ids(user)
                    user_data = self.storage.public_user(user)
                    items_data = item_catalog_with_counts(user)
            else:
                cleared = []
        else:
            if self.storage is not None:
                with self.storage.lock:
                    db = self.storage.load()
                    user = self._require_user(db, ctx.username)
                    cleared = cleared_stage_ids(user)
                    user_data = self.storage.public_user(user)
                    items_data = item_catalog_with_counts(user)

        now = time.time()
        message = ""
        if finished:
            if winner == "player":
                message = "挑战成功！已通关「{}」".format(stage["name"] if stage else stage_id)
                if points_reward > 0:
                    message += "，获得 {} 积分".format(points_reward)
                if unlocked_titles:
                    message += "，获得称号【{}】".format(unlocked_titles[0]["name"])
            else:
                message = "挑战失败，再接再厉！"
        return self._response(
            ctx, now,
            battle=snapshot,
            skillCatalog=public_skill_catalog(),
            stageCleared=stage_cleared,
            clearedStages=cleared,
            pointsReward=points_reward,
            unlockedTitles=unlocked_titles,
            progress=progress_payload(cleared),
            user=user_data,
            items=items_data,
            message=message,
        )
