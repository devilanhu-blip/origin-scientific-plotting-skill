"""SIMULATED left/right, reversed columns, partial evidence and explicit withdrawal."""
from pathlib import Path
import sys
from copy import deepcopy
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import draft_store
from studio.drafts import draft
from studio.review import prefill
from studio.selection import ChoiceError,Studio
from studio.workbook_demo import _workbook
from test_p181_choices import sensor
from test_p9_dual import Offline
from test_p14_partition import write


class Partial(Offline):
    def setUp(self):
        super().setUp()
        self.q,self.table=sensor("入口","出口")
        self.q["requirements"]=dict(errors="dual",origin="user")
        self.path=self.folder/"SIMULATED_sensors.csv"
        write(self.path,self.table[0],self.table[1:])
        self.s=Studio(self.path,runs=self.runs)

    def test_two_slots_only_one_complete(self):
        left,right=self.q["error_columns"]
        for fields,missing in ((None,[0,1]),([left],[1]),([{},right],[0]),([left,{}],[1]),
                ([dict(header=left["header"]),dict(header=right["header"])],[0,1])):
            q=deepcopy(self.q)
            if fields is None:q.pop("error_columns")
            else:q["error_columns"]=fields
            s=self.s
            old=s.offer(s.session_id,self.q)
            z=draft(s,q)
            self.assertEqual([i for i,t in enumerate(z["error_tasks"]) if t["missing"]],missing)
            self.assertFalse(s.current)
            self.assertFalse(z["plan_id"])
            with self.assertRaises(ChoiceError):s.confirm(old["token"],old["plan_id"],"plan")
            self.denied(self.path,q)
            saved=draft_store.save(s,s.session_id,q)
            self.assertEqual(saved["error_mode"],"pending")
            again=draft_store.restore(s,self.runs,saved["draft_id"],session=s.session_id)
            self.assertEqual(again["choice"],z["choice"])
            self.assertEqual(again["missing"],z["missing"])
        one=dict(self.q,error_columns=[left,dict(header=right["header"])])
        z=draft(self.s,one)
        self.assertEqual(z["missing"],["error_columns[1].source","error_columns[1].definition"])
        self.assertEqual(z["choice"]["error_columns"][0],left)
        self.assertEqual(z["error_tasks"][1]["column"],2)
        self.assertTrue(self.cli(self.path,self.q)["plan"])

    def test_known_conflict_never_suppressed_by_partial(self):
        for item in ({"header":"出口半宽 [mV]"},{"header":"未知列"},{"header":"入口半宽 [mV]","unit":"V"},
                     {"header":"入口半宽 [mV]","source":"来自出口探头"},
                     {"header":"入口半宽 [mV]","definition":"相对误差"},{"header":"时间 [s]"},{"token":"bad"}):
            q=dict(self.q,error_columns=[item,{}])
            with self.assertRaises(ChoiceError):draft(self.s,q)
            with self.assertRaises(ChoiceError):draft_store.save(self.s,self.s.session_id,q)
            self.assertIsNone(self.s.current)

    def test_paired_suggestion_uses_source_columns_not_position(self):
        raw,areas=_workbook([("测量",self.table,set(),"SIMULATED")])
        p=self.path.with_suffix(".xlsx")
        p.write_bytes(raw)
        for path in (self.path,p):
            s=Studio(path,runs=self.runs)
            if path==p:s.select_range(s.session_id,"测量",areas["测量"])
            for reverse in (False,True):
                ys=self.q["y"][::-1] if reverse else self.q["y"]
                z=draft(s,dict(y=ys,requirements={"errors":"dual"}))
                advice,=z["suggestions"]["dual_widths"]
                self.assertEqual(set(advice["error_columns"][0]),{"header"})
                self.assertEqual(advice["y"],ys)
                pairs=advice["pairs"][::-1] if reverse else advice["pairs"]
                self.assertEqual([(v["y_column"],v["column"]) for v in pairs],[(3,5),(4,2)])
                self.assertEqual([r["h_text"] for r in pairs[0]["rows"]],[".05",".04","0"])
                if path==p:
                    self.assertEqual((pairs[0]["header_cell"],pairs[0]["y_header_cell"]),("G4","E4"))
                    self.assertEqual(pairs[1]["rows"][0]["h_cell"],"D5")
                self.assertFalse(s.current)
                self.assertTrue(all(not v for v in z["choice"]["error_columns"]))

    def test_known_parent_even_when_half_width_not_selected(self):
        for i in (0,1):
            for field in ("source","definition"):
                q=deepcopy(self.q)
                q["error_columns"]=[{},{}]
                q["error_columns"][i][field]=self.q["error_columns"][1-i][field]
                with self.assertRaises(ChoiceError) as e:draft(self.s,q)
                self.assertEqual(e.exception.diagnostics[0]["field"],f"error_columns[{i}].{field}")
                with self.assertRaises(ChoiceError):draft_store.save(self.s,self.s.session_id,q)
                q["error_columns"][i][field]=self.q["error_columns"][i][field]
                z=draft(self.s,q)
                self.assertIn(f"error_columns[{i}].header",z["missing"])
                self.assertNotIn("header",z["choice"]["error_columns"][i])
        self.assertFalse(self.s.current)

    def test_explicit_scatter_only(self):
        q=deepcopy(self.q)
        q.pop("error_columns")
        self.assertFalse(self.cli(self.path,q)["plan"])
        q["requirements"]=dict(errors="none",previous=q["requirements"],origin="user")
        seed=prefill(self.s,q)
        self.assertFalse(seed["requirement_check"]["differences"])
        view=self.s.preview(self.s.session_id,q)
        self.assertNotIn("error_rows",view)
        self.assertNotIn("errors",view)
        self.assertNotIn("token",view)
        self.assertEqual(len(view["rows"]),3)

    def test_unrelated_requirements_cannot_cancel_partial_errors(self):
        for goal in (None,dict(black=True,origin="user"),dict(opju=True,origin="agent"),
                     dict(page="85mm",formats=["pdf"],origin="user"),dict(errors="dual",origin="user")):
            for restore in (False,True):
                complete=dict(self.q,preset="mono",page="85mm",formats=["pdf"])
                if goal:complete["requirements"]=goal
                else:complete.pop("requirements")
                q=deepcopy(complete)
                q["error_columns"][1]={"header":q["error_columns"][1]["header"]}
                plain={k:v for k,v in complete.items() if k!="error_columns"}
                for operation in ("complete","withdraw"):
                    s=Studio(self.path,runs=self.runs)
                    if restore:
                        card=draft_store.save(s,s.session_id,q)
                        z=draft_store.restore(s,self.runs,card["draft_id"],session=s.session_id)
                    else:
                        z=draft(s,q)
                    self.assertEqual(z["missing"],["error_columns[1].source","error_columns[1].definition"])
                    anchor=goal or {"errors":"dual"}
                    self.assertEqual(s.requirement_anchor(),anchor)
                    self.assertTrue(s.pending_widths())
                    self.assertEqual(s.current_requirements(),anchor)
                    s.current_requirements().clear()
                    self.assertEqual(s.current_requirements(),anchor)
                    self.assertRaises(ChoiceError,s.offer,s.session_id,plain)
                    changed=dict(origin="user",previous=anchor,page="85mm",black=True,formats=["pdf"])
                    self.assertRaises(ChoiceError,s.offer,s.session_id,dict(plain,requirements=changed))
                    if not goal or "errors" not in goal:
                        self.assertRaises(ChoiceError,s.preview,s.session_id,plain)
                        self.assertRaises(ChoiceError,draft_store.save,s,s.session_id,plain)
                        self.assertRaises(ChoiceError,draft,s,plain)
                        self.assertRaises(ChoiceError,draft_store.save,s,s.session_id,
                                          dict(plain,requirements=dict(origin="user",previous=anchor)))
                    self.assertIsNone(s.current)
                    if operation=="complete":
                        offered=s.offer(s.session_id,complete)
                        self.assertEqual(offered["plan_id"],self.cli(self.path,complete)["plan"]["plan_id"])
                        self.assertEqual(len(offered["error_bindings"]),2)
                    else:
                        withdrawal=dict(goal or {},errors="none",origin="user",previous=anchor)
                        offered=s.offer(s.session_id,dict(plain,requirements=withdrawal))
                        self.assertNotIn("error_bindings",offered)
                        self.assertEqual(offered["requirements"],withdrawal)
                        self.assertEqual(s.current_requirements(),withdrawal)
                        s.current_requirements()["previous"].clear()
                        self.assertEqual(s.current_requirements()["previous"],anchor)
                    self.assertFalse(s.pending_widths())
                    s.load(self.path)
                    self.assertIsNone(s.current_requirements())
                    self.assertFalse(s.pending_widths())

    def test_declared_owner_in_qualified_source(self):
        q,table=sensor("北池","南池")
        write(self.path,table[0],table[1:])
        s=Studio(self.path,runs=self.runs)
        for index in (0,1):
            mine,other=q["labels"][index],q["labels"][1-index]
            for pattern in ("只用于{}的绝对半宽","该半宽仅适用于{}电压。","{}模拟仪器逐点记录",
                            "仪器给定{}半宽","本组读数来自{}。","该偏移量对应于{}的读数"):
                for owner in (mine,other):
                    request=deepcopy(q)
                    request["error_columns"][index]["source"]=pattern.format(owner)
                    result=self.cli(self.path,request)
                    self.assertEqual(bool(result["plan"]),owner==mine)
                    for header in (False,True):
                        item=request["error_columns"][index]
                        fields=[{},{}]
                        fields[index]={"source":item["source"]}
                        if header:
                            fields[index]["header"]=item["header"]
                        pending=dict(request,error_columns=fields)
                        if owner==mine:
                            self.assertTrue(draft(s,pending)["missing"])
                        else:
                            with self.assertRaises(ChoiceError) as caught:
                                draft_store.save(s,s.session_id,pending)
                            self.assertEqual(caught.exception.diagnostics[0]["field"],f"error_columns[{index}].source")
                        self.assertIsNone(s.current)
            for neutral in ("模拟仪器逐行记录",f"不适用于{other}电压，由本组仪器提供",
                            f"并非来自{other}，本次只用于{mine}的绝对半宽",f"仪器给定{other}新装置校验后的读数"):
                request=deepcopy(q)
                request["error_columns"][index]["source"]=neutral
                self.assertTrue(self.cli(self.path,request)["plan"])
