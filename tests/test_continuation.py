"""SIMULATED workspaces only. No native imports, browser launch, mail or file sharing."""
from __future__ import annotations
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import launch
from studio import draft_store, history, result_index, web
from studio.selection import ChoiceError, Studio, file_hash
from studio.workbook_demo import example_workbook

SAMPLE=ROOT/"examples/SIMULATED_phased.csv"
Q=json.loads(SAMPLE.with_suffix(".json").read_text("utf8"))


def saved(app, q):
    offer=app.dispatch("offer",dict(session=app.studio.session_id,choice=q))
    app.dispatch("submit",dict(token=offer["token"],plan_id=offer["plan_id"],action="plan"))
    app.worker.join(20)
    if app.job["status"]!="done":
        raise AssertionError(app.job)
    return app.folder


def identity(folder,scope="archive"):
    return dict(scope=scope,run_id=folder.name,published_sha256=file_hash(folder/"published.json"))


class Continued(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_project_")
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.live=self.root/"SIMULATED_当前"
        self.old=self.root/"SIMULATED_旧版"
        self.path=self.root/"SIMULATED_温程甲.csv"
        shutil.copyfile(SAMPLE,self.path)
        self.s=Studio(self.path,runs=self.live)
        self.s.archive=self.old
        self.app=web.App(self.s)
        self.enterContext(patch("sys.stdout",new_callable=io.StringIO))
        self.enterContext(patch("sys.stderr",new_callable=io.StringIO))
        self.x=dict(data_kind="SIMULATED",x=Q["x"],page="85mm",formats=["pdf"])

    def park(self,**extra):
        return self.app.dispatch("save-draft",dict(dict(session=self.s.session_id,choice=self.x,note="未核对乙"),**extra))

    def restore(self,item,**extra):
        return self.app.dispatch("restore-draft",dict(dict(session=self.s.session_id,scope="current",
                                  draft_id=item["draft_id"]),**extra))

    def history(self):
        return saved(web.App(Studio(self.path,runs=self.old)),Q)

    def test_partial_drafts_are_immutable_separate_and_have_no_token(self):
        first=self.s.offer(self.s.session_id,Q)
        a=self.park()
        with self.assertRaises(ChoiceError):
            self.s.confirm(first["token"],first["plan_id"],"plan")
        b=self.park(note="第二版")
        self.assertEqual(["y"],a["missing"])
        self.assertNotEqual(a["draft_id"],b["draft_id"])
        self.assertEqual([],history.recent(self.live))
        page=self.app.dispatch("draft-list",dict(scope="current",offset=0))
        self.assertEqual([v["draft_id"] for v in page["entries"]],[b["draft_id"],a["draft_id"]])
        for secret in ("未核对乙",self.path.name,"温度","x_unit",str(self.root.name)):
            self.assertNotIn(secret,json.dumps(page,ensure_ascii=False))
        for path in (self.live/"drafts").iterdir():
            body=json.loads(path.read_text("utf8"))
            for field in ("plan","target","token","action","request","plan_id","rows","confirmation"):
                self.assertNotIn(field,body)
            self.assertNotIn("source_ref",body["source"])
        old=self.s.session_id
        response=self.restore(a)
        self.assertEqual(response["proposal"]["choice"],self.x)
        self.assertNotEqual(self.s.session_id,old)
        self.assertIsNone(self.s.current)
        self.assertIsNone(response["proposal"]["plan_id"])
        self.assertFalse(list(self.live.glob("SIMULATED_*")))

    def test_invalid_and_injected_choices_are_refused(self):
        for option in [dict(token="fake"),dict(action="native"),dict(target="unapproved.csv"),
                       dict(expected_sha256="0"*64),dict(acknowledge_similar_roles=True),
                       dict(job=dict(path="none")),dict(partition=dict(source_ref="none")),
                       dict(data_kind="MEASURED"),dict(page="85mm",formats=["png"])]:
            with self.subTest(option=option),self.assertRaises(ChoiceError):
                self.park(choice={**self.x,**option})
        with self.assertRaises(ChoiceError):
            self.park(note="two\nlines")
        with self.assertRaises(ChoiceError):
            self.park(session="no")
        self.assertFalse(self.live.exists())

    def test_changed_draft_is_isolated_and_cannot_be_used(self):
        a=self.park()
        b=self.park()
        path=self.live/"drafts"/(a["draft_id"]+".json")
        path.write_bytes(path.read_bytes()+b" ")
        listing=draft_store.recent(self.live)
        self.assertEqual({v["status"] for v in listing["entries"]},{"draft","invalid"})
        with self.assertRaisesRegex(ChoiceError,"草稿内容"):
            self.restore(a)
        self.assertEqual(self.restore(b)["proposal"]["choice"],self.x)
        for n in ("../"+b["draft_id"],"DRAFT_none",None,False,"./"+a["draft_id"]):
            with self.assertRaises(ChoiceError):self.restore(dict(draft_id=n))

    def test_archive_restore_cli_and_changed_source(self):
        first=Studio(self.path,runs=self.old)
        item=draft_store.save(first,first.session_id,self.x,note="待选")
        copy=self.root/"SIMULATED_同字节.csv"
        shutil.copyfile(self.path,copy)
        saved_digests={p:file_hash(p) for p in self.old.rglob("*.json")}
        args=["--workspace",str(self.live),"--archive",str(self.old),"--plan-only",
              "--resume-draft",item["draft_id"],str(copy)]
        with patch('studio.web.serve',return_value=0) as serve:
            self.assertEqual(launch.main(args),0)
            s=serve.call_args.args[0]
            self.assertIsNone(s.current)
            self.assertTrue(s.proposal[1]["draft"])
            self.assertEqual(s.proposal[1]["choice"],self.x)
            serve.reset_mock()
            copy.write_bytes(copy.read_bytes().replace(b"0.74",b"0.72"))
            with self.assertRaises(SystemExit):launch.main(args)
            serve.assert_not_called()
        self.s.load(copy)
        self.s.offer(self.s.session_id,Q)
        with self.assertRaisesRegex(ChoiceError,"来源值已变"):
            self.restore(item,scope="archive")
        self.assertIsNone(self.s.current)
        self.assertEqual(saved_digests,{p:file_hash(p) for p in self.old.rglob("*.json")})

    def test_partial_inverse_and_pending_connection(self):
        self.s.load(ROOT/'examples/SIMULATED_inverse.csv')
        q=dict(data_kind="SIMULATED",x="浓度 [mg/L]",fit="calibration",inverse={"id_column":"样号"})
        for i in range(8):item=self.park(choice=q)
        self.assertIn('inverse.blank',item['missing'])
        self.assertIn('y',item['missing'])
        self.assertTrue(draft_store.recent(self.live)["more"])
        self.assertEqual(2,len(draft_store.recent(self.live,offset=6)["entries"]))
        self.assertEqual(self.restore(item)["proposal"]["choice"],q)
        self.s.load(self.path)
        q=dict(Q);q.pop("connect")
        item=self.park(choice=q)
        self.assertIn('connect',item['missing'])
        self.assertNotIn("connect",self.restore(item)["proposal"]["choice"])

    def test_workbook_range_and_whole_file_binding(self):
        blob,areas=example_workbook()
        book=self.root/"SIMULATED_测量.xlsx"
        book.write_bytes(blob)
        self.s.load(book)
        with self.assertRaises(ChoiceError):self.park()
        self.s.select_range(self.s.session_id,"传感器",areas["传感器"])
        item=self.park(choice=dict(self.x,x="时间 [s]"))
        self.assertEqual(item["source"]["cell_range"],"C4:G16")
        self.s.load(book)
        self.assertEqual("C4:G16",self.restore(item)["state"]["source"]["cell_range"])
        self.s.load(book)
        self.s.select_range(self.s.session_id,"升降温",areas["升降温"])
        with self.assertRaises(ChoiceError):self.restore(item)
        self.s.load(book)
        book.write_bytes(blob+b" ")
        with self.assertRaises(ChoiceError):self.restore(item)
        book.write_bytes(blob)
        self.s.load(book)
        self.assertEqual("传感器",self.restore(item)["proposal"]["sheet"])

    def test_browser_digest_required_for_draft_and_transfer(self):
        folder=self.history()
        self.s.load(self.path,browser_import=True)
        sha=file_hash(self.path)
        candidate=self.s.preview(self.s.session_id,Q)
        with self.assertRaises(ChoiceError):self.park()
        item=self.park(browser_sha256=sha)
        for proof in (None,"0"*64):
            with self.assertRaises(ChoiceError):self.restore(item,browser_sha256=proof)
        self.assertEqual(self.restore(item,browser_sha256=sha)["proposal"]["choice"],self.x)
        params=dict(identity(folder),session=self.s.session_id,choice=Q,
                    known=[candidate["digests"][k] for k in ("data_analysis","chart_semantics")])
        with self.assertRaises(ChoiceError):self.app.dispatch("map-look",params)
        with self.assertRaises(ChoiceError):self.app.dispatch("map-look",dict(params,browser_sha256="0"*64))
        mapping=self.app.dispatch("map-look",dict(params,browser_sha256=sha))
        self.assertEqual(mapping["mapping"],[1,2,3,4])
        self.assertIsNone(self.s.current)

    def test_archived_snapshot_is_explicit_remains_distinct_and_can_be_edited(self):
        folder=self.history()
        records={f:file_hash(f) for f in folder.rglob('*') if f.is_file()}
        req=dict(identity(folder),session=self.s.session_id,replacement_preset=None)
        self.assertTrue(self.app.dispatch('inspect-run',identity(folder))['can_use_snapshot'])
        old=self.s.offer(self.s.session_id,Q)
        for change in [dict(use_snapshot=False),dict(use_snapshot=1),dict(use_snapshot=True,session="not-this"),
                       dict(use_snapshot=True,published_sha256="0"*64)]:
            with self.assertRaises(ChoiceError):self.app.dispatch('from-snapshot',dict(req,**change))
        with self.assertRaises(ChoiceError):self.s.confirm(old["token"],old["plan_id"],"plan")
        self.path.write_bytes(self.path.read_bytes().replace(b"0.74",b"0.73"))
        out=self.app.dispatch('from-snapshot',dict(req,use_snapshot=True))
        self.assertTrue(out["proposal"]["from_snapshot"])
        self.assertTrue(self.s.path.is_relative_to(self.live))
        self.assertEqual(self.s.path.read_bytes(),SAMPLE.read_bytes())
        self.assertNotEqual(self.s.path.read_bytes(),self.path.read_bytes())
        self.assertIsNone(self.s.current)
        changed=dict(Q,style_overrides={"y4":{"symbol":"triangle"}})
        target=saved(self.app,changed)
        self.assertEqual(json.loads((target/'published.json').read_text('utf8'))['parent']['run'],folder.name)
        self.assertEqual(records,{f:file_hash(f) for f in folder.rglob('*') if f.is_file()})
        self.assertNotIn('token',out['proposal'])

    def test_changed_parent_and_changed_copied_source_stop(self):
        folder=self.history()
        req=dict(identity(folder),session=self.s.session_id,replacement_preset=None,use_snapshot=True)
        f=folder/'input_snapshot.csv'
        raw=f.read_bytes()
        f.write_bytes(raw+b" ")
        with self.assertRaises(ChoiceError):self.app.dispatch('from-snapshot',req)
        f.write_bytes(raw)
        self.app.dispatch('from-snapshot',req)
        offer=self.s.offer(self.s.session_id,Q)
        f.write_bytes(raw+b" ")
        with self.assertRaises(ChoiceError):
            self.app.dispatch('submit',dict(action='plan',plan_id=offer['plan_id'],token=offer['token']))
        self.assertIsNone(self.s.current)
        f.write_bytes(raw)
        self.s.path.write_bytes(raw+b" ")
        with self.assertRaises(ChoiceError):self.s.offer(self.s.session_id,Q)

    def test_managed_input_needs_all_three_files_even_for_drafts(self):
        raw=b"SIMULATED\nX [s];Y [mV]\n0;1\n1;2\n2;3\n3;4\n"
        opts=dict(header=2,units=False,decimal_columns=[],separator="semicolon",encoding="utf8")
        args=("SIMULATED_meter.csv",raw,opts)
        proof=self.app.instrument("preview-table",*args)['proof']
        self.app.instrument("prepare-table",*args,proof)
        q=dict(data_kind="SIMULATED",x="X [s]",y="Y [mV]")
        item=self.park(choice=q)
        folder=saved(self.app,q)
        common=identity(folder,'current')
        info=self.app.dispatch('inspect-run',common)
        self.assertTrue(info['prepared_source'])
        self.assertFalse(info['can_use_snapshot'])
        with self.assertRaises(ChoiceError):
            self.app.dispatch('from-snapshot',dict(common,session=self.s.session_id,replacement_preset=None,use_snapshot=True))
        self.restore(item)
        original=self.s.path.parent/'original.bin'
        original.write_bytes(raw+b" ")
        with self.assertRaises(ChoiceError):self.restore(item)
        with self.assertRaises(ChoiceError):self.park(choice=q)

    def test_sharing_boundaries_in_static_and_live_results(self):
        folder=self.history()
        page=(folder/'result.html').read_text('utf8')
        self.assertIn('没有可分享的正式图件或工程',page)
        self.assertIn('后不会同步更新',page)
        self.assertNotIn('delivery/graph.png',page)
        lines=result_index.sharing(dict(format="xlsx",inverse=dict(id_column="ID")),
            [dict(purpose='delivery',path='delivery/project.opju'),
             dict(purpose='delivery',path='delivery/graph.pdf'),
             dict(purpose='review',path='graph.png')],True)
        self.assertIn('delivery/graph.pdf',lines)
        self.assertNotIn('graph.png',' '.join(lines))
        self.assertIn('可能存在的其他工作表',' '.join(lines))

    def test_progressive_cards_must_be_checked_again(self):
        f=self.history()
        page=self.app.dispatch('browse',dict(scope='archive',offset=0))
        self.assertEqual(len(page['entries']),1)
        self.assertTrue(page['entries'][0]['pending'])
        self.assertNotIn(self.path.name,json.dumps(page,ensure_ascii=False))
        args=identity(f)
        self.assertTrue(self.app.dispatch('verify-card',args)['can_view'])
        path=f/'rows.csv';path.write_bytes(path.read_bytes()+b" ")
        for key in ['verify-card','inspect-run']:
            with self.assertRaises(ChoiceError):self.app.dispatch(key,args)

    def test_slow_card_does_not_hold_the_selection_lock(self):
        f=self.history()
        started,finished=threading.Event(),threading.Event()
        result=[]
        inspect=history._inspect
        def read(*args):
            started.set()
            if not finished.wait(timeout=8):
                raise AssertionError("slow card never released")
            return inspect(*args)
        with patch.object(history,'_inspect',side_effect=read):
            worker=threading.Thread(target=lambda:result.append(self.app.dispatch("verify-card",identity(f))))
            worker.start()
            try:
                self.assertTrue(started.wait(4))
                self.assertTrue(self.app.lock.acquire(timeout=2))
                try:
                    self.assertEqual(self.app.dispatch("locations",{})["mode"],"plan")
                finally:self.app.lock.release()
            finally:
                finished.set()
                worker.join(10)
        self.assertEqual(len(result),1)
        self.assertTrue(result[0]["can_view"])
        self.assertNotIn("files",result[0])

    def test_draft_rechecks_mapped_style_and_keeps_original_numeric_spelling(self):
        from studio.review import prefill
        import copy
        self.s.load(ROOT/'examples/SIMULATED_inverse.csv')
        request=json.loads(self.s.path.with_suffix('.json').read_text('utf8'))
        request['inverse']['x_range']=[0.0,4.0]
        original=prefill(self.s,request)
        values=copy.deepcopy(request)
        values['inverse']['x_range']=[0,4]
        item=self.park(choice=values)
        seed=self.restore(item)["proposal"]
        self.assertIs(type(seed['choice']['inverse']['x_range'][0]),float)
        current=self.app.dispatch('offer',dict(session=self.s.session_id,choice=values))
        self.assertEqual(current["plan_id"],original["plan_id"])
        ref=self.s.save_style(self.s.session_id,current['plan_id'],'SIMULATED 预设')
        item=self.park(choice=dict(values,style_ref=ref['ref']))
        path=next((self.live/'styles').rglob('00000001.json'))
        path.write_bytes(path.read_bytes()+b" ")
        with self.assertRaises(ChoiceError):self.restore(item)
        self.assertIsNone(self.s.current)

    def test_timing_is_opt_in_bounded_and_has_no_sources(self):
        item=dict(number=1,draw_ms=7.5,frames_ms=24.1,ready_ms=42,visible=True,focus=True,interrupted=False)
        req=dict(session=self.s.session_id,view="looks",samples=[item],first_ms=1234.5)
        with self.assertRaises(ChoiceError):self.app.dispatch("timing-log",req)
        self.s.offer(self.s.session_id,Q)
        for bad in [dict(draw_ms=-1),dict(draw_ms=True),dict(focus=1),dict(name=self.path.name),
                    dict(frames_ms=float("nan")),dict(number=-1),dict(session="secret")]:
            with self.subTest(bad=bad),self.assertRaises(ChoiceError):
                self.app.dispatch("timing-log",dict(req,samples=[dict(item,**bad)]))
        with self.assertRaises(ChoiceError):
            self.app.dispatch("timing-log",dict(req,samples=[item]*41))
        self.assertFalse((self.live/'timing').exists())
        output=self.app.dispatch('timing-log',req)
        data=(self.live/'timing'/output['file']).read_text('utf8')
        self.assertEqual(json.loads(data)["samples"],[item])
        for secret in [self.path.name,str(self.live),self.s.session_id,self.s.current['token']]:
            self.assertNotIn(secret,data)
        page=dict(number=1,cards=8,listed_ms=9,first_checked_ms=18,page_checked_ms=61,focus=False,visible=True)
        request=dict(req,view="history",samples=[page],first_ms=None)
        written=self.app.dispatch('timing-log',request)
        self.assertNotEqual(output['file'],written['file'])
        with self.assertRaises(ChoiceError):
            self.app.dispatch('timing-log',dict(request,samples=[dict(page,cards=9)]))
        self.assertFalse(history.recent(self.live))

    def test_default_names_and_service_routes_disclose_no_other_workspaces(self):
        s=Studio()
        status=web.App(s).dispatch('locations',{})
        self.assertIn("runs",status["label"])
        self.assertIsNone(status["archive"])
        self.assertEqual(status["origin"],"direct")
        info=self.app.dispatch("locations",{})
        self.assertEqual(Path(info["workspace"]),self.live)
        self.assertEqual(Path(info["archive"]),self.old)
        for key in ("locations","draft-list","from-snapshot","map-look","apply-map"):
            with self.assertRaises(ChoiceError):
                self.app.dispatch(key,{"workspace":str(self.root)})
        self.assertFalse(self.live.exists())
