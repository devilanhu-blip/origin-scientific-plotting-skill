"""SIMULATED complete proposal -> browser -> history, without launching Origin."""
from __future__ import annotations

import contextlib
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from studio.review import prefill
from studio.selection import ChoiceError, Studio
from studio.versions import resume
from studio.web import App, _restore_form_types


def browser_values(choice):
    """JSON.stringify sends integral floats as bare integers."""
    fields = deepcopy(choice)
    inverse = fields["inverse"]
    for key in ("dilution", "min_abs_slope", "qc_tolerance"):
        if key in inverse and float(inverse[key]).is_integer():
            inverse[key] = int(inverse[key])
    inverse["x_range"] = [int(x) if float(x).is_integer() else x for x in inverse["x_range"]]
    inverse["reason"] = inverse["reason"].replace("\r\n", "\n")
    return fields


class RestoredValues(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="SIMULATED_form_")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.folder = root / "history"
        self.file = root / "SIMULATED_roles.csv"
        self.file.write_text(
            "角色,样号,浓度 [mg/L],吸光度 [1]\n"
            "标准,S0,0,0.021\n标准,S2,2,0.218\n未知样,01,,0.32\n"
            "标准,S4,4,0.421\n标准,S6,6,0.62\n",
            encoding="utf8",
        )
        self.choice = {
            "x": "浓度 [mg/L]", "y": "吸光度 [1]", "data_kind": "SIMULATED",
            "fit": "calibration", "fit_reason": "模拟方案确定使用无权自由截距直线。",
            "role_column": "角色", "standard_value": "标准",
            "inverse": dict(
                id_column="样号", unknown_value="未知样", blank="none", dilution=1,
                x_range=[0, 6], min_abs_slope=0.01, independent=True, homoscedastic=True,
                reason="各次响应独立同方差，每份未知样单次测量，无需扣空白。",
            ),
        }

    def open_source(self):
        s = Studio(self.file, runs=self.folder)
        return s, App(s)

    def test_reopen_and_offer_use_same_confirmable_plan(self):
        basis = self.choice["inverse"]["reason"]
        for update in ({}, dict(x_range=[0.0, 6.0]), dict(dilution=1.0),
                       dict(x_range=[.25, 5.75]), dict(reason=" " + basis + " "),
                       dict(reason="\r\n" + basis + "\r\n", x_range=[-0.0, 6.0])):
            with self.subTest(update=update):
                s, app = self.open_source()
                q = deepcopy(self.choice)
                q["inverse"].update(update)
                seed = prefill(s, q)
                self.assertIsNone(s.current)
                data = browser_values(q)
                old = deepcopy(data)
                args = dict(session=s.session_id, choice=data)
                preview = app.dispatch("preview", dict(args, known=[]))
                self.assertNotIn("token", preview)
                self.assertEqual(seed["plan_id"], preview["plan_id"])
                choice = app.dispatch("offer", args)
                self.assertEqual(seed["plan_id"], choice["plan_id"])
                self.assertEqual(choice["inverse"]["unknowns"][0]["x_original"], 3)
                self.assertEqual(choice["inverse"]["reason"], q["inverse"]["reason"])
                self.assertEqual(old, data)
                folder = s.confirm(choice["token"], choice["plan_id"], "plan")
                with contextlib.redirect_stdout(StringIO()):
                    app.publish(folder, "plan")
                self.assertEqual(app.job["native_execution"], "NOT_EXECUTED")
                s, app = self.open_source()
                restored = resume(s, folder.name)
                self.assertIsNone(s.current)
                self.assertEqual(restored["plan_id"], seed["plan_id"])
                nxt = app.dispatch("offer", dict(session=s.session_id, choice=data))
                self.assertEqual(nxt["plan_id"], seed["plan_id"])
                self.assertNotEqual(nxt["token"], choice["token"])

    def test_no_silent_edits_or_authority_from_previous_source(self):
        s, app = self.open_source()
        self.choice["inverse"].update(x_range=[0.0, 6.0], dilution=1.0)
        seed = prefill(s, self.choice)
        data = browser_values(self.choice)
        a = _restore_form_types(s, "other", data)
        self.assertIs(type(a["inverse"]["dilution"]), int)
        b = _restore_form_types(s, s.session_id, data)
        self.assertIs(type(b["inverse"]["dilution"]), float)
        self.assertIs(type(data["inverse"]["dilution"]), int)
        for value in (True, "1", None, 1.0000000000000002):
            edited = deepcopy(data)
            edited["inverse"]["dilution"] = value
            self.assertIs(_restore_form_types(s, s.session_id, edited)["inverse"]["dilution"], value)
        first = app.dispatch("offer", dict(session=s.session_id, choice=data))
        changed = deepcopy(data)
        changed["inverse"]["dilution"] = 2
        second = app.dispatch("offer", dict(session=s.session_id, choice=changed))
        self.assertNotEqual(seed["plan_id"], second["plan_id"])
        self.assertEqual(second["inverse"]["unknowns"][0]["x_original"], 6)
        with self.assertRaises(ChoiceError):
            s.confirm(first["token"], first["plan_id"], "plan")
        del data["inverse"]["independent"]
        with self.assertRaises(ChoiceError):
            app.dispatch("offer", dict(session=s.session_id, choice=data))
        self.assertIsNone(s.current)

    def test_only_numeric_method_fields_are_restored(self):
        s, app = self.open_source()
        q = json.loads((ROOT / "examples/SIMULATED_inverse.json").read_text("utf8"))
        q["inverse"].update(qc_tolerance=1.0, x_range=[0.0, 4.0])
        s = Studio(ROOT / "examples/SIMULATED_inverse.csv", runs=self.folder)
        seed = prefill(s, q)
        result = App(s).dispatch("offer", dict(session=s.session_id, choice=browser_values(q)))
        self.assertEqual(seed["plan_id"], result["plan_id"])
        payload = browser_values(q)
        payload["inverse"].update(unknown_value=" 未知样 ", x_range=[0, 3.9999999999999996])
        restored = _restore_form_types(s, s.session_id, payload)
        self.assertEqual(restored["inverse"]["unknown_value"], " 未知样 ")
        self.assertEqual(restored["inverse"]["x_range"][1], 3.9999999999999996)
        del payload["inverse"]["qc_tolerance"]
        self.assertNotIn("qc_tolerance", _restore_form_types(s, s.session_id, payload)["inverse"])

    @unittest.skipUnless(shutil.which("node"), "optional JavaScript checks need Node")
    def test_scope_panel_matches_six_supported_families(self):
        from studio.workbook_demo import job_workbook
        checks = {}
        for key in ("partition", "replicates_long", "replicates_wide", "inverse", "arrhenius", "job"):
            source = ROOT / "examples" / ("SIMULATED_" + key + ".csv")
            q = json.loads(source.with_suffix(".json").read_text("utf8"))
            if key == "job":
                source = self.folder.parent / "SIMULATED_pair.xlsx"
                source.write_bytes(job_workbook()[0])
            if key == "replicates_wide":
                q["labels"] = q["y"][:]
                q["replicates"]["reason"] = " " + q["replicates"]["reason"] + " "
            if key == "partition":
                q["partition"]["groups"][0]["label"] = " 甲一圈 "
            s = Studio(source, runs=self.folder)
            prefill(s, q)
            sent = deepcopy(q)
            sent.pop("sheet", None)
            sent.pop("cell_range", None)
            output = App(s).dispatch("preview", dict(session=s.session_id, choice=sent, known=[]))
            checks[key] = [output, q]
        text = (ROOT / "studio/checks.js").read_text("utf8")
        study = (ROOT / "studio/study.js").read_text("utf8")
        script = text[text.index("function segmentEvidence("):text.index("function showScienceSummary(")]
        script += study[study.index("function applyStudy("):study.index("function studyGap(")]
        script += "const fixtures=" + json.dumps(checks, ensure_ascii=False) + ";\n"
        script += r"""
const assert=require('node:assert/strict');
const rowList=a=>a.join('、'),statName=x=>x;
for(const [name,[v,q]] of Object.entries(fixtures)){
 const lines=scienceFacts(v,q);
 assert.ok(lines.length>=2,name);
 assert.ok(!JSON.stringify(lines).includes('undefined'),name);
 if(name==='partition'){
  assert.equal(lines[1][0],v.traces[0].label);
  assert.equal(v.partition.groups[0].label,' 甲一圈 ');
 }
 if(name==='inverse')assert.ok(lines[1][1].includes('0 至 4'));
 if(name==='job')assert.ok(lines[0][1].includes('A [1]'));
}
const [v,q]=fixtures.replicates_wide,st={proposal:v},statMode=()=>'raw';
const phasedMode=()=>false,partitionMode=()=>false,wideReadings=()=>true,repeated=()=>true,statError=()=>false;
const same={labels:q.labels.slice(),y:q.y.slice()};
applyStudy(same);assert.deepEqual(same.labels,q.y);
const moved={labels:q.labels.slice().reverse(),y:q.y.slice().reverse()};
applyStudy(moved);assert.ok(!moved.labels);
const entered={labels:[' 01 ','1','03'],y:q.y.slice()};
applyStudy(entered);assert.equal(entered.labels[0],' 01 ');
"""
        subprocess.run(["node"], input=script.encode("utf8"), check=True, timeout=12)

    @unittest.skipUnless(shutil.which("node"), "optional JavaScript checks need Node")
    def test_live_form_code_rejects_unrepresentable_digits(self):
        source = (ROOT / "studio/inverse.js").read_text("utf8")
        js = source[source.index("function inverseNumber"):source.index("function inverseSummary")]
        js += source[source.index("const inverseFields"):source.index("function syncInverse")]
        js += source[source.index("function collectInverse"):source.index("function reconsiderInverse")]
        js += r"""
const assert = require('node:assert/strict');
const controls = new Map(), $ = id => {
 if(!controls.has(id))controls.set(id,{value:''});
 return controls.get(id)
};
for (const value of ['12.00000000000000001','0.100000000000000001','9007199254740993','0x10','1e-500','Infinity'])
 assert.equal(inverseNumber(value),null);
for (const value of ['-0.0','1.0000','+.50','1e-4','042.5','1.5E+04','0.003','10.0e-2'])
 assert.equal(inverseNumber(value),Number(value));
const v = {reason:'  独立同方差  ',x_range:[0,6],id_column:'样号',unknown_value:'01',dilution:1,
           min_abs_slope:.01,independent:true,homoscedastic:true,blank:'none'};
restoreInverse(v);
assert.deepEqual(collectInverse(),v);
assert.ok(inverseIssue({...v,reason:'   '}));
"""
        subprocess.run(["node"], input=js.encode("utf8"), check=True, timeout=12)
