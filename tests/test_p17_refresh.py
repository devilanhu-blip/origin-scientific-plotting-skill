"""SIMULATED bounded look refresh and pending-only history pages."""
from pathlib import Path
import csv
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import history,selection
from studio.agent_entry import prepare
from studio.import_table import convert,create_copy
from studio.quick_look import header
from studio.selection import Studio,ChoiceError,file_hash
from studio.versions import resume
from test_p8_versions import publish,read

Q=dict(x="时间 [s]",y=["甲电压 [mV]","乙电压 [mV]"],data_kind="SIMULATED",
       labels=["甲","乙"],y_quantity="电压",kind="linesymbol",connect=True,connect_reason="按两路独立采集时序连接。")
BASE=dict(data_kind="SIMULATED",x=Q["x"],y=Q["y"][0])
VISUAL=dict(preset="mono",style_order=[2,1],page="16:9",formats=["png"],
            style_overrides={"y2":{"color":"#785634","line":"dot","line_width":2}})


def keys(offer):
    return [offer["digests"][k] for k in ("data_analysis","chart_semantics")]


def sample(path,n):
    with path.open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow([Q["x"],*Q["y"],"备注"])
        for i in range(n):
            writer.writerow([i if i!=15 else 14, i%31, 81 if i==n-4 else i%9, "模拟\n记录" if not i else ""])


class Refresh(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(temp.cleanup)
        self.area=Path(temp.name)
        self.runs=self.area/"runs"
        self.file=self.area/"SIMULATED_never_disclose.csv"
        sample(self.file,2401)

    def test_threshold_and_exact_revalidation(self):
        for kind in ("scatter","linesymbol"):
            q=Q if kind=="linesymbol" else {k:v for k,v in Q.items() if k not in ("connect","connect_reason","kind")}
            for n in (2400,2401):
                sample(self.file,n)
                s=Studio(self.file,runs=self.runs)
                o=s.offer(s.session_id,q)
                self.assertEqual(o["rows"][-1][0],n+2)
                self.assertEqual(o["rows"][-4][-1],81)
                switched=dict(q,**VISUAL) if kind=="linesymbol" else dict(q,preset="talk")
                now=s.refresh_look(s.session_id,switched,keys(o))
                if n==2400:
                    self.assertIsNone(now)
                    self.assertIsNone(s.current)
                    continue
                truth=prepare(self.file,switched,runs=self.runs)["plan"]
                self.assertTrue(now["reuse_rows"])
                self.assertNotIn("rows",now)
                self.assertEqual(s.current["plan"],header(truth))
                self.assertEqual(now["digests"],truth["digests"])
                self.assertEqual(now["plan_id"],truth["plan_id"])
                self.assertLess(len(json.dumps(now,ensure_ascii=False)),9000)
                with patch.object(selection,"compile_checked",wraps=selection.compile_checked) as rebuild:
                    folder=s.confirm(now["token"],now["plan_id"],"plan")
                    self.assertTrue(rebuild.called)
                self.assertEqual(read(folder/"plan.json"),truth)
                self.assertEqual(file_hash(folder/"input_snapshot.csv"),file_hash(self.file))

    def test_preview_reorder_and_mutation(self):
        a=Studio(self.file,runs=self.runs)
        old=a.offer(a.session_id,Q)
        current=a.current
        known=keys(old)
        preview=a.refresh_look(a.session_id,dict(Q,**VISUAL),known,preview=True)
        self.assertIs(a.current,current)
        self.assertNotIn("token",preview)
        self.assertEqual(preview["style"]["series"][1]["line"],"dot")
        preview["style"]["series"][1]["line"]="solid"
        for edit in (dict(connect_reason="不同的连接依据"),dict(connect=False),dict(kind="line"),
                     dict(labels=Q["labels"][::-1]),dict(y=Q["y"][::-1]),dict(fit="calibration")):
            self.assertIsNone(a.refresh_look(a.session_id,dict(Q,**edit),known,preview=True))
        for edit in (dict(connect_reason=None),dict(connect=1)):
            with self.assertRaises(ChoiceError):
                a.refresh_look(a.session_id,dict(Q,**edit),known,preview=True)
        for invalid in (known[::-1],["0"*64]*2,[],[1,2]):
            self.assertIsNone(a.refresh_look(a.session_id,Q,invalid,preview=True))
        with patch.object(selection,"compile_checked",side_effect=AssertionError):
            fresh=a.refresh_look(a.session_id,dict(Q,**VISUAL),known)
        self.assertEqual(fresh["style"]["series"][1]["line"],"dot")
        self.assertNotEqual(fresh["token"],old["token"])
        data=self.file.read_bytes()
        self.file.write_bytes(data.replace(b"81",b"82",1))
        with self.assertRaises(ChoiceError):
            a.refresh_look(a.session_id,Q,known)
        self.assertFalse(a.current)
        self.assertFalse(self.runs.exists())

    def test_managed_value_tables_never_cache(self):
        raw=self.file.read_bytes()
        options=dict(encoding="utf8",separator="comma",header=1,units=False,decimal_columns=[])
        preview,_,_=convert(self.file.name,raw,options)
        entry=create_copy(self.runs,self.file.name,raw,options,preview["proof"])
        s=Studio(entry["source"],runs=self.runs)
        for q in (Q,BASE):
            o=s.offer(s.session_id,q)
            self.assertIsNone(s._look)
            self.assertIsNone(s.refresh_look(s.session_id,dict(q,preset="mono"),keys(o)))
        with (s.path.parent/"source-map.json").open("ab") as f:
            f.write(b"\n")
        with self.assertRaises(ChoiceError):
            s.offer(s.session_id,Q)

    def test_history_pages_are_opaque_bounded_and_non_authorizing(self):
        self.assertFalse(history.browse(self.runs))
        sample(self.file,3)
        s=Studio(self.file,runs=self.runs)
        items=[publish(s,dict(Q,preset=style)) for style in ("clean","mono","talk","clean")]
        truth=history.recent(self.runs)
        with patch.object(history,"_inspect",side_effect=AssertionError):
            first=history.browse(self.runs,limit=2)
            last=history.browse(self.runs,limit=2,offset=2)
        self.assertEqual([d["run_id"] for d in first+last],[d["run_id"] for d in truth])
        for entry in first+last:
            self.assertEqual(entry["status"],"pending")
            self.assertFalse(entry["can_view"] or entry["can_relink"])
            self.assertEqual(entry["published_sha256"],file_hash(self.runs/entry["run_id"]/"published.json"))
            for sensitive in ("never_disclose","电压","甲","乙","preset","method","plan_id","source_ref"):
                self.assertNotIn(sensitive,json.dumps(entry,ensure_ascii=False))
        victim=items[0]
        (victim/"rows.csv").write_bytes(b"SIMULATED replaced")
        self.assertEqual(len(history.browse(self.runs)),4)
        self.assertFalse(history.inspect_run(self.runs,victim.name)["can_view"])
        with self.assertRaises(ChoiceError):
            resume(s,victim.name)
        (items[1]/"published.json").write_bytes(b"x"*65537)
        bad=next(i for i in history.browse(self.runs) if i["run_id"]==items[1].name)
        self.assertEqual(bad["status"],"invalid")
        self.assertFalse(bad["pending"])
        for kw in (dict(limit=0),dict(limit=21),dict(offset=-1),dict(limit=True),dict(offset=True)):
            with self.assertRaises(ChoiceError):
                history.browse(self.runs,**kw)


if __name__=="__main__":
    unittest.main()
