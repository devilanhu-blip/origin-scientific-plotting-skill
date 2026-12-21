"""SIMULATED: no renderer, launch, registration helper or machine discovery."""
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import history,visual_review
from studio.selection import Studio,ChoiceError,file_hash
from test_p8_versions import publish,read
from test_p13_history import BASIC


def marker(folder):
    publication=read(folder/"published.json")
    return dict(schema="studio.visual-review/1",run_id=folder.name,plan_id=publication["plan_id"],
                published_sha256=file_hash(folder/"published.json"),source=True,graphics=True,files=True,
                reviewed=read(folder/"confirmation.json")["confirmed"])


def record(folder,body=None):
    dst=folder.parent/"reviews"/(folder.name+".json")
    dst.parent.mkdir(exist_ok=True)
    dst.write_text(json.dumps(marker(folder) if body is None else body),encoding="utf8")
    return dst


def files(root):
    return {str(f.relative_to(root)):file_hash(f) for f in root.rglob("*") if f.is_file()}


class VerifiedCards(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.runs=self.root/"work"
        self.path=self.root/"SIMULATED_secret.csv"
        self.path.write_text("时间 [s],电压 [mV],备注\n0,5,机密样品\n1,8,SIMULATED\n",encoding="utf8")
        self.s=Studio(self.path,runs=self.runs,allow_native=True)

    def test_three_identical_plans_only_one_review(self):
        group=[publish(self.s,BASIC,native=True) for _ in range(3)]  # offline placeholders
        self.assertEqual(len({read(f/"plan.json")["plan_id"] for f in group}),1)
        reviewed=group[1]
        local=record(reviewed)
        before=files(self.runs)
        with patch.object(visual_review,"status",side_effect=AssertionError("early disclosure")):
            for card in history.browse(self.runs):
                self.assertFalse(card["can_view"])
                self.assertFalse({"local_review","delivery_names","files"} & card.keys())
        for card in history.recent(self.runs):
            summary=json.dumps(card,ensure_ascii=False)
            for secret in ("secret","机密样品",str(self.root),"时间 [s]"):
                self.assertNotIn(secret,summary)
            status=card["local_review"]
            if card["run_id"]==reviewed.name:
                self.assertEqual(status["state"],"verified")
                self.assertTrue(status["complete"])
                self.assertEqual(status["sha256"],file_hash(local))
            else:
                self.assertEqual(status,dict(state="missing",complete=False))
            self.assertEqual(card["delivery_names"],["project.opju","graph.pdf"])
            self.assertEqual(card["review_names"],["graph.png"])
            info=history.inspect_run(self.runs,card["run_id"],details=True)
            self.assertEqual(info["local_review"],status)
            self.assertEqual([f["path"] for f in info["delivery_files"]],["delivery/project.opju","delivery/graph.pdf"])
            for f in info["delivery_files"]+info["review_files"]:
                self.assertEqual(f["sha256"],file_hash(self.runs/card["run_id"]/f["path"]))
        self.assertEqual(before,files(self.runs))
        self.assertIsNone(self.s.current)

    def test_same_name_only_in_this_root(self):
        f=publish(self.s,BASIC,native=True)
        src=record(f)
        archive=self.root/"archive"
        copied=archive/f.name
        shutil.copytree(f,copied)
        before=files(archive)
        self.assertEqual(history.inspect_run(archive,f.name)["local_review"]["state"],"missing")
        self.assertEqual(files(archive),before)
        local=record(copied)
        self.assertEqual(history.inspect_run(archive,f.name)["local_review"]["sha256"],file_hash(local))
        local.write_bytes(b"{")
        self.assertEqual(history.inspect_run(archive,f.name)["local_review"]["state"],"invalid")
        self.assertEqual(history.inspect_run(self.runs,f.name)["local_review"]["sha256"],file_hash(src))

    def test_invalid_marker_does_not_corrupt_engineering_files(self):
        f=publish(self.s,BASIC,native=True)
        path=record(f)
        for update in (dict(files=1),dict(source=False),dict(plan_id="e"*64),dict(reviewed="not a timestamp"),
                       dict(published_sha256="0"*64),dict(extra=True),dict(reviewed="2026-12-21")):
            record(f,dict(marker(f),**update))
            info=history.inspect_run(self.runs,f.name)
            self.assertTrue(info["can_view"])
            self.assertEqual(info["local_review"]["state"],"invalid")
            self.assertNotIn("sha256",info["local_review"])
        for raw in (b"[]",b"{}"*4097,b"",b'{"files":true,"files":false}'):
            path.write_bytes(raw)
            self.assertEqual(history.inspect_run(self.runs,f.name)["local_review"]["state"],"invalid")
        path=record(f)
        before=file_hash(path)
        path.write_bytes(path.read_bytes()+b"\n")
        row=history.inspect_run(self.runs,f.name)
        self.assertNotEqual(row["local_review"]["sha256"],before)
        self.assertEqual(row["local_review"]["sha256"],file_hash(path))
        (f/"delivery/project.opju").write_bytes(b"SIMULATED changed")
        invalid=history.inspect_run(self.runs,f.name,details=True)
        self.assertFalse(invalid["can_view"])
        self.assertFalse({"files","delivery_files","local_review"} & invalid.keys())

    def test_only_plan_and_mid_check_change(self):
        plan=publish(self.s,BASIC)
        record(plan)
        p=history.inspect_run(self.runs,plan.name,details=True)
        self.assertEqual(p["local_review"]["state"],"not_applicable")
        self.assertEqual(p["delivery_files"],[])
        self.assertEqual(p["review_names"],[])
        self.assertNotIn("project.opju",p["delivery_names"])
        native=publish(self.s,BASIC,native=True)
        review=record(native)
        original=history._check_again
        def changed(*args):
            original(*args)
            review.write_bytes(b"SIMULATED substitution")
        with patch.object(history,"_check_again",side_effect=changed):
            info=history.inspect_run(self.runs,native.name)
        self.assertEqual(info["local_review"]["state"],"invalid")
        self.assertNotIn("sha256",info["local_review"])

    def test_review_time_uses_real_instants_not_clock_text(self):
        f=publish(self.s,BASIC,native=True)
        instant=datetime.fromisoformat(marker(f)["reviewed"])
        for zone in (timezone.utc,timezone(timedelta(hours=8)),timezone(timedelta(hours=-7))):
            time=instant.astimezone(zone).isoformat().replace("+00:00","Z")
            path=record(f,dict(marker(f),reviewed=time))
            review=history.inspect_run(self.runs,f.name)["local_review"]
            self.assertTrue(review["complete"])
            self.assertEqual(review["sha256"],file_hash(path))
        for time in ((instant-timedelta(microseconds=1)).isoformat(),"9999-12-31T23:59:59Z",
                     "0001-01-01T01:00:00+23:00","9999-12-31T22:59:00-23:00",
                     instant.isoformat().replace("T","?"),instant.replace(tzinfo=None).isoformat()):
            path=record(f,dict(marker(f),reviewed=time))
            before=files(self.runs)
            card=history.inspect_run(self.runs,f.name)
            self.assertTrue(card["can_view"])
            self.assertEqual(card["local_review"]["state"],"invalid")
            self.assertIn("时间",card["local_review"]["issue"])
            self.assertNotIn("sha256",card["local_review"])
            self.assertEqual(files(self.runs),before)
        self.assertFalse(visual_review._valid_time({"confirmed":"2026-01-01T12:30:00"},instant.isoformat()))
        self.assertTrue(visual_review._valid_time({},instant.isoformat()))

    def test_future_confirmation_cannot_create_a_marker(self):
        f=publish(self.s,BASIC,native=True)
        row=history.inspect_run(self.runs,f.name)
        row["confirmed"]="9999-12-30T00:00:00Z"
        before=files(self.runs)
        with self.assertRaises(ChoiceError):
            visual_review.confirm(self.runs,row,dict(source=True,graphics=True,files=True,plan_id=row["plan_id"]),lambda:row)
        self.assertEqual(files(self.runs),before)
        self.assertFalse((self.runs/"reviews").exists())
