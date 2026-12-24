"""回忆篇规则与真实 Router 集成测试（无网络、真实数据、随机源）。"""
import itertools
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from app import create_application, config
from app.errors import ApiError
from app.games.military_club_split import RATING_POINTS
from app.games.military_club_split_content import CLAUSES, OPTIONS, VALID_FINAL, HARD
from app.games.military_club_split_engine import (
    RunState, RuleError, new_run, transition, evaluate_kevin, vote_failures,
    public_snapshot, PACKAGE, TERMINAL,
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


class MilitaryClubSplitRules(unittest.TestCase):
    def test_config_and_initial_values(self):
        self.assertEqual(len(CLAUSES), 5)
        self.assertEqual(len(OPTIONS), 19)
        self.assertEqual([(o.cj, o.ck, o.pj, o.pk) for o in (OPTIONS["A3.1"], OPTIONS["A3.4"])],
                         [(4, 5, 25, -20), (-12, -10, -15, 30)])
        s = new_run()
        self.assertEqual((s.cj, s.ck, s.pj, s.pk, s.trust), (50, 50, 30, 35, 50))
        self.assertEqual((s.phase, s.normal_remaining, s.emergency_remaining), ("INTRO", 18, 3))
        s = play(s, "intro_continue")
        self.assertEqual((s.phase, s.active, s.normal_remaining), ("NEGOTIATING", "A1", 18))

    def test_two_complete_routes_and_no_early_voting(self):
        for tone, grade, score in (("formal", "A", 85), ("empathy", "S", 86)):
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
        with self.assertRaises(RuleError):
            play(p, "probe", clauseId="A1", optionId="A1.2")
        self.assertEqual(s.normal_remaining, before)
        h = propose(s, "A1.3", "hard")
        self.assertEqual(h.agreed, {})
        self.assertEqual(h.ck, s.ck-4)

    def test_private_reply_package_and_invalidation(self):
        s = play(new_run(), "intro_continue")
        with self.assertRaises(RuleError):
            propose(s, "A3.1","exchange",commitmentId=PACKAGE)
        s = propose(s, "A1.1")
        s = propose(s, "A2.2","empathy")
        self.assertEqual(s.pj,37)
        self.assertEqual(s.pk,39)
        with self.assertRaises(RuleError):
            propose(s, "A3.1","exchange",commitmentId=PACKAGE)
        s = play(s,"private_reply",choice="explain")
        with self.assertRaises(RuleError):
            play(s,"private_reply",choice="explain")
        a = propose(s,"A3.1","exchange",commitmentId=PACKAGE)
        self.assertEqual((a.pj,a.pk,a.agreed["A3"]), (62,13,"A3.1"))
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
        self.assertEqual(updated.ck,s.ck-4)
        self.assertEqual(updated.trust,s.trust-8)
        self.assertTrue(any("话术变为" in m["text"] for m in updated.log))
        s.pj=100
        s.permanent_cj=-46
        lost=play(s,"calm")
        self.assertEqual((lost.cj,lost.phase),(0,"LOSS"))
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
                         ["lol_ge","market","liushui_zhishang","chat_runner","military_club_split","slot_6"])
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
        self.assertEqual(RATING_POINTS, {"S":100000, "A":50000, "B":20000, "BE":5000})
        expected_total = 100
        for grade, reward in RATING_POINTS.items():
            with self.subTest(grade=grade):
                run = self.req("POST", "/start", {"restart": True}, self.tok)["run"]
                # 服务端规则测试已覆盖完整路线；用终局前快照覆盖所有评级及真实账户结算。
                state = route_to_vote("empathy" if grade == "S" else "formal")
                state.run_id = run["runId"]
                if grade == "B":
                    state.trust = 0
                    state.pj = 100
                    state.permanent_cj -= 30
                    state.permanent_ck -= 30
                if grade == "BE":
                    state.emergency_used = True
                    state.pk = 50
                game._runs["testA"] = state
                action = {"runId": state.run_id, "expectedRevision": state.revision,
                          "actionId":"final", "type":"vote", "approve":True,
                          "pointsReward":999999, "grade":"S"}
                with ThreadPoolExecutor(max_workers=4) as pool:
                    results = list(pool.map(lambda _: self.req("POST","/action",action,self.tok),range(4)))
                expected_total += reward
                self.assertEqual(sum(not r["duplicate"] for r in results), 1)
                for result in results:
                    self.assertEqual(result["run"]["outcome"]["grade"], grade)
                    self.assertEqual(result["run"]["outcome"]["pointsReward"], reward)
                    self.assertEqual(result["user"]["totalPoints"], expected_total)
                self.assertEqual(self.req("GET","/state",token=self.tok)["user"]["totalPoints"], expected_total)
                self.assertEqual(self.req("POST","/start",{},self.tok)["run"]["outcome"]["pointsReward"],reward)
                with self.assertRaises(ApiError):
                    self.req("POST","/action",{**action,"actionId":"new-final",
                        "expectedRevision": results[0]["run"]["revision"]},self.tok)
                db = self.app.storage.load()
                self.assertEqual(self.app.storage.find_user(db,"testA")["totalPoints"],expected_total)
                self.assertEqual(self.app.storage.find_user(db,"testB")["totalPoints"],200)

    def test_abandon_requires_confirmation_and_restart(self):
        a=self.req("POST","/start",{},self.tok)["run"]
        action={"runId":a["runId"],"expectedRevision":0,"actionId":"x"}
        with self.assertRaises(ApiError):
            self.req("POST","/abandon",action,self.tok)
        end=self.req("POST","/abandon",{**action,"confirm":True},self.tok)["run"]
        self.assertEqual(end["phase"],"ABANDONED")
        self.assertEqual(end["outcome"]["pointsReward"],0)
        self.assertEqual(self.app.storage.find_user(self.app.storage.load(),"testA")["totalPoints"],100)
        self.assertEqual(self.req("POST","/start",{},self.tok)["run"]["runId"],a["runId"])
        self.assertNotEqual(self.req("POST","/start",{"restart":True},self.tok)["run"]["runId"],a["runId"])


if __name__ == "__main__":
    unittest.main()
