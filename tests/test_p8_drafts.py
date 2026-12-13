"""SIMULATED. No server, shell launch or native worker."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT),str(ROOT/"tests")]
from studio.drafts import draft, suggestions
from studio.review import prefill
from studio.selection import Studio, ChoiceError
from test_p6a_offline import workbook, parts, REGION, X, Y, Y2

MONO = {"preset":"mono","formats":["pdf"]}
DEMO = ROOT/"examples/SIMULATED_sensor_channels.csv"


class DraftTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.runs = self.folder/"runs"
        self.app = Studio(DEMO,runs=self.runs)

    def test_partial_and_complete(self):
        app = self.app
        group = suggestions(app.source)["groups"][0]["choice"]
        self.assertEqual(group["x"],"时间 [s]")
        self.assertEqual(group["y"],app.source["headers"][2:])
        self.assertEqual(group["y_quantity"],"电压")
        old = app.offer(app.session_id,dict(**group,data_kind="SIMULATED"))
        with patch.object(app,"offer",side_effect=AssertionError):
            seed = draft(app,MONO)
            self.assertEqual(seed["choice"],dict(**MONO,data_kind="SIMULATED"))
            self.assertEqual(seed["missing"],["x","y"])
            self.assertEqual(seed["suggestions"]["choice"],{"x":"时间 [s]"})
            self.assertEqual(draft(app,dict(MONO,x=group["x"]))["missing"],["y"])
            pair = dict(MONO,x=group["x"],y=group["y"])
            self.assertEqual(draft(app,pair)["missing"],["y_quantity","labels"])
            full = draft(app,{**MONO,**group})
            self.assertEqual(full["missing"],[])
            self.assertIsNone(full["plan_id"])
            self.assertNotIn("token",full)
            self.assertIsNone(app.current)
            self.assertEqual(app.proposal,(app.session_id,full))
        with self.assertRaises(ChoiceError):
            app.confirm(old["token"],old["plan_id"],"plan")
        with self.assertRaises(ChoiceError):
            prefill(app,dict(MONO,data_kind="SIMULATED"))
        self.assertFalse(self.runs.exists())

    def test_ambiguous_columns(self):
        path = self.folder/"SIMULATED_reverse.csv"
        path.write_text("备注,编号,阶段,信号 [mV],温度 [K],半宽 [mV]\n"
                        "1,1,升温,0,301,1\n2,2,升温,1,302,1\n3,3,降温,2,302,2\n4,4,降温,1,301,1\n","utf8")
        s = suggestions(self.app.load(path)["source"])
        self.assertEqual(s["choice"],dict(x="温度 [K]",y="信号 [mV]"))
        self.assertEqual(s["stages"][0]["segments"][1],dict(label="降温",start=4,end=5))
        path.write_text("编号,A,B,C,D\n1,1,1,1,1\n2,2,2,2,2\n","utf8")
        self.app.load(path)
        seed = draft(self.app,dict(x="A",y="B"))
        self.assertEqual(seed["missing"],["x_unit","y_unit"])
        self.assertEqual(seed["suggestions"]["choice"],{})

    def test_xlsx(self):
        path = self.folder/"SIMULATED_area.xlsx"
        path.write_bytes(workbook(parts()))
        app = Studio(path,runs=self.runs)
        self.assertEqual(draft(app,MONO)["missing"],["sheet","cell_range"])
        self.assertEqual(draft(app,dict(MONO,sheet=REGION["sheet"]))["missing"],["cell_range"])
        for options in (dict(sheet="not present"),dict(cell_range="A0:AAA"),dict(kind="bad")):
            with self.assertRaises(ChoiceError):
                draft(app,options)
        seed = draft(app,dict(MONO,**REGION,x=X))
        self.assertEqual(seed["missing"],["y"])
        self.assertEqual(seed["cell_range"],REGION["cell_range"])
        self.assertTrue(seed["suggestions"]["stages"])
        with self.assertRaises(ChoiceError):
            draft(app,dict(MONO,expected_range_sha256="x"))
        self.assertFalse(draft(app,dict(MONO,x=X,y=Y))["missing"])

    def test_metadata_qualifiers_and_stage(self):
        for header in ("信号 (批次甲) [mV]", "电压（编号 M） [mV]", "信号 [mV] (group A)",
                       "样品信号（批号 M1） [mV]"):
            path = self.folder/"SIMULATED_stages.csv"
            path.write_text(f"过程编号,温程,时间 [s],{header},备注\n100,升,0,1,9\n100,升,1,2,9\n"
                            "101,降,2,2,8\n101,降,3,1,8\n","utf8")
            result = suggestions(self.app.load(path)["source"])
            self.assertEqual(result["choice"],{"x":"时间 [s]","y":header})
            self.assertEqual([c["header"] for c in result["stages"]],["温程"])
            self.assertEqual(result["stages"][0]["segments"][1]["start"],4)

    def test_xlsx_unit_fields(self):
        entries=parts()
        key="xl/sharedStrings.xml"
        entries[key]=entries[key].replace(" [mm]","").replace(" [N]","")
        path=self.folder/"SIMULATED_units.xlsx"
        path.write_bytes(workbook(entries))
        app=Studio(path,runs=self.runs)
        q=dict(x="位移",y="力")
        seed=draft(app,dict(**REGION,**q))
        self.assertEqual(seed["missing"],["x_unit","y_unit"])
        self.assertIn("F4",seed["diagnostics"][1]["location"])
        self.assertEqual(draft(app,dict(q,x_unit="mm"))["missing"],["y_unit"])
        error=dict(q,x_unit="mm",y_unit="N",error_column="半宽",error_source="模拟仪器",
                   error_definition="与读数同单位的逐点对称绝对半宽")
        self.assertEqual(draft(app,error)["missing"],["error_unit"])

    def test_pinned_appearance(self):
        app = self.app
        q = dict(**suggestions(app.source)["groups"][0]["choice"],data_kind="SIMULATED",preset="mono")
        offer = app.offer(app.session_id,q)
        ref = app.save_style(app.session_id,offer["plan_id"],"模拟风格")["ref"]
        seed = draft(app,dict(style_ref=ref))
        self.assertEqual((seed["preset"],seed["preset_name"]),("mono","模拟风格"))
        self.assertEqual(seed["choice"]["preset"],"mono")
        self.assertNotIn("y",seed["choice"])
        self.assertIsNone(app.current)
        with self.assertRaises(ChoiceError):
            draft(app,dict(style_ref=ref,preset="clean"))

    def test_invalid_never_pending(self):
        for change in (dict(unknown=True),dict(fit="spline"),dict(acknowledge_similar_roles=True),
                       dict(data_kind="MEASURED"),dict(x="时间 [s]",x_unit="K"),dict(x="missing"),
                       dict(expected_sha256="0"*64),dict(preset="bad"),dict(formats=["png"],page="85mm"),
                       dict(style_ref={}),dict(style_overrides={"y1":{"color":"#FFFFFF"}}),
                       dict(kind="line",connect_reason="不连线"),dict(token="x")):
            with self.subTest(change=change),self.assertRaises(ChoiceError):
                draft(self.app,change)
            self.assertIsNone(self.app.current)
            self.assertIsNone(self.app.proposal)
        path = self.folder/"SIMULATED_scale.csv"
        path.write_text("甲 [mM],乙［μM］\n1,1000\n2,2000\n","utf8")
        self.app.load(path)
        with self.assertRaises(ChoiceError):
            draft(self.app,dict(y=["甲 [mM]","乙［μM］"],y_unit="mM"))
        path.write_text("甲,乙\n1,2\n","utf8")
        with self.assertRaises(ChoiceError):
            draft(self.app,MONO)


if __name__=="__main__":
    unittest.main()
