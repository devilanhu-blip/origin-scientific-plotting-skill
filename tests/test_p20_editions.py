"""Small SIMULATED fixtures for the versioned, direct two-edition relationship."""
from unittest.mock import patch
from pathlib import Path
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import sys
import shutil
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import history
from studio.selection import Studio, ChoiceError, file_hash
from test_p8_versions import publish, read, replace
from test_p81_offline import fixture
from test_p13_history import BASIC, indexed, tree
from test_p20_history import record

P19="v0.19.0-alpha.1"
P20="v0.20.0-alpha.1"
ONE=dict(BASIC,page="85mm",requirements=dict(origin="agent",kind="scatter",errors="none",
         black=True,page="85mm",formats=["pdf"],next_edition="talk"))
TWO=dict(BASIC,page="16:9",preset="talk",formats=["png"],
         requirements=dict(kind="scatter",errors="none",page="16:9",black=False,
                           origin="user",formats=["png"],previous=ONE["requirements"]))


def stamp(folder,version,first=None):
    indexed(folder)
    p=folder/"published.json"
    item=read(p)
    item["studio_version"]=version
    if first:
        item["parent"]=dict(run=first.name,plan_id=read(first/"plan.json")["plan_id"],
                            published_sha256=file_hash(first/"published.json"),changed=["appearance","delivery"])
        if version!=P19:
            item["edition_of"]=first.name
    replace(p,item)
    return folder


def related(folder):
    return history.related_editions(folder.parent,folder.name,file_hash(folder/"published.json"))


class Editions(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name)
        self.runs=self.tmp/"copies"
        self.file=self.tmp/"SIMULATED_not_for_listing.csv"
        self.file.write_text("时间 [s],电压 [mV],备注\n0,1,SIMULATED\n1,2,样品机密\n",encoding="utf8")
        self.s=Studio(self.file,runs=self.runs,allow_native=True)

    def pair(self,version=P20):
        first=stamp(publish(self.s,ONE,native=True),version)
        second=stamp(fixture(self.s,TWO),version,first)
        return first,second

    def test_both_directions_and_separate_workspaces(self):
        for version,evidence in ((P19,"p19_parent"),(P20,"edition_of")):
            a,b=self.pair(version)
            record(b)
            duplicate=stamp(publish(Studio(self.file,runs=self.runs,allow_native=True),ONE,native=True),version)
            self.assertEqual(read(a/"plan.json"),read(duplicate/"plan.json"))
            self.assertEqual(related(duplicate)["state"],"insufficient")
            before=tree(self.runs)
            for f,g,direction in ((a,b,"child"),(b,a,"parent")):
                result=related(f)
                peer,=result["items"]
                self.assertEqual(peer["run_id"],g.name)
                self.assertEqual(peer["relation"],direction)
                self.assertEqual(peer["evidence"],evidence)
                self.assertEqual(peer["local_review"]["complete"],g==b)
                self.assertEqual(peer["delivery_names"],read(g/"confirmation.json")["selected"])
                for private in ("not_for_listing","样品机密","电压","时间","token","source_ref","directory","url"):
                    self.assertNotIn(private,str(peer))
                with patch.object(Path,"iterdir",guarded_iterdir(self.runs)):
                    exact=history.verify_related(self.runs,f.name,file_hash(f/"published.json"),
                                                g.name,file_hash(g/"published.json"))
                    self.assertEqual(peer,exact)
            self.assertEqual(tree(self.runs),before)
            self.assertIsNone(self.s.current)
            archive=self.tmp/version
            shutil.copytree(b,archive/b.name)
            self.assertEqual(related(archive/b.name)["state"],"insufficient")
            shutil.copytree(a,archive/a.name)
            self.assertEqual(related(archive/a.name)["items"][0]["local_review"]["state"],"missing")
            self.s.load(self.file)

    def test_p20_requires_explicit_matching_marker_and_checked_parent(self):
        a,b=self.pair()
        path=b/"published.json"
        original=read(path)
        expected=file_hash(path)
        for change in (dict(edition_of=None),dict(edition_of=b.name),
                       dict(parent=dict(original["parent"],changed=["delivery"])),
                       dict(parent=dict(original["parent"],plan_id="9"*64)),
                       dict(parent=dict(original["parent"],published_sha256="f"*64)),
                       dict(studio_version=P19)):
            altered=dict(original,**change)
            if not altered["edition_of"]:altered.pop("edition_of")
            replace(path,altered)
            self.assertFalse(related(a)["items"])
            self.assertFalse(related(b)["items"])
            with self.assertRaises(ChoiceError):
                history.verify_related(self.runs,a.name,file_hash(a/"published.json"),b.name,expected)
        replace(path,original)
        self.assertTrue(related(a)["items"])
        (a/"rows.csv").write_bytes(b"SIMULATED changed")
        self.assertEqual(related(b)["state"],"insufficient")
        self.assertTrue(history.inspect_run(self.runs,b.name)["can_view"])

    def test_multiple_peers_search_once_filter_independently(self):
        a,b=self.pair()
        c=stamp(fixture(self.s,TWO),P20,a)
        bad=publish(self.s,TWO)
        (bad/"published.json").write_bytes(b"{bad")
        before=tree(self.runs)
        with patch.object(history,"_inspect",wraps=history._inspect) as inspect:
            peers=related(a)["items"]
            self.assertEqual({v["run_id"] for v in peers},{b.name,c.name})
            self.assertEqual(inspect.call_count,3)
        self.assertEqual(tree(self.runs),before)
        (c/"delivery/project.opju").write_bytes(b"SIMULATED corrupted")
        self.assertEqual([v["run_id"] for v in related(a)["items"]],[b.name])
        self.assertFalse(related(bad.parent/b.name)["items"][0].get("url"))

    def test_plan_same_pixels_or_cross_method_cannot_supply_a_pair(self):
        a=stamp(publish(self.s,ONE,native=True),P20)
        plan=stamp(publish(self.s,TWO),P20,a)
        self.assertEqual(related(plan)["state"],"not_applicable")
        self.assertFalse(related(a)["items"])
        for field,new in (("previous",dict(ONE["requirements"],origin="user")),("origin","agent")):
            q=deepcopy(TWO)
            q["requirements"][field]=new
            if field=="origin":
                q["requirements"].pop("previous")
            s=Studio(self.file,runs=self.runs,allow_native=True)
            stamp(fixture(s,q),P20,a)
            self.assertFalse(related(a)["items"])
        alt=self.tmp/"SIMULATED_changed.csv"
        alt.write_bytes(self.file.read_bytes().replace(b"1,2",b"1,3"))
        stamp(fixture(Studio(alt,runs=self.runs,allow_native=True),TWO),P20,a)
        self.assertFalse(related(a)["items"])
        self.assertTrue(history.inspect_run(self.runs,a.name)["can_view"])

    def test_reject_change_after_listing(self):
        a,b=self.pair()
        before=file_hash(a/"published.json")
        child=file_hash(b/"published.json")
        self.assertEqual(related(a)["items"][0]["published_sha256"],child)
        (b/"delivery/graph.png").write_bytes(b"SIMULATED changed")
        self.assertEqual(related(a)["state"],"insufficient")
        with self.assertRaises(ChoiceError):
            history.verify_related(self.runs,a.name,before,b.name,child)
        with self.assertRaises(ChoiceError):
            history.related_editions(self.runs,a.name,"f"*64)

    def test_confirmation_order_excludes_only_the_relationship(self):
        for version in (P19,P20):
            a,b=self.pair(version)
            before=file_hash(a/"published.json")
            stamp_a=datetime.fromisoformat(read(a/"confirmation.json")["confirmed"])
            receipt=b/"confirmation.json"
            marker=b/"published.json"
            original=read(receipt)
            original_marker=read(marker)
            for text,allowed in (
                ("2000-01-01T00:00:00Z",False),
                ((stamp_a-timedelta(microseconds=1)).astimezone(timezone(timedelta(hours=12))).isoformat(),False),
                (stamp_a.astimezone(timezone.utc).isoformat().replace("+00:00","Z"),True),
                (stamp_a.astimezone(timezone(timedelta(hours=8))).isoformat(),True),
                ((stamp_a+timedelta(microseconds=1)).astimezone(timezone(timedelta(hours=-10))).isoformat(),True),
                (stamp_a.replace(tzinfo=None).isoformat(),False),
                ("0001-01-01T00:00:00+08:00",False),
            ):
                with self.subTest(version=version,child_time=text):
                    replace(receipt,dict(original,confirmed=text))
                    changed=deepcopy(original_marker)
                    changed["sha256"]["confirmation.json"]=file_hash(receipt)
                    replace(marker,changed)
                    after=file_hash(marker)
                    for f,g,fh,gh in ((a,b,before,after),(b,a,after,before)):
                        self.assertTrue(history.inspect_run(self.runs,f.name)["can_view"])
                        self.assertEqual(bool(related(f)["items"]),allowed)
                        if allowed:
                            self.assertEqual(history.verify_related(self.runs,f.name,fh,g.name,gh)["run_id"],g.name)
                        else:
                            with self.assertRaises(ChoiceError):
                                history.verify_related(self.runs,f.name,fh,g.name,gh)
            self.s.load(self.file)


def guarded_iterdir(root):
    original=Path.iterdir
    def scan(path):
        if path==root:
            raise AssertionError("direct access must not scan the workspace")
        return original(path)
    return scan
