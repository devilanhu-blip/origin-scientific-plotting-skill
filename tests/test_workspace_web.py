"""SIMULATED public launcher, explicit root and portable result acceptance checks."""
import http.client
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import launch
from studio import diagnostics, selection, workspace, web
from studio.history import inspect_run
from studio.selection import ChoiceError, Studio, revalidate, file_hash


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs=[]
        self.scripts=[]

    def handle_starttag(self,tag,attrs):
        if tag in ("script","frame","iframe","form","base","object"):
            self.scripts.append(tag)
        for key,value in attrs:
            if key in ("href","src"):
                self.refs.append(value)


def result(app,choice):
    offered=app.dispatch("offer",dict(session=app.studio.session_id,choice=choice))
    app.dispatch("submit",dict(action="plan",token=offered["token"],plan_id=offered["plan_id"]))
    app.worker.join(20)
    assert not app.worker.is_alive()
    return app.job


def test_report(native="BLOCKED"):
    status={"status":native,"blockers":[] if native=="PRECHECK_OK" else
        [dict(code="SESSION_BUSY",reason="SIMULATED 已打开",action="请先核对")]}
    return dict(python=dict(implementation="CPython",version="3.12.0",bits=64),origin={},
                dependencies={},offline=dict(status="AVAILABLE",blockers=[]),
                layout_85mm=status,native=status)


class Workspace(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(td.cleanup)
        self.tmp=Path(td.name).resolve()
        self.live=self.tmp/"SIMULATED 新 工作区"
        self.old=self.tmp/"SIMULATED_只读副本"
        self.file=self.tmp/"SIMULATED_双路.csv"
        self.file.write_text("时间 [s],电极甲 [mV],电极乙 [mV]\n0,1.00,2.5\n1,1.2,2.70\n2,1.20,2.80\n","utf8")
        self.q=dict(data_kind="SIMULATED",x="时间 [s]",y=["电极甲 [mV]","电极乙 [mV]"],
                    y_quantity="电压",labels=["电极甲","电极乙"],preset="mono",formats=["pdf"],page="85mm")
        self.stream=self.enterContext(patch("sys.stdout",new_callable=io.StringIO))
        self.err=self.enterContext(patch("sys.stderr",new_callable=io.StringIO))

    def app(self,once=False):
        workspace.check_pair(self.live,write=True)
        s=Studio(self.file,runs=self.live)
        s.workspace=self.live
        return web.App(s,once=once)

    def archive(self):
        app=self.app()
        job=result(app,self.q)
        self.assertEqual(job["status"],"done")
        shutil.copytree(self.live,self.old)
        loc=Path(job["folder"])
        return loc.name,file_hash(loc/"published.json")

    def test_guide_can_change_roots_check_and_fall_back(self):
        self.old.mkdir()
        answers=iter(["3",'"'+str(self.live)+'"',"4",str(self.old),"2"])
        with patch.object(diagnostics,"doctor",return_value=test_report()),patch("builtins.input",side_effect=answers), \
                patch.object(web,"serve",return_value=0) as server:
            self.assertEqual(launch.main(["--start","--no-browser","--once",str(self.file)]),0)
        s=server.call_args.args[0]
        self.assertEqual(s.runs,self.live)
        self.assertEqual(s.archive,self.old)
        self.assertEqual(s.path,self.file)
        self.assertFalse(s.enabled())
        self.assertIn("先打开离线计划",self.err.getvalue())
        self.assertFalse(any(self.live.iterdir()))
        self.assertFalse(any(self.old.iterdir()))

    def test_start_must_explicitly_enable_native(self):
        with patch.object(diagnostics,"doctor",return_value=test_report("PRECHECK_OK")):
            for choice,mode in [("",False),("1",False),("2",True)]:
                config=workspace.start(self.live,None,input_fn=lambda:choice)
                self.assertIs(config[2],mode)
                self.assertIs(config[3]["checked_license"],False)
            self.assertIsNone(workspace.start(self.live,None,input_fn=lambda:"q"))
            with patch.object(workspace.tempfile,"TemporaryFile",side_effect=PermissionError()):
                self.assertIsNone(workspace.start(self.live,None,input_fn=iter(["1","q"]).__next__))
            self.assertIn("无法写入",self.err.getvalue())

    def test_workspaces_are_bounded(self):
        self.old.mkdir()
        for a,b in [(self.live,self.tmp),(self.old,self.old),(self.tmp,self.old),
                    (self.file,None),(self.live,self.file),(self.live,self.tmp/"not_here"),
                    (Path(self.tmp.anchor),None),(ROOT,None),(ROOT/"studio",None),
                    (self.tmp/"SIMULATED_20241201_011213_abc456ef",None)]:
            with self.subTest(a=a,b=b),self.assertRaises(ChoiceError):
                workspace.check_pair(a,b,write=True)
        self.assertFalse(self.live.exists())
        self.assertFalse(any(self.old.iterdir()))
        for k in ("workspace","archive","target","path","source"):
            with self.assertRaises(ChoiceError):
                self.app().dispatch("recent",dict(scope="current",offset=0,**{k:str(self.tmp)}))

    def test_cli_worker_keeps_independent_root(self):
        self.live.mkdir()
        run="SIMULATED_20261215_010203_0099aafe"
        args=["--workspace",str(self.live),"--native","--worker",run]
        with patch.object(launch,"native_issue",return_value=""),patch("studio.native.run") as worker, \
               patch.object(sys,"stdin",io.StringIO("5"*64)):
            self.assertEqual(launch.main(args),0)
            worker.assert_called_once_with(self.live/run,"5"*64,workspace=self.live)
            with self.assertRaises(SystemExit):
                launch.main([*args,"--archive",str(self.old)])
            self.assertEqual(worker.call_count,1)

    def test_archive_cloning_and_cli_relink(self):
        run,h=self.archive()
        snapshot={p:file_hash(p) for p in self.old.rglob("*") if p.is_file()}
        copy=self.tmp/"SIMULATED_更名.csv"
        shutil.copyfile(self.file,copy)
        with patch.object(web,"serve",return_value=0) as server:
            flag=["--workspace",str(self.live),"--archive",str(self.old),"--relink",run,"--once",str(copy)]
            self.assertEqual(launch.main(flag),0)
            s=server.call_args.args[0]
            self.assertIsNone(s.current)
            self.assertEqual(s.linked_record[3],h)
            self.assertTrue(s.proposal[1]["rebinding"]["location_changed"])
            self.assertTrue(s.proposal[1]["rebinding"]["source_changed"])
            copy.write_text(copy.read_text("utf8").replace("2.80","2.81"),"utf8")
            with self.assertRaises(SystemExit):
                launch.main(flag)
            self.assertEqual(server.call_count,1)
        self.assertEqual(snapshot,{p:file_hash(p) for p in self.old.rglob("*") if p.is_file()})

    def test_history_does_not_disclose_names_and_guards_moved_files(self):
        run,h=self.archive()
        other=self.app()
        other.studio.archive=self.old
        page=other.dispatch("recent",dict(scope="archive",offset=0))
        self.assertNotIn("电极甲",str(page))
        self.assertNotIn(self.file.name,str(page))
        self.assertNotIn(str(self.tmp),str(page))
        self.assertEqual(page["entries"][0]["run_id"],run)
        params=dict(scope="archive",run_id=run,published_sha256=h)
        x=other.dispatch("inspect-run",params)
        self.assertEqual(x["directory"],str(self.old/run))
        self.assertEqual(x["source_name"],self.file.name)
        self.assertEqual(x["labels"],self.q["labels"])
        self.assertTrue(x["has_index"])
        self.assertEqual({i["path"] for i in x["files"]},{"rows.csv","evidence.json","plan.json"})
        key=next(i["url"] for i in x["files"] if i["path"]=="rows.csv")
        view,raw=web.workspace_api.requested_file(other,key)
        self.assertEqual(view.read_bytes(),raw)
        for bad in ("result.html","../input_snapshot.csv","not-present"):
            with self.assertRaises(ChoiceError):
                web.workspace_api.requested_file(other,"history-file/"+bad)
        view.write_bytes(b"SIMULATED replacement")
        with self.assertRaises(ChoiceError):
            web.workspace_api.requested_file(other,key)
        with self.assertRaises(ChoiceError):
            other.dispatch("inspect-run",params)

    def test_revoked_parent_cannot_publish(self):
        run,h=self.archive()
        app=self.app()
        app.studio.archive=self.old
        link=dict(scope="archive",run_id=run,published_sha256=h,replacement_preset=None,
                  session=app.studio.session_id)
        with self.assertRaises(ChoiceError):
            app.dispatch("relink",dict(link,published_sha256="1"*64))
        current=app.dispatch("relink",link)
        self.assertNotIn("token",current["proposal"])
        choice=app.dispatch("offer",dict(session=app.studio.session_id,choice=self.q))
        (self.old/run/"rows.csv").write_bytes(b"SIMULATED change")
        with self.assertRaises(ChoiceError):
            app.dispatch("submit",dict(token=choice["token"],plan_id=choice["plan_id"],action="plan"))
        self.assertIsNone(app.studio.current)
        self.assertIsNone(app.worker)
        self.assertFalse((self.live/choice["run"]).exists())

    def test_renamed_location_and_changed_calculation_are_not_confused(self):
        run,h=self.archive()
        copy=self.tmp/"SIMULATED_输入改名.csv"
        shutil.copyfile(self.file,copy)
        for new_quantity in (False,True):
            app=self.app()
            s=app.studio
            s.load(copy)
            s.archive=self.old
            data=app.dispatch("relink",dict(scope="archive",run_id=run,published_sha256=h,
                         replacement_preset=None,session=s.session_id))
            flags=data["proposal"]["rebinding"]
            self.assertTrue(flags["location_only"])
            q=dict(self.q)
            if new_quantity:
                q["y_quantity"]="测量电压"
            view=s.preview(s.session_id,q)
            self.assertEqual(flags["data_sha256"]==view["digests"]["data_analysis"],not new_quantity)
            job=result(app,q)
            self.assertIs(job.get("source_metadata_only",False),not new_quantity)
            self.assertEqual(job["parent"]["published_sha256"],h)

    def test_scope_style_transfer_without_open_source(self):
        plan=self.app()
        s=plan.studio
        choice=s.offer(s.session_id,self.q)
        name="SIMULATED_互换"
        saved=plan.dispatch("save-finish",dict(session=s.session_id,plan_id=choice["plan_id"],name=name))
        fresh=web.App(Studio(runs=self.old))
        self.assertEqual(fresh.dispatch("scope-styles",dict(scope="current"))["styles"],[])
        fresh.studio.archive=self.live
        export=dict(scope="archive",ref=saved["ref"],include_finish=True)
        current=fresh.dispatch("portable-style",export)
        self.assertNotIn(name,str(current))
        payload=dict(text=json.dumps(current),name="SIMULATED_新外观",include_finish=True)
        fresh.dispatch("import-style",payload)
        self.assertIsNone(fresh.studio.source)
        self.assertEqual(len(fresh.studio.list_styles()),1)
        before=fresh.studio.list_styles()[0]
        self.assertNotEqual(saved["ref"],before["ref"])
        self.assertEqual(fresh.dispatch("scope-styles",dict(scope="current"))["styles"][0]["finish"],current["finish"])

    def test_copy_transfers_only_the_selected_properties(self):
        app=self.app()
        s=app.studio
        offered=s.offer(s.session_id,self.q)
        saved=app.dispatch("save-finish",dict(name="SIMULATED_旧显示名",session=s.session_id,
                                               plan_id=offered["plan_id"]))
        second=web.App(Studio(runs=self.old))
        second.studio.archive=self.live
        state=second.dispatch("scope-styles",dict(scope="archive"))
        self.assertEqual(state["styles"][0]["ref"],saved["ref"])
        original={p:file_hash(p) for p in self.live.rglob("*") if p.is_file()}
        back=second.dispatch("portable-style",dict(scope="archive",ref=saved["ref"],include_finish=True))
        self.assertEqual(back,app.dispatch("export-style",dict(ref=saved["ref"],include_finish=True)))
        for text in [str(self.tmp),"电极甲",self.file.name,offered["plan_id"],"旧显示名",offered["token"]]:
            self.assertNotIn(text,str(back))
        text=json.dumps(back,ensure_ascii=False,indent=2)
        self.assertEqual(second.dispatch("inspect-style",dict(text=text)),back)
        for bad in ['{"count":2,"count":3}',json.dumps(dict(back,path="xyz")),'{"preset":NaN}',"{"+" "*16384]:
            with self.assertRaises(ChoiceError):
                second.dispatch("inspect-style",dict(text=bad))
        ref=second.dispatch("import-style",dict(text=text,name="SIMULATED_本地新名",include_finish=False))
        self.assertNotIn("finish",second.dispatch("read-style",dict(ref=ref["ref"])))
        extra=second.dispatch("import-style",dict(text=text,name="SIMULATED_本地新名",include_finish=True))
        self.assertEqual(extra["ref"]["version"],2)
        self.assertEqual(second.dispatch("read-style",dict(ref=extra["ref"]))["finish"],saved["finish"])
        self.assertFalse(second.studio.current)
        self.assertIsNone(second.studio.source)
        self.assertEqual(original,{p:file_hash(p) for p in self.live.rglob("*") if p.is_file()})

    def test_duplicate_names_or_directory_references_do_not_expand_scope(self):
        app=self.app()
        for request in [dict(scope="archive",offset=0),dict(scope="../",offset=0),
                        dict(scope="current",offset=True),dict(scope="current",offset=-1)]:
            with self.assertRaises(ChoiceError):
                app.dispatch("recent",request)
        for run in ("../invalid","",None,0,"SIMULATED_20261201_202606_abcd0000/../"):
            with self.assertRaises(ChoiceError):
                app.dispatch("inspect-run",dict(scope="current",run_id=run,published_sha256="0"*64))
        self.assertFalse(any(self.live.iterdir()))

    def test_real_http_relink_does_not_grant_a_stale_execution(self):
        run,h=self.archive()
        s=Studio(runs=self.live)
        s.archive=self.old
        loaded=s.load(self.file,browser_import=True)
        app=web.App(s)
        httpd=web.LocalServer(app)
        thread=threading.Thread(target=httpd.serve_forever,daemon=True)
        thread.start()
        def post(key,data,expected):
            client=http.client.HTTPConnection(httpd.host,timeout=12)
            try:
                client.request("POST",app.prefix+key,json.dumps(data).encode("utf8"),
                               {"Content-Type":"application/json","Origin":httpd.origin,"X-Studio":app.token})
                response=client.getresponse()
                value=json.loads(response.read())
                self.assertEqual(response.status,expected,str(value)[:130])
                return value
            finally:
                client.close()
        try:
            inputs=dict(scope="archive",run_id=run,published_sha256=h,replacement_preset=None,
                        session=loaded["session"])
            post("relink",inputs,400)
            post("relink",dict(inputs,browser_sha256="2"*64),400)
            restored=post("relink",dict(inputs,browser_sha256=file_hash(self.file)),200)
            self.assertNotEqual(restored["state"]["session"],loaded["session"])
            self.assertTrue(restored["proposal"]["rebinding"]["mode_changed"])
            self.assertNotIn("token",restored["proposal"])
            self.assertFalse(s.current)
            post("offer",dict(session=loaded["session"],choice=self.q),400)
        finally:
            httpd.shutdown()
            thread.join(5)
            httpd.server_close()

    def test_native_revalidation_requires_exact_configured_root(self):
        s=Studio(self.file,runs=self.live,allow_native=True)
        offer=s.offer(s.session_id,self.q)
        folder=s.confirm(offer["token"],offer["plan_id"],"native")
        self.assertEqual(revalidate(folder,runs=self.live)["plan_id"],offer["plan_id"])
        with self.assertRaises(ChoiceError):
            revalidate(folder)
        with patch.object(selection,"RUNS",self.tmp/"SIMULATED_absent"),self.assertRaises(ChoiceError):
            revalidate(folder)
        with self.assertRaises(ChoiceError):
            revalidate(self.live/"SIMULATED_20260101_001001_041aabce",runs=self.live)
        self.old.mkdir()
        clone=self.old/folder.name
        shutil.copytree(folder,clone)
        for f,r in [(clone,self.live),(clone,self.old),(folder,self.old)]:
            with self.assertRaises(ChoiceError):
                revalidate(f,runs=r)
        with patch("studio.web.subprocess.run") as runner,self.assertRaises(ChoiceError):
            web.launch(clone,file_hash(clone/"confirmation.json"),workspace=self.live)
        runner.assert_not_called()

    def test_result_directory_relocates_without_old_server(self):
        app=self.app(once=True)
        receipt=result(app,self.q)
        self.assertTrue(app.complete)
        self.assertEqual(receipt["action"],"plan")
        self.assertEqual(receipt["native_execution"],"NOT_EXECUTED")
        self.assertTrue(all("url" not in f for f in receipt["files"]))
        folder=Path(receipt["folder"])
        target=self.old/folder.name
        shutil.copytree(folder,target)
        raw=(target/"result.html").read_text("utf8")
        self.assertIn("仅保存计划",raw)
        self.assertNotIn(str(self.tmp),raw)
        self.assertNotIn("127.0.0.1",raw)
        parser=Links()
        parser.feed(raw)
        self.assertFalse(parser.scripts)
        self.assertEqual(sorted(parser.refs),["evidence.json","plan.json","rows.csv"])
        self.assertTrue(all((target/link).is_file() for link in parser.refs))
        self.assertEqual(receipt["index"]["sha256"],file_hash(target/"result.html"))
        self.assertTrue(inspect_run(self.old,folder.name)["can_view"])
        (target/"result.html").write_text("changed","utf8")
        self.assertFalse(inspect_run(self.old,folder.name)["can_view"])
        self.assertTrue(inspect_run(self.live,folder.name)["can_view"])

    def test_relay_is_pinned_to_the_previous_publication(self):
        run,h=self.archive()
        app=self.app()
        app.studio.archive=self.old
        data=app.dispatch("relink",dict(scope="archive",run_id=run,published_sha256=h,
                          replacement_preset=None,session=app.studio.session_id))
        self.assertEqual(data["proposal"]["resumed_from"],run)
        new=result(app,self.q)
        self.assertEqual(new["parent"]["published_sha256"],h)
        self.assertNotEqual(Path(new["folder"]).name,run)
        self.assertEqual(file_hash(self.old/run/"published.json"),h)
        self.assertNotIn("index.html",str(new["files"]))
        self.assertTrue(all("url" in item for item in new["files"]))

    def test_damaged_companion_does_not_authorize_relink(self):
        run,h=self.archive()
        app=self.app()
        app.studio.archive=self.old
        index=self.old/run/"result.html"
        index.write_text("SIMULATED modified","utf8")
        v=app.dispatch("recent",dict(scope="archive",offset=0))
        self.assertFalse(v["entries"][0]["can_view"])
        self.assertNotIn("files",v["entries"][0])
        with self.assertRaises(ChoiceError):
            app.dispatch("relink",dict(scope="archive",run_id=run,published_sha256=h,
                         replacement_preset=None,session=app.studio.session_id))

    def test_untrusted_label_is_never_html(self):
        from studio.result_index import document
        landing=self.tmp/"SIMULATED_portable"
        landing.mkdir()
        sample=dict(data_analysis=dict(data_kind="SIMULATED",x={"quantity":"a & b"},y={"quantity":"<img src=other.png>"}),
                    plan_id="id",delivery=dict(page="origin_default",formats=["pdf"]),appearance=dict(preset="mono"),
                    chart_semantics=dict(kind="scatter",legend=[dict(label="</p><script>2</script>")]))
        file=landing/"plan.json";file.write_text(json.dumps(sample),"utf8")
        record=dict(name="原表",path="plan.json",purpose="record",sha256=file_hash(file))
        raw=document(landing,"plan","id",{"plan.json":file_hash(file)},[record]).decode("utf8")
        parser=Links()
        parser.feed(raw)
        self.assertEqual(parser.refs,["plan.json"])
        self.assertNotIn("<script",raw)
        self.assertIn("&lt;img",raw)
        for target in ("../plan.json","delivery/../graph.png","http://example.test/a","notes.html"):
            with self.assertRaises(ChoiceError):
                document(landing,"plan","id",{"plan.json":file_hash(file)},[dict(record,path=target)])

    def test_startup_is_explicit_and_does_not_disclose_full_reports_in_state(self):
        with patch.object(diagnostics,"doctor",return_value=test_report()) as doctor:
            s=self.app()
            doctor.assert_not_called()
            self.assertNotIn("workspace",s.studio.state())
            state=s.dispatch("environment",{})
            self.assertEqual(state["workspace"],str(self.live))
            self.assertEqual(state["startup"]["native_execution"],"NOT_EXECUTED")
            doctor.assert_called_once()
        for flags in (["--start","--native"],["--archive",str(self.old),"--worker","x"],
                      ["--relink","../x"],["--doctor","--workspace",str(self.live)]):
            with self.assertRaises(SystemExit):
                launch.main(flags)
