"""Synthetic end-to-end selection and native contract checks. Never starts Origin."""
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio import native, native_replicates as rep
from studio.artifacts import generated_names
from studio.selection import Studio, ChoiceError
from studio.web import App


def fixture(name):
    path=ROOT/"examples"/("SIMULATED_"+name+".csv")
    return path,json.loads(path.with_suffix(".json").read_text("utf8"))


class Study(unittest.TestCase):
    def setUp(self):
        self.area=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(self.area.cleanup)
        self.runs=Path(self.area.name)/"runs"

    def confirmed(self,name,mode=None):
        path,q=fixture(name)
        if mode:
            r=q["replicates"]
            r["mode"]=mode
            if mode=="raw":
                del r["independent"],r["reason"]
        s=Studio(path,runs=self.runs)
        a=s.offer(s.session_id,q)
        root=s.confirm(a["token"],a["plan_id"],"plan")
        return json.loads((root/"plan.json").read_text("utf8")),root

    def test_phased_columns_rebind_each_stage_to_one_original_y(self):
        plan,root=self.confirmed("phased")
        native.validate_xy(plan,root)
        output=json.loads((root/"validation.json").read_text("utf8"))
        self.assertEqual(output['ranges'],[[1,1,4],[1,5,8],[1,9,12],[1,13,16]])
        chart=plan["chart_semantics"]
        self.assertEqual([t['y']['column'] for t in chart["traces"]],[5,5,2,2])
        self.assertEqual([t['source_rows'] for t in chart["traces"]],[[2,3,4,5],[6,7,8,9]]*2)
        self.assertNotIn([5,6],[e for t in chart['traces'] for e in t['edges']])
        task=json.loads((root/"task.json").read_text("utf8"))
        self.assertEqual(task["phases"]["values"],["升温","降温"])

    def test_phased_wrong_columns_keys_and_neighbors_never_reach_origin(self):
        plan,root=self.confirmed("phased")
        for prop in ["stage_key","sample_key","pair","label","trace_column","axis_order","lost_value",
                     "source_cell","stage_order","duplicate_axis","gap","wrong_kind"]:
            x=deepcopy(plan)
            d,c=x['data_analysis'],x['chart_semantics']
            t=c['traces'][1]
            if prop=="stage_key":t['key']['phase']="升温"
            elif prop=="sample_key":t['key']['sample']="乙"
            elif prop=="pair":t['edges'][0]=[5,6]
            elif prop=="label":t['label']=c['legend'][1]['label']="另一个阶段"
            elif prop=="trace_column":t['y']=c['traces'][3]['y']
            elif prop=="axis_order":c['y_columns'].reverse()
            elif prop=="lost_value":d['rows'][2]['y']+=1
            elif prop=="source_cell":d['source_rows'][4]['cells'][2]="升温"
            elif prop=="stage_order":d['phases']['values'].reverse()
            elif prop=="duplicate_axis":d['phases']['axes'][1]=d['phases']['axes'][0]
            elif prop=="gap":t['first']+=1
            elif prop=="wrong_kind":c['kind']='line'
            with self.subTest(prop=prop),self.assertRaises(ChoiceError):
                native.validate_xy(x,root)
            self.assertFalse((root/"task.json").exists())

    def test_four_keys_same_order_disjoint_paths(self):
        path,q=fixture("partition")
        s=Studio(path,runs=self.runs)
        app=App(s)
        keys=dict(session=s.session_id,sample_column="样品",cycle_column="循环",condition_column=None)
        result=app.dispatch("partition-options",keys)
        self.assertEqual([g["source_rows"] for g in result["groups"]],[[2,4,6],[3,5,7],[8,10,12],[9,11]])
        self.assertIsNone(s.current)
        self.assertFalse(self.runs.exists())
        for value in ("样品",[],None,"不存在"):
            with self.assertRaises(ChoiceError):
                app.dispatch("partition-options",dict(keys,cycle_column=value))
        plan,root=self.confirmed("partition")
        native.validate_xy(plan,root)
        item=json.loads((root/"validation.json").read_text("utf8"))
        self.assertEqual(item["ranges"],[[1,1,3],[1,4,6],[1,7,9],[1,10,11]])
        traces=plan["chart_semantics"]["traces"]
        self.assertEqual(sum(len(t["edges"]) for t in traces),7)
        self.assertEqual(traces[0]["edges"],[[2,4],[4,6]])
        self.assertEqual([r["x"] for r in plan["data_analysis"]["rows"][3:6]],[0,2,1])

    def test_real_values_but_false_attachments_or_edges_are_refused(self):
        plan,root=self.confirmed("partition")
        for kind in ("edges","source_rows","label","key","range","value","request"):
            x=deepcopy(plan)
            first=x["chart_semantics"]["traces"][0]
            if kind=="edges":
                first["edges"][-1]=[4,8]
            if kind=="source_rows":
                first["source_rows"][-1]=8
            if kind=="label":
                first["label"]="乙一圈"
            if kind=="key":
                first["key"]["cycle"]="2"
            if kind=="range":
                first["last"]+=1
            if kind=="value":
                x["data_analysis"]["rows"][0]["x"]=9
            if kind=="request":
                x["data_analysis"]["partition"]["sample_column"]="电压 [mV]"
            with self.subTest(kind=kind),self.assertRaises(ChoiceError):
                native.validate_xy(x,root)
        self.assertFalse((root/"validation.json").exists())

    def test_unit_ids_and_summary_columns(self):
        for layout in ("long","wide"):
            for mode in ("mean_sd","mean_sem","raw"):
                with self.subTest(layout=layout,mode=mode):
                    plan,root=self.confirmed("replicates_"+layout,mode)
                    native.validate_xy(plan,root)
                    data=plan["data_analysis"]
                    spec=data["replicates"]
                    self.assertIn("replicates.txt",generated_names(plan))
                    self.assertIn("replicates.json",generated_names(plan))
                    self.assertTrue(rep.metadata(data)["Level count"].startswith("Levels = "))
                    self.assertFalse(rep.metadata(data)["Y columns"].isdigit())
                    columns=rep.matrix(data)
                    self.assertEqual(len(columns[0]),len(data["rows"]))
                    refs=rep.links(data)
                    self.assertEqual(len(refs[-1]),sum(z["n"] for z in spec["levels"]))
                    self.assertEqual(len(set(refs[-1])),len(refs[-1]))
                    if mode=="raw":
                        self.assertFalse(rep.formulas(spec))
                        self.assertNotIn("error",data)
                        self.assertEqual(len(columns[0]),len(refs[-1]))
                    else:
                        self.assertEqual(columns[1][0],2)
                        self.assertEqual(columns[3][0],3)
                        self.assertEqual(columns[4][0],2)
                        self.assertAlmostEqual(columns[2][0],1 if mode=="mean_sd" else 1/math.sqrt(3))
                        self.assertEqual(columns[2][1],0)
                        self.assertIn("sum(G:I)_sd",rep.formulas(spec).values())
                        self.assertEqual(refs[-1][:3],["G1","H1","I1"])
                        changed=rep.matrix(data,5)
                        self.assertEqual(changed[1][1:],columns[1][1:])
                        self.assertEqual(changed[2][1:],columns[2][1:])
                        self.assertNotEqual(changed[2][0],columns[2][0])
                        if layout=="long":
                            self.assertIsNone(columns[8][1])
                            self.assertEqual([g["level"] for g in spec["levels"]][:2],["01","1"])

    def test_derived_statistics_and_csv_identity_protected(self):
        plan,root=self.confirmed("replicates_long")
        for change in ("source_row","n","identity","observations","formula","h","units","slot","title"):
            val=deepcopy(plan)
            d=val["data_analysis"]
            level=d["replicates"]["levels"][0]
            if change=="source_row":level["source_rows"][0]+=1
            if change=="n":level["n"]=77
            if change=="identity":level["observations"][0]["unit_id"]="else"
            if change=="observations":level["observations"][1]["y"]+=0.5
            if change=="formula":level["sd"]=0
            if change=="h":d["rows"][0]["h"]+=1
            if change=="units":d["error"]["unit"]="s"
            if change=="slot":d["error_bindings"][0]["error_plot"]=3
            if change=="title":d["y"].update(quantity="水平",quantity_source="request")
            with self.subTest(change=change),self.assertRaises(ChoiceError):
                native.validate_xy(val,root)
        with (root/"rows.csv").open("a",encoding="utf8") as out:
            out.write("0,0,0\n")
        with self.assertRaises(ChoiceError):
            native.validate_xy(plan,root)

    def test_equivalent_worksheet_values_and_edit_mapping(self):
        plan,root=self.confirmed("replicates_long")
        d=plan["data_analysis"]
        for edit in (None,5.0):
            mat=rep.matrix(d,edit)
            obs=dict(x=mat[0],y=mat[1],statistics=dict(columns=mat,input_edit=(
                dict(before=1,after=edit,cell="G1") if edit else None),
                formulas={chr(65+k):v for k,v in rep.formulas(d["replicates"]).items()}),
                errors=[{"h":mat[2]}])
            checked=rep.verified_values(obs,d,edit is not None)
            self.assertEqual(checked["rows"][0]["y"],mat[1][0])
            self.assertEqual(checked["rows"][0]["h"],mat[2][0])
            bad=deepcopy(obs);bad["errors"][0]["h"]=list(reversed(mat[2]))
            with self.assertRaises(ChoiceError):
                rep.verified_values(bad,d,edit is not None)
            bad=deepcopy(obs);bad["statistics"]["columns"][8][1]=0
            with self.assertRaises(ChoiceError):
                rep.verified_values(bad,d,edit is not None)


if __name__=="__main__":
    unittest.main()
