"""SIMULATED. Exact joins, mole fractions, two endpoints, and sealed fake exports."""
from contextlib import redirect_stdout
from copy import deepcopy
import csv
from fractions import Fraction as F
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile,ZIP_DEFLATED

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import agent_entry,selection
from studio.agent_entry import prepare,revise_plan
from studio.artifacts import generated_names
from studio.drafts import draft
from studio.review import prefill
from studio.selection import Studio,ChoiceError,persist,file_hash
from studio.versions import resume,versions
from studio.workbook_demo import _workbook,job_workbook
from test_p8_versions import publish,read

Q=json.loads('{"data_kind":"SIMULATED","sheet":"读数","cell_range":"C4:H26","labels":["甲组","乙组"],"job":{"recipe_sheet":"配方","recipe_range":"C4:I26","reading":{"group":"组别","sample":"样号","absorbance":"A [1]","wavelength":"波长 [nm]","reference":"参比"},"recipe":{"group":"组别","sample":"样号","metal_volume":"Fe体积 [mL]","ligand_volume":"配体体积 [mL]","metal_concentration":"Fe浓度 [mmol/L]","ligand_concentration":"配体浓度 [mM]","final_volume":"定容体积 [mL]"},"groups":["甲","乙"],"fraction":"ligand","baseline":"endpoints","confirm_baseline":true,"reason":"同波长同参比，按每组两个实测纯端点作线性基线"}}')
RAW=deepcopy(Q)
RAW["job"]["baseline"]="none"
for field in ("reason","confirm_baseline"):
    del RAW["job"][field]


def choice(q):
    return {k:v for k,v in q.items() if k not in ("sheet","cell_range")}


def tables():
    result=[]
    for name in ("readings","recipes"):
        with (ROOT/"examples"/f"SIMULATED_job_{name}.csv").open(encoding="utf-8-sig",newline="") as f:
            result.append(list(csv.reader(f)))
    return result


def book(a,b):
    return _workbook([("读数",a,{0,1,4,5},"SIMULATED"),("配方",b,{0,1},"SIMULATED")])[0]


class Job(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.path=self.folder/"SIMULATED_dual_tables.xlsx"
        self.runs=self.folder/"runs"
        self.path.write_bytes(job_workbook()[0])

    def cli(self,q,flags=None):
        r=prepare(self.path,q,runs=self.runs)
        with redirect_stdout(io.StringIO()) as stream:
            code=agent_entry.main([str(self.path),*(flags or ["--request",json.dumps(q)])])
        self.assertEqual(json.loads(stream.getvalue()),r)
        self.assertEqual(code,2 if r["status"]=="REJECTED" else 0)
        self.assertEqual(r["native_execution"],"NOT_EXECUTED")
        return r

    def blocked(self,q):
        r=self.cli(q)
        self.assertIsNone(r["plan"])
        app=Studio(self.path,runs=self.runs)
        with self.assertRaises(ChoiceError):
            prefill(app,q)
        self.assertIsNone(app.current)
        return r["diagnostics"]

    def test_exact_rows_fractions_and_correction(self):
        flags=["--sheet","读数","--cell-range",Q["cell_range"],"--labels",*Q["labels"],
               "--data-kind","SIMULATED","--job",json.dumps(Q["job"])]
        plan=self.cli(Q,flags)["plan"]
        data=plan["data_analysis"]
        job=data["job"]
        source,recipe=tables()
        index={tuple(r[:2]):(i,r) for i,r in enumerate(recipe[1:],5)}
        self.assertEqual(job["conditions"],dict(wavelength_nm=510,reference="溶剂空白"))
        self.assertEqual(job["units"]["ligand_concentration"],"mM")
        self.assertEqual(job["unit_keys"]["ligand_concentration"],"mmol/L")
        self.assertEqual(job["group_details"][1]["corrected_max_rows"],[16,18])
        self.assertEqual(data["row_count"],22)
        self.assertEqual(len(data["rows"]),22)
        self.assertEqual(job["recipe_source"]["source_rows"][0]["cells"],recipe[1])
        self.assertEqual(job["reading_source"]["source_rows"][0]["cells"],source[1])
        self.assertEqual(job["recipe_source"]["sha256"],data["sha256"])
        self.assertNotEqual(job["recipe_range_sha256"],data["range_sha256"])
        traces=plan["chart_semantics"]["traces"]
        self.assertEqual([(t["first"],t["last"]) for t in traces],[(1,11),(12,22)])
        self.assertEqual(traces[0]["source_rows"],list(range(5,27,2)))
        self.assertFalse(plan["chart_semantics"]["connect"])
        reverse=deepcopy(Q)
        reverse["job"]["fraction"]="metal"
        rev=self.cli(reverse)["plan"]["data_analysis"]
        for row,other in zip(data["rows"],rev["rows"],strict=True):
            original=source[row["source_row"]-4]
            self.assertEqual([row["group"],row["sample"],row["y_text"]],original[:3])
            line,raw=index[tuple(original[:2])]
            self.assertEqual(row["recipe_row"],line)
            self.assertEqual(row["recipe_cell_refs"][2],f"E{line}")
            self.assertEqual(row["cell_refs"][2],"E"+str(row["source_row"]))
            m,l,cm,cl=map(F,raw[2:6])
            x=(l*cl)/(l*cl+m*cm)
            start,end=(F("0.04"),F("0.09")) if row["group"]=="甲" else (F("0.08"),F("0.18"))
            baseline=(1-x)*start+x*end
            for k,v in dict(metal_mol=m*cm/10**6,ligand_mol=l*cl/10**6,
                            x=x,baseline=baseline,corrected=F(original[2])-baseline).items():
                self.assertAlmostEqual(row[k],float(v),delta=1e-12)
            self.assertAlmostEqual(row["x"]+other["x"],1,delta=1e-12)
            self.assertEqual(row["corrected"],other["corrected"])
        self.assertEqual(data["rows"][16]["x"],.5)
        self.assertNotAlmostEqual(data["rows"][16]["x"],5/7.5)

    def test_order_and_literal_keys(self):
        a,b=tables()
        a[1],a[5]=a[5],a[1]
        b[1:]=b[:0:-1]
        a[1][1]=" 03 "
        next(r for r in b if r[:2]==["甲","03"])[1]=" 03 "
        q=deepcopy(Q)
        q["job"]["groups"]=["乙","甲"]
        q["labels"]=["B","A"]
        self.path.write_bytes(book(a,b))
        data=self.cli(q)["plan"]["data_analysis"]
        self.assertEqual(data["rows"][11]["sample"]," 03 ")
        self.assertEqual(data["rows"][11]["source_row"],5)
        a[1][1]="03"
        self.path.write_bytes(book(a,b))
        problems=self.blocked(q)
        self.assertEqual({e["code"] for e in problems},{"JOB_ORPHAN_READING","JOB_ORPHAN_RECIPE"})
        self.assertIn("读数!D5",[e["location"] for e in problems])
        for side,i,value in ((0,1,"1"),(0,1,""),(1,0,""),(1,1,"待定"),(0,0,"其他")):
            items=tables()
            items[side][1][i]=value
            self.path.write_bytes(book(*items))
            self.blocked(q)
        for side in (0,1):
            items=tables()
            items[side][2][:2]=items[side][1][:2]
            self.path.write_bytes(book(*items))
            self.assertIn("JOB_DUPLICATE",[d["code"] for d in self.blocked(q)])

    def test_conservation_and_limits(self):
        for col,value in ((2,"-1"),(4,"0"),(5,"-2"),(3,""),(6,"0"),(6,"5"),(6,"21"),(4,"4.1"),(3,"4.9")):
            a,b=tables()
            b[1][col]=value
            self.path.write_bytes(book(a,b))
            self.blocked(Q)
        a,b=tables()
        b[1][2]=b[1][3]="0"
        self.path.write_bytes(book(a,b))
        self.assertEqual(self.blocked(Q)[0]["code"],"JOB_ZERO_TOTAL")
        for value,ok in (("5.000000009",True),("5.000000011",False)):
            a,b=tables()
            for r in b[1:]:
                if r[0]=="乙":
                    r[4:6]=["4e-15","2e-15"]
            b[1][3]=value
            self.path.write_bytes(book(a,b))
            self.assertEqual(self.cli(Q)["status"]=="PLAN_READY",ok)
        for value,ok in (("20.000000019",True),("20.000000022",False)):
            a,b=tables()
            b[1][6]=value
            self.path.write_bytes(book(a,b))
            self.assertEqual(self.cli(Q)["status"]=="PLAN_READY",ok)
        a,b=tables()
        for r in b[1:]:
            if r[0]=="乙":
                r[2:4]=["0","10"] if r[1]=="11" else ["5","0"]
        self.path.write_bytes(book(a,b))
        self.assertEqual(self.blocked(RAW)[0]["code"],"JOB_COMPOSITIONS")

    def test_molar_units(self):
        a,b=tables()
        q=deepcopy(Q)
        b[0][4]=q["job"]["recipe"]["metal_concentration"]="Fe浓度 [mol/L]"
        for r in b[1:]:
            r[4]="0.004" if r[0]=="乙" else "0.001"
        self.path.write_bytes(book(a,b))
        self.assertEqual(self.cli(q)["plan"]["data_analysis"]["rows"][16]["x"],.5)
        b[0][4]=q["job"]["recipe"]["metal_concentration"]="Fe浓度 [mg/L]"
        self.path.write_bytes(book(a,b))
        self.assertEqual(self.blocked(q)[0]["code"],"JOB_UNIT")

    def test_baseline_requires_conditions_and_endpoints(self):
        for col,value in ((3,""),(3,"511"),(4,"待确认"),(4,"不同溶剂"),(4,"")):
            a,b=tables()
            a[2][col]=value
            self.path.write_bytes(book(a,b))
            self.assertEqual(self.blocked(Q)[0]["code"],"JOB_CONDITION")
            plan=self.cli(RAW)["plan"]
            self.assertTrue(plan["data_analysis"]["job"]["warnings"])
            self.assertTrue(all(r["corrected"] is None for r in plan["data_analysis"]["rows"]))
            self.assertNotIn("corrected.pdf",plan["delivery"]["files"])
        for sample,target in (("01",["9","1"]),("03",["0","10"])):
            a,b=tables()
            next(r for r in b if r[:2]==["甲",sample])[2:4]=target
            self.path.write_bytes(book(a,b))
            self.assertEqual(self.blocked(Q)[0]["code"],"JOB_ENDPOINT")
            self.assertEqual(self.cli(RAW)["status"],"PLAN_READY")
        a,b=tables()
        next(r for r in b if r[:2]==["甲","03"])[2:4]=["9","1"]
        self.path.write_bytes(book(a,b))
        rows=self.cli(Q)["plan"]["data_analysis"]["rows"]
        self.assertEqual(rows[1]["x"],rows[2]["x"])
        self.assertNotEqual(rows[1]["y"],rows[2]["y"])

    def test_invalid_and_draft(self):
        for key in ("reason","confirm_baseline"):
            q=deepcopy(Q)
            del q["job"][key]
            self.blocked(q)
            self.assertIn("job."+key,draft(Studio(self.path,runs=self.runs),q)["missing"])
        for edit in (dict(confirm_baseline=1),dict(reason="不做校正"),dict(reason="待确认"),
                     dict(recipe_sheet="读数"),dict(recipe_sheet="缺表"),dict(recipe_range="C4:I25"),
                     dict(fraction="volume"),dict(groups=["甲","甲"]),dict(path="arbitrary"),
                     dict(expected_recipe_sha256="0"*64),dict(baseline="guess")):
            self.blocked(dict(Q,job={**Q["job"],**edit}))
        for edit in (dict(x="样号"),dict(error_column="组别"),dict(segments=[]),dict(fit="calibration"),
                     dict(kind="line",connect=True,connect_reason="采集顺序"),dict(labels=["相同","相同"])):
            self.blocked(dict(Q,**edit))
        q=deepcopy(RAW)
        del q["job"]["reading"]["wavelength"]
        del q["job"]["reading"]["reference"]
        self.assertTrue(self.cli(q)["plan"]["data_analysis"]["job"]["warnings"])

    def test_unresolved_reference_is_not_a_shared_reference(self):
        a,b=tables()
        invalid=("参比未知","参比待确认","未核实","没有参比","无参比液","未测参比","参比不详",
                 "参比不一致","参比未记录","参比缺失","未知","待确认","Unknown reference",
                 "Reference not recorded","No reference","Reference TBD","TBD","N/A","参比：未核实")
        valid=("水空白","空白组 1","去离子水作参比","试剂空白（无金属）","Solvent blank","Blank #00")
        for ref in (*invalid,*valid):
            for row in a[1:]:
                row[4]=ref
            self.path.write_bytes(book(a,b))
            with self.subTest(reference=ref):
                if ref in valid:
                    j=prepare(self.path,Q)["plan"]["data_analysis"]["job"]
                    self.assertEqual(j["conditions"]["reference"],ref)
                    self.assertFalse(j["warnings"])
                else:
                    result=prepare(self.path,Q)
                    self.assertIsNone(result["plan"])
                    self.assertEqual(result["diagnostics"][0]["location"],"读数!G5")
                    raw=prepare(self.path,RAW)["plan"]["data_analysis"]["job"]
                    self.assertTrue(raw["warnings"])
                    self.assertIsNone(raw["conditions"]["reference"])
                    self.assertEqual(raw["reading_source"]["source_rows"][0]["cells"][4],ref)

    def test_confirm_and_history(self):
        app=Studio(self.path,runs=self.runs,allow_native=True)
        seed=prefill(app,Q)
        self.assertEqual(seed["trace_mode"],"job")
        self.assertEqual(len(seed["legend"]),2)
        preview=app.preview(app.session_id,choice(Q))
        self.assertFalse(app.current)
        self.assertEqual(len(preview["corrected_rows"]),22)
        self.assertEqual(preview["job_rows"][0]["sample"],"01")
        folder=publish(app,choice(Q))
        receipt=read(folder/"confirmation.json")
        self.assertEqual(receipt["request"]["job"]["expected_recipe_sha256"],seed["job"]["recipe_range_sha256"])
        with (folder/"rows.csv").open(encoding="utf-8-sig",newline="") as f:
            rows=list(csv.reader(f))
        self.assertEqual(rows[1][5:7],["甲","01"])
        self.assertEqual(rows[1][2],"0.040")
        self.assertEqual(resume(Studio(self.path,runs=self.runs),folder.name)["job"],seed["job"])
        plan=read(folder/"plan.json")
        for page in ("16:9","85mm"):
            b=revise_plan(plan,dict(page=page,formats=["pdf"]))["plan"]
            self.assertEqual(b["data_analysis"],plan["data_analysis"])
            self.assertEqual(b["delivery"]["files"],["project.opju","graph.pdf","corrected.pdf"])
        o=app.offer(app.session_id,choice(Q))
        native=app.confirm(o["token"],o["plan_id"],"native")
        with patch.object(selection,"RUNS",self.runs):
            self.assertEqual(selection.revalidate(native)["plan_id"],o["plan_id"])
            r=read(native/"confirmation.json")
            del r["request"]["job"]["expected_recipe_sha256"]
            (native/"confirmation.json").write_text(json.dumps(r),"utf8")
            with self.assertRaises(ChoiceError):
                selection.revalidate(native)
        a,b=tables()
        b[1],b[4]=b[4],b[1]
        self.path.write_bytes(book(a,b))
        self.assertFalse(versions(app))
        with self.assertRaises(ChoiceError):
            resume(app,folder.name)

    def test_method_conflict_and_negation(self):
        for note in ("禁止端点校正","不同意进行端点校正","端点校正未获授权","不进行端点基线校正",
                     "禁止扣除基线","不做任何校正","没有可用的纯组分端点","两组参比不同",
                     "波长不一致，不能使用端点法","用两组共用的端点计算校正值","用体积比替代摩尔分数",
                     "Do not apply endpoint correction.","Baseline correction is not authorized.",
                     "Wavelengths differ, use raw absorbance only.","Use the same endpoints for both groups.",
                     "Do not subtract the baseline.","No endpoint correction."):
            with self.subTest(reason=note):
                q=dict(Q,job={**Q["job"],"reason":note})
                self.assertIn("JOB_REASON",[d["code"] for d in self.blocked(q)])
                with self.assertRaises(ChoiceError):
                    draft(Studio(self.path,runs=self.runs),q)
        for note in ("同一波长和参比，不使用体积比，依据本组两个纯端点进行线性校正",
                     "同组同波长与参比，用两纯端实测值校正，不混用不同组端点。",
                     "Do not share endpoints across groups. Use each measured endpoint pair.",
                     "Use each group's measured pure endpoints at the same wavelength and reference."):
            self.assertEqual(self.cli(dict(Q,job={**Q["job"],"reason":note}))["status"],"PLAN_READY")

    def test_recipe_role_conflicts_and_neutral_codes(self):
        for roles in (("volume",),("concentration",),("volume","concentration")):
            for base in (Q,RAW):
                q=deepcopy(base)
                mapping=q["job"]["recipe"]
                for role in roles:
                    left,right="metal_"+role,"ligand_"+role
                    mapping[left],mapping[right]=mapping[right],mapping[left]
                self.assertEqual(self.blocked(q)[0]["code"],"JOB_RECIPE_ROLE")
        a,b=tables()
        q=deepcopy(Q)
        fields=("metal_volume","ligand_volume","metal_concentration","ligand_concentration","final_volume")
        for i,(key,code) in enumerate(zip(fields,("B7","A2","stock_Q","stock_P","Vf")),2):
            unit=b[0][i].split(" [")[1]
            b[0][i]=q["job"]["recipe"][key]=code+" ["+unit
        self.path.write_bytes(book(a,b))
        self.assertEqual(self.cli(q)["status"],"NEEDS_CONFIRMATION")
        q["job"]["species_basis"]="金属列为 Fe³⁺，配体列为钛铁试剂。"
        self.assertEqual(self.cli(q)["plan"]["data_analysis"]["rows"][0]["x"],0)
        for col,key,name in ((2,"metal_volume","定容体积 [mL]"),(3,"ligand_volume","Final volume [mL]"),
                             (6,"final_volume","加入体积 [mL]"),(6,"final_volume","金属储液用量 [mL]"),
                             (2,"metal_volume","Ligand solution [mL]"),(5,"ligand_concentration","Fe(III) [mM]")):
            with self.subTest(header=name):
                rows=deepcopy(b)
                rows[0][col]=name
                changed=deepcopy(q)
                changed["job"]["recipe"][key]=name
                self.path.write_bytes(book(a,rows))
                self.assertEqual(self.blocked(changed)[0]["code"],"JOB_RECIPE_ROLE")

    def test_direction_conflict(self):
        for fraction,opposite in (("ligand","金属"),("metal","配体")):
            for reason in (f"按{opposite}物质的量分数为横轴，固定参比波长下以各组两实测端点作线性校正。",
                           f"横轴采用{opposite}摩尔分数，按同组实测端点校正。",f"以{opposite}的物质的量分数作为横坐标",
                           "Use the "+("metal" if fraction=="ligand" else "ligand")+" mole fraction as x-axis."):
                q=dict(Q,job=dict(Q["job"],fraction=fraction,reason=reason))
                self.assertEqual(self.blocked(q)[0]["code"],"JOB_DIRECTION")
                with self.assertRaises(ChoiceError):
                    draft(Studio(self.path,runs=self.runs),q)
        for reason in ("按配体物质的量分数为横轴，按同组实测端点校正。",
                       "不使用金属摩尔分数作横轴，采用配体分数，按同组两端点校正。",
                       "以金属和配体两种储液制备的纯端点做线性校正","Use ligand mole fraction as x-axis."):
            self.assertEqual(self.cli(dict(Q,job=dict(Q["job"],reason=reason)))["status"],"PLAN_READY")

    def test_reagent_names_do_not_assign_roles(self):
        for label in ("钛铁试剂","钛铁试剂储液","钛铁试剂（配体）","Tiron","配体","试剂 Z"):
            with self.subTest(label=label):
                a,b=tables()
                q=deepcopy(Q)
                fields=q["job"]["recipe"]
                b[0][3]=fields["ligand_volume"]=label+"体积 [mL]"
                b[0][5]=fields["ligand_concentration"]=label+"浓度 [mM]"
                self.path.write_bytes(book(a,b))
                before=self.cli(q)["plan"]
                self.assertIsNotNone(before)
                q["job"]["reason"]=f"明确指定 Fe 为金属、{label}为配体，同波长同参比，两个纯端点线性校正。"
                self.assertEqual(self.cli(q)["plan"]["data_analysis"]["rows"],before["data_analysis"]["rows"])
                for suffix in ("volume","concentration"):
                    left,right="metal_"+suffix,"ligand_"+suffix
                    fields[left],fields[right]=fields[right],fields[left]
                self.assertEqual(self.blocked(q)[0]["code"],"JOB_RECIPE_ROLE")
        for name in ("铁浓度 [mM]","铁离子储液浓度 [mM]","铁(III)浓度 [mM]"):
            a,b=tables()
            q=deepcopy(Q)
            b[0][5]=q["job"]["recipe"]["ligand_concentration"]=name
            self.path.write_bytes(book(a,b))
            self.assertEqual(self.blocked(q)[0]["code"],"JOB_RECIPE_ROLE")


if __name__=="__main__":
    unittest.main()
