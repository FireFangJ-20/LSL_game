"""确定性谈判状态机；无 HTTP、时钟、存储或随机数依赖。"""
from copy import deepcopy
from dataclasses import dataclass, field
from .military_club_split_content import (
    CLAUSES, BY_CLAUSE, OPTIONS, HARD, VALID_FINAL, CLUES, INTRO,
    TONE_LABEL, TONE_EFFECT, TONE_PREFIX, REACTIONS, PRIVATE_CHOICES, ENDINGS,
    PROPOSAL_PENALTIES, REPEAT_REJECTED_PENALTY,
)

NORMAL = 18
EMERGENCY = 3
TERMINAL = {"WIN", "LOSS", "ABANDONED"}
IDS = tuple(c.id for c in CLAUSES)
PACKAGE = "A1_A2_PROCESS"


class RuleError(ValueError):
    def __init__(self, message, code="NEGOTIATION_INVALID_ACTION"):
        super().__init__(message)
        self.code = code


@dataclass
class RunState:
    run_id: str
    phase: str = "INTRO"
    revision: int = 0
    active: str = ""
    normal_remaining: int = NORMAL
    emergency_remaining: int = EMERGENCY
    emergency_used: bool = False
    agreed: dict = field(default_factory=dict)
    visited: set = field(default_factory=set)
    deferred: set = field(default_factory=set)
    pending: dict = field(default_factory=dict)
    pj: int = 30
    pk: int = 35
    trust: int = 50
    permanent_cj: int = 0
    permanent_ck: int = 0
    pressure_applied: set = field(default_factory=set)
    empathy_used: set = field(default_factory=set)
    probes: set = field(default_factory=set)
    rejected_options: set = field(default_factory=set)
    flags: set = field(default_factory=set)
    clues: dict = field(default_factory=dict)
    promises: list = field(default_factory=list)
    log: list = field(default_factory=list)
    private_reply: str = ""
    calm_count: int = 0
    consecutive_rejections: int = 0
    reasons: list = field(default_factory=list)
    outcome: dict = field(default_factory=dict)

    @property
    def cj(self):
        return clamp(50 + self.permanent_cj + sum(OPTIONS[o].cj for o in self.agreed.values()))

    @property
    def ck(self):
        return clamp(50 + self.permanent_ck + sum(OPTIONS[o].ck for o in self.agreed.values()))


def clamp(n):
    return max(0, min(100, n))


def say(s, who, text, channel="dialogue"):
    s.log.append({"seq": len(s.log) + 1, "speaker": who, "text": text, "channel": channel})


def effect(s, pj=0, pk=0, trust=0, cj=0, ck=0):
    # 囧哥压力在完整行动结束后统一限制范围和判定，避免交换条件前
    # 中间值截断到100而错误抵消后续压力（或提前结束）。
    s.pj += pj
    s.pk, s.trust = clamp(s.pk + pk), clamp(s.trust + trust)
    s.permanent_cj += cj
    s.permanent_ck += ck


def event(s, key, who, message, channel="event", **delta):
    if key in s.flags:
        return False
    s.flags.add(key)
    effect(s, **delta)
    say(s, who, message, channel)
    return True


def new_run(run_id="test"):
    s = RunState(run_id)
    for text in INTRO:
        say(s, "旁白", text)
    return s


def pressure_label(n):
    return ("冷静" if n < 30 else "紧张" if n < 60 else "焦躁" if n < 80
            else "激怒" if n < 100 else "失控")


def tolerance_label(n):
    return ("退出谈判" if n == 0 else "濒临决裂" if n <= 20 else "出现不满"
            if n <= 40 else "相对稳定" if n <= 70 else "高度支持")


def trust_label(n):
    return "互不信任" if n < 25 else "存在疑虑" if n < 45 else "谨慎合作" if n < 70 else "相互信任"


def open_clause(s, cid):
    if cid in s.visited:
        return
    s.visited.add(cid)
    c = BY_CLAUSE[cid]
    opening = "A4.2" if cid == "A4" and (s.pk >= 45 or s.trust < 45) else c.ai_opening
    s.pending[cid] = opening
    say(s, "旁白", "议题：" + c.title, "event")
    if cid == "A3":
        event(s, "FRIEND_REQUEST", "朋友", "囧哥，这件事你得帮我说说话啊。", "private", pj=10)
        event(s, "OLD_CASE_REOPEN", "旁白", "旧事被重新提起。Kevin 等着一个交代。", pk=10)
    say(s, "Kevin", c.opening)


def advance(s):
    """只推进顺序主议程；修订旧条款不跳过当前条款。"""
    if s.phase != "NEGOTIATING":
        return
    if s.normal_remaining <= 0:
        s.phase = "VOTE"
        s.active = ""
        say(s, "旁白", "普通磋商时间已经用完。请检查协议，准备最终表决。", "event")
        return
    for cid in IDS:
        if cid not in s.agreed and cid not in s.deferred:
            s.active = cid
            open_clause(s, cid)
            return
    s.phase = "VOTE"
    s.active = ""
    say(s, "旁白", "五个议题均已讨论。请检查协议并决定是否表决。", "event")


def accessible(s):
    if s.phase == "EMERGENCY":
        return IDS
    if s.phase == "NEGOTIATING":
        return tuple(c for c in IDS if c in s.visited)
    return ()


def package_available(s, cid="A3", option="A3.1"):
    return (cid == "A3" and option == "A3.1" and
            s.agreed.get("A1") == "A1.1" and s.agreed.get("A2") in VALID_FINAL["A2"]
            and s.private_reply == "explain" and "PROCESS_AGREED" not in s.flags)


def effective_tone(s, tone):
    if s.pj >= 80:
        return {"empathy": "formal", "formal": "hard", "tentative": "hard",
                "exchange": "hard"}.get(tone, tone)
    return tone


def evaluate_kevin(s, oid, tone, package=False):
    """返回内部评分与决策。硬底线先于话术、情绪和还价效果。"""
    if oid in HARD:
        return {"kind": "reject", "score": None, "hard": True, "counter": None}
    o = OPTIONS[oid]
    modifier = TONE_EFFECT[tone][4]
    if tone == "empathy" and oid.split(".")[0] in s.empathy_used:
        modifier = 0
    score = clamp(50 + 2 * o.ck + (s.trust - 50) // 5
                  - max(s.pk - 30, 0) // 4 + modifier + o.preference + (8 if package else 0))
    kind = "accept" if score >= 50 else "counter" if score >= 30 else "reject"
    counter = None
    if kind == "counter":
        cid = oid.split(".")[0]
        alts = [alt for alt in BY_CLAUSE[cid].options if alt.id != oid and alt.id not in HARD]
        if alts:
            # 同分优先公开立场，再以配置顺序稳定择优。
            alts.sort(key=lambda a: (-(2 * a.ck + a.preference),
                                    a.id != BY_CLAUSE[cid].ai_opening, a.id))
            counter = alts[0].id
        else:
            kind = "reject"
    return {"kind": kind, "score": score, "hard": False, "counter": counter}


def record(s, cid, oid, kind):
    s.promises.append({"clause": cid, "option": oid, "kind": kind,
                       "revision": s.revision + 1, "valid": True})


def settle(s, cid, oid, package=False):
    if oid in HARD:
        raise RuleError("对方未接受这一方案")
    old = s.agreed.get(cid)
    if old == oid:
        raise RuleError("该方案已经确认，如需缓和气氛请选择安抚")
    if old is not None:
        effect(s, pj=5, pk=5, trust=-8)
        for p in s.promises:
            if p["clause"] == cid and p["kind"] == "agreed":
                p["valid"] = False
        say(s, "旁白", "修改已确认协议使双方必须重新面对此前承诺。", "event")
    s.agreed[cid] = oid
    s.deferred.discard(cid)
    s.pending.pop(cid, None)
    record(s, cid, oid, "agreed")
    o = OPTIONS[oid]
    if oid not in s.pressure_applied:
        s.pressure_applied.add(oid)
        effect(s, pj=o.pj, pk=o.pk)
    if cid == "A3" and oid == "A3.1":
        if s.private_reply in ("seek_relief", "avoid", ""):
            event(s, "FRIEND_DISAPPOINTED", "旁白",
                  "个人关系仍然需要面对；承诺承担责任令囧哥感到为难。", pj=8)
        if package:
            event(s, "PROCESS_AGREED", "Kevin",
                  "费用明细可以先核对清楚，但道歉、补件和维修费用不能免掉。", pj=-16, pk=-4)
    if oid == "A4.1":
        event(s, "SHARED_HOBBY", "旁白", "两人想起曾经因为共同爱好而相聚的日子。", pj=-10, pk=-10)
    if oid == "A2.1" and s.cj <= 45:
        event(s, "ELDER_QUERY", "老派成员", "我们当初支持你，可不是为了让我们毫无话语权。", "private", pj=3)
    say(s, "系统", "已写入草案：" + BY_CLAUSE[cid].title + " · " + o.label, "event")


def rejected(s):
    s.consecutive_rejections += 1
    if s.consecutive_rejections >= 2:
        event(s, "SHAHE_DISPUTE", "旁白", "沙河分社的阴影让双方都感到谈判愈发困难。", pj=4, pk=6)


def check_terminal(s):
    s.pj = clamp(s.pj)
    if s.pj == 100:
        say(s, "旁白", "囧哥终于无法承受来自各方的压力，不得不结束谈判。", "event")
        finish(s, False, ["囧哥个人压力达到100，无法继续谈判"])
        return False
    if s.pj >= 80:
        event(s, "PRESSURE_WARNING_J", "旁白", "囧哥已经很难保持冷静。如果压力继续积累，会谈可能立即失败。")
    for key, val, who, text in (
        ("J", s.cj, "派系成员", "再这样谈下去，我们无法继续支持你了。"),
        ("K", s.ck, "旁白", "Kevin 查看手机后神色凝重，新派耐心快耗尽了。"),
    ):
        if 0 < val <= 20:
            event(s, "FACTION_WARNING_" + key, who, text, "private" if key == "J" else "event")
    if not s.cj or not s.ck:
        finish(s, False, ["囧哥派系退出谈判" if not s.cj else "Kevin 派系退出谈判"])
        return False
    return True


def vote_failures(s):
    reasons = []
    for cid, allowed in VALID_FINAL.items():
        if s.agreed.get(cid) not in allowed:
            reasons.append(BY_CLAUSE[cid].title + ("尚未确定" if cid not in s.agreed else "未能满足统一协议"))
    if s.pk >= 50:
        reasons.append("Kevin 目前情绪压力过高，需要缓和")
    if s.pj >= 100:
        reasons.append("囧哥个人压力达到100")
    if s.cj <= 0 or s.ck <= 0:
        reasons.append("至少一方派系已退出")
    return reasons


def rating_notes(s, score):
    """S 级额外要求；只在终局输出复盘，不暴露实时隐藏量。"""
    checks = (
        (score >= 88, "综合评分至少88"),
        (s.pj <= 35, "囧哥个人压力不高于35"),
        (s.pk <= 15, "Kevin 个人压力不高于15"),
        (s.cj >= 65, "囧哥派系容忍度至少65"),
        (s.ck >= 75, "Kevin 派系容忍度至少75"),
        (s.trust >= 70, "双方信任度至少70"),
        ("PROCESS_AGREED" in s.flags, "完成赔偿跨条款协商"),
        (not s.emergency_used, "不使用紧急磋商"),
    )
    return [label for passed, label in checks if not passed]


def finish(s, won, reasons=()):
    s.phase = "WIN" if won else "LOSS"
    s.active = ""
    s.reasons = list(reasons)
    if won:
        # 使用整数算术准确实现非负四舍五入。
        weighted = 10 * s.cj + 5 * s.ck + 15 * s.trust + 10 * (100 - s.pj)
        score = min(100, 60 + (weighted + 50) // 100)
        notes = rating_notes(s, score)
        grade = "S" if not notes else "A" if score >= 82 else "B"
    else:
        score, grade = None, "BE"
    title, text = ENDINGS[grade]
    s.outcome = {"won": won, "grade": grade, "score": score, "title": title,
                 "text": text, "reasons": list(reasons)}
    if won:
        s.outcome["ratingNotes"] = notes
    say(s, "旁白", "回到隆昌街头。" + text, "ending")


def vote(s, approve):
    if type(approve) is not bool:
        raise RuleError("请明确选择是否通过协议")
    if not check_terminal(s):
        return
    reasons = vote_failures(s)
    if not approve:
        reasons.append("囧哥没有通过最终协议")
    if not reasons:
        finish(s, True)
    elif s.emergency_used:
        finish(s, False, reasons)
    else:
        s.reasons = reasons
        s.emergency_used = True
        s.phase = "EMERGENCY"
        s.active = next((c for c in IDS if s.agreed.get(c) not in VALID_FINAL[c]), "A3")
        say(s, "旁白", "最终表决未通过。现在只剩三次紧急磋商机会。", "event")
        say(s, "Kevin", "我们再谈最后一次。要是这些问题仍然解决不了，就只能接受谈不拢的结果。")


def _require_clause(s, action):
    cid = action.get("clauseId")
    if not isinstance(cid, str) or cid not in accessible(s):
        raise RuleError("当前不能操作这个条款")
    open_clause(s, cid)
    return cid


def _require_option(cid, action):
    oid = action.get("optionId")
    if not isinstance(oid, str) or oid not in {o.id for o in BY_CLAUSE[cid].options}:
        raise RuleError("条款方案无效")
    return oid


def _talk(s, action, typ):
    cid = _require_clause(s, action)
    oid = _require_option(cid, action)
    tone = "tentative" if typ == "probe" else action.get("tone")
    if tone not in ("formal", "hard", "empathy", "exchange", "tentative"):
        raise RuleError("未知话术")
    if typ == "propose" and tone == "tentative":
        raise RuleError("请使用试探操作")
    if typ == "propose" and oid == s.agreed.get(cid):
        raise RuleError("方案已确认，请改选其他方案或安抚")
    if typ == "probe" and cid in s.probes:
        raise RuleError("每个条款仅允许一次有效试探")
    if tone == "exchange" and (action.get("commitmentId") != PACKAGE or not package_available(s, cid, oid)):
        raise RuleError("所引用的交换条件尚未满足或已经使用")
    actual = effective_tone(s, tone)
    if actual != tone:
        say(s, "旁白", "囧哥因压力过高，实际话术变为「" + TONE_LABEL[actual] + "」。", "event")
    if actual == "empathy" and cid in s.empathy_used:
        actual = "formal"
        say(s, "旁白", "同一议题的重复理解已无法继续缓解情绪。", "event")
    package = actual == "exchange"
    if actual != "tentative":
        judgment = evaluate_kevin(s, oid, actual, package)
    else:
        judgment = None
    dpj, dpk, dh, dck, _ = TONE_EFFECT[actual]
    effect(s, pj=dpj, pk=dpk, trust=dh, ck=dck)
    if actual == "empathy":
        s.empathy_used.add(cid)
    prefix = TONE_PREFIX[actual]
    line = OPTIONS[oid].line
    if actual == "exchange":
        line = "朋友应当向 Kevin 道歉并承担完整补件及维修费用。"
    say(s, "囧哥", prefix + line)
    if judgment is None:
        # 假设性试探最多一次/条款，半额内容压力，不扣永久容忍度。
        penalty = PROPOSAL_PENALTIES.get(oid)
        if penalty:
            effect(s, pk=(penalty[0] + 1) // 2)
        s.probes.add(cid)
        s.clues[cid] = CLUES[cid]
        record(s, cid, oid, "hypothesis")
        say(s, "Kevin", HARD.get(oid, CLUES[cid]))
        say(s, "系统", "已发现该议题的立场线索；试探没有写入协议。", "event")
        return
    record(s, cid, oid, "public_proposal")
    penalty = PROPOSAL_PENALTIES.get(oid)
    if penalty:
        effect(s, pk=penalty[0], ck=penalty[1])
        if oid in s.rejected_options:
            repeat_pk, repeat_ck = REPEAT_REJECTED_PENALTY
            effect(s, pk=repeat_pk, ck=repeat_ck)
            say(s, "Kevin", "这个方案我已经明确反对过了，为什么还要再次提出？")
    if cid == "A3" and oid == "A3.4" and s.agreed.get("A2") in VALID_FINAL["A2"]:
        event(s, "DOUBLE_STANDARD", "Kevin",
              "刚刚还在强调军协内部应该公平，怎么到了你朋友这里，就换了一套标准？",
              pj=15, trust=-10)
    kind = judgment["kind"]
    if kind != "accept":
        s.rejected_options.add(oid)
    if kind != "accept" and actual == "hard" and cid in s.agreed and s.agreed[cid] != oid:
        event(s, "PROMISE_BROKEN", "Kevin", "前面已经确认的协议现在又要被推翻，让我怎么相信接下来的承诺？", trust=-10)
    if kind == "accept":
        s.consecutive_rejections = 0
        say(s, "Kevin", REACTIONS[cid]["accept"])
        settle(s, cid, oid, package)
    elif kind == "counter":
        if judgment["counter"] == s.agreed.get(cid):
            s.pending.pop(cid, None)
            say(s, "Kevin", "我希望维持已经谈好的方案。")
            rejected(s)
            return
        s.pending[cid] = judgment["counter"]
        say(s, "Kevin", REACTIONS[cid]["counter"] + " 我建议：" + OPTIONS[judgment["counter"]].label + "。")
        rejected(s)
    else:
        # 旧的 AI 提议仍可接受，拒绝不会向前写入协议。
        say(s, "Kevin", HARD.get(oid, REACTIONS[cid]["reject"]))
        if judgment["hard"]:
            s.clues[cid] = CLUES[cid]
        rejected(s)


def _action(s, action):
    typ = action.get("type")
    if not isinstance(typ, str):
        raise RuleError("无效操作")
    if s.phase in TERMINAL:
        raise RuleError("对局已结束", "NEGOTIATION_FINISHED")
    if typ == "abandon":
        s.phase = "ABANDONED"
        s.active = ""
        s.outcome = {"won": False, "grade": None, "score": None, "title": "已放弃本次回忆",
                     "text": "你可以随时重新开始会谈。", "reasons": []}
        return
    if s.phase == "INTRO":
        if typ != "intro_continue":
            raise RuleError("请先进入会谈")
        s.phase = "NEGOTIATING"
        advance(s)
        return
    if typ == "vote":
        if s.phase != "VOTE" and not (s.phase == "EMERGENCY" and not vote_failures(s)):
            raise RuleError("现在还不能进行最终表决")
        vote(s, action.get("approve"))
        return
    if s.phase not in ("NEGOTIATING", "EMERGENCY"):
        raise RuleError("请先进行最终表决")
    counter_field = "normal_remaining" if s.phase == "NEGOTIATING" else "emergency_remaining"
    remain = getattr(s, counter_field)
    if remain <= 0:
        raise RuleError("剩余操作次数不足")
    # 所有校验在副本内完成；抛出异常时不影响原对局或次数。
    if s.pj >= 100:
        check_terminal(s)
        return
    if s.pk == 100:
        effect(s, ck=-5)
    if typ in ("propose", "probe"):
        _talk(s, action, typ)
    elif typ == "accept_counter":
        cid = _require_clause(s, action)
        oid = _require_option(cid, action)
        if s.pending.get(cid) != oid:
            raise RuleError("该反提议已变化，请重新查看")
        effect(s, pj=1)
        say(s, "囧哥", "这一条就按你提出的方案确定吧。")
        say(s, "Kevin", REACTIONS[cid]["accept"])
        s.consecutive_rejections = 0
        settle(s, cid, oid)
    elif typ == "defer":
        cid = _require_clause(s, action)
        if s.phase != "NEGOTIATING" or cid in s.deferred or cid in s.agreed or cid != s.active:
            raise RuleError("仅能暂缓当前未确定条款")
        s.deferred.add(cid)
        effect(s, pj=-5, pk=-5, trust=-3)
        say(s, "囧哥", "我们先谈下一项，这件事稍后再回来讨论。")
    elif typ == "calm":
        if s.calm_count >= 2:
            raise RuleError("本局已经使用两次暂停机会")
        s.calm_count += 1
        effect(s, pj=-6)
        say(s, "囧哥", "让我先缓一缓，我们继续谈。")
    elif typ == "reassure":
        cid = _require_clause(s, action)
        if s.pj >= 80 or cid in s.empathy_used:
            raise RuleError("当前不能继续安抚该议题")
        s.empathy_used.add(cid)
        effect(s, pj=-4, pk=-8, trust=4)
        say(s, "囧哥", "我知道你在担心什么。我们先把话说清楚，不推翻前面谈好的内容。")
        say(s, "Kevin", "好，那我们尽量冷静地谈。")
    elif typ == "private_reply":
        if ("A3" not in s.visited or s.private_reply or s.agreed.get("A3")
                or not isinstance(action.get("choice"), str)
                or action.get("choice") not in {v[0] for v in PRIVATE_CHOICES}):
            raise RuleError("当前不能回复这条私聊")
        choice = action["choice"]
        s.private_reply = choice
        effect(s, pj={"explain": 6, "seek_relief": -2, "avoid": -4}[choice])
        say(s, "囧哥", dict(PRIVATE_CHOICES)[choice] + "。", "private")
    else:
        raise RuleError("未知操作")
    setattr(s, counter_field, remain - 1)
    if not check_terminal(s):
        return
    if s.phase == "NEGOTIATING":
        advance(s)
        # 自动开启下一议题也可能产生一次性压力（如历史赔偿事件）。
        check_terminal(s)
    else:
        reasons = vote_failures(s)
        if not reasons:
            s.phase = "VOTE"
            s.active = ""
            s.reasons = []
            say(s, "旁白", "补救条件已满足，可以重新表决。", "event")
        elif s.emergency_remaining == 0:
            finish(s, False, reasons)
        else:
            s.reasons = reasons
            s.active = next((c for c in IDS if s.agreed.get(c) not in VALID_FINAL[c]), "A3")


def transition(state, action):
    if not isinstance(action, dict):
        raise RuleError("操作格式错误")
    nxt = deepcopy(state)
    _action(nxt, action)
    nxt.revision += 1
    return nxt


def public_snapshot(s):
    if s is None:
        return None
    available = accessible(s)
    clauses = []
    for c in CLAUSES:
        chosen = s.agreed.get(c.id)
        record_item = {"id": c.id, "title": c.title, "selected": chosen,
                       "selectedLabel": OPTIONS[chosen].label if chosen else "",
                       "status": "AGREED" if chosen else "DEFERRED" if c.id in s.deferred else
                                 "NEGOTIATING" if c.id in s.visited else "UNSET",
                       "available": c.id in available}
        if c.id in available:
            pending = s.pending.get(c.id)
            record_item.update({
                "options": [{"id": o.id, "label": o.label, "line": o.line}
                            for o in c.options],
                "pending": {"id": pending, "label": OPTIONS[pending].label} if pending else None,
                "canProbe": c.id not in s.probes,
                "canReassure": s.pj < 80 and c.id not in s.empathy_used,
                "canDefer": s.phase == "NEGOTIATING" and c.id == s.active
                            and c.id not in s.agreed and c.id not in s.deferred,
                "canExchange": package_available(s, c.id),
            })
        clauses.append(record_item)
    out = {
        "runId": s.run_id, "revision": s.revision, "phase": s.phase, "activeClause": s.active,
        "normalRemaining": s.normal_remaining, "emergencyRemaining": s.emergency_remaining,
        "emergencyUsed": s.emergency_used,
        "player": {"pressure": s.pj, "emotion": pressure_label(s.pj), "tolerance": tolerance_label(s.cj)},
        "kevin": {"emotion": pressure_label(s.pk), "tolerance": tolerance_label(s.ck)},
        "trust": {"value": s.trust, "label": trust_label(s.trust)},
        "clauses": clauses, "clues": [{"clause": cid, "text": line} for cid, line in s.clues.items()],
        "log": deepcopy(s.log), "canCalm": bool(available and s.calm_count < 2),
        "privateChoices": [{"id": v[0], "label": v[1]} for v in PRIVATE_CHOICES]
            if available and "A3" in s.visited and not s.private_reply and "A3" not in s.agreed else [],
        "reasons": list(s.reasons),
        "canVote": s.phase == "VOTE" or (s.phase == "EMERGENCY" and not vote_failures(s)),
    }
    if s.phase in TERMINAL:
        out["outcome"] = deepcopy(s.outcome)
        out["finalValues"] = {"playerTolerance": s.cj, "kevinTolerance": s.ck,
                              "playerPressure": s.pj, "kevinPressure": s.pk, "trust": s.trust}
    return out
