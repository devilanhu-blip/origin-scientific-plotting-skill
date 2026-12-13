"""SIMULATED dual absolute half-widths, entirely offline."""
from contextlib import redirect_stdout
from copy import deepcopy
import csv
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT),str(ROOT/"tests")]
from studio import agent_entry,selection
from studio.agent_entry import prepare,revise_plan
from studio.selection import Studio,ChoiceError
from studio.review import prefill
from studio.drafts import draft
from studio.versions import resume
from test_p8_versions import publish
from test_p6a_offline import workbook,parts,REGION

DUAL = ROOT/"examples/SIMULATED_dual_width.csv"
Q = dict(data_kind="SIMULATED",x="时间 [s]",y=["乙响应 [mV]","甲响应 [mV]"],
         labels=["乙","甲"],y_quantity="响应电压",
         error_columns=[dict(header=s+"半宽 [mV]",source=s+"仪器记录",definition="逐点对称绝对半宽") for s in "乙甲"])


class Offline(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.runs=self.folder/"runs"

    def cli(self,path,q,flags=None):
        result=prepare(path,q,runs=self.runs)
        with redirect_stdout(io.StringIO()) as out:
            rc=agent_entry.main([str(path),*(flags or ["--request",json.dumps(q)])])
        self.assertEqual(json.loads(out.getvalue()),result)
        self.assertEqual(rc,2 if result["status"]=="REJECTED" else 0)
        self.assertEqual(result["native_execution"],"NOT_EXECUTED")
        return result

    def denied(self,path,q):
        r=self.cli(path,q)
        self.assertIsNone(r["plan"],str(q))
        app=Studio(path,runs=self.runs)
        with self.assertRaises(ChoiceError):
            prefill(app,q)
        with self.assertRaises(ChoiceError):
            app.offer(app.session_id,q)
        self.assertIsNone(app.current)
        return r["diagnostics"]


class Dual(Offline):
    def test_binding_and_endpoints(self):
        flags=["--data-kind","SIMULATED","--x",Q["x"],"--y",*Q["y"],"--labels",*Q["labels"],
               "--y-quantity",Q["y_quantity"],"--error-columns",json.dumps(Q["error_columns"])]
        plan=self.cli(DUAL,Q,flags)["plan"]
        data=plan["data_analysis"]
        self.assertEqual([c["column"] for c in data["errors"]],[5,3])
        self.assertEqual(plan["chart_semantics"]["error_columns"],[5,3])
        for i,b in enumerate(data["error_bindings"]):
            self.assertEqual((b["parent_id"],b["parent_plot"],b["error_plot"]),("y"+str(i+1),2*i+1,2*i+2))
            self.assertEqual((b["y_column"],b["error_column"]),[(4,5),(2,3)][i])
            self.assertEqual(b["source_rows"],list(range(2,8)))
            self.assertEqual([b["first"],b["last"]],[1,6])
        app=Studio(DUAL,runs=self.runs)
        self.assertEqual(draft(app,Q)["missing"],[])
        self.assertEqual(prefill(app,Q)["errors"],data["errors"])
        o=app.preview(app.session_id,Q)
        self.assertEqual(o["rows"][0],[2,0,-.1,.2])
        self.assertEqual(o["error_rows"][0][:3],[.25,-.35,.15])
        self.assertEqual(o["error_rows"][1][3:],[0,.3,.3])
        self.assertEqual(o["rows"][1][1],o["rows"][2][1])
        self.assertEqual(o["error_rows"][2][1:3],[-.01,.01])
        for i,row in enumerate(data["rows"]):
            self.assertEqual([float(v) for v in row["hs_text"]],row["hs"])
            for j in range(2):
                y,h=row["ys"][j],row["hs"][j]
                self.assertEqual(o["error_rows"][i][j*3:j*3+3],[h,y-h,y+h])
        folder=publish(app,Q)
        with (folder/"rows.csv").open(encoding="utf-8-sig",newline="") as f:
            rows=list(csv.reader(f))
        self.assertEqual(rows[0],["source_row","x","y1","h1","y2","h2"])
        self.assertEqual(rows[1],["2","0","-0.10","0.25","0.20","0.05"])
        self.assertEqual(resume(app,folder.name)["errors"],o["errors"])

    def test_appearance_and_revalidation(self):
        q=deepcopy(Q)
        q["error_columns"][1]["unit"]="mV"
        for kind in ("scatter","line","linesymbol"):
            choice=dict(q,kind=kind)
            if kind!="scatter":
                choice.update(connect=True,connect_reason="按测量顺序逐条连接")
            app=Studio(DUAL,runs=self.runs,allow_native=True)
            final=app.offer(app.session_id,choice)
            ref=app.save_style(app.session_id,final["plan_id"],"模拟"+kind)["ref"]
            self.assertTrue(app.read_style(ref)["has_error"])
            with self.assertRaises(ChoiceError):
                app.preview(app.session_id,{**{k:v for k,v in choice.items() if k!="error_columns"},"style_ref":ref})
            target=app.confirm(final["token"],final["plan_id"],"native")
            with patch.object(selection,"RUNS",self.runs):
                plan=selection.revalidate(target)
            b=revise_plan(plan,dict(style_ref=ref,style_overrides={"y2":{"color":"#112233"}}),runs=self.runs)["plan"]
            self.assertEqual(b["appearance"]["series"][0],plan["appearance"]["series"][0])
            self.assertEqual(b["appearance"]["series"][1]["error_color"],"#112233")
            self.assertEqual(plan["data_analysis"],b["data_analysis"])

    def test_invalid_binding(self):
        e1,e2=Q["error_columns"]
        for fields in ([],[e1],[e1,e1],[e1,None],[dict(e1,weight=True),e2],[dict(e1,source="待确认"),e2],
                       [e1,dict(e2,definition="相对半宽")],[dict(e1,unit="V"),e2],
                       [e1,dict(e2,header=Q["y"][0])],[dict(e1,header=Q["x"]),e2],
                       [dict(e1,definition="SD"),e2],[e1,dict(e2,source="SEM")]):
            with self.subTest(fields=fields):
                self.denied(DUAL,dict(Q,error_columns=fields))
        for change in (dict(segments=[]),dict(y=Q["y"][0]),dict(y=Q["y"]+["其他"]),
                       dict(error_column="甲半宽 [mV]"),dict(fit="calibration"),
                       dict(standards_only=True),dict(style_overrides={"e1":{"color":"#222222"}})):
            self.denied(DUAL,{**Q,**change})

    def test_numeric_guards(self):
        for i,(y,h,code) in enumerate((("1","-0.1","ERROR_NEGATIVE"),("1","","MISSING_VALUE"),
                                       ("1e308","1e308","ERROR_BOUNDS"),("1e14","1e-12","ERROR_RESOLUTION"))):
            p=self.folder/f"SIMULATED_{i}.csv"
            p.write_text(DUAL.read_text("utf8").replace("-0.10,0.25",f"{y},{h}"),"utf8")
            issue=self.denied(p,Q)[0]
            self.assertEqual(issue["code"],code)
            self.assertIn("row[2].column[5]",issue["location"])

    def test_draft_nested_fields(self):
        app=Studio(DUAL,runs=self.runs)
        for i in range(2):
            q=deepcopy(Q)
            q["error_columns"][i]["header"]="不存在"
            with self.assertRaises(ChoiceError) as raised:
                draft(app,q)
            self.assertEqual(raised.exception.diagnostics[0]["location"],f"error_columns[{i}].header")
            for field in ("source","definition"):
                q=deepcopy(Q)
                q["error_columns"][i][field]="待确认"
                seed=draft(app,q)
                self.assertEqual(seed["missing"],[f"error_columns[{i}].{field}"])
                self.assertIsNone(app.current)
                self.assertNotIn("token",seed)
            p=self.folder/f"SIMULATED_unmarked{i}.csv"
            q=deepcopy(Q)
            original=q["error_columns"][i]["header"]
            plain=original.split(" ")[0]
            p.write_text(DUAL.read_text("utf8").replace(original,plain),"utf8")
            q["error_columns"][i]["header"]=plain
            self.assertEqual(draft(Studio(p,runs=self.runs),q)["missing"],[f"error_columns[{i}].unit"])

    def test_first_half_width_change_only(self):
        original=DUAL.read_bytes()
        copy=self.folder/"SIMULATED_copy.csv"
        copy.write_bytes(original)
        first=prepare(copy,Q)["plan"]
        copy.write_bytes(original.replace(b"-0.10,0.25",b"-0.10,0.45"))
        second=prepare(copy,Q)["plan"]
        self.assertEqual(first["appearance"],second["appearance"])
        a,b=first["data_analysis"],second["data_analysis"]
        self.assertEqual(a["error_bindings"],b["error_bindings"])
        self.assertEqual(b["rows"][0]["hs"],[.45,.05])
        for old,new in zip(a["rows"],b["rows"],strict=True):
            for key in ("ys","ys_text","hs","hs_text","lowers","uppers"):
                self.assertEqual(old[key][1],new[key][1])
        copy.write_bytes(original)
        self.assertEqual(first,prepare(copy,Q)["plan"])

    def test_workbook(self):
        key="xl/sharedStrings.xml"
        from test_p6a_offline import VALUES
        rows=deepcopy(VALUES)
        for row in rows:
            row[2]="0.11"
        with patch("test_p6a_offline.VALUES",rows):
            entries=parts()
        entries[key]=entries[key].replace("备注","第二半宽 [N]")
        p=self.folder/"SIMULATED_dual.xlsx"
        p.write_bytes(workbook(entries))
        q=dict(Q,**REGION,x="位移 [mm]",y=["复测 [N]","力 [N]"],y_quantity="力",
               error_columns=[dict(e,header=h) for e,h in zip(Q["error_columns"],["第二半宽 [N]","半宽 [N]"])])
        plan=self.cli(p,q)["plan"]
        self.assertEqual([e["header_cell"] for e in plan["data_analysis"]["errors"]],["E4","H4"])
        self.assertEqual(plan["data_analysis"]["rows"][0]["hs_text"],["0.11","0"])


if __name__=="__main__":
    unittest.main()
