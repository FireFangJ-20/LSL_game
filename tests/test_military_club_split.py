"""回忆篇规则与真实 Router 集成测试（无网络、真实数据、随机源）。"""
import itertools
import json
import os
import tempfile
import unittest
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor

from app import create_application, config
from app.errors import ApiError
from app.titles import TITLE_MILITARY_CLUB_SPLIT_S, owned_title_ids
from app.games.military_club_split import RATING_POINTS
from app.games.military_club_split_content import CLAUSES, OPTIONS, VALID_FINAL, HARD, PROPOSAL_PENALTIES
from app.games.military_club_split_engine import (
    RunState, RuleError, new_run, transition, evaluate_kevin, vote_failures,
    public_snapshot, PACKAGE, TERMINAL,
    rating_notes,
)


def play(s, typ, **kw):
    return transition(s, {"type": typ, **kw})


def propose(s, oid, tone="formal", **kw):
    return play(s, "propose", clauseId=oid.split(".")[0], optionId=oid, tone=tone, **kw)


def route_to_vote(last="formal"):
    s = play(new_run(), "intro_continue")
    s = propose(s, "A1.1")
    s = propose(s, "A2.2", "empathy")
    s = play(s, "private_reply", choice="explain")
    s = propose(s, "A3.1", "exchange", commitmentId=PACKAGE)
    s = propose(s, "A4.1", "empathy")
    return propose(s, "A5.2", last)

def optimal_route(calms=2):
    s = play(new_run(), "intro_continue")
    s = propose(s, "A1.1", "empathy")
    s = propose(s, "A2.2", "empathy")
    s = play(s, "private_reply", choice="explain")
    for _ in range(calms):
        s = play(s, "calm")
    s = play(s, "reassure", clauseId="A3")
    s = propose(s, "A3.1", "exchange", commitmentId=PACKAGE)
    s = propose(s, "A4.1", "empathy")
    return propose(s, "A5.1", "empathy")

def basic_route():
    s = play(new_run(), "intro_continue")
    s = propose(s, "A1.1")
    s = propose(s, "A2.2")
    s = play(s, "calm")
    s = propose(s, "A3.1", "empathy")
    s = propose(s, "A4.1")
    return propose(s, "A5.2")


class MilitaryClubSplitRules(unittest.TestCase):
    def test_config_and_initial_values(self):
        self.assertEqual(len(CLAUSES), 5)
        self.assertEqual(len(OPTIONS), 19)
        self.assertEqual([(o.cj, o.ck, o.pj, o.pk) for o in (OPTIONS["A3.1"], OPTIONS["A3.4"])],
                         [(4, 5, 36, -20), (-12, -10, -15, 30)])
        self.assertEqual([OPTIONS[o].pj for o in ("A1.1", "A2.1", "A2.2")], [10, 18, -2])
        self.assertEqual(len(PROPOSAL_PENALTIES), 11)
        s = new_run()
        self.assertEqual((s.cj, s.ck, s.pj, s.pk, s.trust), (50, 50, 30, 35, 50))
        self.assertEqual((s.phase, s.normal_remaining, s.emergency_remaining), ("INTRO", 18, 3))
        s = play(s, "intro_continue")
        self.assertEqual((s.phase, s.active, s.normal_remaining), ("NEGOTIATING", "A1", 18))

    def test_two_complete_routes_and_no_early_voting(self):
        for tone, grade, score in (("formal", "A", 84), ("empathy", "A", 85)):
            with self.subTest(tone=tone):
                s = route_to_vote(tone)
                self.assertEqual(s.phase, "VOTE")
                self.assertEqual(s.normal_remaining, 12)
                self.assertEqual(vote_failures(s), [])
                self.assertEqual(s.agreed, {"A1":"A1.1","A2":"A2.2","A3":"A3.1","A4":"A4.1","A5":"A5.2"})
                self.assertIn("PROCESS_AGREED", s.flags)
                s = play(s, "vote", approve=True)
                self.assertEqual((s.phase, s.outcome["grade"], s.outcome["score"]), ("WIN", grade, score))
                with self.assertRaises(RuleError):
                    play(s, "calm")
        with self.assertRaises(RuleError):
            play(play(new_run(),"intro_continue"), "vote", approve=True)

    def test_full_routes_high_difficulty_and_rating_notes(self):
        for state, grade, score, pj, trust in (
                (optimal_route(), "S", 88, 34, 72),
                (optimal_route(calms=1), "A", 88, 40, 72),
                (basic_route(), "B", 80, 79, 46)):
            self.assertEqual(state.phase, "VOTE")
            self.assertEqual(vote_failures(state), [])
            self.assertEqual((state.pj, state.trust), (pj, trust))
            self.assertNotIn("outcome", public_snapshot(state))
            end = play(state, "vote", approve=True)
            self.assertEqual((end.outcome["grade"], end.outcome["score"]), (grade, score))
            self.assertEqual(not end.outcome["ratingNotes"], grade == "S")
        s = optimal_route()
        s.emergency_used = True
        self.assertEqual(play(s, "vote", approve=True).outcome["grade"], "A")

    def test_rating_exact_gates(self):
        s = optimal_route()
        s.pj, s.pk, s.trust = 35, 15, 70
        s.permanent_cj += 65 - s.cj
        s.permanent_ck += 75 - s.ck
        self.assertEqual(rating_notes(s, 88), [])
        self.assertEqual(len(rating_notes(s, 87)), 1)
        for field, value in (("pj", 36), ("pk", 16), ("trust", 69),
                             ("permanent_cj", s.permanent_cj - 1),
                             ("permanent_ck", s.permanent_ck - 1),
                             ("emergency_used", True)):
            copy = deepcopy(s)
            setattr(copy, field, value)
            self.assertEqual(len(rating_notes(copy, 88)), 1)
        s.flags.remove("PROCESS_AGREED")
        self.assertEqual(len(rating_notes(s, 88)), 1)

    def test_blind_agreement_and_repeated_unreasonable_proposal_lose(self):
        s = play(new_run(), "intro_continue")
        for expected in (41, 73, 100):
            cid = s.active
            s = play(s, "accept_counter", clauseId=cid, optionId=s.pending[cid])
            self.assertEqual(s.pj, expected)
        self.assertEqual((s.phase, s.outcome["grade"]), ("LOSS", "BE"))
        self.assertFalse(s.emergency_used)
        self.assertIn("100", s.reasons[0])
        s = play(new_run(), "intro_continue")
        for pk, ck in ((55, 35), (85, 16), (100, 0)):
            s = propose(s, "A1.3")
            self.assertEqual((s.pk, s.ck), (pk, ck))
        self.assertEqual((s.phase, s.outcome["grade"]), ("LOSS", "BE"))
        self.assertEqual(s.reasons, ["Kevin 派系退出谈判"])

    def test_pressure_atomic_package_and_automatic_clause_event(self):
        base = play(new_run(), "intro_continue")
        base = propose(base, "A1.1")
        base = propose(base, "A2.2", "empathy")
        base = play(base, "private_reply", choice="explain")
        base.pj = 77
        survived = propose(base, "A3.1", "exchange", commitmentId=PACKAGE)
        self.assertEqual((survived.pj, survived.phase), (99, "NEGOTIATING"))
        base.pj = 78
        lost = propose(base, "A3.1", "exchange", commitmentId=PACKAGE)
        self.assertEqual((lost.pj, lost.phase), (100, "LOSS"))
        s = propose(play(new_run(), "intro_continue"), "A1.1")
        s.pj = 68
        s = play(s, "accept_counter", clauseId="A2", optionId="A2.1")
        self.assertEqual((s.pj, s.phase), (100, "LOSS"))

    def test_eight_valid_combinations_and_pressure_boundary(self):
        for opts in itertools.product(*(sorted(VALID_FINAL[c.id]) for c in CLAUSES)):
            agreements = dict(zip((c.id for c in CLAUSES), opts))
            s = RunState("x", phase="VOTE", agreed=agreements, pk=49)
            self.assertEqual(vote_failures(s), [])
            self.assertEqual(play(s, "vote", approve=True).phase, "WIN")
            s.pk = 50
            self.assertTrue(vote_failures(s))
            s.pk = 49
            for c in CLAUSES:
                for other in [o.id for o in c.options if o.id not in VALID_FINAL[c.id]] + [None]:
                    bad = dict(agreements)
                    if other is None: del bad[c.id]
                    else: bad[c.id] = other
                    self.assertTrue(vote_failures(RunState("x", phase="VOTE", agreed=bad, pk=49)))

    def test_hard_bottom_and_probe(self):
        s = play(new_run(), "intro_continue")
        s.trust = 100
        for oid in HARD:
            for tone in ("formal", "hard", "empathy", "exchange"):
                self.assertTrue(evaluate_kevin(s, oid, tone, True)["hard"])
        before = s.normal_remaining
        p = play(s, "probe", clauseId="A1", optionId="A1.3")
        self.assertEqual(p.agreed, {})
        self.assertIn("A1", p.clues)
        self.assertEqual(p.normal_remaining, before-1)
        self.assertEqual((p.pk, p.ck), (s.pk + 4 + 9, s.ck))
        self.assertNotIn("A1.3", p.rejected_options)
        with self.assertRaises(RuleError):
            play(p, "probe", clauseId="A1", optionId="A1.2")
        self.assertEqual(s.normal_remaining, before)
        h = propose(s, "A1.3", "hard")
        self.assertEqual(h.agreed, {})
        self.assertEqual((h.pk, h.ck), (s.pk+12+18, s.ck-4-15))

    def test_private_reply_package_and_invalidation(self):
        s = play(new_run(), "intro_continue")
        with self.assertRaises(RuleError):
            propose(s, "A3.1","exchange",commitmentId=PACKAGE)
        s = propose(s, "A1.1")
        s = propose(s, "A2.2","empathy")
        self.assertEqual(s.pj,45)
        self.assertEqual(s.pk,39)
        with self.assertRaises(RuleError):
            propose(s, "A3.1","exchange",commitmentId=PACKAGE)
        s = play(s,"private_reply",choice="explain")
        with self.assertRaises(RuleError):
            play(s,"private_reply",choice="explain")
        a = propose(s,"A3.1","exchange",commitmentId=PACKAGE)
        self.assertEqual((a.pj,a.pk,a.agreed["A3"]), (73,13,"A3.1"))
        self.assertIn("PROCESS_AGREED",a.flags)
        self.assertFalse(public_snapshot(a)["clauses"][2]["canExchange"])
        self.assertTrue(any(m["channel"]=="private" for m in a.log))

    def test_revision_and_no_empathy_farming(self):
        s=play(new_run(),"intro_continue")
        s=propose(s,"A1.1")
        s=propose(s,"A2.1")
        self.assertEqual(s.agreed["A2"],"A2.1")
        v=s.cj
        k=s.ck
        s=propose(s,"A2.2","empathy")
        self.assertEqual((s.cj,s.ck),(v+7,k-5))
        self.assertEqual(s.agreed["A2"],"A2.2")
        self.assertTrue(any(p["option"]=="A2.1" and not p["valid"] for p in s.promises))
        with self.assertRaises(RuleError): propose(s,"A2.2","empathy")
        with self.assertRaises(RuleError): play(s,"reassure",clauseId="A2")
        self.assertEqual(s.active,"A3")

    def test_counter_accept_and_tentative_phase(self):
        s=play(new_run(),"intro_continue")
        s=propose(s,"A1.2","empathy")
        self.assertEqual(s.agreed,{})
        self.assertEqual(s.pending["A1"],"A1.1")
        s=play(s,"accept_counter",clauseId="A1",optionId="A1.1")
        self.assertEqual(s.agreed["A1"],"A1.1")
        self.assertEqual(s.active,"A2")

    def test_emergency_success_and_expiration(self):
        base=route_to_vote()
        del base.agreed["A1"]
        base=play(base,"vote",approve=True)
        self.assertEqual((base.phase,base.emergency_remaining),("EMERGENCY",3))
        # Last operation may repair the agreement.
        repaired=play(base,"calm")
        repaired=play(repaired,"calm")
        repaired=propose(repaired,"A1.1","formal")
        self.assertEqual((repaired.phase,repaired.emergency_remaining),("VOTE",0))
        self.assertEqual(play(repaired,"vote",approve=True).phase,"WIN")
        failed=play(base,"calm")
        failed=play(failed,"calm")
        failed=play(failed,"reassure",clauseId="A1")
        self.assertEqual((failed.phase,failed.emergency_remaining),("LOSS",0))
        with self.assertRaises(RuleError): play(failed,"calm")

    def test_pressure_upgrade_and_tolerance_exit(self):
        s=play(new_run(),"intro_continue")
        s.pj=80
        updated=propose(s,"A1.3","formal")
        self.assertEqual(updated.ck,s.ck-4-15)
        self.assertEqual(updated.trust,s.trust-8)
        self.assertTrue(any("话术变为" in m["text"] for m in updated.log))
        s.pj=99
        lost=propose(s,"A1.3","formal")
        self.assertEqual((lost.pj,lost.phase),(100,"LOSS"))
        self.assertEqual(lost.outcome["grade"],"BE")
        self.assertLessEqual(lost.pk,100)

    def test_defer_and_budget(self):
        s=play(new_run(),"intro_continue")
        s=play(s,"defer",clauseId="A1")
        self.assertEqual(s.active,"A2")
        self.assertIn("A1",s.deferred)
        with self.assertRaises(RuleError): play(s,"defer",clauseId="A1")
        s=propose(s,"A1.1")
        self.assertNotIn("A1",s.deferred)
        self.assertEqual(s.active,"A2")
        s.normal_remaining=1
        s=play(s,"calm")
        self.assertEqual((s.phase,s.normal_remaining),("VOTE",0))

    def test_public_snapshot_private_values_hidden_and_copy(self):
        s=play(new_run(),"intro_continue")
        p=public_snapshot(s)
        self.assertEqual(set(p["kevin"]),{"emotion","tolerance"})
        self.assertEqual(p["player"]["pressure"],30)
        self.assertNotIn("finalValues",p)
        self.assertNotIn("clues",p["kevin"])
        self.assertNotIn("options",p["clauses"][1])
        self.assertTrue(all(set(o) == {"id","label","line"} for o in p["clauses"][0]["options"]))
        p["log"].clear()
        self.assertTrue(s.log)
        self.assertNotIn("finalValues",public_snapshot(s))
        q=play(route_to_vote(),"vote",approve=True)
        self.assertEqual(public_snapshot(q)["finalValues"]["kevinPressure"],2)

    def test_invalid_requests_leave_state_untouched(self):
        s=play(new_run(),"intro_continue")
        for a in ({"type":"propose","clauseId":"A1","optionId":"A3.1","tone":"formal"},
                  {"type":"propose","clauseId":[],"optionId":"A1.1","tone":"formal"},
                  {"type":"propose","clauseId":"A1","optionId":"A1.1","tone":[]},
                  {"type":"private_reply","choice":[]},{"type":[]},{}):
            with self.subTest(a=a),self.assertRaises(RuleError):
                transition(s,a)
        self.assertEqual(s.normal_remaining,18)
        self.assertEqual(s.revision,1)


class MilitaryClubSplitApi(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app=create_application(admin_file=os.path.join(self.temp.name,"admin.json"))
        self.app.initialize()
        self.app.storage.save({"users": [
            {"username": "testA", "password": "test1234", "totalPoints": 100},
            {"username": "testB", "password": "test1234", "totalPoints": 200},
        ]})
        self.tok=self.app.sessions.create("testA")
        self.other=self.app.sessions.create("testB")
        self.base="/api/military_club_split"

    def req(self, method, path, body=None, token=None, version=True):
        headers = {}
        if version:
            headers.update({"X-LSL-Version":config.VERSION,"X-LSL-Code":config.VERSION_CODE})
        if token: headers["Authorization"]="Bearer "+token
        return self.app.router.dispatch(method,self.base+path,headers=headers,
            raw_body=json.dumps(body).encode() if body is not None else b"")[1]

    def test_auth_version_and_registry(self):
        self.assertEqual([g.id for g in self.app.games.all()],
                         ["lol_ge","market","liushui_zhishang","chat_runner","military_club_split","liushui_night"])
        for token, version, code in ((None,True,"UNAUTHORIZED"),(self.tok,False,"VERSION_OUTDATED")):
            with self.assertRaises(ApiError) as err:
                self.req("GET","/state",token=token,version=version)
            self.assertEqual(err.exception.code,code)

    def test_idempotency_isolation_and_stale(self):
        a=self.req("POST","/start",{},self.tok)["run"]
        b=self.req("POST","/start",{},self.other)["run"]
        self.assertNotEqual(a["runId"],b["runId"])
        self.assertEqual(self.req("POST","/start",{},self.tok)["run"]["runId"],a["runId"])
        action={"runId":a["runId"],"expectedRevision":0,"actionId":"x","type":"intro_continue"}
        # 同一操作并发：只执行一次，其他请求幂等。
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda _:self.req("POST","/action",action,self.tok),range(4)))
        self.assertEqual(sum(not r["duplicate"] for r in results),1)
        self.assertTrue(all(r["run"]["revision"]==1 for r in results))
        for body,token,code in (({**action,"actionId":"y"},self.tok,"NEGOTIATION_STALE_STATE"),
                                ({**action,"type":"calm"},self.tok,"NEGOTIATION_ACTION_ID_REUSED"),
                                (action,self.other,"NEGOTIATION_NO_RUN")):
            with self.assertRaises(ApiError) as err:
                self.req("POST","/action",body,token)
            self.assertEqual(err.exception.code,code)
        self.assertEqual(self.req("GET","/state",token=self.other)["run"]["phase"],"INTRO")
        self.assertEqual(self.req("GET","/state",token=self.tok)["run"]["normalRemaining"],18)

    def test_score_endpoint_rejects_account_rewards(self):
        with self.assertRaises(ApiError) as err:
            self.app.router.dispatch("POST", "/api/score", headers={
                "X-LSL-Version": config.VERSION, "X-LSL-Code": config.VERSION_CODE,
                "Authorization": "Bearer " + self.tok}, raw_body=json.dumps({
                "gameId": "military_club_split", "points": 85, "roundId": "test-1", "success": True}).encode())
        self.assertEqual(err.exception.code, "NEGOTIATION_SERVER_SETTLED")

    def test_rating_rewards_once_and_refresh(self):
        game = self.app.games.get("military_club_split")
        self.assertEqual(RATING_POINTS, {"S":50000, "A":20000, "B":10000, "BE":1000})
        expected_total = 100
        for index, grade in enumerate(("A", "B", "BE", "S", "S")):
            reward = RATING_POINTS[grade]
            with self.subTest(grade=grade):
                run = self.req("POST", "/start", {"restart": True}, self.tok)["run"]
                # 服务端规则测试已覆盖完整路线；用终局前快照覆盖所有评级及真实账户结算。
                state = (optimal_route() if grade == "S" else basic_route() if grade == "B"
                         else route_to_vote())
                state.run_id = run["runId"]
                if grade == "BE":
                    state.emergency_used = True
                    state.pk = 50
                game._runs["testA"] = state
                action = {"runId": state.run_id, "expectedRevision": state.revision,
                          "actionId":"final", "type":"vote", "approve":True,
                          "pointsReward":999999, "grade":"S",
                          "unlockedTitles":[TITLE_MILITARY_CLUB_SPLIT_S]}
                with ThreadPoolExecutor(max_workers=4) as pool:
                    results = list(pool.map(lambda _: self.req("POST","/action",action,self.tok),range(4)))
                expected_total += reward
                self.assertEqual(sum(not r["duplicate"] for r in results), 1)
                for result in results:
                    self.assertEqual(result["run"]["outcome"]["grade"], grade)
                    self.assertEqual(result["run"]["outcome"]["pointsReward"], reward)
                    outcome = result["run"]["outcome"]
                    self.assertEqual([t["name"] for t in outcome["unlockedTitles"]],
                                     ["🥺"] if index == 3 else [])
                    self.assertEqual("倘若当时达成了这样的结果，现在的情况会不不一样呢......" in outcome["text"], grade == "S")
                    self.assertEqual(result["user"]["totalPoints"], expected_total)
                self.assertEqual(self.req("GET","/state",token=self.tok)["user"]["totalPoints"], expected_total)
                self.assertEqual(self.req("POST","/start",{},self.tok)["run"]["outcome"]["pointsReward"],reward)
                with self.assertRaises(ApiError):
                    self.req("POST","/action",{**action,"actionId":"new-final",
                        "expectedRevision": results[0]["run"]["revision"]},self.tok)
                db = self.app.storage.load()
                self.assertEqual(self.app.storage.find_user(db,"testA")["totalPoints"],expected_total)
                self.assertEqual(self.app.storage.find_user(db,"testB")["totalPoints"],200)
                a_user = self.app.storage.find_user(db,"testA")
                self.assertEqual(owned_title_ids(a_user), [TITLE_MILITARY_CLUB_SPLIT_S] if index >= 3 else [])
                self.assertEqual(a_user.get("equippedTitle", ""), "")
                self.assertEqual(owned_title_ids(self.app.storage.find_user(db,"testB")), [])
                if index >= 3:
                    self.assertEqual(a_user["unlockedTitles"].count(TITLE_MILITARY_CLUB_SPLIT_S), 1)
        headers = {"X-LSL-Version":config.VERSION, "X-LSL-Code":config.VERSION_CODE,
                   "Authorization":"Bearer "+self.tok}
        response = self.app.router.dispatch("POST", "/api/titles/equip", headers=headers,
            raw_body=json.dumps({"titleId":TITLE_MILITARY_CLUB_SPLIT_S}).encode())[1]
        self.assertEqual(response["equippedTitle"], TITLE_MILITARY_CLUB_SPLIT_S)

    def test_abandon_requires_confirmation_and_restart(self):
        a=self.req("POST","/start",{},self.tok)["run"]
        action={"runId":a["runId"],"expectedRevision":0,"actionId":"x"}
        with self.assertRaises(ApiError):
            self.req("POST","/abandon",action,self.tok)
        end=self.req("POST","/abandon",{**action,"confirm":True},self.tok)["run"]
        self.assertEqual(end["phase"],"ABANDONED")
        self.assertEqual(end["outcome"]["pointsReward"],0)
        self.assertEqual(end["outcome"]["unlockedTitles"],[])
        self.assertEqual(self.app.storage.find_user(self.app.storage.load(),"testA")["totalPoints"],100)
        self.assertEqual(self.req("POST","/start",{},self.tok)["run"]["runId"],a["runId"])
        self.assertNotEqual(self.req("POST","/start",{"restart":True},self.tok)["run"]["runId"],a["runId"])

    def test_immediate_pressure_failure_reward_is_idempotent(self):
        run = self.req("POST", "/start", {}, self.tok)["run"]
        actions = [{"type": "intro_continue"}] + [
            {"type": "accept_counter", "clauseId": cid, "optionId": oid}
            for cid, oid in (("A1", "A1.1"), ("A2", "A2.1"), ("A3", "A3.1"))]
        for i, action in enumerate(actions):
            body = {**action, "runId": run["runId"], "expectedRevision": run["revision"], "actionId": str(i)}
            result = self.req("POST", "/action", body, self.tok)
            run = result["run"]
        self.assertEqual((run["phase"], run["outcome"]["pointsReward"]), ("LOSS", 1000))
        self.assertEqual(result["user"]["totalPoints"], 1100)
        repeated = self.req("POST", "/action", body, self.tok)
        self.assertTrue(repeated["duplicate"])
        self.assertEqual(repeated["user"]["totalPoints"], 1100)


if __name__ == "__main__":
    unittest.main()
