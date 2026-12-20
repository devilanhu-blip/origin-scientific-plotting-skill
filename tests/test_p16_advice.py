"""SIMULATED advisory-only previews and explicit application of one suggestion."""
import json
from pathlib import Path
import sys
import unittest
from copy import deepcopy

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio.drafts import draft,suggestions
from studio.selection import Studio,ChoiceError
from studio.agent_entry import prepare
from studio.review import prefill
from studio.workbook_demo import _workbook
from test_p9_dual import Offline
from test_p14_partition import write
from test_p16_phases import Q,RAW,H,ROWS,W


class Advice(Offline):
    def _checked(self,app,mode):
        initial=suggestions(app.source)
        entries=initial["structures"]
        self.assertEqual([i["mode"] for i in entries],[mode,"raw"])
        for purpose in ("daily","paper","print","talk"):
            seed=draft(app,{"purpose":purpose})
            self.assertEqual(entries,seed["suggestions"]["structures"])
            self.assertFalse({"x","y","labels","phases","partition","connect","kind","fit"}&seed["choice"].keys())
            self.assertFalse(seed["plan_id"])
        for item in entries:
            self.assertFalse(item["missing"] or item["truncated"])
            self.assertEqual(item["sha256"],app.source["sha256"])
            self.assertEqual(item["checked_rows"],app.source["row_count"])
            self.assertFalse({"connect","connect_reason","data_kind","kind","fit","token","action","plan_id",
                              "style_ref","preset","formats","page","error_column","replicates"}&item["choice"].keys())
            view=app.preview(app.session_id,dict(item["choice"],data_kind="SIMULATED"))
            self.assertEqual(view["kind"],"scatter")
            self.assertFalse(view["connect"])
            self.assertNotIn("token",view)
            self.assertIsNone(app.current)
            if "traces" in view:
                for track,trace in zip(item["tracks"],view["traces"],strict=True):
                    self.assertEqual(track["key"],trace["key"])
                    self.assertEqual(track["source_rows"],trace["source_rows"])
                    self.assertEqual(trace["edges"],[])
        self.assertFalse(self.runs.exists())
        return entries[0]

    def test_explicit_requests_and_wide_advice(self):
        a=Studio(W,runs=self.runs)
        best=self._checked(a,"phased")
        self.assertEqual(dict(best["choice"],data_kind="SIMULATED"),RAW)
        self.assertEqual([t["source_rows"] for t in best["tracks"]],[[2,3,4,5],[6,7,8,9]]*2)
        self.assertFalse(suggestions(a.source,Q)["structures"])
        self.assertFalse(suggestions(a.source,dict(y=Q["y"][::-1]))["structures"])
        self.assertFalse(suggestions(a.source,dict(x=Q["y"][0]))["structures"])
        seed=draft(a,Q)
        self.assertEqual(seed["choice"],Q)
        self.assertFalse(seed["missing"])
        self.assertIsNone(a.current)
        self.assertEqual(prefill(a,Q)["plan_id"],prepare(W,Q)["plan"]["plan_id"])
        best["choice"]["y"].reverse()
        self.assertEqual(suggestions(a.source)["structures"][0]["choice"]["y"],Q["y"])

    def test_sample_cycle_evidence_and_source_line_metadata(self):
        p=self.folder/"SIMULATED_laps.csv"
        h=["原记录行 · SIMULATED","样品","循环","时间 [s]","探头电压 [mV]","备注"]
        rows=[[i+70,s,v,t,i%2,"模拟\n跨行" if i==2 else ""] for i,(s,v,t) in enumerate(
              (("甲","01",0),("乙","01",0),("甲","01",1),("乙","01",1),
               ("甲","1",0),("甲","1",0),("乙","1",0),("乙","1",1),("乙","1",1)))]
        rows[-1][4]=rows[-2][4]
        write(p,h,rows)
        a=Studio(p,runs=self.runs)
        item=self._checked(a,"partitioned")
        self.assertEqual(item["choice"]["x"],h[3])
        self.assertEqual(item["choice"]["y"],h[4])
        self.assertEqual([t["source_rows"] for t in item["tracks"]],[[2,4],[3,6],[7,8],[9,10,11]])
        self.assertEqual([t["key"]["cycle"] for t in item["tracks"]],["01","01","1","1"])
        self.assertNotIn(h[0],[e["header"] for key in ("x","y") for e in suggestions(a.source)[key]])
        q=dict(item["choice"],data_kind="SIMULATED",kind="linesymbol",connect=True,connect_reason="按各样品每一圈内实际顺序连线")
        view=a.preview(a.session_id,q)
        self.assertEqual(view["traces"][-1]["edges"][-1],[10,11])
        self.assertEqual(view["rows"][-1][1:],view["rows"][-2][1:])

    def test_offset_cells_and_three_phases(self):
        path=self.folder/"SIMULATED_worksheet.xlsx"
        rows=deepcopy(ROWS)
        for n in (3,4):
            rows[n][2]="中间"
        blob,areas=_workbook([("测量",[H,*rows],{2,5},"SIMULATED")])
        path.write_bytes(blob)
        app=Studio(path,runs=self.runs)
        self.assertFalse(suggestions(app.source)["structures"])
        app.select_range(app.session_id,"测量",areas["测量"])
        best=self._checked(app,"phased")
        self.assertEqual(best["range_sha256"],app.source["range_sha256"])
        self.assertEqual(len(best["tracks"]),6)
        self.assertEqual(best["tracks"][-1]["y_cells"],["D10","D11","D12"])
        self.assertEqual(best["tracks"][0]["x_cells"],["F5","F6","F7"])

    def test_instrument_line_number_is_provenance_not_a_measurement(self):
        p=self.folder/"SIMULATED_instrument.csv"
        for name in ("原记录行 · SIMULATED","原记录行","源记录起始行","原始数据行","Source row","Original Line Number"):
            write(p,[*H,name],[[*row,n+7] for n,row in enumerate(ROWS)])
            app=Studio(p,runs=self.runs)
            hints=suggestions(app.source)
            self.assertNotIn(name,[v["header"] for role in ("x","y") for v in hints[role]])
            for entry in hints["groups"]+hints["structures"]:
                self.assertNotIn(name,json.dumps(entry["choice"],ensure_ascii=False))
            joint=hints["structures"][0]
            self.assertEqual(dict(joint["choice"],data_kind="SIMULATED"),RAW)
            self.assertFalse(app.current)

    def test_missing_conflicting_or_too_many_rows(self):
        path=self.folder/"SIMULATED_uncertain.csv"
        for header,missing in (("电流乙 [mA]","y_quantity"),("电压乙 [V]","y_unit"),("电压乙","y_unit"),
                               ("半宽乙 [mV]","y"),("通道 [mV]","y_quantity")):
            write(path,[H[0],header,*H[2:]],ROWS)
            app=Studio(path,runs=self.runs)
            s=suggestions(app.source)["structures"]
            self.assertIn(missing,s[0]["missing"])
            self.assertFalse(s[0]["choice"])
        rows=deepcopy(ROWS)
        rows[2][2]=""
        write(path,H,rows)
        s=suggestions(Studio(path,runs=self.runs).source)["structures"]
        self.assertEqual(s[0]["missing"],["phases.values"])
        self.assertEqual(s[1]["mode"],"raw")
        write(path,H,ROWS*530)
        info=suggestions(Studio(path,runs=self.runs).source)["structures"]
        self.assertTrue(info[0]["truncated"])
        self.assertTrue(info[0]["missing"])
        self.assertFalse(info[0]["choice"])
        self.assertLess(info[0]["checked_rows"],len(ROWS)*530)


if __name__=="__main__":
    unittest.main()
