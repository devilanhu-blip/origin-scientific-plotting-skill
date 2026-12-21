"""SIMULATED P8.1: planning and replay with synthetic receipts, never a renderer."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT),str(ROOT/"tests")]
from simulated_vector import native_pdf
from studio import agent_entry, selection
from studio.agent_entry import prepare, revise_plan
from studio.artifacts import generated_names
from studio.drafts import draft
from studio.plan import digest
from studio.review import prefill
from studio.selection import ChoiceError, Studio, file_hash, persist
from studio.versions import resume, versions
from test_p6a_offline import REGION, BASE, workbook, parts
from test_p8_versions import publish, read
from test_p8_standards import CSV, REQ

WIDE = dict(width_px=2400,height_px=1350,pdf_ratio_tolerance=0.005,min_font_pt=12.0,purpose="presentation")
SOURCE = ROOT/"examples/SIMULATED_half_width.csv"
XY = dict(x="温度 [K]",y="电压 [mV]",data_kind="SIMULATED")
Q = dict(XY,page="16:9")
FORMATS = (["png"],["pdf"],["png","pdf"])


def fixture(app,request,*,edit=None,pixels=(2400,1350)):
    """Populate a private test directory; no worker or real plot is produced."""
    offer = app.offer(app.session_id,request)
    folder = app.confirm(offer["token"],offer["plan_id"],"native")
    with patch.object(selection,"RUNS",app.runs):
        plan = selection.revalidate(folder)
    plan_id,hashes = app.verify_publication(folder,"native")
    files = plan["delivery"]["files"]
    names = generated_names(plan)
    assert "layout.json" in names and "origin-original.pdf" not in names
    (folder/"delivery").mkdir()
    for name in names:
        if name=="layout.json":
            continue
        raw = native_pdf(name) if name.endswith(".pdf") else b"SIMULATED placeholder "+name.encode()
        if name=="graph.png":
            raw = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"+struct.pack(">II",*pixels)+raw
        (folder/name).write_bytes(raw)
    layout = dict(profile=deepcopy(WIDE),engine="Origin native presentation page",visual_review="pending",
                  final=dict(width_mm=320,height_mm=180,min_font_pt=12.0,
                             text_margins_pt=dict(left=2,right=3,top=4,bottom=1),
                             sha256=file_hash(folder/"graph.pdf")),
                  png=dict(width=2400,height=1350,sha256=file_hash(folder/"graph.png")),
                  page=dict(width=9600,height=2700,resx=720,resy=360,ratio=16/9,
                            layer=dict(unit=1,left=12,top=10,width=70,height=60)))
    if edit:
        edit(layout)
    persist(folder/"layout.json",layout)
    generated = {name:file_hash(folder/name) for name in names}
    for name in files:
        shutil.copyfile(folder/name,folder/"delivery"/name)
    hashes.update({("delivery/"+n if n in files else n):h for n,h in generated.items()})
    hashes["evidence.json"]=persist(folder/"evidence.json",dict(
        plan_id=plan_id,status="NATIVE_VERIFIED_VISUAL_PENDING",native_execution="FINISHED",
        files=files,project_sha256=generated["project.opju"],generated_sha256=generated,
        sha256={**generated,"rows.csv":hashes["rows.csv"]},fixture="SIMULATED"))
    persist(folder/"published.json",dict(schema="studio.published/1",status="done",action="native",
            plan_id=plan_id,native_execution="FINISHED",sha256=hashes))
    return folder


class Wide(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.runs=self.folder/"runs"
        self.app=Studio(SOURCE,runs=self.runs,allow_native=True)

    def cli(self,path,q,flags=None):
        result=prepare(path,q,runs=self.runs)
        with redirect_stdout(io.StringIO()) as output:
            rc=agent_entry.main([str(path),*(flags or ["--request",json.dumps(q)])])
        self.assertEqual(rc,2 if result["status"]=="REJECTED" else 0)
        self.assertEqual(json.loads(output.getvalue()),result)
        self.assertEqual(result["native_execution"],"NOT_EXECUTED")
        return result

    def test_media_style_and_identity(self):
        for formats in FORMATS:
            for preset in ("clean","talk","mono"):
                q=dict(XY,preset=preset,formats=formats)
                before=prepare(SOURCE,q)["plan"]
                after=self.cli(SOURCE,dict(q,page="16:9"),
                    ["--x",q["x"],"--y",q["y"],"--data-kind","SIMULATED","--page","16:9",
                     "--preset",preset,"--formats",*formats])["plan"]
                self.assertEqual(after["delivery"]["layout"],WIDE)
                self.assertEqual(after["delivery"]["files"],["project.opju",*["graph."+f for f in formats]])
                self.assertEqual([k for k in after["digests"] if after["digests"][k]!=before["digests"][k]],
                                 ["delivery"])
                self.assertEqual(after["plan_id"],digest({k:v for k,v in after.items() if k not in ("plan_id","digests")}))
                self.assertEqual(revise_plan(before,{"page":"16:9"})["plan"],after)
                if "pdf" in formats:
                    single=prepare(SOURCE,dict(q,page="85mm"))["plan"]
                    self.assertEqual(revise_plan(single,{"page":"16:9"})["plan"],after)
                    self.assertEqual(revise_plan(after,{"page":"85mm"})["plan"],single)
        self.assertNotIn("layout",before["delivery"])
        self.assertEqual(before["delivery"]["page"],"origin_default")

    def test_invalid(self):
        for edit in ([dict(page=v) for v in ("16∶9","16x9","wide","16:9 ",169,True,None,["85mm","16:9"])]
                     + [dict(layout=WIDE),dict(width_px=2400),dict(formats=[]),dict(formats=["pdf","pdf"]),
                        dict(page="85mm",formats=["png"]),dict(style_overrides={"y1":{"page":"16:9"}})]):
            with self.subTest(edit=edit):
                q={**Q,**edit}
                self.assertEqual(self.cli(SOURCE,q)["status"],"REJECTED")
                with self.assertRaises(ChoiceError):
                    draft(self.app,q)
                with self.assertRaises(ChoiceError):
                    self.app.preview(self.app.session_id,q)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(agent_entry.main([str(SOURCE),"--page","85mm","--page","16:9"]),2)

    def test_draft_preview_and_preset(self):
        app=self.app
        seed=draft(app,dict(page="16:9",preset="mono",formats=["png"]))
        self.assertEqual(seed["missing"],["x","y"])
        self.assertEqual(seed["choice"]["page"],"16:9")
        prepared=prefill(app,Q)
        comparison=app.preview(app.session_id,Q)
        self.assertEqual(comparison["delivery"],prepared["delivery"])
        self.assertEqual(comparison["delivery"]["layout"],WIDE)
        self.assertIsNone(app.current)
        self.assertNotIn("token",comparison)
        o=app.offer(app.session_id,Q)
        ref=app.save_style(app.session_id,o["plan_id"],"模拟宽屏风格")["ref"]
        saved=app.read_style(ref)
        self.assertFalse(set(saved).intersection({"page","layout"}))
        regular=app.preview(app.session_id,dict(XY,style_ref=ref))
        self.assertEqual(regular["delivery"]["page"],"origin_default")
        self.assertEqual(app.preview(app.session_id,dict(Q,style_ref=ref))["delivery"]["layout"],WIDE)
        app.offer(app.session_id,XY)
        with self.assertRaises(ChoiceError):
            app.confirm(o["token"],o["plan_id"],"plan")

    def test_series_segments_and_analysis(self):
        book=self.folder/"SIMULATED_book.xlsx"
        book.write_bytes(workbook(parts()))
        channels=ROOT/"examples/SIMULATED_sensor_channels.csv"
        multi=dict(data_kind="SIMULATED",x="时间 [s]",y=[f"通道 {s} [mV]" for s in "CAB"],
                   labels=list("CAB"),y_quantity="电压")
        error=dict(XY,kind="linesymbol",connect=True,connect_reason="按实际采集顺序连接段内各点",
                   segments=[dict(start=2,end=6,label="升温"),dict(start=7,end=11,label="降温")],
                   error_column="半宽 [mV]",error_source="模拟仪器逐点记录",error_definition="给定的对称绝对半宽")
        fit={k:v for k,v in REQ.items() if k!="standards_only"}
        fit.update(fit="calibration",fit_reason="模拟方法明确指定线性标准曲线")
        for path,req in ((book,dict(**REGION,**BASE)),(channels,multi),(SOURCE,error),(CSV,fit),(CSV,REQ)):
            with self.subTest(name=path.name):
                q=dict(req,page="16:9")
                plan=self.cli(path,q)["plan"]
                self.assertEqual(plan["delivery"]["layout"],WIDE)
                self.assertEqual(plan["data_analysis"],prepare(path,req)["plan"]["data_analysis"])
                app=Studio(path,runs=self.runs)
                self.assertEqual(prefill(app,q)["plan_id"],plan["plan_id"])
                choice={k:v for k,v in q.items() if k not in ("sheet","cell_range")}
                folder=publish(app,choice)
                reopened=Studio(path,runs=self.runs)
                self.assertEqual(resume(reopened,folder.name)["plan_id"],plan["plan_id"])
                self.assertFalse((folder/"layout.json").exists())
                self.assertEqual(read(folder/"evidence.json")["native_execution"],"NOT_EXECUTED")

    def test_publication_and_missing_files(self):
        for formats in FORMATS:
            app=self.app
            folder=fixture(app,dict(Q,formats=formats))
            self.assertEqual(resume(app,folder.name)["delivery"]["layout"],WIDE)
            self.assertIn(folder.name,[r["run_id"] for r in versions(app) if r["page"]=="16:9"])
            for name in ("layout.json","graph.pdf","graph.png","input_snapshot.csv","evidence.json",
                         "published.json","plan.json","confirmation.json","rows.csv","delivery/graph."+formats[0]):
                file=folder/name
                saved=file.read_bytes()
                file.write_bytes(saved+b"SIMULATED replacement")
                with self.assertRaises(ChoiceError):
                    resume(app,folder.name)
                file.write_bytes(saved)
            (folder/"origin-original.pdf").write_bytes(b"SIMULATED unexpected")
            with self.assertRaises(ChoiceError):
                resume(app,folder.name)
            self.assertIsNone(app.current)
            self.assertIsNone(app.proposal)

    def test_resealed_layout(self):
        # Recompute all outer hashes to isolate the actual internal layout checks.
        for section,key,value in (("png","width",2399),("png","height",1351),("png","sha256","0"*64),
                                  ("final","min_font_pt",11.999),("final","height_mm",-180),
                                  ("final","sha256","a"*64),("final","width_mm",321.61),
                                  ("page","ratio",1.1),("page","height",5400),("page","resx",360),
                                  ("page","resy",False),("profile","purpose","scaled"),
                                  ("profile","min_font_pt",11),("page","width",None)):
            with self.subTest(section=section,key=key):
                folder=fixture(self.app,Q,edit=lambda obj:obj[section].update({key:value}))
                with self.assertRaises(ChoiceError):
                    resume(self.app,folder.name)
                self.assertIsNone(self.app.proposal)
        for mutate in (lambda obj:obj.pop("page"),lambda obj:obj["page"].pop("resx"),
                       lambda obj:obj.update(engine="Origin export + pypdf uniform scaling"),
                       lambda obj:obj.update(scale=1),lambda obj:obj["page"]["layer"].update(top=40),
                       lambda obj:obj["final"]["text_margins_pt"].update(left=0)):
            folder=fixture(self.app,Q,edit=mutate)
            with self.assertRaises(ChoiceError):
                resume(self.app,folder.name)
        wrong=fixture(self.app,Q,pixels=(1920,1080))
        with self.assertRaises(ChoiceError):
            resume(self.app,wrong.name)
        for w in (318.4,321.6):
            valid=fixture(self.app,Q,edit=lambda obj:obj["final"].update(width_mm=w))
            self.assertEqual(resume(self.app,valid.name)["delivery"]["page"],"16:9")


if __name__=="__main__":
    unittest.main()
