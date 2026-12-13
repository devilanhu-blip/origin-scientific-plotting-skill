"""SIMULATED tests of the user-facing draft, comparison, selection and history handoff."""
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import launch
from studio import selection,web
from studio.drafts import draft
from studio.selection import ChoiceError,Studio
from studio.versions import versions

def read(path):return json.loads(path.read_text("utf8"))
def digest(path):return sha256(path.read_bytes()).hexdigest()
Q=dict(data_kind="SIMULATED",x="时间 [s]",y=["甲电压 [mV]","乙电压 [mV]"],
       labels=["甲","乙"],y_quantity="电压",preset="mono",formats=["pdf"])
DATA="编号,乙电压 [mV],时间 [s],甲电压 [mV]\n52,2,1,0\n51,3,1,2\n53,4,3,2.4\n".encode()


class Handoff(unittest.TestCase):
    def setUp(self):
        self.dir=Path(self.enterContext(tempfile.TemporaryDirectory(prefix="SIMULATED_plot_")))
        self.path=self.dir/"SIMULATED_响应.csv"
        self.path.write_bytes(DATA)
        self.runs=self.dir/"cases"
        self.s=Studio(self.path,runs=self.runs)
        self.a=web.App(self.s)
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(web.subprocess,"run",side_effect=AssertionError("no launch")))

    def ask(self,op,**fields):
        return self.a.dispatch(op,dict(session=self.s.session_id,**fields))

    def save(self,q):
        offer=self.ask("offer",choice=q)
        body=dict(plan_id=offer["plan_id"],token=offer["token"],action="plan")
        if self.s.browser_import:body["browser_sha256"]=self.s.source["sha256"]
        self.a.dispatch("submit",body)
        self.a.worker.join(5)
        self.assertEqual(self.a.job["status"],"done",self.a.job)
        return self.a.folder

    def test_compare_is_read_only_and_compact_replies_never_take_values(self):
        x=self.ask("preview",choice=Q,known=[])
        self.assertIsNone(self.s.current)
        self.assertTrue({"token","run","target"}.isdisjoint(x))
        known=[x["digests"][k] for k in ("data_analysis","chart_semantics")]
        changed=self.ask("preview",choice=dict(Q,preset="talk"),known=known)
        self.assertTrue(changed["reuse_rows"])
        self.assertNotIn("rows",changed)
        self.assertNotIn("token",changed)
        self.assertNotEqual(x["plan_id"],changed["plan_id"])
        switched=dict(Q,y=list(reversed(Q["y"])),labels=["乙","甲"])
        other=self.ask("preview",choice=switched,known=known)
        self.assertEqual(other["rows"][0],[2,1,2,0])
        self.assertFalse(self.runs.exists())
        with self.assertRaises(ChoiceError):
            self.ask("preview",choice=Q,known=known,rows=[[2,1,100,200]])
        first=self.ask("offer",choice=Q)
        selected=self.ask("refresh-look",choice=dict(Q,preset="talk"),known=known)
        self.assertEqual(changed["plan_id"],selected["plan_id"])
        self.assertTrue(selected["token"])
        self.assertNotEqual(selected["token"],first["token"])
        self.path.write_bytes(DATA+b"54,6,4,2.6\n")
        with self.assertRaises(ChoiceError):
            self.ask("refresh-look",choice=Q,known=known)
        self.assertIsNone(self.s.current)

    def test_real_publication_replay_then_single_slot_edit(self):
        first=self.save(Q)
        original={p.name:digest(p) for p in first.iterdir() if p.is_file()}
        self.assertEqual(self.ask("versions")["versions"][0]["run_id"],first.name)
        data=self.ask("resume",run_id=first.name)
        self.assertEqual(data["proposal"]["resumed_from"],first.name)
        self.assertIsNone(self.s.current)
        self.assertNotIn("token",data["proposal"])
        second=self.save(dict(Q,style_overrides={"y2":dict(symbol="triangle")}))
        self.assertNotEqual(first,second)
        parent=read(second/"published.json")["parent"]
        self.assertEqual(parent["run"],first.name)
        self.assertEqual(parent["published_sha256"],original["published.json"])
        self.assertEqual(parent["changed"],["appearance"])
        self.assertEqual(digest(first/"rows.csv"),digest(second/"rows.csv"))
        self.assertEqual(original,{p.name:digest(p) for p in first.iterdir() if p.is_file()})
        self.assertEqual(len(versions(self.s)),2)
        (second/"rows.csv").write_bytes(b"SIMULATED changed")
        with self.assertRaises(ChoiceError):
            self.ask("resume",run_id=second.name)
        self.assertEqual([v["run_id"] for v in versions(self.s)],[first.name])

    def test_reselection_requires_original_file_and_previous_marker(self):
        self.a.import_csv(self.path.name,DATA)
        folder=self.save(Q)
        for missing in ({},{"browser_sha256":"a"*64}):
            with self.assertRaises(ChoiceError):
                self.ask("versions",**missing)
            with self.assertRaises(ChoiceError):
                self.ask("resume",run_id=folder.name,**missing)
        self.a.import_csv(self.path.name,DATA)
        src=digest(self.path)
        actual=self.ask("resume",run_id=folder.name,browser_sha256=src)
        self.assertTrue(actual["state"]["browser_import"])
        (folder/"published.json").write_text("{}",encoding="utf8")
        with self.assertRaises(ChoiceError):
            self.ask("resume",run_id=folder.name,browser_sha256=src)
        self.assertIsNone(self.s.current)

    def test_legacy_input_and_proposal_cache_are_not_carried_to_new_file(self):
        d=draft(self.s,{"formats":["pdf"],"preset":"mono"})
        self.assertEqual(set(d["missing"]),{"x","y"})
        self.assertEqual(d["suggestions"]["groups"][0]["choice"]["x"],Q["x"])
        self.assertEqual(self.s.current,None)
        old=self.s.session_id
        self.a.import_csv("SIMULATED_2.csv",DATA)
        for op,payload in (("preview",dict(choice=Q,known=[])),("versions",dict(browser_sha256=digest(self.path)))):
            with self.assertRaises(ChoiceError):
                self.a.dispatch(op,dict(session=old,**payload))

    def test_partial_xlsx_revalidates_sheet_and_carries_presentation(self):
        from studio.workbook_demo import example_workbook
        content,ranges=example_workbook()
        p=self.dir/"SIMULATED_book.xlsx"
        p.write_bytes(content)
        self.s.load(p)
        seed=draft(self.s,dict(sheet="升降温",preset="mono",formats=["pdf"]))
        self.assertIn("cell_range",seed["missing"])
        v=self.ask("range",sheet="升降温",cell_range=ranges["升降温"])
        self.assertEqual(v["proposal"]["choice"]["formats"],["pdf"])
        self.assertEqual(v["proposal"]["choice"]["preset"],"mono")
        self.assertIsNone(self.s.current)

    def test_formal_preview_limited_to_current_intact_image(self):
        file=self.dir/"graph.png"
        file.write_bytes(b"SIMULATED test bytes")
        h=digest(file)
        with self.assertRaises(ChoiceError):
            self.a.preview_image(h)
        self.a.actual_image=(file,h)
        self.a.job=dict(status="done",action="native")
        self.assertEqual(self.a.preview_image(h),file.read_bytes())
        for candidate in ["../graph.png","c"*64]:
            with self.assertRaises(ChoiceError):
                self.a.preview_image(candidate)
        file.write_bytes(b"SIMULATED altered")
        with self.assertRaises(ChoiceError):
            self.a.preview_image(h)
        self.a.job=dict(status="failed",action="native")
        with self.assertRaises(ChoiceError):
            self.a.preview_image(h)

    def test_launch_draft_resume_and_mixed_modes(self):
        f=self.dir/"SIMULATED_field.json"
        f.write_text('{"preset":"mono","formats":["pdf"]}',encoding="utf8")
        with patch.object(web,"serve",return_value=0) as serve, patch.object(selection,"RUNS",self.runs):
            self.assertEqual(launch.main([str(self.path),"--draft",str(f)]),0)
            s=serve.call_args.args[0]
            self.assertTrue(s.proposal[1]["draft"])
            self.assertIsNone(s.current)
            with patch("sys.stderr",new=io.StringIO()):
                for args in (["--draft",str(f)], [str(self.path),"--resume","../test"],
                             [str(self.path),"--draft",str(f),"--review",str(f)],
                             ["--doctor","--draft",str(f)]):
                    with self.assertRaises(SystemExit):
                        launch.main(args)
            serve.assert_called_once()

    def test_resource_bundle(self):
        self.assertNotIn(b"__PICKER_", self.a.page)
        self.assertEqual(self.a.page.count(b"<script>"),1)
        self.assertIn("用我的表试这个外观".encode(),self.a.page)
        self.assertIn(b"function beginCompare(",self.a.page)
        for name in web.GALLERY.values():
            self.assertTrue((ROOT/"docs/gallery"/name).is_file())


if __name__=="__main__":
    unittest.main()
