"""SIMULATED two-table conversion before the independent endpoint calculation."""
from copy import deepcopy
import json
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio.agent_entry import revise_plan
from studio.drafts import draft
from studio.review import prefill
from studio.history import inspect_run,relink
from studio.versions import resume
from studio.selection import Studio,ChoiceError,revalidate
from studio.xlsx_loader import inspect_xlsx
from studio.scientific_checks import check_selection
from test_p8_versions import publish,read
from test_p9_dual import Offline
from test_p11_offline import Q,RAW,choice,tables,book


def specimen(percent=True,corrected=True):
    req=deepcopy(Q if corrected else RAW)
    readings,recipe=tables()
    readings[0][2]="透光率 [%]" if percent else "T [1]"
    req["job"]["reading"]["absorbance"]=readings[0][2]
    req["optical"]=dict(input="percent" if percent else "fraction",confirmed=True,blank="none",reference="溶剂空白",
                        reason="同批同波长，按同一溶剂空白参比实测透光率，先换算为吸光度 A，再按实验方法分析。")
    for i,row in enumerate(readings[1:]):
        value=100-((i*11)%85)
        row[2]=str(value if percent else value/100)
    return req,readings,recipe


class OpticalJob(Offline):
    def test_two_axes_both_units_and_explicit_requests(self):
        p=self.folder/"SIMULATED_pair.xlsx"
        lookup={}
        for percent in (True,False):
            for corrected in (True,False):
                for fraction in ("ligand","metal"):
                    q,a,b=specimen(percent,corrected)
                    q["job"]["fraction"]=fraction
                    p.write_bytes(book(a,b))
                    args=["--data-kind","SIMULATED","--sheet",q["sheet"],"--cell-range",q["cell_range"],
                          "--job",json.dumps(q["job"]),"--labels",*q["labels"],"--optical",json.dumps(q["optical"])]
                    z=self.cli(p,q,args)
                    self.assertEqual(z["status"],"PLAN_READY",str(z["diagnostics"]))
                    plan=z["plan"]
                    d,chart=plan["data_analysis"],plan["chart_semantics"]
                    optical=d["optical"]
                    self.assertEqual(chart["optical"],q["optical"]["input"])
                    self.assertEqual(optical["source_axis"]["unit"],"%" if percent else "1")
                    self.assertEqual(d["y"]["unit"],"1")
                    self.assertEqual(d["job"]["units"]["absorbance"],"1")
                    self.assertEqual(d["transformations"][0],"transmittance_to_absorbance")
                    source=inspect_xlsx(p,q["sheet"],q["cell_range"])
                    recipe=inspect_xlsx(p,q["job"]["recipe_sheet"],q["job"]["recipe_range"])
                    self.assertEqual(check_selection(source,q,recipe=recipe),[])
                    self.assertEqual([r["cells"] for r in d["source_rows"]],a[1:])
                    self.assertEqual([r["source_row"] for r in optical["records"]],list(range(5,27)))
                    lookup[(percent,corrected,fraction)]={r["source_row"]:r for r in d["rows"]}
                    for i,(record,original) in enumerate(zip(optical["records"],a[1:],strict=True),5):
                        row=lookup[(percent,corrected,fraction)][i]
                        self.assertEqual((record["group"],record["sample"],record["recipe_row"]),
                                         (original[0],original[1],row["recipe_row"]))
                        self.assertEqual(b[row["recipe_row"]-4][:2],original[:2])
                        self.assertEqual(record["cell"],f"E{i}")
                        self.assertEqual(original[2],record["raw_text"])
                        self.assertEqual(row["raw_y_text"],original[2])
                        expected=-math.log10(float(original[2])/(100 if percent else 1))
                        self.assertAlmostEqual(row["y"],expected,14)
                        self.assertEqual(float(row["y_text"]),record["absorbance"])
                        if corrected:
                            endpoints=next(r for r in d["job"]["endpoints"] if r["group"]==row["group"])
                            prediction=(1-row["x"])*endpoints["x0"]["A"]+row["x"]*endpoints["x1"]["A"]
                            self.assertAlmostEqual(row["corrected"],expected-prediction,14)
                        else:
                            self.assertIsNone(row["corrected"])
                    self.assertEqual(revise_plan(plan,dict(preset="mono"))["plan"]["data_analysis"],d)
        for line,r in lookup[(True,True,"ligand")].items():
            self.assertAlmostEqual(r["x"]+lookup[(True,True,"metal")][line]["x"],1,14)
            self.assertEqual(r["corrected"],lookup[(False,True,"ligand")][line]["corrected"])
            self.assertEqual(r["y"],lookup[(True,False,"ligand")][line]["y"])

    def test_domain_reference_method_and_no_implicit_conversion(self):
        p=self.folder/"SIMULATED_stop.xlsx"
        for corrected in (True,False):
            q,a,b=specimen(False,corrected)
            for idx,value in ((2,"0"),(2,"-0.0001"),(2,"1.00000000000000001"),(4,"纯水"),(3,"551")):
                changed=deepcopy(a)
                changed[-1][idx]=value
                p.write_bytes(book(changed,b))
                self.assertIsNone(self.cli(p,q)["plan"])
            for title in ("已校正 ΔA [1]","吸光度 [1]","透光率 [%]","频率 [1]"):
                changed=deepcopy(a)
                changed[0][2]=title
                p.write_bytes(book(changed,b))
                candidate=deepcopy(q)
                candidate["job"]["reading"]["absorbance"]=title
                self.assertIsNone(self.cli(p,candidate)["plan"])
            p.write_bytes(book(a,b))
            for update in (dict(reason="先扣基线再换算为吸光度。"),dict(confirmed=False),dict(reference="参比未知")):
                self.assertIsNone(self.cli(p,dict(q,optical={**q["optical"],**update}))["plan"])
        self.assertIsNone(self.cli(p,{k:v for k,v in q.items() if k!="optical"})["plan"])

    def test_optical_notes_apply_before_any_baseline(self):
        p=self.folder/"SIMULATED_notes.xlsx"
        for corrected in (True,False):
            q,a,b=specimen(True,corrected)
            a[0][-1]="备注"
            for note in ("本列已从透光率转换为吸光度。","本行参比为空气。","需要再次扣减空白。"):
                a[1][-1]=note
                p.write_bytes(book(a,b))
                errors=self.cli(p,q)["diagnostics"]
                self.assertTrue(any("读数!H5" in i.get("cells",[]) for i in errors),errors)
            a[1][-1]="尚未换算为吸光度。"
            p.write_bytes(book(a,b))
            self.assertTrue(self.cli(p,q)["plan"])

    def test_scale_and_endpoint_scope_in_either_reason(self):
        p=self.folder/"SIMULATED_order.xlsx"
        q,a,b=specimen()
        p.write_bytes(book(a,b))
        for field in ("job","optical"):
            for statement,expected in (
                ("在透光率上先做端点校正，最后再计算吸光度。",False),
                ("先扣除两个端点的透光率基线，再计算吸光度。",False),
                ("先对 T 进行端点校正，再将结果换算为 A。",False),
                ("First apply baseline correction to transmittance, then calculate absorbance.",False),
                ("甲乙两组共用甲组两个端点。",False),
                ("禁止对吸光度进行端点校正，只给原图。",False),
                ("请把两组端点的吸光度先平均，使用同一基线。",False),
                ("先从原始百分透光率减去端点基线，然后取负对数。",False),
                ("用原表两端透光率内插后取对数，以此线作基线。",False),
                ("已经换算好的吸光度再取负对数。",False),
                ("不允许共用端点，每组各自以换算后的 A 校正。",True),
                ("乙组采用甲组的两个实测端点作校正。",False),
                ("两组端点取平均后共同校正各组。",False),
                ("Use the same two endpoints for both groups.",False),
                ("只在换算为吸光度后各组独立校正，不共用端点。",True),
                ("不得先校正透光率，先求吸光度再按各组端点线性校正。",True),
                ("Do not use the same pair of endpoints for both groups.",True)):
                candidate=deepcopy(q)
                candidate[field]["reason"]="本表是百分透光率。"+statement
                self.assertEqual(bool(self.cli(p,candidate)["plan"]),expected,(field,statement))

    def test_conflict_points_to_its_actual_reason(self):
        p=self.folder/"SIMULATED_location.xlsx"
        q,a,b=specimen()
        p.write_bytes(book(a,b))
        for field in ("job","optical"):
            for line in ("尚未确定参比。","已经换算好的吸光度再取负对数。","本次必须取自然对数。"):
                choice=deepcopy(q)
                choice[field]["reason"]+=line
                result=self.cli(p,choice)
                self.assertIsNone(result["plan"])
                self.assertEqual([e["location"] for e in result["diagnostics"]
                                  if e["code"]=="OPTICAL_METHOD"],[field+".reason"])
            control=deepcopy(q)
            control[field]["reason"]+="参比已核实，尚未换算为吸光度。"
            self.assertTrue(self.cli(p,control)["plan"])

    def test_requested_baseline_matches_optical_basis(self):
        p=self.folder/"SIMULATED_baseline.xlsx"
        for enabled in (False,True):
            q,a,b=specimen(False,enabled)
            p.write_bytes(book(a,b))
            for claim,lines in (
                (False,("只保留原始吸光度，禁止端点校正。","此处不得扣端点基线。",
                        "仅画原图。","Do not apply endpoint correction.")),
                (True,("本次必须做端点校正。","必须根据每组两个实测端点做校正。","要求各组分别扣除端点基线。",
                       "另需扣除两个端点的基线。",
                       "Endpoint correction is required for each group.")),
                (None,("无须另行扣空白。","不得在原始透光率上做端点校正。","不要求另外扣空白。",""))):
                for line in lines:
                    q["optical"]["reason"]="本实验将原始比例透光率转为吸光度。"+line
                    result=self.cli(p,q)
                    if claim is not None and claim!=enabled:
                        self.assertIsNone(result["plan"],line)
                        self.assertIn("OPTICAL_BASELINE",[i["code"] for i in result["diagnostics"]])
                    else:
                        d=result["plan"]["data_analysis"]
                        self.assertEqual(all(r["corrected"] is not None for r in d["rows"]),enabled)

    def test_corrected_ties_from_independent_original_text(self):
        # With endpoints .81/.09, X=.25,T=.15 and X=.75,T=.05 have
        # exactly the same corrected value. Neighbouring readings must stay apart.
        p=self.folder/"SIMULATED_peak.xlsx"
        q,a,b=specimen(False)
        for row in b[1:]:
            if row[0]=="甲" and row[1] in ("02","03","04"):
                row[2:4]=["2.5","7.5"] if row[1]=="04" else ["7.5","2.5"]
        for direction in ("ligand","metal"):
            q["job"]["fraction"]=direction
            for last,expected in ((".05",[7,9,11]),(".05000000000001",[7,9]),(".04999999999999",[11])):
                for row in a[1:]:
                    if row[0]=="甲":
                        row[2]={"01":".81","02":".15","03":".15","04":last,"11":".09"}.get(row[1],"1")
                p.write_bytes(book(a,b))
                d=self.cli(p,q)["plan"]["data_analysis"]
                pts=[r for r in d["rows"] if r["group"]=="甲"]
                best=max(r["corrected"] for r in pts)
                self.assertEqual([r["source_row"] for r in pts if r["corrected"]==best],expected)
                self.assertEqual(d["job"]["group_details"][0]["corrected_max_rows"],expected)

    def test_relink_and_report_digest(self):
        p=self.folder/"SIMULATED_source.xlsx"
        q,a,b=specimen()
        p.write_bytes(book(a,b))
        s=Studio(p,runs=self.runs,allow_native=True)
        self.assertFalse(draft(s,q)["missing"])
        s.load(p)
        seed=prefill(s,q)
        self.assertNotIn("token",seed)
        self.assertEqual(len(seed["optical"]["records"]),22)
        for name in ("optical.json","optical.txt"):
            folder=publish(s,choice(q),native=True)  # SIMULATED file placeholders only
            title=inspect_run(self.runs,folder.name)["title"]
            self.assertIn("配体分数",title)
            self.assertIn("换算与校正",title)
            self.assertEqual(revalidate(folder,runs=self.runs)["plan_id"],seed["plan_id"])
            self.assertEqual(resume(s,folder.name)["optical"],seed["optical"])
            m=self.folder/"SIMULATED_other.xlsx"
            m.write_bytes(p.read_bytes())
            target=Studio(m,runs=self.runs)
            self.assertEqual(relink(target,self.runs,folder.name)["optical"],seed["optical"])
            self.assertFalse(target.current)
            (folder/name).write_bytes(b"SIMULATED changed")
            self.assertFalse(inspect_run(self.runs,folder.name)["can_view"])
            with self.assertRaises(ChoiceError):resume(s,folder.name)
