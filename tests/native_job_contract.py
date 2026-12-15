"""SIMULATED two-table worker validation without importing Origin."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import native, native_job
from studio.guard import GuardedSession
from studio.selection import Studio,ChoiceError
from studio.workbook_demo import job_workbook
from test_p11_offline import Q, RAW, choice


class NativeComposition(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_job_")
        self.addCleanup(temp.cleanup)
        self.directory=Path(temp.name)
        self.path=self.directory/"SIMULATED_job.xlsx"
        self.path.write_bytes(job_workbook()[0])

    def saved(self, q=Q):
        s=Studio(self.path,runs=self.directory/"runs")
        s.select_range(s.session_id,q["sheet"],q["cell_range"])
        o=s.offer(s.session_id,choice(q))
        plan=s.current["plan"]
        return plan,s.confirm(o["token"],o["plan_id"],"plan")

    def test_method_and_source_checked_again_before_creation(self):
        p,out=self.saved()
        p["data_analysis"]["job"]["reason"]="方法仅适用于 650 nm，同组实测端点线性校正。"
        with self.assertRaises(ChoiceError):
            native_job.validate(p,out)
        self.assertFalse((out/"task.json").exists())

    def test_report_identifies_declared_stock_codes(self):
        p,out=self.saved()
        d=p["data_analysis"]
        mapping="P = Fe³⁺，Q = 钛铁试剂"
        d["job"]["species_basis"]=mapping
        view=dict(columns=native_job.columns(d),pages={},formulas=native_job.formulas(d))
        record=native_job.report(p,view,{})
        self.assertEqual(record["species_basis"],mapping)
        self.assertIn(mapping,native_job.report_text(record))

    def test_two_pages_and_key_columns(self):
        p,out=self.saved()
        native.validate_xy(p,out)
        d=p["data_analysis"]
        cols=native_job.columns(d)
        self.assertEqual(len(cols),20)
        self.assertEqual(cols[5],list(range(5,27,2))+list(range(6,27,2)))
        self.assertEqual(cols[13][:2],[7,16])
        self.assertEqual(cols[15][:3],['"01"','"02"','"03"'])
        self.assertEqual([col[16] for col in cols[6:8]],[10.,10.])
        self.assertEqual(cols[0][16],.5)
        self.assertAlmostEqual(cols[3][16],.49)
        self.assertAlmostEqual(cols[3][17],.49)
        self.assertEqual(native_job.page_names(d),["StudioGraph","Corrected"])
        self.assertEqual(set(native.generated_names(p)),{
            "project.opju","graph.png","graph.pdf","corrected.png","corrected.pdf","job.json","job.txt"})
        self.assertTrue(all(ref in native_job.formulas(d)[2] for ref in
                            ("col(B)[1]","col(B)[11]","col(B)[12]","col(B)[22]")))

    def test_raw_page_and_inverse_axis(self):
        q=deepcopy(Q);q["job"]["fraction"]="metal"
        left,folder=self.saved(q);native.validate_xy(left,folder)
        right,folder=self.saved();native.validate_xy(right,folder)
        a,b=[native_job.columns(t["data_analysis"]) for t in (left,right)]
        for i in range(22):
            self.assertAlmostEqual(a[0][i]+b[0][i],1)
            self.assertAlmostEqual(a[3][i],b[3][i])
        raw,out=self.saved(RAW);native.validate_xy(raw,out)
        self.assertEqual(native_job.page_names(raw["data_analysis"]),["StudioGraph"])
        self.assertFalse(any("corrected" in v for v in native.generated_names(raw)))
        self.assertNotIn("col(B)",native_job.formulas(raw["data_analysis"])[2])

    def test_reject_wrong_pair_before_launch(self):
        for path,value in (
            (("data_analysis","rows",0,"sample"),"1"),
            (("data_analysis","rows",2,"recipe_row"),500),
            (("data_analysis","rows",3,"recipe_cell_refs",2),"G4"),
            (("data_analysis","rows",1,"x"),.3),
            (("data_analysis","rows",0,"metal_mol"),.01),
            (("data_analysis","rows",2,"corrected"),.4),
            (("data_analysis","rows",3,"baseline"),.1),
            (("data_analysis","job","conditions","wavelength_nm"),280),
            (("data_analysis","job","recipe_range_sha256"),"0"*64),
            (("chart_semantics","traces",0,"recipe_rows",0),1),
            (("chart_semantics","traces",1,"first"),10),
            (("chart_semantics","legend",0,"label"),"not the requested group"),
        ):
            with self.subTest(path=path):
                plan,out=self.saved()
                nested=plan
                for k in path[:-1]:
                    nested=nested[k]
                nested[path[-1]]=value
                with self.assertRaises(ChoiceError):
                    native.validate_xy(plan,out)

    def test_edit_interactions_and_formula_ownership(self):
        p,_=self.saved()
        data=p["data_analysis"]
        expected=native_job.columns(data)
        inside=native_job.columns(data,{(1,1):expected[1][1]+.125})
        anchor=native_job.columns(data,{(0,1):expected[1][0]+.125})
        self.assertEqual(expected[2],inside[2])
        self.assertAlmostEqual(inside[3][1]-expected[3][1],.125)
        self.assertEqual(anchor[3][0],0)
        self.assertAlmostEqual(anchor[3][1]-expected[3][1],-.1125)
        self.assertEqual([v[11:] for v in expected],[v[11:] for v in anchor])
        sheet=MagicMock(rows=22,cols=20)
        sheet.to_list.side_effect=expected.__getitem__
        sheet.get_labels.return_value=list(native_job.UNITS)
        formulas=native_job.formulas(data)
        objects=[MagicMock() for _ in range(20)]
        for i,obj in enumerate(objects):
            obj.GetStrProp.return_value=formulas.get(i,"")
        sheet.obj.__getitem__.side_effect=objects.__getitem__
        native_job.inspect_sheet(sheet,expected,formulas)
        objects[2].GetStrProp.return_value="col(B)"
        with self.assertRaises(ChoiceError):
            native_job.inspect_sheet(sheet,expected,formulas)

    def test_second_graph_identity(self):
        s=GuardedSession(self.directory,table=object(),host=object())
        s.sheets=["XYData"]
        s.graph=True
        s.series_count=2
        op=s.op=MagicMock()
        op.po.OPT_WORKSHEET=2;op.po.OPT_GRAPH=3
        def window(name,kind):
            w=MagicMock();w.GetName.return_value=name;w.GetType.return_value=kind
            return w
        book=MagicMock();book.lname=s.tag
        w=MagicMock();w.name="XYData"
        op.find_book.return_value=book
        book.__iter__.return_value=[w]
        graphs={}
        for k,label in (("StudioGraph","_plot"),("Corrected","_corrected")):
            g=MagicMock();g.lname=s.tag+label;g.__len__.return_value=1
            g.__getitem__.return_value.plot_list.return_value=[object(),object()]
            graphs[k]=g
        op.find_graph.side_effect=graphs.get
        windows=[window("StudioData",2),window("StudioGraph",3),window("Corrected",3)]
        op.po.GetPages.return_value=windows
        with self.assertRaises(RuntimeError):
            s._contents()
        s.corrected_count=2;s._contents()
        for invalid in (windows[:2],windows+[window("other",3)]):
            op.po.GetPages.return_value=invalid
            with self.assertRaises(RuntimeError):
                s._contents()
        op.po.GetPages.return_value=windows
        graphs["Corrected"].lname="foreign"
        with self.assertRaises(RuntimeError):
            s._contents()


if __name__=="__main__":
    unittest.main()
