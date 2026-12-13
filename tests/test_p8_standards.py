"""SIMULATED standards-only path, including physical rows and acknowledgment."""
from contextlib import redirect_stdout
import csv
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import agent_entry, selection
from studio.drafts import draft
from studio.review import prefill
from studio.selection import Studio, ChoiceError
from test_p6a_offline import workbook, parts, REGION, FIRST, X, Y

CSV=ROOT/"examples/SIMULATED_calibration.csv"
REQ=dict(data_kind="SIMULATED",x="浓度 [mg/L]",y="吸光度 [1]",standards_only=True,
         role_column="角色",standard_value="标准")


class Standards(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.runs=self.folder/"runs"

    def check(self,path,q,flags=None):
        result=agent_entry.prepare(path,q)
        with redirect_stdout(io.StringIO()) as out:
            code=agent_entry.main([str(path),*(flags or ["--request",json.dumps(q)])])
        self.assertEqual(code,2 if result["status"]=="REJECTED" else 0)
        self.assertEqual(result,json.loads(out.getvalue()))
        self.assertEqual(result["native_execution"],"NOT_EXECUTED")
        return result

    def test_no_model(self):
        flags=["--x",REQ["x"],"--y",REQ["y"],"--standards-only","--data-kind","SIMULATED",
               "--role-column","角色","--standard-value","标准"]
        plan=self.check(CSV,REQ,flags)["plan"]
        data=plan["data_analysis"]
        self.assertEqual(data["model"],"none")
        self.assertNotIn("calibration",data)
        self.assertNotIn("fit_line",plan["appearance"])
        self.assertEqual(data["source_rows"][5]["cells"][2],"")
        self.assertEqual(len(data["source_rows"]),10)
        scope=data["standards"]
        self.assertEqual(scope["standard_rows"],[3,4,6,8,9,10,11])
        self.assertEqual([r["source_row"] for r in scope["excluded_rows"]],[2,5,7])
        self.assertEqual(scope["standard_rows"],plan["chart_semantics"]["source_rows"])
        self.assertEqual(scope["n"],7)
        app=Studio(CSV,runs=self.runs)
        self.assertEqual(prefill(app,REQ)["standards"],scope)
        preview=app.offer(app.session_id,REQ)
        self.assertEqual(preview["standards"],scope)
        saved=app.confirm(preview["token"],preview["plan_id"],"plan")
        with (saved/"rows.csv").open(encoding="utf-8-sig") as f:
            self.assertEqual([int(r["source_row"]) for r in csv.DictReader(f)],scope["standard_rows"])
        self.assertEqual(agent_entry.revise_plan(plan,{"preset":"mono"})["plan"]["data_analysis"],data)

    def test_roles_and_change_of_method(self):
        book=self.folder/"SIMULATED_roles.xlsx"
        entries=parts()
        entries[FIRST]=entries[FIRST].replace(">质控<",">标准 <")
        book.write_bytes(workbook(entries))
        q=dict(REQ,x=X,y=Y)
        app=Studio(book,runs=self.runs,allow_native=True)
        seed=prefill(app,dict(q,**REGION))
        self.assertTrue(seed["pending_roles"])
        self.assertNotIn("fit",seed)
        self.assertIsNone(app.current)
        self.assertIn("acknowledge_similar_roles",draft(app,q)["missing"])
        with self.assertRaises(ChoiceError) as pending:
            app.offer(app.session_id,q)
        warning=pending.exception.diagnostics[0]
        self.assertEqual(warning["similar_roles"],[dict(role="标准 ",count=1,source_rows=[6])])
        ack=dict(acknowledge_similar_roles=True,similar_roles_sha256=warning["similar_roles_sha256"])
        fit=dict(q,fit="calibration",fit_reason="根据试验方法执行线性标准曲线")
        del fit["standards_only"]
        self.assertEqual(self.check(book,{**REGION,**fit,**ack})["status"],"REJECTED")
        fit_hash=self.check(book,{**REGION,**fit})["diagnostics"][0]["similar_roles_sha256"]
        self.assertNotEqual(fit_hash,ack["similar_roles_sha256"])
        self.assertEqual(self.check(book,{**REGION,**q,**ack,"similar_roles_sha256":fit_hash})["status"],"REJECTED")
        with self.assertRaises(ChoiceError):
            prefill(app,{**q,**ack})
        offer=app.offer(app.session_id,{**q,**ack})
        self.assertEqual(offer["standards"]["standard_rows"],[5,7,8,10])
        target=app.confirm(offer["token"],offer["plan_id"],"native")
        with patch.object(selection,"RUNS",self.runs):
            plan=selection.revalidate(target)
            self.assertEqual(plan["data_analysis"]["source_rows"][1]["cell_refs"][0],"C6")
            self.assertEqual(plan["data_analysis"]["rows"][1]["cell_refs"][0],"C7")
            self.assertEqual(agent_entry.revise_plan(plan,{"formats":["pdf"]})["plan"]["data_analysis"],
                             plan["data_analysis"])

    def test_conflicts_and_insufficient(self):
        for change in (dict(fit="calibration"),dict(fit_reason="线性"),dict(standards_only=False),
                       dict(role_column=REQ["x"]),dict(standard_value="不匹配"),dict(role_column="不存在"),
                       dict(y=[REQ["y"],"样品"]),dict(kind="line",connect=True,connect_reason="原采集顺序"),
                       dict(error_column="样品"),dict(all_standards=True),dict(segments=[]),
                       dict(acknowledge_similar_roles=True)):
            with self.subTest(change=change):
                self.assertEqual(self.check(CSV,{**REQ,**change})["status"],"REJECTED")
        for n in (1,2):
            path=self.folder/f"SIMULATED_{n}.csv"
            path.write_text("角色,浓度 [mg/L],吸光度 [1],注\n未知样,,1,空\n"
                            +'标准,2,3,"跨\n行"\n'*n,"utf8")
            r=self.check(path,REQ)
            self.assertEqual(r["status"],"PLAN_READY" if n==2 else "OFFLINE_ONLY")
            self.assertEqual(r["plan"]["data_analysis"]["standards"]["standard_rows"],[3,5][:n])
            path.write_text(path.read_text("utf8").replace("标准,2","标准,"),"utf8")
            self.assertEqual(self.check(path,REQ)["status"],"REJECTED")


if __name__=="__main__":
    unittest.main()
