"""SIMULATED local-only history. No direct or indirect worker calls."""
from copy import deepcopy
from pathlib import Path
import json
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio.history import recent,inspect_run,relink,_location_only
from studio.plan import digest
from studio.selection import Studio,ChoiceError,file_hash
from studio.versions import resume,versions
from test_p8_versions import publish,read,replace
from test_p8_standards import REQ,CSV
from test_p11_history import publish_fixture
from test_p11_offline import choice,job_workbook,Q as JOB,RAW

BASIC=dict(data_kind="SIMULATED",x="时间 [s]",y="电压 [mV]",preset="mono",formats=["pdf"])
CYCLE=dict(data_kind="SIMULATED",x="温度 [K]",y="电压 [mV]",preset="mono",kind="linesymbol",
           connect=True,connect_reason="各阶段按采集顺序连续记录",
           segments=[dict(start=2,end=6,label="内部甲"),dict(start=7,end=11,label="内部乙")])
FIT={**{k:v for k,v in REQ.items() if k!="standards_only"},"fit":"calibration","fit_reason":"模拟标准线性校准"}


def indexed(folder):
    marker=read(folder/"published.json")
    path=folder/"result.html"
    path.write_text("<p>SIMULATED offline index</p>","utf8")
    marker.update(index_sha256=file_hash(path),studio_version="v0.13.0-alpha.1")
    replace(folder/"published.json",marker)
    return folder


def tree(base):
    return {p.relative_to(base).as_posix():file_hash(p) for p in base.rglob("*") if p.is_file()}


def link_to(child,parent):
    marker=read(child/"published.json")
    marker["parent"]=dict(run=parent.name,published_sha256=file_hash(parent/"published.json"),
                          plan_id=read(parent/"plan.json")["plan_id"],changed=["appearance"])
    replace(child/"published.json",marker)


def seven(area):
    runs=area/"SIMULATED 模拟工作区"
    csv=area/"SIMULATED_不可披露.csv"
    shutil.copyfile(CSV,csv)
    session=Studio(csv,runs=runs)
    results=[publish(session,q) for q in (REQ,FIT)]
    phase=area/"SIMULATED_内部热分析.csv"
    shutil.copyfile(ROOT/"examples/SIMULATED_cycle.csv",phase)
    session.load(phase)
    results.extend(publish(session,dict(CYCLE,style_overrides={"s2":{"symbol":symbol,"fill":"open"}}))
                   for symbol in ("square","triangle"))
    xlsx=area/"SIMULATED_配方私有.xlsx"
    xlsx.write_bytes(job_workbook()[0])
    session.load(xlsx)
    session.select_range(session.session_id,JOB["sheet"],JOB["cell_range"])
    for q in (JOB,dict(JOB,job=dict(JOB["job"],fraction="metal")),RAW):
        results.append(indexed(publish(session,dict(choice(q),labels=["内部橙","内部蓝"]))))
    return runs,results,dict(csv=csv,xlsx=xlsx,phase=phase)


class History(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(temp.cleanup)
        self.area=Path(temp.name)
        self.runs=self.area/"SIMULATED 私有工作区"
        self.source=self.area/"SIMULATED 私密资料.csv"
        self.source.write_text("时间 [s],电压 [mV]\n0,2.307112\n1,2.91\n","utf8")
        self.app=Studio(self.source,runs=self.runs,allow_native=True)

    def test_seven_private_summaries(self):
        runs,folders,inputs=seven(self.area)
        before=tree(runs)
        all_items=recent(runs)
        self.assertEqual(len(all_items),7)
        self.assertTrue(all(r["can_view"] and r["can_relink"] for r in all_items))
        self.assertEqual(len({r["title"]+r["summary"] for r in all_items}),7)
        self.assertEqual(sum(r["has_index"] for r in all_items),3)
        text=json.dumps(all_items,ensure_ascii=False)
        for forbidden in ("不可披露","内部甲","内部乙","内部热分析","配方私有","内部蓝","内部橙",
                          "source_ref","source_name","style_ref","recipe_sheet","测量依据",str(self.area)):
            self.assertNotIn(forbidden,text)
        self.assertEqual(recent(runs,limit=3)+recent(runs,offset=3,limit=4),all_items)
        for f in folders:
            d=inspect_run(runs,f.name,details=True)
            self.assertEqual(d["source_name"],read(f/"plan.json")["data_analysis"]["name"])
            self.assertNotIn("result.html",[r["path"] for r in d["files"]])
        self.assertEqual(tree(runs),before)

    def test_no_serialized_source_access(self):
        f=indexed(publish(self.app,BASIC))
        self.source.rename(self.area/"SIMULATED_removed.csv")
        old_open=Path.open
        def guard(path,*args,**kwargs):
            self.assertNotEqual(path,self.source)
            return old_open(path,*args,**kwargs)
        with patch.object(Path,"open",guard):
            summary=inspect_run(self.runs,f.name)
            self.assertEqual(summary["status"],"verified")
            self.assertNotIn("2.307112",json.dumps(summary))
            self.assertNotIn("files",summary)
            self.assertEqual(recent(self.runs),[summary])

    def test_position_only_differences_and_fit(self):
        runs,folders,inputs=seven(self.area)
        parent,child=folders[2:4]
        link_to(child,parent)
        result=inspect_run(runs,child.name)
        self.assertEqual(result["changed_pens"],[dict(slot="s2",field="symbol",before="square",after="triangle")])
        self.assertEqual(result["pens"][1]["fill"],"open")
        app=Studio(inputs["phase"],runs=runs)
        same=next(item for item in versions(app) if item["run_id"]==child.name)
        self.assertEqual(same["changed_pens"],result["changed_pens"])
        fitted=inspect_run(runs,folders[1].name)
        self.assertEqual(len(fitted["pens"]),2)
        self.assertEqual(set(fitted["pens"][0]),{"color","fill","symbol","symbol_size"})
        self.assertEqual(set(fitted["pens"][1]),{"color","line","line_width"})
        self.assertNotIn("内部",json.dumps(result,ensure_ascii=False))
        for item in recent(runs):
            for pen in item["pens"]:
                self.assertTrue(set(pen)<={"symbol","fill","symbol_size","color","line","line_width"})

    def test_color_and_size_with_missing_or_untrusted_parent(self):
        parent=indexed(publish(self.app,BASIC))
        child=publish(self.app,dict(BASIC,style_overrides={"y1":{"color":"#31465B","symbol_size":12}}))
        link_to(child,parent)
        item=inspect_run(self.runs,child.name)
        self.assertEqual(item["changed_pens"],[
            dict(slot="y1",field="color",before="#000000",after="#31465B"),
            dict(slot="y1",field="symbol_size",before=5.0,after=12.0)])
        separate=self.area/"SIMULATED no parent"
        shutil.copytree(child,separate/child.name)
        self.assertEqual(inspect_run(separate,child.name)["changed_pens"],[])
        for filename in ("plan.json","confirmation.json","published.json","result.html"):
            path=parent/filename
            raw=path.read_bytes()
            try:
                path.write_bytes(raw+b"SIMULATED changed")
                safe=inspect_run(self.runs,child.name)
                self.assertTrue(safe["can_view"])
                self.assertEqual(safe["changed_pens"],[])
                self.assertEqual(safe["pens"],item["pens"])
            finally:
                path.write_bytes(raw)
        with patch("studio.history.redirected",side_effect=lambda p:p==parent):
            self.assertEqual(inspect_run(self.runs,child.name)["changed_pens"],[])
        marker=read(child/"published.json")
        for key in ("plan_id","published_sha256"):
            invalid=deepcopy(marker)
            invalid["parent"][key]="0"*64
            replace(child/"published.json",invalid)
            result=inspect_run(self.runs,child.name)
            self.assertTrue(result["can_view"])
            self.assertEqual(result["changed_pens"],[])
        replace(child/"published.json",marker)

    def test_parent_pen_digest_and_no_recursion(self):
        ancestor=publish(self.app,BASIC)
        parent=publish(self.app,dict(BASIC,preset="clean"))
        child=publish(self.app,dict(BASIC,preset="talk"))
        link_to(parent,ancestor)
        link_to(child,parent)
        old_open=Path.open
        def guard(path,*args,**kwargs):
            self.assertNotIn(ancestor,path.parents)
            return old_open(path,*args,**kwargs)
        with patch.object(Path,"open",guard):
            self.assertTrue(inspect_run(self.runs,child.name)["changed_pens"])
        plan=read(parent/"plan.json")
        plan["digests"]["appearance"]="5"*64
        replace(parent/"plan.json",plan)
        receipt=read(parent/"confirmation.json")
        receipt["plan_sha256"]=file_hash(parent/"plan.json")
        replace(parent/"confirmation.json",receipt)
        marker=read(parent/"published.json")
        marker["sha256"]["plan.json"]=receipt["plan_sha256"]
        marker["sha256"]["confirmation.json"]=file_hash(parent/"confirmation.json")
        replace(parent/"published.json",marker)
        link_to(child,parent)
        checked=inspect_run(self.runs,child.name)
        self.assertTrue(checked["can_view"])
        self.assertFalse(checked["changed_pens"])

    def test_moved_folder_and_renamed_source(self):
        original=indexed(publish(self.app,BASIC))
        moved=self.area/"SIMULATED 档案"
        shutil.copytree(self.runs,moved)
        copy=self.area/"SIMULATED_新位置.csv"
        shutil.copyfile(self.source,copy)
        before=tree(moved)
        new=Studio(runs=self.area/"SIMULATED_new")
        new.load(copy,browser_import=True)
        old=new.offer(new.session_id,BASIC)
        sid=new.session_id
        for digest in (None,"a"*64):
            with self.assertRaises(ChoiceError):
                relink(new,moved,original.name,browser_sha256=digest)
            self.assertEqual(new.session_id,sid)
            self.assertIsNone(new.proposal)
            self.assertIsNone(new.current)
        self.assertEqual(versions(new),[])
        summary=inspect_run(moved,original.name)
        seed=relink(new,moved,original.name,browser_sha256=file_hash(copy),
                    expected_published_sha256=summary["published_sha256"])
        self.assertTrue(all(seed["rebinding"][key] for key in ("location_changed","mode_changed","source_changed")))
        self.assertEqual(seed["rebinding"]["changed"],["data_analysis"])
        self.assertTrue(seed["rebinding"]["location_only"])
        self.assertEqual(seed["rebinding"]["data_sha256"],
                         new.preview(new.session_id,BASIC)["digests"]["data_analysis"])
        self.assertEqual(seed["resumed_record_sha256"],summary["published_sha256"])
        self.assertNotEqual(seed["plan_id"],seed["resumed_plan_id"])
        self.assertIsNone(new.current)
        self.assertNotIn("token",seed)
        with self.assertRaises(ChoiceError):
            new.confirm(old["token"],old["plan_id"],"plan",file_hash(copy))
        second=publish(new,BASIC)
        self.assertNotEqual(second,original)
        self.assertEqual(tree(moved),before)
        copy.write_bytes(copy.read_bytes().replace(b"2.91",b"2.93"))
        with self.assertRaises(ChoiceError):
            relink(new,moved,original.name,browser_sha256=file_hash(copy))
        self.assertFalse(new.proposal)

    def test_location_only_compares_nested_scientific_fields(self):
        f=publish(self.app,BASIC)
        old=read(f/"plan.json")
        data=old["data_analysis"]
        copy=self.area/"SIMULATED renamed.csv"
        shutil.copyfile(self.source,copy)
        app=Studio(copy,runs=self.area/"SIMULATED_new")
        seed=relink(app,self.runs,f.name)
        binding=seed["rebinding"]
        self.assertTrue(binding["location_only"])
        self.assertEqual(seed["resumed_digests"],old["digests"])
        self.assertEqual(seed["resumed_plan_id"],old["plan_id"])
        renamed=dict(data,name=copy.name,source_ref=str(copy.resolve()))
        self.assertEqual(digest(renamed),binding["data_sha256"])
        for path,key,value in ((["x"],"unit","ms"),(["rows",0],"x_text","0.0"),
                               (["rows",0],"source_row",3),(["rows",0],"x",False),
                               ([],"model","linear"),([],"extra",None)):
            edited=deepcopy(renamed)
            node=edited
            for k in path:
                node=node[k]
            node[key]=value
            self.assertFalse(_location_only(data,app.source,digest(edited),binding["changed"]))
        self.assertFalse(_location_only(data,app.source,binding["data_sha256"],["data_analysis","appearance"]))
        self.assertFalse(_location_only(data,app.source,None,["data_analysis"]))
        self.assertEqual(read(f/"plan.json"),old)

    def test_workspace_or_mode_only_does_not_report_source_move(self):
        f=publish(self.app,BASIC)
        checksum=read(f/"plan.json")["digests"]["data_analysis"]
        archive=self.area/"SIMULATED_archive"
        shutil.copytree(self.runs,archive)
        for mode in (False,True):
            app=Studio(runs=self.area/"SIMULATED_new")
            app.load(self.source,browser_import=mode)
            binding=relink(app,archive,f.name,browser_sha256=file_hash(self.source) if mode else None)["rebinding"]
            self.assertTrue(binding["location_changed"])
            self.assertEqual(binding["mode_changed"],mode)
            self.assertEqual(binding["changed"],[])
            self.assertFalse(binding["location_only"])
            self.assertEqual(binding["data_sha256"],checksum)

    def test_replacement_same_bytes_is_not_location_only(self):
        offered=self.app.offer(self.app.session_id,BASIC)
        ref=self.app.save_style(self.app.session_id,offered["plan_id"],"模拟测试")["ref"]
        f=publish(self.app,dict(BASIC,style_ref=ref))
        other=self.area/"SIMULATED other.csv"
        shutil.copyfile(self.source,other)
        app=Studio(other,runs=self.area/"SIMULATED_other")
        seed=relink(app,self.runs,f.name,replacement_preset="talk")
        self.assertFalse(seed["rebinding"]["location_only"])
        self.assertEqual(seed["rebinding"]["changed"],["data_analysis","appearance"])
        self.assertTrue(seed["rebinding"]["data_sha256"])

    def test_strict_resume_and_index_contract(self):
        f=indexed(publish(self.app,BASIC))
        self.assertTrue(resume(self.app,f.name)["plan_id"])
        entry=read(f/"published.json")
        for key in ("index_sha256","studio_version"):
            forged=dict(entry)
            del forged[key]
            replace(f/"published.json",forged)
            self.assertFalse(inspect_run(self.runs,f.name)["can_view"])
            self.assertFalse(versions(self.app))
            with self.assertRaises(ChoiceError):
                resume(self.app,f.name)
        replace(f/"published.json",entry)
        with self.assertRaises(ChoiceError):
            relink(self.app,self.runs,f.name,expected_published_sha256="0"*64)
        (f/"result.html").write_bytes(b"SIMULATED changed")
        self.assertFalse(inspect_run(self.runs,f.name)["can_view"])
        self.assertFalse(versions(self.app))
        with self.assertRaises(ChoiceError):
            relink(self.app,self.runs,f.name)

    def test_invalid_names_and_independent_bad_item(self):
        f=indexed(publish(self.app,BASIC))
        other=publish(self.app,BASIC)
        for bad in ("../"+f.name,str(f),"",None,"SIMULATED_20309999_999999_12345678","f.txt"):
            self.assertFalse(inspect_run(self.runs,bad,details=True)["can_view"])
            with self.assertRaises(ChoiceError):
                relink(self.app,self.runs,bad)
        for name in ("rows.csv","confirmation.json","plan.json","input_snapshot.csv","published.json","evidence.json"):
            p=f/name
            old=p.read_bytes()
            p.write_bytes(old+b"SIMULATED alteration")
            states=recent(self.runs)
            self.assertEqual([r["run_id"] for r in states if r["can_view"]],[other.name])
            self.assertNotIn("files",inspect_run(self.runs,f.name,details=True))
            p.write_bytes(old)
        with patch("studio.history.redirected",side_effect=lambda p:p==f):
            self.assertFalse(inspect_run(self.runs,f.name)["can_view"])

    def test_native_fixture_and_sealed_rows(self):
        f=indexed(publish(self.app,dict(BASIC,page="85mm"),native=True))
        info=inspect_run(self.runs,f.name,details=True)
        self.assertEqual(info["files"][0]["path"],"graph.png")
        self.assertEqual(info["files"][0]["purpose"],"review")
        for name in ("delivery/graph.pdf","project.opju","graph.png","layout.json","origin-original.pdf"):
            p=f/name
            raw=p.read_bytes()
            p.write_bytes(raw+b"x")
            self.assertFalse(inspect_run(self.runs,f.name)["can_view"])
            p.write_bytes(raw)
        offline=publish(self.app,BASIC)
        marker=read(offline/"published.json")
        receipt=read(offline/"confirmation.json")
        rows=offline/"rows.csv"
        rows.write_bytes(rows.read_bytes().replace(b"2.91",b"9.99"))
        receipt["rows_sha256"]=marker["sha256"]["rows.csv"]=file_hash(rows)
        replace(offline/"confirmation.json",receipt)
        marker["sha256"]["confirmation.json"]=file_hash(offline/"confirmation.json")
        replace(offline/"published.json",marker)
        self.assertFalse(inspect_run(self.runs,offline.name)["can_view"])

    def test_job_areas_and_workbook_integrity(self):
        path=self.area/"SIMULATED_copy.xlsx"
        path.write_bytes(job_workbook()[0])
        app=Studio(path,runs=self.runs,allow_native=True)
        app.select_range(app.session_id,JOB["sheet"],JOB["cell_range"])
        f=publish_fixture(app,dict(JOB,page="16:9",formats=["png"]))
        details=inspect_run(self.runs,f.name,details=True)
        self.assertEqual(details["recipe_range"],JOB["job"]["recipe_range"])
        new=Studio(path,runs=self.area/"SIMULATED_new")
        self.assertEqual(relink(new,self.runs,f.name)["plan_id"],details["plan_id"])
        self.assertEqual(new.source["cell_range"],JOB["cell_range"])
        new.select_range(new.session_id,"读数","C4:H25")
        with self.assertRaises(ChoiceError):
            relink(new,self.runs,f.name)
        self.assertEqual(new.source["cell_range"],"C4:H25")
        path.write_bytes(path.read_bytes()+b"SIMULATED outside")
        changed=Studio(path,runs=self.area/"SIMULATED_new")
        with self.assertRaises(ChoiceError):
            relink(changed,self.runs,f.name)

    def test_near_roles_never_reconfirmed(self):
        p=self.area/"SIMULATED_roles.csv"
        p.write_text(CSV.read_text("utf8").replace("S3,标准,","S3,标准 ,"),"utf8")
        for req in (REQ,FIT):
            app=Studio(p,runs=self.runs)
            with self.assertRaises(ChoiceError) as err:
                app.offer(app.session_id,req)
            q=dict(req,acknowledge_similar_roles=True,
                   similar_roles_sha256=err.exception.diagnostics[0]["similar_roles_sha256"])
            f=publish(app,q)
            self.assertTrue(inspect_run(self.runs,f.name)["can_view"])
            p2=self.area/"SIMULATED_other.csv"
            shutil.copyfile(p,p2)
            new=Studio(p2,runs=self.area/"SIMULATED_b")
            seed=relink(new,self.runs,f.name)
            self.assertTrue(seed["pending_roles"])
            self.assertIsNone(seed["plan_id"])
            self.assertFalse(seed["rebinding"]["location_only"])
            self.assertIsNone(seed["rebinding"]["data_sha256"])
            self.assertFalse(seed["fit" if req==FIT else "standards"]["acknowledge_similar_roles"])
            self.assertIsNone(new.current)
