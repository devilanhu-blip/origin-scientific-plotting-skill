"""SIMULATED two-plot files. All native artifacts are byte fixtures only."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from simulated_vector import native_pdf
from studio import selection
from studio.agent_entry import prepare,revise_plan
from studio.artifacts import generated_names
from studio.selection import Studio,ChoiceError,file_hash,persist
from studio.versions import resume,versions,_verify_narrow
from studio.workbook_demo import job_workbook
from test_p11_offline import Q,RAW,choice
from test_p8_versions import read


def publish_fixture(app,q,change=None):
    offer=app.offer(app.session_id,choice(q))
    folder=app.confirm(offer["token"],offer["plan_id"],"native")
    with patch.object(selection,"RUNS",app.runs):
        plan=selection.revalidate(folder)
    plan_id,hashes=app.verify_publication(folder,"native")
    delivery=plan["delivery"]
    names=generated_names(plan)
    (folder/"delivery").mkdir()
    for name in names:
        if name.endswith("layout.json"):
            continue
        raw=native_pdf(name) if name.endswith(".pdf") else b"SIMULATED test fixture: "+name.encode()
        if name.endswith(".png"):
            raw=b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"+struct.pack(">II",2400,1350)+raw
        (folder/name).write_bytes(raw)
    for stem,prefix in (("graph",""),("corrected","corrected-")):
        filename=prefix+"layout.json"
        if filename not in names:
            continue
        png=file_hash(folder/(stem+".png"))
        pdf=file_hash(folder/(stem+".pdf"))
        if delivery["page"]=="85mm":
            original=file_hash(folder/(prefix+"origin-original.pdf"))
            layout=dict(profile=deepcopy(delivery["layout"]),original=dict(sha256=original),
                        final=dict(width_mm=85.0,min_font_pt=7.0,sha256=pdf,
                                   text_margins_pt=dict(left=1,right=2,top=1,bottom=2)))
        else:
            layout=dict(profile=deepcopy(delivery["layout"]),engine="Origin native presentation page",
                        final=dict(width_mm=320,height_mm=180,min_font_pt=12.2,sha256=pdf),
                        png=dict(width=2400,height=1350,sha256=png),
                        page=dict(width=1920,height=1080,resx=144,resy=144,ratio=16/9))
        if change:
            change(folder,stem,layout)
        persist(folder/filename,layout)
    files=delivery["files"]
    for name in files:
        shutil.copyfile(folder/name,folder/"delivery"/name)
    generated={name:file_hash(folder/name) for name in names}
    hashes.update({("delivery/"+name if name in files else name):h for name,h in generated.items()})
    hashes["evidence.json"]=persist(folder/"evidence.json",dict(
        plan_id=plan_id,status="NATIVE_VERIFIED_VISUAL_PENDING",native_execution="FINISHED",files=files,
        project_sha256=generated["project.opju"],generated_sha256=generated,
        sha256={**generated,"rows.csv":hashes["rows.csv"]},fixture="SIMULATED"))
    persist(folder/"published.json",dict(schema="studio.published/1",status="done",action="native",
            native_execution="FINISHED",plan_id=plan_id,sha256=hashes))
    return folder


class History(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(temp.cleanup)
        self.directory=Path(temp.name)
        self.path=self.directory/"SIMULATED_history.xlsx"
        self.path.write_bytes(job_workbook()[0])
        self.app=Studio(self.path,runs=self.directory/"runs",allow_native=True)
        self.app.select_range(self.app.session_id,Q["sheet"],Q["cell_range"])

    def deny(self,target):
        with self.assertRaises(ChoiceError):
            resume(self.app,target.name)
        self.assertIsNone(self.app.current)
        self.assertIsNone(self.app.proposal)

    def test_default_and_both_layouts(self):
        for req in (Q,RAW):
            for page,formats in ((None,["png","pdf"]),("85mm",["pdf"]),("16:9",["png"])):
                with self.subTest(mode=req["job"]["baseline"],page=page):
                    q=dict(req,formats=formats)
                    if page:
                        q["page"]=page
                    folder=publish_fixture(self.app,q)
                    plan=read(folder/"plan.json")
                    names=generated_names(plan)
                    selected=plan["delivery"]["files"]
                    self.assertTrue({"job.txt","job.json"}<=set(names))
                    self.assertEqual("corrected.png" in names,req is Q)
                    self.assertEqual("corrected-layout.json" in names,req is Q and bool(page))
                    self.assertEqual("corrected-origin-original.pdf" in names,req is Q and page=="85mm")
                    self.assertEqual("corrected.png" in selected,req is Q and "png" in formats)
                    self.assertEqual("corrected.pdf" in selected,req is Q and "pdf" in formats)
                    self.assertEqual(sorted(p.name for p in (folder/"delivery").iterdir()),sorted(selected))
                    restored=resume(self.app,folder.name)
                    self.assertEqual(restored["plan_id"],plan["plan_id"])
                    self.assertFalse(self.app.current)
                    for name in ("job.txt","job.json","project.opju","input_snapshot.xlsx",
                                 *(["corrected.png","corrected.pdf"] if req is Q else [])):
                        file=folder/name
                        initial=file.read_bytes()
                        file.write_bytes(initial+b"SIMULATED replacement")
                        self.deny(folder)
                        file.write_bytes(initial)
        self.assertEqual(len(versions(self.app)),6)

    def test_cross_binding_or_wrong_measurement(self):
        for page in ("85mm","16:9"):
            for key in (("final","original","width") if page=="85mm" else ("final","png","font","pixel","ratio")):
                def mutate(folder,stem,layout):
                    if stem!="corrected":
                        return
                    if key in ("final","original","png"):
                        file=dict(final="graph.pdf",original="origin-original.pdf",png="graph.png")[key]
                        layout[key]["sha256"]=file_hash(folder/file)
                    elif key=="width":
                        layout["final"]["width_mm"]=85.3
                    elif key=="font":
                        layout["final"]["min_font_pt"]=11.99
                    elif key=="pixel":
                        layout["png"]["height"]=1349
                    elif key=="ratio":
                        layout["page"]["resy"]=288
                with self.subTest(page=page,key=key):
                    folder=publish_fixture(self.app,dict(Q,page=page),mutate)
                    self.deny(folder)
        self.assertFalse(versions(self.app))

    def test_simulated_source_and_old_authority(self):
        for name in ("SIMULATED_job_readings.csv","SIMULATED_job_recipes.csv"):
            path=self.directory/"renamed.csv"
            path.write_bytes((ROOT/"examples"/name).read_bytes())
            result=prepare(path,{"data_kind":"MEASURED"})
            self.assertIn("SIMULATED_SOURCE",[d["code"] for d in result["diagnostics"]])
        invalid=deepcopy(Q)
        invalid["job"]["recipe_range"]="C4:I25"
        old=self.app.offer(self.app.session_id,choice(Q))
        with self.assertRaises(ChoiceError):
            self.app.offer(self.app.session_id,choice(invalid))
        with self.assertRaises(ChoiceError):
            self.app.confirm(old["token"],old["plan_id"],"plan")
        self.assertFalse(self.app.runs.exists())

    def test_minimum_font_in_both_single_column_measurements(self):
        request=dict(Q,page="85mm",formats=["pdf"])
        for graph in ("graph","corrected"):
            for size in (4.0,6.999,None,False,"12","omit"):
                with self.subTest(graph=graph,size=size):
                    def change(folder,stem,layout):
                        if stem==graph:
                            if size=="omit":
                                del layout["final"]["min_font_pt"]
                            else:
                                layout["final"]["min_font_pt"]=size
                    folder=publish_fixture(self.app,request,change)
                    self.deny(folder)
        self.assertFalse(versions(self.app))
        valid=publish_fixture(self.app,request)
        self.assertEqual(resume(self.app,valid.name)["delivery"]["layout"]["min_font_pt"],7.0)
        profile=read(valid/"plan.json")["delivery"]["layout"]
        generated=read(valid/"evidence.json")["generated_sha256"]
        for second in (False,True):
            _verify_narrow(valid,profile,generated,corrected=second)
            for name in (("corrected-layout.json","corrected-origin-original.pdf","corrected.pdf")
                         if second else ("layout.json","origin-original.pdf","graph.pdf")):
                path=valid/name
                raw=path.read_bytes()
                path.write_bytes(raw+b"SIMULATED update")
                try:
                    with self.assertRaises(ChoiceError):
                        _verify_narrow(valid,profile,generated,corrected=second)
                    _verify_narrow(valid,profile,generated,corrected=not second)
                finally:
                    path.write_bytes(raw)

    def test_preset_and_identity(self):
        app=self.app
        o=app.offer(app.session_id,choice(Q))
        ref=app.save_style(app.session_id,o["plan_id"],"模拟双图")["ref"]
        request=dict(Q,style_ref=ref)
        plan=prepare(self.path,request,runs=app.runs)["plan"]
        revised=revise_plan(plan,dict(style_overrides={"y2":{"symbol":"triangle","fill":"open"}}),
                            runs=app.runs)["plan"]
        self.assertEqual(plan["data_analysis"],revised["data_analysis"])
        self.assertEqual(plan["chart_semantics"],revised["chart_semantics"])
        self.assertEqual(plan["appearance"]["series"][0],revised["appearance"]["series"][0])
        self.assertEqual(revised["appearance"]["series"][1]["symbol"],"triangle")
        self.assertNotIn("job",app.read_style(ref))
        self.assertNotIn("job",app.read_style(ref)["slots"][0])

    def test_revalidation_binds_both_tables_and_compiled_rows(self):
        app=self.app
        offer=app.offer(app.session_id,choice(Q))
        folder=app.confirm(offer["token"],offer["plan_id"],"native")
        receipt=folder/"confirmation.json"
        original=receipt.read_bytes()
        table=folder/"rows.csv"
        raw=table.read_bytes()
        with patch.object(selection,"RUNS",app.runs):
            for key in ("expected_sha256","expected_range_sha256","expected_recipe_sha256"):
                for value in (None,"0"*64):
                    entry=json.loads(original)
                    request=entry["request"]
                    target=request["job"] if key=="expected_recipe_sha256" else request
                    if value is None:
                        del target[key]
                    else:
                        target[key]=value
                    receipt.write_text(json.dumps(entry),"utf8")
                    with self.assertRaises(ChoiceError):
                        selection.revalidate(folder)
            for change in (raw.replace(b"0.040",b"0.999"),raw[3:],raw.replace(b"\r\n",b"\n")):
                self.assertNotEqual(raw,change)
                table.write_bytes(change)
                entry=json.loads(original)
                entry["rows_sha256"]=file_hash(table)
                receipt.write_text(json.dumps(entry),"utf8")
                with self.assertRaises(ChoiceError):
                    selection.revalidate(folder)
            table.write_bytes(raw)
            receipt.write_bytes(original)
            self.assertEqual(selection.revalidate(folder)["plan_id"],offer["plan_id"])


if __name__=="__main__":
    unittest.main()
