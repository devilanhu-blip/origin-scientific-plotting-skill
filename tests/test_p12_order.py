"""SIMULATED presentation order belongs to paint attributes, never row binding."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import agent_entry, selection
from studio.agent_entry import prepare,revise_plan
from studio.drafts import draft
from studio.review import prefill
from studio.selection import Studio,ChoiceError
from studio.versions import resume
from test_p8_versions import publish
from test_p9_dual import DUAL,Q as WIDTH
from test_p9_traces import TABLE,Q as GROUP
from test_p9_pairs import PATH,Q as PAIR
from test_p11_offline import Q as JOB,job_workbook,choice

CHANNELS=ROOT/"examples/SIMULATED_sensor_channels.csv"
Q=dict(x="时间 [s]",y=[f"通道 {c} [mV]" for c in "ABC"],
       labels=list("ABC"),data_kind="SIMULATED",y_quantity="电压")
LINE=dict(kind="linesymbol",connect=True,connect_reason="各组按原始采集次序逐点连接")


class PaintOrder(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(tmp.cleanup)
        self.directory=Path(tmp.name)
        self.runs=self.directory/"runs"

    def compile(self,p,q):
        r=prepare(p,q,runs=self.runs)
        self.assertEqual(r["status"],"PLAN_READY",r["diagnostics"])
        return r["plan"]

    def test_revision_keeps_order_and_only_deliberate_edits(self):
        order=[2,3,1]
        base=self.compile(CHANNELS,dict(Q,preset="mono"))
        changed=revise_plan(base,dict(style_order=order))["plan"]
        self.assertEqual([key for key in base["digests"] if changed["digests"][key]!=base["digests"][key]],["appearance"])
        self.assertNotIn("style_order",base["appearance"])
        edited=revise_plan(changed,dict(style_overrides={"y2":{"symbol_size":11}}))["plan"]
        talk=revise_plan(edited,dict(preset="talk"))["plan"]
        old=self.compile(CHANNELS,dict(Q,preset="talk"))
        self.assertEqual(talk["appearance"]["style_order"],order)
        for i,src in enumerate(order):
            pen=old["appearance"]["series"][src-1]
            want=dict(pen,id="y"+str(i+1))
            if i==1:
                want["symbol_size"]=11
            self.assertEqual(talk["appearance"]["series"][i],want)
        self.assertEqual(talk["appearance"]["style_overrides"],{"y2":{"symbol_size":11}})
        self.assertEqual(revise_plan(talk,dict(reset_style=True))["plan"],old)
        self.assertEqual(revise_plan(talk,dict(preset="talk"))["plan"],talk)
        self.assertIsNone(revise_plan(talk,dict(reset_style=True,style_order=order))["plan"])

    def test_pair_and_group_and_stages(self):
        stages=dict(data_kind="SIMULATED",x="温度 [K]",y="电压 [mV]",
                    segments=[dict(label="升",start=2,end=6),dict(label="降",start=7,end=11)])
        for path,req in ((PATH,PAIR),(TABLE,GROUP),(DUAL,WIDTH),
                         (ROOT/"examples/SIMULATED_half_width.csv",stages)):
            for kind in ("scatter","line","linesymbol"):
                q=dict(req,**({**LINE,"kind":kind} if kind!="scatter" else {}))
                before=self.compile(path,q)
                q.update(style_order=[2,1],style_overrides={("s1" if path.name.endswith("_half_width.csv") else "y1"):
                                                          {"color":"#792941"}})
                plan=self.compile(path,q)
                self.assertEqual(plan["data_analysis"],before["data_analysis"])
                self.assertEqual(plan["chart_semantics"],before["chart_semantics"])
                self.assertEqual(plan["delivery"],before["delivery"])
                a=plan["appearance"]
                for i,s in enumerate(a["series"]):
                    want=dict(before["appearance"]["series"][1-i],id=before["appearance"]["series"][i]["id"])
                    if not i:
                        want["color"]="#792941"
                        if path==DUAL:
                            want["error_color"]=want["color"]
                    self.assertEqual(s,want)
                for k in ("symbol","fill","symbol_size","color","line","line_width","error_color"):
                    if k in a:
                        self.assertEqual(a[k],a["series"][0][k])

    def test_invalid_permutations_and_collision(self):
        studio=Studio(CHANNELS,runs=self.runs)
        for order in ([],None,True,1,{},[1,1,3],[1,2],[1,2,4],[0,1,2],[False,1,2],[2,1.0,3],["1",2,3],[1,2,3,4]):
            with self.subTest(order=order):
                q=dict(Q,style_order=order)
                self.assertIsNone(prepare(CHANNELS,q)["plan"])
                with self.assertRaises(ChoiceError):
                    draft(studio,q)
                with self.assertRaises(ChoiceError):
                    prefill(studio,q)
                self.assertIsNone(studio.current)
        bad=dict(Q,style_order=[2,1,3],preset="mono",style_overrides={"y1":{"symbol":"circle","fill":"solid"}})
        self.assertEqual(prepare(CHANNELS,bad)["diagnostics"][0]["code"],"STYLE_COLLISION")

    def test_catalog_save_and_resume(self):
        studio=Studio(CHANNELS,runs=self.runs,allow_native=True)
        q=dict(Q,preset="mono",style_order=[2,3,1],style_overrides={"y2":{"color":"#792941"}})
        draft_seed=draft(studio,dict(q,purpose="paper"))
        self.assertEqual(draft_seed["choice"]["style_order"],q["style_order"])
        seed=prefill(studio,q)
        self.assertEqual(seed["style"]["style_order"],q["style_order"])
        old=studio.offer(studio.session_id,q)
        ref=studio.save_style(studio.session_id,old["plan_id"],"模拟映射")["ref"]
        stored=studio.read_style(ref)
        self.assertNotIn("style_order",stored)
        self.assertEqual(stored["slots"][1]["color"],"#792941")
        first=self.compile(CHANNELS,q)
        pinned=revise_plan(first,{"style_ref":ref},runs=self.runs)["plan"]
        self.assertNotIn("style_order",pinned["appearance"])
        self.assertEqual(first["appearance"]["series"],pinned["appearance"]["series"])
        request=dict(Q,style_ref=ref,style_order=[3,1,2],style_overrides={"y1":{"symbol_size":12}})
        folder=publish(studio,request)
        restored=resume(Studio(CHANNELS,runs=self.runs),folder.name)
        self.assertEqual(restored["style"]["style_order"],[3,1,2])
        self.assertEqual(restored["style"]["series"][0]["symbol_size"],12)
        self.assertEqual(restored["style"]["series"][2]["color"],"#792941")
        next_offer=studio.offer(studio.session_id,request)
        native=studio.confirm(next_offer["token"],next_offer["plan_id"],"native")
        with patch.object(selection,"RUNS",self.runs):
            self.assertEqual(selection.revalidate(native)["appearance"],restored["style"])
        with self.assertRaises(ChoiceError):
            studio.confirm(old["token"],old["plan_id"],"plan")

    def test_cli_and_two_pages(self):
        flags=["--x",Q["x"],"--y",*Q["y"],"--labels",*Q["labels"],"--y-quantity","电压","--data-kind","SIMULATED"]
        q=dict(Q,style_order=[2,1,3])
        for args in (["--style-order","2","1","3"],["--style-order","[2,1,3]"]):
            with redirect_stdout(io.StringIO()) as out:
                rc=agent_entry.main([*flags,*args,str(CHANNELS)])
            self.assertEqual(rc,0)
            self.assertEqual(json.loads(out.getvalue()),prepare(CHANNELS,q))
        sheet=self.directory/"SIMULATED_job.xlsx"
        sheet.write_bytes(job_workbook()[0])
        plan=self.compile(sheet,JOB)
        request=dict(JOB,style_order=[2,1])
        b=self.compile(sheet,request)
        self.assertEqual(plan["chart_semantics"],b["chart_semantics"])
        self.assertEqual(b["appearance"]["series"][0]["color"],plan["appearance"]["series"][1]["color"])
        self.assertEqual(revise_plan(b,dict(page="16:9"))["plan"]["appearance"],b["appearance"])
        studio=Studio(sheet,runs=self.runs)
        self.assertEqual(prefill(studio,request)["style"],b["appearance"])
        self.assertEqual(studio.preview(studio.session_id,choice(request))["style"],b["appearance"])


if __name__=="__main__":
    unittest.main()
