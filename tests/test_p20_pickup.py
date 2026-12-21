"""SIMULATED transfers on a local work root. No Origin, no network beyond loopback."""
import http.client
import io
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import pickup, workspace_api
from studio.selection import Studio, ChoiceError, file_hash
from studio.web import App, LocalServer
from test_p8_versions import publish
from test_p13_history import tree
from test_p20_history import record
from test_p20_editions import ONE, TWO, P20, stamp, fixture


def identity(folder,scope="current"):
    return dict(scope=scope,run_id=folder.name,published_sha256=file_hash(folder/"published.json"))


def prior(row):
    return dict(run_id=row["run_id"],published_sha256=row["published_sha256"],review=pickup.stamp(row))


class Pickup(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory(prefix="SIMULATED_pickup_")
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.runs=self.base/"SIMULATED_current"
        self.file=self.base/"SIMULATED_hidden.csv"
        self.file.write_text("时间 [s],电压 [mV],备注\n0,1,SIMULATED\n1,2,私人标识\n",encoding="utf8")
        self.s=Studio(self.file,runs=self.runs,allow_native=True)
        self.app=App(self.s)
        self.a=stamp(publish(self.s,ONE,native=True),P20)
        self.b=stamp(fixture(self.s,TWO),P20,self.a)
        self.review=record(self.a)

    def detail(self,path,scope="current",via=None):
        row=self.app.dispatch("verify-card",identity(path,scope))
        self.assertFalse(any(v in json.dumps(row,ensure_ascii=False)
                             for v in [self.file.name,"私人标识","source_ref","directory","history-file/"]))
        return self.app.dispatch("open-record",dict(scope=scope,via=via,**prior(row)))

    def bundle(self,item):
        return self.app.dispatch("collect-run",dict(collection=item["collection"]))

    def check_zip(self,name,content,path):
        self.assertEqual(name,path.name+"-delivery.zip")
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            self.assertIsNone(z.testzip())
            expected={path.name+"/delivery/"+p.name:p.read_bytes() for p in (path/"delivery").iterdir()}
            self.assertEqual(len(z.namelist()),len(expected))
            self.assertEqual({n:z.read(n) for n in z.namelist()},expected)

    def test_a_matching_manifest_cannot_make_a_clipped_export_retrievable(self):
        from simulated_vector import native_pdf
        from studio import history
        from test_p13_history import BASIC
        # The producer itself emitted the bad page. Every recorded hash matches.
        for scale in (1.2, 5/6):
            with patch("test_p8_versions.native_pdf",side_effect=lambda n:native_pdf(n,scale=scale)):
                separate=Studio(self.file,runs=self.runs,allow_native=True)
                bad=publish(separate,BASIC,native=True)
            marker=json.loads((bad/"published.json").read_bytes())
            self.assertEqual(marker["sha256"]["delivery/graph.pdf"],file_hash(bad/"graph.pdf"))
            self.assertEqual(file_hash(bad/"delivery/graph.pdf"),file_hash(bad/"graph.pdf"))
            state=history.inspect_run(self.runs,bad.name,details=True)
            self.assertFalse(state["can_view"] or state["can_relink"])
            self.assertNotIn("files",state)
            self.assertNotIn("collection",state)
            with self.assertRaisesRegex(ChoiceError,"原生 PDF 图页"):
                self.app.dispatch("verify-card",identity(bad))
            with self.assertRaises(ChoiceError):
                self.app.dispatch("inspect-run",identity(bad))
        self.check_zip(*self.bundle(self.detail(self.a)),self.a)

    def test_current_archive_and_missing_registration_are_distinct(self):
        other=self.base/"SIMULATED_archive"
        shutil.copytree(self.runs,other,ignore=shutil.ignore_patterns("reviews"))
        self.s.archive=other
        before=tree(self.base)
        for root,scope,state in [(self.runs,"current","verified"),(other,"archive","missing")]:
            first=self.detail(root/self.a.name,scope)
            self.assertEqual(first["local_review"]["state"],state)
            self.check_zip(*self.bundle(first),self.a)
            peers=self.app.dispatch("related-editions",dict(scope=scope,**prior(first)))
            second,=peers["items"]
            self.assertEqual(second["run_id"],self.b.name)
            matched=self.detail(root/self.b.name,scope,prior(first))
            self.check_zip(*self.bundle(matched),self.b)
        with self.assertRaises(ChoiceError):
            self.detail(other/self.a.name,"archive",prior(matched)|{"published_sha256":"1"*64})
        self.assertEqual(tree(self.base),before)
        self.assertIsNone(self.s.current)

    def test_plan_has_no_collection_even_when_request_is_explicit(self):
        p=stamp(publish(Studio(self.file,runs=self.runs),ONE),P20)
        item=self.detail(p)
        self.assertEqual(item["action"],"plan")
        self.assertNotIn("collection",item)
        self.assertEqual(item["delivery_files"],[])
        for v in [item["files"][0]["url"],"delivery-set/bad",{},None]:
            with self.assertRaises(ChoiceError):
                self.app.dispatch("collect-run",dict(collection=v))
        self.assertIsNone(self.s.current)

    def test_after_any_change_retire_the_whole_set_not_an_independent_task(self):
        for path in [self.review,self.a/"delivery/project.opju",self.a/"graph.png",self.a/"result.html"]:
            for single in [False,True]:
                with self.subTest(path=path.name,single=single):
                    item=self.detail(self.a)
                    other=self.detail(self.b)
                    target=next(f for f in item["files"]if f["path"]=="delivery/graph.pdf")
                    original=path.read_bytes()
                    try:
                        path.write_bytes(original+b"!")
                        with self.assertRaises(ChoiceError):
                            if single:
                                workspace_api.requested_file(self.app,target["url"])
                            else:
                                self.bundle(item)
                    finally:
                        path.write_bytes(original)
                    with self.assertRaises(ChoiceError):
                        self.bundle(item)
                    for f in item["files"]:
                        with self.assertRaises(ChoiceError):
                            workspace_api.requested_file(self.app,f["url"])
                    self.check_zip(*self.bundle(other),self.b)
                    self.check_zip(*self.bundle(self.detail(self.a)),self.a)

    def test_archive_pointer_and_linked_record_are_rechecked(self):
        first=self.detail(self.a)
        second=self.detail(self.b,via=prior(first))
        key=second["collection"]
        old=self.review.read_bytes()
        self.review.unlink()
        try:
            with self.assertRaises(ChoiceError):self.bundle(second)
            self.assertNotIn(key,self.app.access)
            with self.assertRaises(ChoiceError):self.detail(self.b,via=prior(first))
            with self.assertRaises(ChoiceError):
                self.app.dispatch("open-record",dict(scope="current",via=None,**prior(first)))
        finally:
            self.review.write_bytes(old)
        self.s.archive=self.runs
        archive_key=self.detail(self.b,"archive")
        self.s.archive=None
        with self.assertRaises(ChoiceError):self.bundle(archive_key)

    def test_bad_peer_revokes_the_broken_side_without_losing_the_other(self):
        for origin,destination in [(self.a,self.b),(self.b,self.a)]:
            for single in [False,True]:
                with self.subTest(link=origin.name,single=single):
                    start=self.detail(origin)
                    via=self.detail(destination,via=prior(start))
                    independent=self.detail(destination)
                    path=origin/"delivery/project.opju"
                    raw=path.read_bytes()
                    try:
                        path.write_bytes(raw+b"!")
                        with self.assertRaises(ChoiceError):
                            if single:
                                workspace_api.requested_file(self.app,via["files"][0]["url"])
                            else:
                                self.bundle(via)
                    finally:
                        path.write_bytes(raw)
                    for invalid in (start,via):
                        with self.assertRaises(ChoiceError):self.bundle(invalid)
                        for f in invalid["files"]:
                            with self.assertRaises(ChoiceError):
                                workspace_api.requested_file(self.app,f["url"])
                    self.check_zip(*self.bundle(independent),destination)
                    for f in independent["files"]:
                        if f["purpose"]=="delivery":
                            actual,b=workspace_api.requested_file(self.app,f["url"])
                            self.assertEqual(b,(destination/f["path"]).read_bytes())
                            expected=destination.resolve(strict=True)/f["path"]
                            self.assertEqual(actual,expected)
                            self.assertTrue(actual.samefile(expected))

    def test_invalid_review_not_confused_with_a_missing_project(self):
        self.review.write_text("not a record",encoding="utf8")
        item=self.detail(self.a)
        self.assertTrue(item["can_view"])
        self.assertEqual(item["local_review"]["state"],"invalid")
        self.assertNotIn("collection",item)
        pdf=next(f for f in item["files"] if f["path"]=="delivery/graph.pdf")
        with self.assertRaises(ChoiceError):
            workspace_api.requested_file(self.app,pdf["url"])

    def test_recheck_after_packing_and_before_returning_any_bytes(self):
        initial=self.detail(self.a)
        data=self.review.read_bytes()
        actual=pickup._bytes
        def read_then_change(folder,path,digest):
            pair=actual(folder,path,digest)
            if path.endswith(".pdf"):
                self.review.write_bytes(data+b"!")
            return pair
        with patch.object(pickup,"_bytes",side_effect=read_then_change):
            with self.assertRaises(ChoiceError):self.bundle(initial)
        self.assertNotIn(initial["collection"],self.app.access)

    def test_local_post_download_is_exact_and_revalidated(self):
        before=tree(self.runs)
        item=self.detail(self.a)
        with LocalServer(self.app) as server:
            loop=threading.Thread(target=server.serve_forever,daemon=True)
            loop.start()
            try:
                def request(body):
                    link=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=18)
                    try:
                        link.request("POST",self.app.prefix+"collect-run",json.dumps(body),
                                     {"Content-Type":"application/json","Origin":server.origin,
                                      "X-Studio":self.app.token})
                        r=link.getresponse()
                        return r.status,r.headers,r.read()
                    finally:
                        link.close()
                payload={"collection":item["collection"]}
                status,headers,blob=request(payload)
                self.assertEqual(status,200)
                self.assertEqual(headers["Content-Type"],"application/zip")
                self.assertEqual(headers["Cache-Control"],"no-store")
                self.check_zip(headers["Content-Disposition"].split("''")[-1],blob,self.a)
                self.assertEqual(request(dict(payload,extra="input_snapshot.csv"))[0],400)
                self.assertEqual(before,tree(self.runs))
                (self.a/"delivery/project.opju").write_bytes(b"SIMULATED incomplete")
                status,headers,error=request(payload)
                self.assertEqual(status,400)
                self.assertNotIn("Content-Disposition",headers)
                self.assertIn("error",json.loads(error))
                self.assertIsNone(self.s.current)
            finally:
                server.shutdown()
                loop.join(5)


if __name__=="__main__":
    unittest.main()
