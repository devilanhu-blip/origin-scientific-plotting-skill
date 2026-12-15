"""SIMULATED, read-only archives and identity-free style exchange."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio.history import inspect_run,relink
from studio.preferences import remember,read as read_finish
from studio.selection import Studio,ChoiceError
from studio.style_exchange import export_style,inspect_style,import_style
from studio.style_presets import encoded,sha
from test_p8_versions import publish
from test_p13_history import CSV,FIT,tree

PROBES=dict(data_kind="SIMULATED",x="时间 [s]",y=["通道 C [mV]","通道 A [mV]","通道 B [mV]"],
            y_quantity="私密仪器读数",labels=["内标紫","内标蓝","内标红"],preset="talk",formats=["pdf"],page="85mm",
            style_order=[2,3,1],style_overrides={"y1":{"color":"#673F11","symbol_size":9}})


def sign(payload):
    clone=deepcopy(payload)
    clone.pop("content_sha256",None)
    clone["content_sha256"]=sha(encoded(clone))
    return clone


class Exchange(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.a=self.root/"SIMULATED 源"
        self.b=self.root/"SIMULATED 目标"
        self.source=ROOT/"examples/SIMULATED_sensor_channels.csv"
        self.app=Studio(self.source,runs=self.a)
        offer=self.app.offer(self.app.session_id,PROBES)
        self.ref=self.app.save_style(self.app.session_id,offer["plan_id"],"私密名称")["ref"]
        remember(self.a,self.ref,offer["delivery"])

    def test_effective_order_and_anonymous_packet(self):
        original=tree(self.a)
        data=export_style(self.a,self.ref)
        self.assertEqual(set(data),{"schema","preset","kind","count","has_fit","has_error","slots","content_sha256"})
        self.assertEqual(data["slots"][0]["color"],"#673F11")
        self.assertIs(type(data["slots"][0]["symbol_size"]),int)
        self.assertEqual(inspect_style(json.loads(json.dumps(data))),data)
        for secret in ("内标","私密","85mm","pdf","style_order","data_kind","source_ref",
                       self.ref["id"],self.ref["sha256"],self.source.name):
            self.assertNotIn(secret,json.dumps(data,ensure_ascii=False))
        entry=import_style(self.b,data,"本地新名")
        self.assertIsNone(read_finish(self.b,entry["ref"]))
        packet=export_style(self.a,self.ref,include_finish=True)
        self.assertEqual(packet["finish"],dict(page="85mm",formats=["pdf"]))
        new=import_style(self.b,packet,"本地新名",include_finish=True)
        self.assertEqual(new["ref"]["version"],2)
        self.assertEqual(read_finish(self.b,new["ref"]),packet["finish"])
        self.assertEqual(export_style(self.b,new["ref"],include_finish=True),packet)
        self.assertEqual(tree(self.a),original)
        target=Studio(self.source,runs=self.b)
        q={k:v for k,v in PROBES.items() if k not in ("style_order","preset","page","formats","style_overrides")}
        o=target.preview(target.session_id,dict(q,style_ref=new["ref"]))
        self.assertEqual(o["style"]["series"][0]["color"],"#673F11")
        self.assertEqual(o["delivery"]["page"],"origin_default")
        with self.assertRaises(ChoiceError):
            target.preview(target.session_id,dict(q,style_ref=new["ref"],y=q["y"][:2],labels=q["labels"][:2]))

    def test_no_extra_fields_or_invalid_compatibility(self):
        data=export_style(self.a,self.ref,include_finish=True)
        baseline=import_style(self.b,data,"SIMULATED valid")
        previous=tree(self.b)
        corrupted=deepcopy(data)
        corrupted["slots"][0]["color"]="#333333"
        invalid=[corrupted]
        for key,value in (("name","private"),("source","path"),("authorization",True),("version",1),
                          ("kind","scatter3D"),("count",True),("has_error",1),("has_fit",True),
                          ("finish",{"page":"85mm","formats":["png"]}),("finish",dict(data["finish"],units="s")),
                          ("fit_line",data["slots"][0])):
            invalid.append(sign(dict(data,**{key:value})))
        for key,value in (("source","path"),("color","#FFFFFF"),("symbol_size",True),("fill","invalid")):
            edit=deepcopy(data)
            edit["slots"][1][key]=value
            invalid.append(sign(edit))
        equal=deepcopy(data)
        equal["slots"][1]=equal["slots"][0]
        invalid.append(sign(equal))
        for candidate in invalid:
            with self.assertRaises(ChoiceError):
                import_style(self.b,candidate,"SIMULATED valid")
            self.assertEqual(tree(self.b),previous)
        with self.assertRaises(ChoiceError):
            import_style(self.b,data,"../escape")
        with self.assertRaises(ChoiceError):
            import_style(self.b,export_style(self.a,self.ref),"新名",include_finish=True)
        self.assertEqual(export_style(self.b,baseline["ref"]),export_style(self.a,self.ref))

    def test_fit_and_error_capabilities(self):
        from test_p9_dual import DUAL,Q as dual
        for path,request in ((CSV,FIT),(DUAL,dual)):
            app=Studio(path,runs=self.a)
            o=app.offer(app.session_id,request)
            ref=app.save_style(app.session_id,o["plan_id"],"SIMULATED visual")["ref"]
            payload=export_style(self.a,ref)
            self.assertEqual(payload["has_fit"],path==CSV)
            self.assertEqual(payload["has_error"],path==DUAL)
            self.assertNotIn("fit_reason",str(payload))
            meta=import_style(self.b,payload,"新名称")
            self.assertEqual(export_style(self.b,meta["ref"]),payload)

    def test_missing_pin_keeps_read_access_only(self):
        q={k:v for k,v in PROBES.items() if k not in ("style_order","style_overrides")}
        q["style_ref"]=self.ref
        f=publish(self.app,q)
        path=next((self.a/"styles").rglob("*.json"))
        path.rename(path.with_suffix(".SIMULATED_detached"))
        prior=tree(self.a)
        info=inspect_run(self.a,f.name,details=True)
        self.assertTrue(info["can_view"])
        self.assertTrue(info["missing_style"])
        new=Studio(self.source,runs=self.b)
        with self.assertRaises(ChoiceError):
            relink(new,self.a,f.name)
        self.assertIsNone(new.current)
        seed=relink(new,self.a,f.name,replacement_preset="clean")
        self.assertNotIn("style_ref",seed["style"])
        self.assertTrue(seed["rebinding"]["style_replaced"])
        self.assertTrue(seed["rebinding"]["pen_changes"])
        self.assertEqual(seed["rebinding"]["changed"],["appearance"])
        self.assertEqual(seed["delivery"]["page"],"85mm")
        self.assertEqual(tree(self.a),prior)
        self.assertFalse(self.b.exists())
