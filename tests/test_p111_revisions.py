"""SIMULATED style changes, explicit resets, and independent pinning failures."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import selection
from studio.agent_entry import prepare,revise_plan
from studio.selection import Studio,ChoiceError
from studio.versions import versions,resume
from test_p8_versions import publish

REQUEST=dict(data_kind="SIMULATED",x="时间 [s]",y=["东路电压 [mV]","南路电压 [mV]","西路电压 [mV]"],
             labels=["东","南","西"],y_quantity="电压",preset="mono",formats=["pdf"],page="85mm",
             style_overrides={"y2":{"color":"#863E92","symbol":"triangle","fill":"open","symbol_size":9}})


class Edits(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.runs=self.root/"runs"
        self.path=self.root/"SIMULATED_cases.csv"
        self.path.write_text("时间 [s],东路电压 [mV],南路电压 [mV],西路电压 [mV]\n0,1,2,3\n1,2,3,4\n","utf8")
        self.app=Studio(self.path,runs=self.runs,allow_native=True)
        self.plan=prepare(self.path,REQUEST,runs=self.runs)["plan"]

    def revise(self,**kwargs):
        return revise_plan(self.plan,kwargs,runs=self.runs)["plan"]

    def save(self,name):
        o=self.app.offer(self.app.session_id,REQUEST)
        return self.app.save_style(self.app.session_id,o["plan_id"],name)["ref"]

    def edition(self,ref):
        return self.runs/"styles"/ref["id"]/f"{ref['version']:08d}.json"

    def test_exact_changes(self):
        self.assertEqual(self.plan,self.revise(preset="mono"))
        talk=self.revise(preset="talk")
        expected=prepare(self.path,dict(REQUEST,preset="talk"))["plan"]
        self.assertEqual(talk,expected)
        self.assertEqual(talk["appearance"]["series"][1],self.plan["appearance"]["series"][1])
        changed=self.revise(style_overrides={"y2":{"symbol_size":11}})
        left,right=self.plan["appearance"]["series"],changed["appearance"]["series"]
        self.assertEqual(right,[left[0],dict(left[1],symbol_size=11),left[2]])
        cleared=self.revise(reset_style=True)
        self.assertNotIn("style_overrides",cleared["appearance"])
        self.assertIsNone(self.revise(reset_style=False))
        self.assertIsNone(self.revise(reset_style=True,style_overrides=REQUEST["style_overrides"]))
        self.assertIsNone(prepare(self.path,dict(REQUEST,reset_style=True))["plan"])

    def test_default_page_is_a_revision_operation(self):
        result=self.revise(page="origin_default",formats=["png"])
        target=dict(REQUEST,formats=["png"])
        del target["page"]
        self.assertEqual(result,prepare(self.path,target)["plan"])
        self.assertEqual(result["appearance"],self.plan["appearance"])
        self.assertNotIn("layout",result["delivery"])
        self.assertIsNone(self.revise(formats=["png"]))
        self.assertIsNone(prepare(self.path,dict(REQUEST,page="origin_default"))["plan"])

    def test_family_isolation_and_gap(self):
        refs=[self.save("SIMULATED 版本") for _ in range(3)]
        independent=self.save("SIMULATED 独立")
        q=dict(REQUEST,style_ref=refs[-1])
        folder=publish(self.app,q)
        valid=publish(self.app,dict(REQUEST,style_ref=independent))
        self.assertEqual(len(versions(self.app)),2)
        active=self.app.offer(self.app.session_id,q)
        self.edition(refs[1]).rename(self.edition(refs[1]).with_suffix(".detached"))
        listed=self.app.list_styles()
        self.assertEqual({r["ref"]["sha256"] for r in listed},{refs[0]["sha256"],independent["sha256"]})
        self.assertEqual(len(self.app.style_issues()),1)
        with self.assertRaises(ChoiceError):
            self.app.confirm(active["token"],active["plan_id"],"plan")
        with self.assertRaises(ChoiceError):
            self.app.read_style(refs[-1])
        with self.assertRaises(ChoiceError):
            resume(self.app,folder.name)
        self.assertEqual(resume(self.app,valid.name)["resumed_from"],valid.name)
        self.edition(refs[0]).write_text("SIMULATED invalid edition","utf8")
        self.assertEqual([r["ref"] for r in self.app.list_styles()],[independent])
        with self.assertRaises(ChoiceError):
            self.app.read_style(refs[0])
        self.assertEqual(self.app.read_style(independent)["ref"],independent)

    def test_stale_source_and_token(self):
        first=self.app.offer(self.app.session_id,REQUEST)
        bad=dict(REQUEST,y=["东路电压 [mV]","西路电压 [mV]","南路电压 [mV]"],labels=["东","西","南"])
        new=self.app.offer(self.app.session_id,bad)
        with self.assertRaises(ChoiceError):
            self.app.confirm(first["token"],first["plan_id"],"plan")
        path=self.app.confirm(new["token"],new["plan_id"],"native")
        with patch.object(selection,"RUNS",self.runs):
            self.assertEqual(selection.revalidate(path)["plan_id"],new["plan_id"])
            self.path.write_bytes(self.path.read_bytes()+b"2,3,4,5\n")
            with self.assertRaises(ChoiceError):
                selection.revalidate(path)
        self.assertIsNone(self.revise(preset="clean"))


if __name__=="__main__":
    unittest.main()
