"""SIMULATED user intent, final-only confirmation, comparison and version replay."""
from pathlib import Path
import json
import sys
from copy import deepcopy
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio.agent_entry import prepare,revise_plan
from studio.selection import Studio,ChoiceError,revalidate
from studio.drafts import draft
from studio.review import prefill
from studio.history import inspect_run,relink
from studio.look_transfer import propose,apply
from studio.versions import resume
from studio import draft_store
from test_p9_dual import Offline,Q,DUAL
from test_p8_versions import publish,read
from test_p81_offline import fixture
from test_p12_refresh import keys,table,Q as LARGE
from test_p18_optical import Q as OPTICAL,P as TABLE

GOAL=dict(structure="shared",series=2,kind="scatter",errors="dual",connect=False,black=True,
          page="85mm",formats=["pdf"],opju=True,origin="agent",next_edition="talk")
PAPER=dict(Q,preset="mono",page="85mm",formats=["pdf"],requirements=GOAL)
TALK_GOAL=dict(black=False,origin="user",page="16:9",formats=["png"],opju=True,errors="dual",previous=GOAL)
TALK=dict(Q,preset="talk",page="16:9",formats=["png"],requirements=TALK_GOAL)
PURPLE=dict(style_overrides={"y1":{"color":"#784BB7"}})


class Requirements(Offline):
    def test_choice_identity_and_preview(self):
        plan=self.cli(DUAL,PAPER)["plan"]
        plain={k:v for k,v in PAPER.items() if k!="requirements"}
        old=self.cli(DUAL,plain)["plan"]
        self.assertEqual(plan["digests"],old["digests"])
        self.assertNotEqual(plan["plan_id"],old["plan_id"])
        self.assertNotIn("requirements",old)
        self.assertEqual(plan["requirements"],GOAL)
        self.assertIsNotNone(self.cli(DUAL,dict(plain,**PURPLE))["plan"])
        with_goal=dict(PAPER,**PURPLE)
        self.denied(DUAL,with_goal)
        s=Studio(DUAL,runs=self.runs)
        seed=prefill(s,PAPER)
        self.assertEqual(seed["requirements"],s.requirement_anchor())
        seed["requirements"]["black"]=False
        old=s.offer(s.session_id,PAPER)
        view=s.preview(s.session_id,with_goal)
        self.assertNotIn("token",view)
        self.assertFalse(s.current)
        self.assertEqual(view["requirement_check"]["differences"][0]["slots"],["y1"])
        self.assertTrue(view["requirement_check"]["pending_native"])
        self.assertEqual(keys(view),keys(old))
        self.assertRaises(ChoiceError,s.confirm,old["token"],old["plan_id"],"plan")
        self.assertRaises(ChoiceError,s.offer,s.session_id,plain)
        self.assertRaises(ChoiceError,s.offer,s.session_id,dict(PAPER,requirements={"origin":"user","previous":{"black":False}}))
        s.offer(s.session_id,TALK)
        latest={k:v for k,v in TALK_GOAL.items() if k!="previous"}
        self.assertEqual(s.requirement_anchor(),latest)
        self.assertRaises(ChoiceError,s.offer,s.session_id,PAPER)
        back=dict(PAPER,requirements=dict(GOAL,origin="user",previous=latest))
        s.offer(s.session_id,back)
        self.assertEqual(s.requirement_anchor(),dict(GOAL,origin="user"))

    def test_most_recent_offer_is_the_anchor_across_handoffs(self):
        latest={k:v for k,v in TALK_GOAL.items() if k!="previous"}
        back=dict(PAPER,requirements=dict(GOAL,origin="user",previous=latest))
        for entry in ("manual","prefill","draft","restored"):
            for saved in (False,True):
                with self.subTest(entry=entry,confirmed=saved):
                    s=Studio(DUAL,runs=self.runs)
                    if entry=="prefill":
                        prefill(s,PAPER)
                    if entry=="draft":
                        draft(s,PAPER)
                    if entry=="restored":
                        card=draft_store.save(s,s.session_id,PAPER)
                        draft_store.restore(s,self.runs,card["draft_id"],session=s.session_id)
                    a=s.offer(s.session_id,PAPER)
                    self.assertNotIn("token",s.preview(s.session_id,TALK))
                    self.assertEqual(s.requirement_anchor(),GOAL)
                    self.assertRaises(ChoiceError,s.offer,s.session_id,dict(TALK,preset="mono"))
                    self.assertEqual(s.requirement_anchor(),GOAL)
                    b=s.offer(s.session_id,TALK)
                    self.assertNotEqual(a["token"],b["token"])
                    if saved:
                        folder=s.confirm(b["token"],b["plan_id"],"plan")
                        self.assertEqual(read(folder/"plan.json")["requirements"],TALK_GOAL)
                    self.assertEqual(s.requirement_anchor(),latest)
                    self.assertRaises(ChoiceError,s.offer,s.session_id,PAPER)
                    self.assertRaises(ChoiceError,s.confirm,b["token"],b["plan_id"],"plan")
                    self.assertEqual(s.offer(s.session_id,TALK)["plan_id"],b["plan_id"])
                    self.assertNotIn("token",s.preview(s.session_id,back))
                    self.assertEqual(s.requirement_anchor(),latest)
                    new=s.offer(s.session_id,back)
                    self.assertEqual(new["requirements"]["previous"],latest)
                    self.assertEqual(s.requirement_anchor(),dict(GOAL,origin="user"))

    def test_unsupported_intent_has_no_token(self):
        for goals in (None,{},{"series":True},{"black":1},{"connect":"false"},{"format":"pdf"},
                      {"formats":["png","png"]},{"unknown":"value"},{"opju":"yes"},{"token":"bad"},
                      {"next_edition":"plot"},{"previous":{"token":"bad"},"origin":"user"},
                      {"kind":"line","previous":{"previous":{"series":1}}}):
            self.denied(DUAL,dict(Q,requirements=goals))
        for mismatch in ({"black":False},{"series":4},{"errors":"none"},{"kind":"linesymbol"},
                         {"connect":True},{"formats":["png"]},{"page":"16:9"},{"structure":"partitioned"}):
            q=dict(PAPER,requirements=mismatch)
            self.denied(DUAL,q)
            s=Studio(DUAL,runs=self.runs)
            self.assertFalse(s.preview(s.session_id,q)["requirement_check"]["matched"])
            self.assertIn("requirements."+next(iter(mismatch)),draft(s,q)["missing"])
            self.assertIsNone(s.current)

    def test_agent_initial_proposal_cannot_withdraw_a_goal(self):
        s=Studio(DUAL,runs=self.runs)
        prefill(s,PAPER)
        first=s.offer(s.session_id,PAPER)
        for origin in ("agent","gallery",None):
            altered=deepcopy(TALK_GOAL)
            if origin:
                altered["origin"]=origin
            else:
                del altered["origin"]
            z=dict(TALK,requirements=altered)
            self.assertRaises(ChoiceError,s.offer,s.session_id,z)
            self.assertRaises(ChoiceError,s.confirm,first["token"],first["plan_id"],"plan")
            self.assertIsNone(self.cli(DUAL,z)["plan"])
            self.assertFalse(revise_plan(self.cli(DUAL,PAPER)["plan"],dict(requirements=altered,
                             page="16:9",formats=["png"],preset="talk"))["plan"])
        self.assertEqual(s.requirement_anchor(),GOAL)
        self.assertTrue(s.offer(s.session_id,TALK)["requirement_check"]["matched"])

    def test_history_second_edition_and_editing(self):
        s=Studio(DUAL,runs=self.runs,allow_native=True)
        first=publish(s,PAPER)
        before={f.name:f.read_bytes() for f in first.iterdir() if f.is_file()}
        self.assertTrue(inspect_run(s.runs,first.name,details=True)["requirement_check"]["pending_native"])
        self.assertEqual(resume(s,first.name)["requirements"],GOAL)
        self.assertFalse(s.current)
        self.assertEqual(s.requirement_anchor(),GOAL)
        plan=read(first/"plan.json")
        self.assertIsNone(revise_plan(plan,dict(preset="talk"),runs=s.runs)["plan"])
        self.assertEqual(revise_plan(plan,{k:TALK[k] for k in ("requirements","preset","page","formats")},runs=s.runs)["plan"],
                         prepare(DUAL,TALK,runs=s.runs)["plan"])
        trial=s.offer(s.session_id,TALK)
        s.cancel()
        self.assertRaises(ChoiceError,s.confirm,trial["token"],trial["plan_id"],"plan")
        second=fixture(s,TALK)  # SIMULATED presentation-page placeholders only
        self.assertNotEqual(second,first)
        checked=revalidate(second,runs=s.runs)
        self.assertEqual(checked["requirements"],TALK_GOAL)
        self.assertEqual(keys(checked),keys(plan))
        self.assertFalse(inspect_run(s.runs,second.name,details=True)["requirement_check"]["pending_native"])
        self.assertEqual(resume(s,second.name)["requirements"],TALK_GOAL)
        self.assertNotIn("previous",s.requirement_anchor())
        target=self.folder/"SIMULATED_copy.csv"
        target.write_bytes(DUAL.read_bytes())
        other=Studio(target,runs=s.runs)
        self.assertEqual(relink(other,s.runs,first.name)["requirements"],GOAL)
        self.assertTrue(other.requirement_anchor()["black"])
        self.assertIsNone(other.current)
        self.assertEqual(before,{f.name:f.read_bytes() for f in first.iterdir() if f.is_file()})

    def test_conditional_confirmation_and_withdrawal(self):
        s=Studio(DUAL,runs=self.runs)
        q=dict(Q,requirements={"errors":"dual","origin":"user"})
        q["error_columns"]=[q["error_columns"][0],{}]
        proposal=draft(s,q)
        self.assertTrue(proposal["missing"])
        saved=draft_store.save(s,s.session_id,q)
        draft_store.restore(s,s.runs,saved["draft_id"],session=s.session_id)
        plain={k:v for k,v in Q.items() if k!="error_columns"}
        self.assertRaises(ChoiceError,s.offer,s.session_id,plain)
        incomplete=dict(origin="user",previous=s.requirement_anchor())
        self.assertRaises(ChoiceError,s.offer,s.session_id,dict(plain,requirements=incomplete))
        release=dict(incomplete,errors="none")
        choice=dict(plain,requirements=release)
        p=s.offer(s.session_id,choice)
        self.assertFalse(p.get("error_rows"))
        self.assertTrue(p["requirement_check"]["matched"])
        self.assertEqual(p["requirements"],release)
        original=draft_store.restore(s,s.runs,saved["draft_id"],session=s.session_id)
        self.assertEqual(original["missing"],proposal["missing"])
        self.assertIsNone(s.current)

    def test_effective_fit_line_and_borrowed_pens(self):
        s=Studio(TABLE,runs=self.runs)
        q=dict(OPTICAL,preset="mono",requirements={"black":True})
        view=s.preview(s.session_id,dict(q,style_overrides={"fit_line":{"color":"#784BB7"}}))
        self.assertEqual(view["requirement_check"]["differences"][0]["slots"],["fit_line"])
        s=Studio(DUAL,runs=self.runs)
        old=publish(s,dict(Q,preset="clean"))
        result=s.offer(s.session_id,PAPER)
        kwargs=dict(published_sha256=inspect_run(s.runs,old.name)["published_sha256"],
                    session=s.session_id,choice=PAPER,known=keys(result))
        candidate=propose(s,s.runs,old.name,**kwargs)
        self.assertIsNone(s.current)
        self.assertRaises(ChoiceError,apply,s,s.runs,old.name,order=candidate["mapping"],**kwargs)
        self.assertIsNone(s.current)

    def test_cached_offer_matches_complete_and_refuses_color(self):
        p=self.folder/"SIMULATED_large.csv"
        table(p,2401)
        s=Studio(p,runs=self.runs)
        q=dict(LARGE,preset="mono",requirements=dict(black=True,opju=True))
        a=s.offer(s.session_id,q)
        trial=s.refresh_look(s.session_id,dict(q,preset="talk"),keys(a),preview=True)
        self.assertTrue(trial["reuse_rows"])
        self.assertFalse(trial["requirement_check"]["matched"])
        self.assertIsNone(s.current)
        self.assertRaises(ChoiceError,s.refresh_look,s.session_id,dict(q,preset="talk"),keys(a))
        b=s.refresh_look(s.session_id,dict(q,page="16:9"),keys(a))
        self.assertEqual(b["plan_id"],prepare(p,dict(q,page="16:9"))["plan"]["plan_id"])
        folder=s.confirm(b["token"],b["plan_id"],"plan")
        self.assertEqual(read(folder/"plan.json")["requirements"],q["requirements"])

    def test_rejected_comparison_and_fallback_have_distinct_effects(self):
        q=dict(LARGE,page="85mm",formats=["pdf"],preset="mono",
               requirements=dict(page="85mm",formats=["pdf"],black=True,origin="agent"))
        p=self.folder/"SIMULATED_threshold.csv"
        for n in (2400,2401):
            table(p,n)
            s=Studio(p,runs=self.runs)
            prefill(s,q)
            for change,code in ((dict(formats=["png"]),"PAGE_REQUIRES_PDF"),
                               (dict(style_overrides={"y2":{"color":"purple"}}),"STYLE_INVALID")):
                first=s.offer(s.session_id,q)
                before=s.current
                self.assertIsNone(s.refresh_look(s.session_id,q,keys(first)[::-1],preview=True))
                self.assertIs(s.current,before)
                valid=dict(q,style_overrides={"y2":{"symbol_size":9}})
                check=s.refresh_look(s.session_id,valid,keys(first),preview=True)
                if n==2400:
                    self.assertIsNone(check)
                    check=s.preview(s.session_id,valid)
                self.assertNotIn("token",check)
                self.assertIs(s.current,before)
                with self.assertRaises(ChoiceError) as caught:
                    changed=dict(q,**change)
                    if n==2400:
                        s.preview(s.session_id,changed)
                    else:
                        s.refresh_look(s.session_id,changed,keys(first),preview=True)
                self.assertEqual(caught.exception.diagnostics[0]["code"],code)
                self.assertIsNone(s.current)
                self.assertRaises(ChoiceError,s.confirm,first["token"],first["plan_id"],"plan")
        self.assertFalse(self.runs.exists())
