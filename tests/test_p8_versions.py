"""SIMULATED publication fixtures. No native program is invoked."""
from pathlib import Path
import json
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from simulated_vector import native_pdf
from studio.selection import Studio, ChoiceError, file_hash, persist
from studio.versions import versions, resume
from studio.artifacts import generated_names
from test_p6a_offline import workbook, parts, REGION, BASE, FIRST
from test_p8_standards import REQ, CSV

Q=dict(data_kind="SIMULATED",x="时间 [s]",y="电压 [mV]",preset="mono",formats=["pdf"])


def read(p):
    return json.loads(p.read_bytes())


def replace(p,obj):
    p.write_text(json.dumps(obj,ensure_ascii=False),"utf8")


def publish(app,q,*,native=False):
    offer=app.offer(app.session_id,q)
    action="native" if native else "plan"
    folder=app.confirm(offer["token"],offer["plan_id"],action,
                       app.source["sha256"] if app.browser_import else None)
    plan_id,hashes=app.verify_publication(folder,action)
    if native:
        plan=read(folder/"plan.json")
        names=generated_names(plan)
        selected=plan["delivery"]["files"]
        (folder/"delivery").mkdir()
        for name in names:
            if name!="layout.json":
                (folder/name).write_bytes(native_pdf(name) if name.endswith(".pdf") else
                                          b"SIMULATED placeholder "+name.encode())
        if "layout.json" in names:
            persist(folder/"layout.json",dict(profile=plan["delivery"]["layout"],
                    original=dict(sha256=file_hash(folder/"origin-original.pdf")),
                    final=dict(sha256=file_hash(folder/"graph.pdf"),width_mm=85,min_font_pt=7.0)))
        generated={name:file_hash(folder/name) for name in names}
        for name in selected:
            shutil.copyfile(folder/name,folder/"delivery"/name)
        hashes.update({("delivery/"+n if n in selected else n):h for n,h in generated.items()})
        hashes["evidence.json"]=persist(folder/"evidence.json",dict(
            plan_id=plan_id,status="NATIVE_VERIFIED_VISUAL_PENDING",native_execution="FINISHED",
            files=selected,project_sha256=generated["project.opju"],generated_sha256=generated,
            sha256={**generated,"rows.csv":hashes["rows.csv"]},fixture="SIMULATED"))
    persist(folder/"published.json",dict(schema="studio.published/1",status="done",action=action,plan_id=plan_id,
            native_execution="FINISHED" if native else "NOT_EXECUTED",sha256=hashes))
    return folder


class Reopen(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.runs=self.root/"runs"
        self.path=self.root/"SIMULATED_signal.csv"
        self.path.write_bytes("时间 [s],电压 [mV]\n0,1.000\n1,2\n2,2\n".encode())
        self.app=Studio(self.path,runs=self.runs,allow_native=True)

    def unavailable(self,app,folder):
        self.assertNotIn(folder.name,[e["run_id"] for e in versions(app)])
        with self.assertRaises(ChoiceError):
            resume(app,folder.name,browser_sha256=app.source["sha256"] if app.browser_import else None)
        self.assertIsNone(app.current)
        self.assertIsNone(app.proposal)

    def test_offline_reopen(self):
        folder=publish(self.app,Q)
        files={p.name:file_hash(p) for p in folder.iterdir()}
        new=Studio(self.path,runs=self.runs)
        old=new.offer(new.session_id,Q)
        self.assertEqual(versions(new)[0]["run_id"],folder.name)
        seed=resume(new,folder.name)
        self.assertEqual(seed["resumed_from"],folder.name)
        self.assertEqual(seed["plan_id"],old["plan_id"])
        self.assertNotIn("token",seed)
        with self.assertRaises(ChoiceError):
            new.confirm(old["token"],old["plan_id"],"plan")
        changed=publish(new,dict(Q,style_overrides={"y1":{"fill":"open"}}))
        self.assertNotEqual(folder,changed)
        self.assertEqual(len(versions(new)),2)
        self.assertEqual(files,{p.name:file_hash(p) for p in folder.iterdir()})
        self.assertEqual(read(folder/"plan.json")["data_analysis"],read(changed/"plan.json")["data_analysis"])
        for invalid in ("../"+folder.name,str(folder),None,"","unknown"):
            with self.assertRaises(ChoiceError):
                resume(new,invalid)
        copy=self.root/"SIMULATED_copy.csv"
        shutil.copyfile(self.path,copy)
        self.unavailable(Studio(copy,runs=self.runs),folder)
        self.path.write_bytes(self.path.read_bytes()+b"\n")
        self.unavailable(new,folder)

    def test_browser_and_sheet(self):
        book=self.root/"SIMULATED_area.xlsx"
        book.write_bytes(workbook(parts()))
        app=Studio(runs=self.runs)
        app.load(book,browser_import=True)
        app.select_range(app.session_id,**REGION)
        folder=publish(app,BASE)
        again=Studio(runs=self.runs)
        again.load(book,browser_import=True)
        self.assertEqual(versions(again)[0]["cell_range"],REGION["cell_range"])
        for missing in (None,"0"*64):
            with self.assertRaises(ChoiceError):
                resume(again,folder.name,browser_sha256=missing)
        seed=resume(again,folder.name,browser_sha256=file_hash(book))
        self.assertEqual(seed["plan_id"],read(folder/"plan.json")["plan_id"])
        self.assertEqual(again.source["sheet"],REGION["sheet"])
        again.select_range(again.session_id,REGION["sheet"],"D4:I10")
        self.unavailable(again,folder)
        self.unavailable(Studio(book,runs=self.runs),folder)

    def test_publication_parent_and_snapshot(self):
        first = publish(self.app,Q)
        original = {p.name:file_hash(p) for p in first.iterdir()}
        app = Studio(self.path,runs=self.runs)
        seed = resume(app,first.name)
        plan = read(first/"plan.json")
        self.assertEqual(seed["resumed_plan_id"],plan["plan_id"])
        self.assertEqual(seed["resumed_record_sha256"],original["published.json"])
        self.assertEqual(seed["resumed_digests"],plan["digests"])
        self.assertNotIn("resumed_digests",versions(app)[0])
        seed["resumed_digests"].clear()
        self.assertEqual(app.proposal[1]["resumed_digests"],plan["digests"])
        second = publish(app,dict(Q,preset="talk"))
        updated = read(second/"plan.json")
        changed = [k for k,v in plan["digests"].items() if updated["digests"][k]!=v]
        self.assertEqual(changed,["appearance"])
        record = read(second/"published.json")
        record["parent"] = dict(run=first.name,plan_id=plan["plan_id"],
                                published_sha256=original["published.json"],changed=changed)
        replace(second/"published.json",record)
        follow = resume(app,second.name)
        self.assertEqual(follow["resumed_record_sha256"],file_hash(second/"published.json"))
        self.assertEqual(follow["resumed_plan_id"],updated["plan_id"])
        self.assertEqual(follow["resumed_digests"],updated["digests"])
        self.assertTrue({"token","parent","native_authorized"}.isdisjoint(follow))
        self.assertEqual({p.name:file_hash(p) for p in first.iterdir()},original)
        self.assertNotIn("parent",updated)
        self.assertNotIn("parent",read(second/"confirmation.json")["request"])
        self.assertEqual(len(versions(app)),2)

    def test_changed_during_resume(self):
        from studio.review import _seed

        offered = self.app.offer(self.app.session_id,Q)
        pin = self.app.save_style(self.app.session_id,offered["plan_id"],"模拟风格")["ref"]
        preset = next((self.runs/"styles").rglob("*.json"))
        for native in (False,True):
            folder = publish(self.app,dict(Q,style_ref=pin,page="85mm"),native=native)
            paths = [self.path,preset,*(p for p in folder.rglob("*") if p.is_file())]
            for path in paths:
                with self.subTest(native=native,file=path.name):
                    raw = path.read_bytes()
                    changed = raw.replace(b"1.000",b"9.125") if path.suffix==".csv" else raw+b" "
                    self.assertNotEqual(raw,changed)

                    def mutate(app,choice):
                        result = _seed(app,choice)
                        self.assertIsNone(app.proposal)
                        path.write_bytes(changed)
                        return result

                    try:
                        with patch("studio.versions._seed",side_effect=mutate),self.assertRaises(ChoiceError):
                            resume(self.app,folder.name)
                        self.assertIsNone(self.app.proposal)
                        self.assertIsNone(self.app.current)
                    finally:
                        path.write_bytes(raw)
            self.assertEqual(resume(self.app,folder.name)["resumed_from"],folder.name)

    def test_pinned_style(self):
        o=self.app.offer(self.app.session_id,Q)
        pin=self.app.save_style(self.app.session_id,o["plan_id"],"实验室模拟")["ref"]
        folder=publish(self.app,dict(Q,style_ref=pin))
        self.assertEqual(resume(self.app,folder.name)["preset_name"],"实验室模拟")
        style=next((self.runs/"styles").rglob("*.json"))
        style.write_bytes(style.read_bytes()+b"\n")
        self.unavailable(self.app,folder)

    def test_roles_reconfirmed(self):
        self.path.write_text(CSV.read_text("utf8").replace("S3,标准,","S3,标准 ,"),"utf8")
        self.app.load(self.path)
        for q in (REQ, {**{k:v for k,v in REQ.items() if k!="standards_only"},
                        "fit":"calibration","fit_reason":"模拟测量方法采用线性校准"}):
            with self.assertRaises(ChoiceError) as error:
                self.app.offer(self.app.session_id,q)
            warning=error.exception.diagnostics[0]
            folder=publish(self.app,dict(q,acknowledge_similar_roles=True,
                                          similar_roles_sha256=warning["similar_roles_sha256"]))
            seed=resume(self.app,folder.name)
            self.assertTrue(seed["pending_roles"])
            self.assertIsNone(seed["plan_id"])
            self.assertEqual(seed["resumed_plan_id"],read(folder/"plan.json")["plan_id"])
            self.assertEqual(seed["resumed_digests"],read(folder/"plan.json")["digests"])
            self.assertEqual(seed["resumed_record_sha256"],file_hash(folder/"published.json"))
            self.assertIsNone(self.app.current)
            self.assertFalse(seed["standards" if "standards_only" in q else "fit"]["acknowledge_similar_roles"])

    def test_native_fixture_tampering(self):
        folder=publish(self.app,dict(Q,page="85mm"),native=True)
        new=Studio(self.path,runs=self.runs)
        self.assertEqual(versions(new)[0]["action"],"native")
        self.assertEqual(resume(new,folder.name)["delivery"]["page"],"85mm")
        for file in tuple(folder.rglob("*")):
            if file.is_file():
                with self.subTest(file=file.name):
                    original=file.read_bytes()
                    file.write_bytes(b"SIMULATED modified")
                    self.unavailable(new,folder)
                    file.write_bytes(original)
        self.assertEqual(len(versions(new)),1)

    def test_no_marker_and_forged_row_mapping(self):
        folder=publish(self.app,Q)
        marker=folder/"published.json"
        record=read(marker)
        marker.rename(folder/"SIMULATED_pending")
        self.unavailable(self.app,folder)
        rows=folder/"rows.csv"
        rows.write_bytes(rows.read_bytes().replace(b"2,0,1.000",b"2,0,99"))
        confirmation=folder/"confirmation.json"
        modified=read(confirmation)
        modified["rows_sha256"]=record["sha256"]["rows.csv"]=file_hash(rows)
        replace(confirmation,modified)
        record["sha256"]["confirmation.json"]=file_hash(confirmation)
        persist(marker,record)
        self.unavailable(self.app,folder)


if __name__=="__main__":
    unittest.main()
