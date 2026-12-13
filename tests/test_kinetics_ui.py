"""SIMULATED picker mechanics for reviewed first-order experiments."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio.selection import Studio, ChoiceError
from studio.web import App
from studio.artifacts import generated_names


class KineticsUI(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="SIMULATED_picker_")
        self.addCleanup(tmp.cleanup)
        self.studio=Studio(runs=Path(tmp.name)/"runs")
        self.app=App(self.studio)

    @staticmethod
    def read(si=False):
        filename="SIMULATED_arrhenius_si.json" if si else "SIMULATED_arrhenius.json"
        return json.loads((ROOT/"examples"/filename).read_text("utf8"))

    def test_equivalent_samples_and_rows(self):
        figures=[]
        for name,si in [("arrhenius",False),("arrhenius-si",True)]:
            state=self.app.dispatch(name,{})
            self.assertTrue(state["source"]["simulated"])
            self.assertIsNone(self.studio.current)
            q=self.read(si)
            seed=state["proposal"]
            self.assertEqual([seed["temperature"]["header"],seed["rate"]["header"]],[q["x"],q["y"]])
            args=dict(session=self.studio.session_id, choice=q)
            view=self.app.dispatch("preview",dict(args,known=[]))
            self.assertEqual(view["plan_id"],seed["plan_id"])
            self.assertNotIn("token",view)
            self.assertEqual(view["arrhenius"]["included_rows"],[2,3,5,6,7,9])
            self.assertEqual([r["source_row"] for r in view["source_rows"] if not r["included"]],[4,8])
            self.assertNotIn("calibration",view)
            figures.append(view["rows"])
            for base in view["baseline"].values():
                self.assertIn("fit_line",base)
            self.assertEqual(view["source_rows"][0]["rate_text"],"0.010" if si else "0.60")
            self.assertEqual(view["source_rows"][0]["rate_s"],.01)
            self.assertEqual(view["source_rows"][0]["temperature_k"],298.15)
            self.assertTrue(all("fit_line" in v for v in view["baseline"].values()))
        self.assertEqual(figures[0],figures[1])

    def test_comparison_is_read_only_and_method_changes_expire_cache(self):
        self.app.dispatch("arrhenius",{})
        q=self.read()
        args=dict(session=self.studio.session_id,choice=q)
        original=self.app.dispatch("offer",args)
        self.assertEqual(set(generated_names(self.studio.current["plan"])),
                         {"arrhenius.txt","arrhenius.json","project.opju","graph.pdf","graph.png"})
        known=[original["digests"][s] for s in ("data_analysis","chart_semantics")]
        proposal=dict(q,preset="talk",page="16:9")
        compact=self.app.dispatch("preview",dict(args,choice=proposal,known=known))
        self.assertTrue(compact["reuse_rows"])
        self.assertFalse(set(compact).intersection(("rows","source_rows","arrhenius","token","run")))
        self.assertEqual(self.studio.current["token"],original["token"])
        q.pop("temperature_range_k")
        q.update(all_temperatures=True)
        with self.assertRaises(ChoiceError):
            self.app.dispatch("preview",dict(args,known=known))
        q.update(fit_reason="模拟方法规定同一一级反应在全表温区按 Arrhenius 模型比较")
        full=self.app.dispatch("preview",dict(args,known=known))
        self.assertFalse(full.get("reuse_rows"))
        self.assertEqual(full["arrhenius"]["n"],8)
        self.assertEqual(len(full["source_rows"]),8)
        self.assertNotEqual(full["arrhenius"]["Ea"],original["arrhenius"]["Ea"])
        self.assertIsNone(full.get("token"))

    @unittest.skipUnless(shutil.which("node"),"optional JavaScript check")
    def test_range_recheck_and_method_flags_in_actual_controls(self):
        source=(ROOT/"studio/kinetics.js").read_text("utf8")
        script=r"""
const assert=require("node:assert/strict");
const controls={};
const $=id=>controls[id]??=( {value:'',checked:false,hidden:true,addEventListener(){}} );
const set=(id,msg)=>$(id).textContent=msg;
function update(){}
"""+source+r"""
const c={};
loadKinetics({reaction_order:'first',same_reaction:true,transform:arrTransform,
              reason:'规定拟合温区为 298.15–338.15 K',temperature_range_k:[298.15,338.15]});
kineticChoice(c);
assert.equal(kineticIssue(c),'');
assert.deepEqual(c.temperature_range_k,[298.15,338.15]);
$('thermalScope').value='all';$('thermalScope').onchange();
const f={};kineticChoice(f);
assert.equal(f.all_temperatures,true);
assert.equal(f.fit_reason,'');
assert.match(kineticIssue(f),/重新填写/);
assert.equal($('thermalChange').hidden,false);
$('thermalScope').value='selected';$('upperK').value='2e310';
const bad={};kineticChoice(bad);
assert.match(kineticIssue(bad),/上下限/);
$('upperK').value='338.15';$('sameReaction').checked=false;
const unconfirmed={};kineticChoice(unconfirmed);
assert.match(kineticIssue(unconfirmed),/同一反应/);
assert.equal(changedInput(),true);
assert.equal($('analysis').value,'arrhenius');
assert.equal($('firstOrder').checked,false);
assert.equal($('thermalScope').value,'');
assert.match($('thermalChange').textContent,/输入列或单位/);
"""
        subprocess.run([shutil.which("node"),"-"],input=script,encoding="utf8",check=True,timeout=20)


if __name__=="__main__":
    unittest.main()
