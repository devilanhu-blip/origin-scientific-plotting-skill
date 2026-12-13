"""SIMULATED negative cases and metadata-only substitutes. No experimental data."""
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT, ROOT/"tests"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from studio import agent_entry, plan, selection
from studio.agent_entry import prepare, revise_plan
from studio.selection import Studio, ChoiceError
from studio.source import table_snapshot
from test_p6a_offline import workbook, parts, REGION, BASE as EXCEL

OUTPUT = ROOT / "acceptance/P7"
BASIC = dict(x="给定横轴 [s]",y="给定纵轴 [V]")
OBSERVATIONS = []


class DataKind(unittest.TestCase):
    def setUp(self):
        OUTPUT.mkdir(parents=True,exist_ok=True)
        temporary = tempfile.TemporaryDirectory(prefix="SIMULATED_contract_", dir=OUTPUT)
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.runs = self.folder/"runs"

    def cli(self,path,request):
        output=io.StringIO()
        with redirect_stdout(output):
            code=agent_entry.main([str(path),"--request",json.dumps(request,ensure_ascii=False)])
        receipt = json.loads(output.getvalue())
        self.assertEqual(receipt,prepare(path,request))
        self.assertEqual(code,2 if receipt["status"]=="REJECTED" else 0)
        self.assertEqual(receipt["native_execution"],"NOT_EXECUTED")
        return receipt

    def deny_relabel(self, path, scenario, choice=None):
        scan=prepare(path,{})
        self.assertTrue(scan["source"]["simulated"])
        studio=Studio(path,runs=self.runs)
        self.assertTrue(studio.state()["source"]["simulated"])
        if path.suffix.lower()==".xlsx":
            studio.select_range(studio.session_id,**REGION)
            self.assertTrue(studio.state()["source"]["simulated"])
        for kind in ("MEASURED","PROCESSED"):
            request={**(choice or BASIC),"data_kind":kind}
            if path.suffix.lower()==".xlsx":
                request.update(REGION)
            receipt=self.cli(path,request)
            self.assertEqual(receipt["status"],"REJECTED")
            self.assertIsNone(receipt["plan"])
            self.assertIn("SIMULATED_SOURCE",[d["code"] for d in receipt["diagnostics"]])
            with self.assertRaises(ChoiceError):
                studio.offer(studio.session_id,{k:v for k,v in request.items() if k not in REGION})
            self.assertIsNone(studio.current)
            OBSERVATIONS.append(dict(scenario=scenario,rejected_kind=kind,status=receipt["status"]))
        self.assertFalse(self.runs.exists())

    def test_bundled_and_renamed_examples(self):
        examples=sorted((ROOT/"examples").glob("SIMULATED*.csv"))
        self.assertGreaterEqual(len(examples),6)
        for example in examples:
            with self.subTest(name=example.name):
                renamed=self.folder/"renamed.csv"
                renamed.write_bytes(example.read_bytes())
                scan=prepare(renamed)["source"]
                names = scan["headers"]
                self.assertGreaterEqual(len(names),2)
                start = 0 if len(names)==2 else 1
                choice=dict(x=names[start],y=names[start+1])
                self.deny_relabel(renamed,example.name,choice)
                rewritten=example.read_text("utf-8-sig").rstrip("\n")+"\n"
                renamed.write_bytes(rewritten.replace("\n","\r\n").encode("utf-8-sig"))
                self.deny_relabel(renamed,example.name+" BOM/CRLF",choice)

    def test_explicit_markers(self):
        header = "说明,给定横轴 [s],给定纵轴 [V]\n"
        for name,marker in (("SIMULATED_输入.csv","值"),("原表_SIMULATED_copy.csv","值"),
                            ("sheet.csv","SIMULATED"),("neutral.csv","备注 simulated 例子")):
            path=self.folder/name
            path.write_text(header+"一,0,1\n二,1,0\n三,2,0\n四,2,2\n"+marker+",5,4\n","utf-8")
            self.deny_relabel(path,"explicit marker")
            self.assertEqual(self.cli(path,dict(BASIC,data_kind="SIMULATED"))["status"],"PLAN_READY")
        path=self.folder/"neutral.xlsx"
        path.write_bytes(workbook())
        self.deny_relabel(path,"inline marker outside selected range",EXCEL)
        entries=parts()
        for name in entries:
            if name.startswith("xl/worksheets/"):
                entries[name]=entries[name].replace("SIMULATED","说明")
        key="xl/sharedStrings.xml"
        entries[key]=entries[key].replace("<t>备注</t>","<t>SIMULATED 备注</t>")
        path.write_bytes(workbook(entries))
        self.deny_relabel(path,"shared string marker",EXCEL)

    def test_no_category_inference(self):
        for kind in (None, "processed", "RAW", True, "computed"):
            request=dict(BASIC,data_kind=kind)
            self.assertIn("DATA_KIND",[d["code"] for d in plan.validate_options(request)])
        self.assertEqual(list(plan.validate_options(dict(BASIC,data_kind="PROCESSED"))), [])
        path=ROOT/"examples/SIMULATED_sensor_response.csv"
        receipt=prepare(path,{})
        self.assertEqual(receipt["status"],"NEEDS_CONFIRMATION")
        self.assertIn("DATA_KIND_REQUIRED",[d["code"] for d in receipt["diagnostics"]])

    def test_chinese_markers_and_inline_runs(self):
        for name, title, text in (
            ("复核.csv", "批次", "（模拟数据）"),
            ("模拟数据_复核.csv", "批次", "样本"),
            ("表头.csv", "模拟数据", "样本"),
            ("规范化.csv", "批次", "ＳＩＭＵＬＡＴＥＤ"),
        ):
            path = self.folder / name
            path.write_text(f"{title},给定横轴 [s],给定纵轴 [V]\n{text},,\n", "utf-8-sig")
            self.deny_relabel(path, name)
        for i, value in enumerate((
            "<r><t>SIMU</t></r><r><t>LATED</t></r>",
            "<r><t>来源 SIMUL</t></r><r><t>ATED — 汇总</t></r>",
            "<t>（模拟数据）</t>",
            "<r><t>模拟</t></r><r><t>数据</t></r>",
        )):
            entries = parts()
            for key in entries:
                if key.startswith("xl/worksheets/"):
                    replacement = value if key.endswith("sheet1.xml") else "<t>标题</t>"
                    entries[key] = entries[key].replace("<t>SIMULATED</t>", replacement)
            path = self.folder / f"分段标识{i}.xlsx"
            path.write_bytes(workbook(entries))
            self.deny_relabel(path, path.name, EXCEL)

    def test_neutral_text_and_separate_cells(self):
        csv = self.folder / "模拟电路.csv"
        csv.write_text("模拟信号,待填\n模拟电路,未选轴\n", "utf-8")
        xlsx = self.folder / "分列.xlsx"
        entries = parts()
        for key in entries:
            if key.startswith("xl/worksheets/"):
                entries[key] = entries[key].replace(
                    "<t>SIMULATED</t>", '<t>SIMU</t></is></c><c r="B1" t="inlineStr"><is><t>LATED</t>'
                )
        xlsx.write_bytes(workbook(entries))
        for source in (csv, xlsx):
            receipt = prepare(source, {})
            self.assertFalse(receipt["source"]["simulated"])
            self.assertIsNone(receipt["plan"])
            self.assertEqual(receipt["status"], "NEEDS_CONFIRMATION")
            OBSERVATIONS.append(dict(scenario="neutral metadata, no classification", marker=False,
                                     file_type=source.suffix))

    def test_processed_metadata_only(self):
        # Exercise propagation with NO numeric observations. The test doubles are
        # intentionally not valid CSV data and cannot serve as measurement evidence.
        path=self.folder/"contract.csv"
        payload=b"SIMULATED metadata-only test double without observations"
        path.write_bytes(payload)
        metadata=table_snapshot(path,payload,list(BASIC.values()),[(2,["",""]),(3,["",""])])
        empty=[dict(source_row=n,x=None,y=None,x_text="",y_text="") for n in (2,3)]
        self.enterContext(patch.object(agent_entry,"inspect_csv",return_value=metadata))
        self.enterContext(patch.object(plan,"selected_rows",return_value=empty))
        self.enterContext(patch.object(selection,"RUNS",self.runs))
        request=dict(BASIC,data_kind="PROCESSED")
        receipt=self.cli(path,request)
        output=io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(agent_entry.main([str(path),"--data-kind","PROCESSED",
                                               "--x",BASIC["x"],"--y",BASIC["y"]]),0)
        self.assertEqual(json.loads(output.getvalue()),receipt)
        original=receipt["plan"]
        self.assertEqual(original["data_analysis"]["data_kind"],"PROCESSED")
        self.assertEqual(original["data_analysis"]["transformations"],[])
        self.assertEqual(original["data_analysis"]["model"],"none")
        self.assertFalse(original["execution"]["native_authorized"])
        self.assertTrue(all(row["x"] is None and row["y"] is None for row in original["data_analysis"]["rows"]))
        self.assertEqual(revise_plan(original,dict(preset="mono"))["plan"]["data_analysis"],
                         original["data_analysis"])
        self.assertEqual(revise_plan(original,dict(data_kind="MEASURED"))["status"],"REJECTED")
        changed=prepare(path,dict(BASIC,data_kind="MEASURED"))["plan"]
        self.assertNotEqual(changed["plan_id"],original["plan_id"])
        self.assertNotEqual(changed["digests"]["data_analysis"],original["digests"]["data_analysis"])
        studio=Studio(path,runs=self.runs)
        offer=studio.offer(studio.session_id,request)
        self.assertEqual(offer["data_kind"],"PROCESSED")
        self.assertEqual(offer["plan_id"],original["plan_id"])
        folder=studio.confirm(offer["token"],offer["plan_id"],"plan")
        self.assertTrue(folder.name.startswith("PROCESSED_"))
        self.assertEqual((folder/"input_snapshot.csv").read_bytes(),payload)
        self.assertEqual(json.loads((folder/"plan.json").read_text("utf8")),original)
        studio.allow_native=True  # Metadata revalidation only, no worker or launcher.
        second=studio.offer(studio.session_id,request)
        target=studio.confirm(second["token"],second["plan_id"],"native")
        self.assertEqual(selection.revalidate(target),original)
        saved=json.loads((target/"confirmation.json").read_text("utf8"))
        saved["request"]["data_kind"]="MEASURED"
        (target/"confirmation.json").write_text(json.dumps(saved),"utf8")
        with self.assertRaises(ChoiceError):
            selection.revalidate(target)
        OBSERVATIONS.append(dict(scenario="SIMULATED metadata-only double",numeric_observations=0,
                                 propagated_kind="PROCESSED",snapshot_sha256=sha256(payload).hexdigest(),
                                 changed_kind_rejected=True,native_execution="NOT_EXECUTED"))


if __name__=="__main__":
    unittest.main(verbosity=2)
