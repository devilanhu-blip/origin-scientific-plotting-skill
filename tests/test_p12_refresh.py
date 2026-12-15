"""SIMULATED: fast repaint is restricted to a verified large CSV scatter."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import selection
from studio.selection import Studio,ChoiceError
from studio.agent_entry import prepare
from studio.quick_look import header
from test_p6a_offline import workbook,parts,REGION,BASE

T="时间 [s]"
HEADERS=["响应甲 [mV]","响应乙 [mV]","响应丙 [mV]"]
Q=dict(data_kind="SIMULATED",x=T,y=HEADERS,labels=["甲","乙","丙"],y_quantity="电压")
BASIC=dict(data_kind="SIMULATED",x=T,y=HEADERS[0])
HOT=dict(Q,preset="talk",style_order=[2,3,1],formats=["png"],page="16:9",
         style_overrides={"y2":{"symbol_size":10,"color":"#214A19"}})


def table(path,n):
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        f.write(",".join([T,*HEADERS,"半宽 [mV]","来源"])+"\r\n")
        for i in range(n):
            f.write(f"{i//2},{i%19},{(i+5)%23},{50 if i==1901 else i%17},0.02,{'A' if i%2 else 'B'}\r\n")


def keys(view):
    return [view["digests"][k] for k in ("data_analysis","chart_semantics")]


class Refresh(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.runs=self.folder/"runs"
        self.path=self.folder/"SIMULATED_scatter.csv"
        table(self.path,2401)
        self.app=Studio(self.path,runs=self.runs)
        self.app.allow_native=True  # Enables recording confirmation only. No native worker.

    def assert_view(self,view,plan):
        self.assertTrue(view["reuse_rows"])
        expected=self.app._display(plan)
        self.assertEqual(len(expected.pop("rows")),2401)
        self.assertEqual({k:v for k,v in view.items() if k not in ("reuse_rows","run","token","target")},expected)

    def test_same_result_and_confirmation(self):
        s=self.app
        for q,changed in ((BASIC,dict(BASIC,preset="mono",page="85mm",formats=["pdf"])),
                          (dict(Q,y=HEADERS[:2],labels=["甲","乙"]),dict(Q,y=HEADERS[:2],labels=["甲","乙"],style_order=[2,1])),
                          (Q,HOT)):
            first=s.offer(s.session_id,q)
            known=keys(first)
            full=prepare(self.path,changed)["plan"]
            original=s.current
            with patch.object(selection,"compile_checked",side_effect=AssertionError):
                trial=s.refresh_look(s.session_id,changed,known,preview=True)
                self.assertIs(s.current,original)
                self.assertFalse({"run","token","target","rows"} & set(trial))
                self.assert_view(trial,full)
                fresh=s.refresh_look(s.session_id,changed,known,preview=False)
                self.assert_view(fresh,full)
            self.assertNotEqual(first["token"],fresh["token"])
            self.assertNotEqual(first["run"],fresh["run"])
            self.assertEqual(s.current["plan"],header(full))
            with self.assertRaises(ChoiceError):
                s.confirm(first["token"],first["plan_id"],"plan")
            with patch.object(selection,"compile_checked",wraps=selection.compile_checked) as compiler:
                f=s.confirm(fresh["token"],fresh["plan_id"],"native")
                self.assertEqual(compiler.call_count,1)
                with patch.object(selection,"RUNS",self.runs):
                    self.assertEqual(selection.revalidate(f),full)
                self.assertEqual(compiler.call_count,2)
            self.assertEqual(json.loads((f/"plan.json").read_bytes()),full)
            self.assertIsNone(s.refresh_look(s.session_id,q,known,preview=True))
            self.assertIsNone(s.current)

    def test_return_values_are_detached(self):
        s=self.app
        source=deepcopy(Q)
        old=s.offer(s.session_id,source)
        known=keys(old)
        source["y"].reverse()
        old["rows"][0][1]=999
        old["ys"][0]["header"]="伪造"
        old["legend"][1]["label"]="伪造"
        old["digests"]["chart_semantics"]="0"*64
        old["style"]["series"].clear()
        s.current["plan"]["data_analysis"]["rows"][0]["x"]=999
        s.current["plan"]["chart_semantics"]["legend"][0]["label"]="旧值"
        s.cancel()
        first=s.refresh_look(s.session_id,HOT,known,preview=True)
        self.assertIsNone(s.current)
        first["ys"].clear()
        first["style"]["style_order"].reverse()
        second=s.refresh_look(s.session_id,HOT,known)
        self.assert_view(second,prepare(self.path,HOT)["plan"])
        second["style"]["series"][1].clear()
        second["x"]["quantity"]="错轴"
        f=s.confirm(second["token"],second["plan_id"],"plan")
        self.assertEqual(json.loads((f/"plan.json").read_bytes()),prepare(self.path,HOT)["plan"])

    def test_false_known_and_changed_science(self):
        s=self.app
        old=s.offer(s.session_id,Q)
        known=keys(old)
        for bad in (None,[],[known[0]],known[::-1],["0"*64,known[1]],tuple(known),[1,known[1]]):
            self.assertIsNone(s.refresh_look(s.session_id,HOT,bad,preview=True))
        changes=[dict(y=HEADERS[::-1],labels=Q["labels"][::-1]),dict(labels=["X","Y","Z"]),
                 dict(y_quantity="响应"),dict(y_unit="mV"),dict(data_kind="PROCESSED"),
                 dict(kind="line",connect=True,connect_reason="按采集次序连接"),dict(x=HEADERS[1]),
                 dict(fit="none"),dict(group_by="样品"),dict(error_column="半宽 [mV]"),
                 dict(style_order=[1,1,2]),dict(page="85mm",formats=["png"]),
                 dict(style_overrides={"y1":{"color":"#FFFFFF"}}),dict(style_ref={}),
                 dict(style_overrides={"y1":{"symbol_size":True}}),dict(style_ref="bad"),
                 dict(formats="png"),dict(token="bad")]
        for change in changes:
            with self.subTest(change=change):
                try: view=s.refresh_look(s.session_id,dict(Q,**change),known,preview=True)
                except ChoiceError: view=None
                self.assertIsNone(view)
                self.assertEqual(s.current["token"],old["token"])
        self.assertIsNone(s.refresh_look(s.session_id,HOT,known[::-1]))
        self.assertIsNone(s.current)
        self.assertFalse(self.runs.exists())

    def test_different_source_and_expiry(self):
        s=self.app
        old=s.offer(s.session_id,Q)
        known=keys(old)
        fresh=s.refresh_look(s.session_id,HOT,known)
        with patch.object(selection.time,"monotonic",return_value=s._look.until+1):
            self.assertIsNone(s.refresh_look(s.session_id,HOT,known))
        self.assertIsNone(s.current)
        with self.assertRaises(ChoiceError):
            s.confirm(fresh["token"],fresh["plan_id"],"plan")
        s.offer(s.session_id,Q)
        old_session=s.session_id
        same=self.folder/"SIMULATED_same.csv"
        same.write_bytes(self.path.read_bytes())
        s.load(same)
        self.assertIsNone(s.refresh_look(s.session_id,HOT,known))
        with self.assertRaises(ChoiceError):
            s.refresh_look(old_session,HOT,known)
        old=s.offer(s.session_id,Q)
        known=keys(old)
        same.write_bytes(same.read_bytes().replace(b"1901",b"1900")+b"\n")
        with self.assertRaises(ChoiceError):
            s.refresh_look(s.session_id,HOT,known)
        self.assertIsNone(s.current)
        self.assertFalse(self.runs.exists())

    def test_source_changed_after_hit_and_browser_guard(self):
        s=self.app
        s.load(self.path,browser_import=True)
        known=keys(s.preview(s.session_id,Q))
        hit=s.refresh_look(s.session_id,HOT,known)
        with self.assertRaises(ChoiceError):
            s.confirm(hit["token"],hit["plan_id"],"plan")
        known=keys(s.preview(s.session_id,Q))
        hit=s.refresh_look(s.session_id,HOT,known)
        self.path.write_bytes(self.path.read_bytes().replace(b",0.02,",b",0.05,"))
        with self.assertRaises(ChoiceError):
            s.confirm(hit["token"],hit["plan_id"],"plan",s.source["sha256"])
        self.assertIsNone(s.current)
        self.assertFalse(self.runs.exists())

    def test_pin_integrity_and_collisions(self):
        s=self.app
        known=keys(s.offer(s.session_id,Q))
        hit=s.refresh_look(s.session_id,HOT,known)
        with patch.object(selection,"compile_checked",wraps=selection.compile_checked) as compiler:
            ref=s.save_style(s.session_id,hit["plan_id"],"模拟大表")["ref"]
            self.assertEqual(compiler.call_count,1)
        pinned=dict(Q,style_ref=ref,style_order=[2,1,3])
        trial=s.refresh_look(s.session_id,pinned,known)
        self.assert_view(trial,prepare(self.path,pinned,runs=self.runs)["plan"])
        edition=next((self.runs/"styles").rglob("*.json"))
        edition.write_bytes(edition.read_bytes()+b" ")
        with self.assertRaises(ChoiceError):
            s.refresh_look(s.session_id,pinned,known)
        self.assertIsNone(s.current)
        with self.assertRaises(ChoiceError):
            s.confirm(trial["token"],trial["plan_id"],"plan")
        with self.assertRaises(ChoiceError):
            s.refresh_look(s.session_id,dict(Q,preset="mono",style_overrides={"y2":{"symbol":"circle","fill":"solid"}}),known)
        self.assertIsNone(s.current)

    def test_small_special_and_workbook_fallback(self):
        s=self.app
        for request in (dict(BASIC,error_column="半宽 [mV]",error_source="模拟仪器",error_definition="逐点对称绝对半宽"),
                        dict(BASIC,kind="line",connect=True,connect_reason="连续采集，依据原序"),
                        dict(BASIC,group_by="来源",group_values=["A","B"],labels=["A","B"]),
                        dict(BASIC,segments=[dict(start=2,end=30,label="一"),dict(start=31,end=2402,label="二")])):
            original=s.offer(s.session_id,request)
            self.assertIsNone(s.refresh_look(s.session_id,dict(request,preset="mono"),keys(original)))
        table(self.path,2400)
        s.load(self.path)
        known=keys(s.offer(s.session_id,Q))
        self.assertIsNone(s.refresh_look(s.session_id,HOT,known))
        book=self.folder/"SIMULATED_source.xlsx"
        book.write_bytes(workbook(parts()))
        s.load(book)
        s.select_range(s.session_id,**REGION)
        known=keys(s.offer(s.session_id,BASE))
        self.assertIsNone(s.refresh_look(s.session_id,BASE,known))


if __name__=="__main__":
    unittest.main()
