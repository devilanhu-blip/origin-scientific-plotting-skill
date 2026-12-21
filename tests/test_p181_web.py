"""SIMULATED mixed-role, width and cycle regressions at the application boundary."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio.result_index import inverse_details
from studio.selection import Studio, ChoiceError
from studio.web import App


class Recheck(unittest.TestCase):
    def setUp(self):
        work=TemporaryDirectory(prefix="SIMULATED_review_")
        self.addCleanup(work.cleanup)
        self.runs=Path(work.name)/"runs"

    def sample(self,name):
        src=ROOT/"examples"/("SIMULATED_"+name+".csv")
        self.session=Studio(src,runs=self.runs)
        self.app=App(self.session)
        return json.loads(src.with_suffix(".json").read_bytes())

    def request(self,q,op="offer",**kw):
        return self.app.dispatch(op,dict(session=self.session.session_id,choice=q,**kw))

    def conflict(self,q,bad,code,field,method):
        accepted=self.request(q)
        k={} if method=="offer" else {"known":[accepted["digests"][name]
                    for name in ("data_analysis","chart_semantics")]}
        with self.assertRaises(ChoiceError) as failure:
            self.request(bad,method,**k)
        reasons=failure.exception.diagnostics
        self.assertIn((code,field),[(r["code"],r["field"]) for r in reasons])
        self.assertIsNone(self.session.current)
        with self.assertRaises(ChoiceError):
            self.app.dispatch("submit",dict(action="plan",plan_id=accepted["plan_id"],token=accepted["token"]))
        resumed=self.request(q)
        self.assertEqual(resumed["plan_id"],accepted["plan_id"])
        self.assertNotEqual(resumed["token"],accepted["token"])
        self.assertFalse(self.runs.exists() and any(self.runs.glob("SIMULATED_*")))

    def test_withdraw_both_ways_and_restore(self):
        q=self.sample("dual_width")
        for method in ("offer","preview","refresh-look"):
            for key in ("source","definition","header"):
                bad=deepcopy(q)
                if key=="header":bad["error_columns"].reverse()
                else:bad["error_columns"][0][key]=q["error_columns"][1][key]
                self.conflict(q,bad,"SAMPLE_WIDTH","error_columns[0]."+key,method)
            bad=deepcopy(q)
            bad["labels"].reverse()
            self.conflict(q,bad,"SAMPLE_LABEL","labels[0]",method)

    def test_order_changes_the_complete_pair(self):
        q=self.sample("dual_width")
        start=self.request(q)
        for key in ("labels","y","error_columns"):q[key].reverse()
        end=self.request(q)
        self.assertEqual(end["errors"],start["errors"][::-1])
        self.assertEqual(end["ys"],start["ys"][::-1])
        for left,right in zip(start["error_rows"],end["error_rows"],strict=True):
            self.assertEqual(left,right[3:]+right[:3])

    def test_optical_review_and_portable_note(self):
        q=self.sample("optical")
        good=self.request(q)
        self.assertTrue(good["inverse"]["qc"][0]["passed"])
        d=self.session.current["plan"]["data_analysis"]
        self.assertIn("先判测液",inverse_details(d,False))
        self.assertNotIn("状态 4",inverse_details(d,False))
        self.assertIn("状态 4",inverse_details(d,True))
        bad=deepcopy(q)
        bad["inverse"]["reason"]+="只使用 A 取值范围 0.5 至 0.8 的标准。"
        self.conflict(q,bad,"OPTICAL_METHOD","inverse.reason","preview")

    @unittest.skipUnless(shutil.which("node"),"needs Node for the view functions")
    def test_specific_controls_and_stale_offer_withdrawal(self):
        checks=(ROOT/"studio/checks.js").read_text("utf8")
        picker=(ROOT/"studio/picker.js").read_text("utf8")
        src=checks[checks.index("function diagnosticTarget("):checks.index("function scientificIssues(")]
        src+=picker[picker.index("let pictureQueue="):picker.index("async function checkedPicture(")]
        src+="""
const assert=require('node:assert/strict');
const st={session:'current'}, calls=[];
const api=async name=>{calls.push(name)}, problem=assert.fail;
for(const [field,id] of [['error_columns[0].source','widthSource'],['error_columns[1].definition','widthMeaning2'],
 ['error_columns[1].header','widthColumn2'],['labels[1]','tag1'],['labels[0]','tag0'],['connect_reason','reason']]){
 assert.equal(diagnosticTarget({field})[1],id)
}
let sequence=1,busy=false;
async function checkedPicture(c){calls.push(c);return c}
(async()=>{
 await queuePicture('first',1);
 withdrawPreviousPicture(); sequence=2;
 await queuePicture('next',2);
 assert.deepEqual(calls,['first','cancel','next']);
 withdrawPreviousPicture(); st.session='other';
 await pictureQueue;
 assert.deepEqual(calls,['first','cancel','next'])
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        subprocess.run(["node","-"],input=src,encoding="utf8",check=True,timeout=25)

    def test_worker_in_isolated_process(self):
        subprocess.run([sys.executable,"-I","-B","-X","utf8",
                        str(ROOT/"tests/native_limits_contract.py"),"-v"],check=True,timeout=75)


if __name__=="__main__":
    unittest.main()
