"""SIMULATED transfer from a verified local record. No native execution."""
from pathlib import Path
import json
import shutil
import sys
import tempfile
import unittest
from copy import deepcopy
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import history
from studio.agent_entry import prepare
from studio.look_transfer import propose,apply
from studio.selection import Studio,ChoiceError,file_hash
from studio.workbook_demo import _workbook
from studio.versions import versions
from test_p8_versions import publish,read,replace
from test_p13_history import FIT,CSV,CYCLE,tree
from test_p14_partition import write
from test_p16_phases import W,Q as PHASED

X="时间 [s]"
A,B,C="北池电压 [mV]","西池电压 [mV]","北池新电压 [mV]"
Q=dict(data_kind="SIMULATED",x=X,y=[A,B],labels=["北池","西池"],y_quantity="电压",
       kind="linesymbol",connect=True,connect_reason="模拟采集，按各通道原序连线。")
OLD=dict(Q,page="16:9",formats=["png"],preset="talk",
         style_overrides={"y1":{"color":"#751A2E","symbol_size":8},"y2":{"color":"#125744","line":"dot"}})
CURRENT=dict(Q,y=[B,A],labels=["西池","北池"],formats=["pdf"],page="85mm",preset="clean",
             connect_reason="本次采集按相邻时间点连线。")


def binding(app,item,q):
    offer=app.offer(app.session_id,q)
    return dict(session=app.session_id,choice=deepcopy(q),published_sha256=file_hash(item/"published.json"),
                known=[offer["digests"][k] for k in ("data_analysis","chart_semantics")],
                browser_sha256=app.source["sha256"] if app.browser_import else None)


class Transfer(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(temp.cleanup)
        self.d=Path(temp.name)
        self.archive=self.d/"archive"
        self.work=self.d/"local"
        self.old=self.d/"SIMULATED_before.csv"
        self.new=self.d/"SIMULATED_after.csv"
        write(self.old,[X,A,B],[[1,"1.001",3],[2,2,4],[3,3,5]])
        write(self.new,[B,X,A],[[88,0,66],[78,1,67],[68,2,68],[50,3,69]])
        self.item=publish(Studio(self.old,runs=self.archive),OLD)
        self.app=Studio(self.new,runs=self.work)

    def test_full_reorder_rebuild_and_approval_boundaries(self):
        before=tree(self.archive)
        args=binding(self.app,self.item,CURRENT)
        old=self.app.current
        intent=propose(self.app,self.archive,self.item.name,**args)
        self.assertEqual(intent["mapping"],[2,1])
        self.assertEqual(intent["source"][0]["y_header"],A)
        self.assertEqual(intent["target"][0]["y_header"],B)
        self.assertEqual([(r["x_column"],r["y_column"]) for r in intent["source"]],[(1,2),(1,3)])
        self.assertEqual([(r["x_column"],r["y_column"]) for r in intent["target"]],[(2,1),(2,3)])
        self.assertIsNone(intent["target"][0]["x_excel"])
        self.assertIsNone(self.app.current)
        with self.assertRaises(ChoiceError):
            self.app.confirm(old["token"],old["plan"]["plan_id"],"plan")
        intent["source"][0]["pen"]["color"]="#000000"
        result=apply(self.app,self.archive,self.item.name,order=[2,1],**args)
        self.assertIsNone(self.app.current)
        self.assertNotIn("token",result)
        q=result["choice"]
        self.assertEqual(q["style_overrides"]["y2"]["color"],"#751A2E")
        self.assertEqual(q["style_overrides"]["y1"]["line"],"dot")
        self.assertEqual({k:v for k,v in q.items() if k!="style_overrides"},CURRENT)
        a=self.app.preview(self.app.session_id,q)
        self.assertEqual([a["digests"][k] for k in ("data_analysis","chart_semantics")],args["known"])
        self.assertEqual(a["rows"][0],[2,0,88,66])
        self.assertEqual(a["delivery"]["page"],"85mm")
        self.assertEqual(a["delivery"]["formats"],["pdf"])
        self.assertEqual(tree(self.archive),before)
        self.assertFalse(self.work.exists())
        folder=publish(self.app,q)
        self.assertEqual((folder/"input_snapshot.csv").read_bytes(),self.new.read_bytes())
        self.assertNotEqual(folder,self.item)
        self.assertFalse(read(folder/"confirmation.json")["native_authorized"])

    def test_no_fuzzy_or_position_match(self):
        write(self.new,[B,X,C],[[1,2,3],[2,3,4]])
        self.app.load(self.new)
        q=dict(CURRENT,y=[B,C],labels=["西池","北池新"])
        args=binding(self.app,self.item,q)
        result=propose(self.app,self.archive,self.item.name,**args)
        self.assertEqual(result["mapping"],[2,None])
        for bad in (None,[1,2],[1,1],[2],[2,1,3],[2,True],[2,1.0],["2","1"]):
            with self.assertRaises(ChoiceError):
                apply(self.app,self.archive,self.item.name,order=bad,**args)
        answer=apply(self.app,self.archive,self.item.name,order=[2,1],**args)
        self.assertEqual(answer["choice"]["labels"],q["labels"])
        self.assertFalse(self.app.current)

    def test_x_alias_and_legend_edits_do_not_release_unique_source_keys(self):
        write(self.new,[B,"采集时间 [s]",A],[[88,0,66],[78,1,67]])
        self.app.load(self.new)
        q=dict(CURRENT,x="采集时间 [s]",labels=["西侧","北侧"])
        args=binding(self.app,self.item,q)
        allowed=propose(self.app,self.archive,self.item.name,**args)["allowed"]
        self.assertEqual(allowed,[[2],[1]])
        with self.assertRaises(ChoiceError):
            apply(self.app,self.archive,self.item.name,order=[1,2],**args)
        self.assertEqual(apply(self.app,self.archive,self.item.name,order=[2,1],**args)["choice"]["labels"],q["labels"])
        for mode in ("phased","partition"):
            p=ROOT/f"examples/SIMULATED_{mode}.csv"
            q=read(p.with_suffix(".json"))
            item=publish(Studio(p,runs=self.archive),q)
            table=p.read_text("utf-8-sig")
            x="探头"+q["x"]
            self.new.write_text(table.replace(q["x"],x),"utf-8-sig")
            q["x"]=x
            if mode=="phased":
                q["y"].reverse()
                q["labels"].reverse()
                q["phases"]["labels"]=[s+"·"+v for s in q["labels"] for v in q["phases"]["values"]]
                order=[3,4,1,2]
            else:
                q["partition"]["groups"].reverse()
                for group in q["partition"]["groups"]:
                    group["label"]=group["sample"]+"·"+group["cycle"]+"圈"
                order=[4,3,2,1]
            self.app.load(self.new)
            args=binding(self.app,item,q)
            self.assertEqual(propose(self.app,self.archive,item.name,**args)["allowed"],[[i] for i in order])
            with self.assertRaises(ChoiceError):
                apply(self.app,self.archive,item.name,order=[1,2,3,4],**args)
            self.assertEqual(apply(self.app,self.archive,item.name,order=order,**args)["order"],order)

    def test_phased_sample_aliases_cannot_override_column_and_phase(self):
        old=publish(Studio(W,runs=self.archive),PHASED)
        for aliases in (["乙池","甲池"],["通道乙","通道甲"],["右池","左池"]):
            q=deepcopy(PHASED)
            q["x"]="探头温度 [K]"
            q["labels"]=aliases
            q["y"].reverse()
            q["phases"].update(column="温程",labels=[a+"·"+v for a in aliases for v in q["phases"]["values"]])
            self.new.write_text(W.read_text("utf-8-sig").replace("阶段","温程").replace(PHASED["x"],q["x"]),"utf-8-sig")
            self.app.load(self.new)
            args=binding(self.app,old,q)
            info=propose(self.app,self.archive,old.name,**args)
            self.assertEqual(info["allowed"],[[3],[4],[1],[2]])
            self.assertEqual(info["mapping"],[None]*4)
            with self.assertRaises(ChoiceError):
                apply(self.app,self.archive,old.name,order=[1,2,3,4],**args)
            mapped=apply(self.app,self.archive,old.name,order=[3,4,1,2],**args)
            self.assertEqual(mapped["choice"]["labels"],aliases)
            self.assertIsNone(self.app.current)

    def test_equivalent_phase_names_preserve_sample_and_response_constraints(self):
        old=publish(Studio(W,runs=self.archive),PHASED)
        for hot,cold in (("升温段","降温段"),("加热","冷却"),("heating","cooling")):
            for aliases in (["乙","甲"],["右池","左池"]):
                q=deepcopy(PHASED)
                q["y"].reverse()
                q["labels"]=aliases
                q["phases"].update(values=[hot,cold],labels=[s+v for s in aliases for v in (hot,cold)])
                text=W.read_text("utf-8-sig").replace("升温",hot).replace("降温",cold)
                self.new.write_text(text,"utf-8-sig")
                self.app.load(self.new)
                args=binding(self.app,old,q)
                result=propose(self.app,self.archive,old.name,**args)
                self.assertEqual(result["mapping"],[None]*4)
                self.assertEqual(result["allowed"],[[3],[4],[1],[2]])
                for bad in ([1,2,3,4],[4,3,2,1]):
                    with self.assertRaises(ChoiceError):
                        apply(self.app,self.archive,old.name,order=bad,**args)
                selected=apply(self.app,self.archive,old.name,order=[3,4,1,2],**args)
                self.assertEqual(selected["choice"]["phases"],q["phases"])
                self.assertEqual(selected["choice"]["labels"],aliases)
                self.assertIsNone(self.app.current)
            # A changed Y spelling cannot erase an unchanged sample identity either.
            q["labels"]=["乙","甲"]
            q["phases"]["labels"]=[s+v for s in q["labels"] for v in (hot,cold)]
            q["y"]=[h.replace("电压","探头电压") for h in q["y"]]
            self.new.write_text(text.replace("电压","探头电压"),"utf-8-sig")
            self.app.load(self.new)
            args=binding(self.app,old,q)
            self.assertEqual(propose(self.app,self.archive,old.name,**args)["allowed"],[[3],[4],[1],[2]])

    def test_columns_come_from_selected_rectangle_or_single_input(self):
        book=self.d/"SIMULATED_offset.xlsx"
        data,areas=_workbook([("信号",[[B,X,A],["88","1","66"],["79","2","63"]],set(),"SIMULATED")])
        book.write_bytes(data)
        app=Studio(book,runs=self.work)
        app.select_range(app.session_id,"信号",areas["信号"])
        args=binding(app,self.item,CURRENT)
        out=propose(app,self.archive,self.item.name,**args)
        self.assertEqual([(r["x_column"],r["x_excel"],r["y_column"],r["y_excel"]) for r in out["target"]],
                         [(2,"D",1,"C"),(2,"D",3,"E")])
        for layout in ("wide","long"):
            p=ROOT/f"examples/SIMULATED_replicates_{layout}.csv"
            q=read(p.with_suffix(".json"))
            f=publish(Studio(p,runs=self.archive),q)
            app.load(p)
            result=propose(app,self.archive,f.name,**binding(app,f,q))
            self.assertEqual(result["source"][0]["y_column"],None if layout=="wide" else 4)
        from test_p11_offline import job_workbook,choice,Q as JOB
        book=self.d/"SIMULATED_job.xlsx"
        book.write_bytes(job_workbook()[0])
        old=Studio(book,runs=self.archive)
        old.select_range(old.session_id,JOB["sheet"],JOB["cell_range"])
        f=publish(old,choice(JOB))
        app.load(book)
        app.select_range(app.session_id,JOB["sheet"],JOB["cell_range"])
        result=propose(app,self.archive,f.name,**binding(app,f,choice(JOB)))
        self.assertEqual([(e["x_column"],e["x_excel"],e["y_column"],e["y_excel"]) for e in result["source"]],
                         [(None,None,3,"E")]*2)

    def test_archive_damage_bad_anchors_and_new_session(self):
        args=binding(self.app,self.item,CURRENT)
        for change in (dict(published_sha256="0"*64),dict(session="expired"),dict(known=args["known"][::-1]),
                       dict(known=[]),dict(browser_sha256=self.app.source["sha256"]),dict(choice=Q)):
            self.app.offer(self.app.session_id,CURRENT)
            with self.assertRaises(ChoiceError):
                propose(self.app,self.archive,self.item.name,**{**args,**change})
            self.assertIsNone(self.app.current)
            self.assertEqual(self.app.path,self.new)
        for bad in ("..",str(self.item),"../"+self.item.name,""):
            with self.assertRaises(ChoiceError):
                apply(self.app,self.archive,bad,order=[2,1],**args)
        self.app.load(self.new,browser_import=True)
        signed=binding(self.app,self.item,CURRENT)
        self.assertEqual(propose(self.app,self.archive,self.item.name,**signed)["mapping"],[2,1])
        with self.assertRaises(ChoiceError):
            apply(self.app,self.archive,self.item.name,order=[2,1],**dict(signed,browser_sha256=None))
        (self.item/"rows.csv").write_bytes(b"SIMULATED changed")
        with self.assertRaises(ChoiceError):
            apply(self.app,self.archive,self.item.name,order=[2,1],**signed)
        self.assertFalse(self.app.current)

    def test_mid_check_source_change(self):
        args=binding(self.app,self.item,CURRENT)
        check=history._check_again
        count=0
        def late(*values):
            nonlocal count
            count+=1
            check(*values)
            if count==2:
                self.new.write_bytes(self.new.read_bytes().replace(b"88",b"89"))
        with patch.object(history,"_check_again",side_effect=late):
            with self.assertRaises(ChoiceError):
                apply(self.app,self.archive,self.item.name,order=[2,1],**args)
        self.assertIsNone(self.app.current)

    def test_incompatible_methods_units_and_measurands(self):
        for q in (dict(CURRENT,kind="line"),dict(CURRENT,y=[A,B,X],labels=["北池","西池","其他"])):
            with self.assertRaises(ChoiceError):
                propose(self.app,self.archive,self.item.name,**dict(binding(self.app,self.item,CURRENT),choice=q))
        for key in ("电压 [V]","电流 [mV]"):
            headers=["西池"+key,"北池"+key]
            write(self.new,[X,*headers],[[1,2,3],[2,3,4]])
            self.app.load(self.new)
            q=dict(CURRENT,y=headers,y_quantity=key.split(" ")[0])
            with self.assertRaises(ChoiceError):
                apply(self.app,self.archive,self.item.name,order=[2,1],**binding(self.app,self.item,q))
        for title,alternate in (("质量分数 [1]","体积分数 [1]"),("速率常数 [s⁻¹]","采样频率 [s⁻¹]")):
            write(self.old,[X,title],[[1,2],[2,3]])
            write(self.new,[X,alternate],[[1,1],[2,2]])
            src=publish(Studio(self.old,runs=self.archive),dict(data_kind="SIMULATED",x=X,y=title))
            self.app.load(self.new)
            args=binding(self.app,src,dict(data_kind="SIMULATED",x=X,y=alternate))
            with self.assertRaises(ChoiceError):
                propose(self.app,self.archive,src.name,**args)

    def test_missing_style_edition_is_not_recreated(self):
        source=Studio(self.old,runs=self.archive)
        o=source.offer(source.session_id,Q)
        source.save_style(source.session_id,o["plan_id"],"双通道")
        o=source.offer(source.session_id,OLD)
        ref=source.save_style(source.session_id,o["plan_id"],"双通道")["ref"]
        self.assertEqual(ref["version"],2)
        f=publish(source,dict(Q,style_ref=ref))
        standalone=self.d/"old"
        shutil.copytree(f,standalone/f.name)
        args=binding(self.app,f,CURRENT)
        status=propose(self.app,standalone,f.name,**args)
        self.assertTrue(status["missing_style"])
        result=apply(self.app,standalone,f.name,order=[2,1],**args)["choice"]
        self.assertNotIn("style_ref",result)
        self.assertNotIn("style_order",result)
        self.assertEqual(result["style_overrides"]["y2"]["color"],"#751A2E")
        self.assertFalse((standalone/"styles").exists())

    def test_phases_and_cycle_keys(self):
        for name in ("phased","partition"):
            p=ROOT/f"examples/SIMULATED_{name}.csv"
            q=read(p.with_suffix(".json"))
            prior=publish(Studio(p,runs=self.archive),q)
            new=deepcopy(q)
            if name=="phased":
                new["labels"].reverse()
                new["y"].reverse()
                new["phases"]["labels"]=q["phases"]["labels"][2:]+q["phases"]["labels"][:2]
                order=[3,4,1,2]
            else:
                new["partition"]["groups"].reverse()
                order=[4,3,2,1]
            target=self.d/p.name
            target.write_bytes(p.read_bytes())
            s=Studio(target,runs=self.work)
            args=binding(s,prior,new)
            self.assertEqual(propose(s,self.archive,prior.name,**args)["mapping"],order)
            with self.assertRaises(ChoiceError):
                apply(s,self.archive,prior.name,order=[1,2,3,4],**args)
            applied=apply(s,self.archive,prior.name,order=order,**args)
            self.assertFalse(s.current)
            self.assertEqual(applied["choice"]["connect_reason"],new["connect_reason"])
        path=ROOT/"examples/SIMULATED_cycle.csv"
        item=publish(Studio(path,runs=self.archive),CYCLE)
        app=Studio(path,runs=self.work)
        args=binding(app,item,CYCLE)
        details=propose(app,self.archive,item.name,**args)
        self.assertEqual([t["key"]["phase"] for t in details["source"]],["升温","降温"])
        with self.assertRaises(ChoiceError):
            apply(app,self.archive,item.name,order=[2,1],**args)

    def test_data_location_when_missing_v2_and_replacing_the_base(self):
        s=Studio(self.old,runs=self.archive)
        for q in (Q,OLD):
            v=s.offer(s.session_id,q)
            ref=s.save_style(s.session_id,v["plan_id"],"旧画笔")["ref"]
        self.assertEqual(ref["version"],2)
        item=publish(s,dict(Q,style_ref=ref))
        copied=self.work/item.name
        shutil.copytree(item,copied)
        self.assertTrue(history.inspect_run(self.work,item.name)["missing_style"])
        dest=self.d/"SIMULATED_renamed.csv"
        shutil.copyfile(self.old,dest)
        for original,expected in ((self.old,False),(dest,True)):
            app=Studio(original,runs=self.work)
            seed=history.relink(app,self.work,item.name,replacement_preset="clean")
            proof=seed["rebinding"]
            self.assertEqual(proof["data_relocated"],expected)
            self.assertFalse(proof["location_only"])
            self.assertIn("appearance",proof["changed"])
            self.assertIsNone(app.current)
        for original,expected in ((self.old,False),(dest,True)):
            seed=history.relink(Studio(original,runs=self.archive),self.archive,item.name)
            self.assertEqual(seed["rebinding"]["location_only"],expected)
            self.assertEqual(seed["rebinding"]["data_relocated"],expected)

    def test_parent_requires_real_digest_without_external_access_or_recursion(self):
        ancestor=publish(Studio(self.old,runs=self.archive),dict(Q,preset="mono"))
        def child(path,q,parent):
            f=publish(Studio(path,runs=self.archive),q)
            marker=read(f/"published.json")
            a,b=read(parent/"plan.json"),read(f/"plan.json")
            marker["parent"]=dict(run=parent.name,published_sha256=file_hash(parent/"published.json"),
                                  plan_id=a["plan_id"],changed=sorted(k for k in a["digests"] if a["digests"][k]!=b["digests"][k]))
            replace(f/"published.json",marker)
            return f
        old=child(self.old,Q,ancestor)
        dest=self.d/"SIMULATED_moved.csv"
        shutil.copyfile(self.old,dest)
        combined=child(dest,OLD,old)
        location=child(dest,Q,old)
        ink=child(self.old,OLD,old)
        different=child(self.new,CURRENT,old)
        self.assertFalse(history.inspect_run(self.archive,ink.name)["data_relocated"])
        self.assertFalse(history.inspect_run(self.archive,different.name)["data_relocated"])
        original_open=Path.open
        def guard(p,*a,**kw):
            self.assertNotIn(ancestor,p.parents)
            self.assertNotIn(p,(self.old,dest))
            return original_open(p,*a,**kw)
        with patch.object(Path,"open",guard):
            for version in (combined,location):
                self.assertTrue(history.inspect_run(self.archive,version.name)["data_relocated"])
        results={r["run_id"]:r for r in versions(Studio(dest,runs=self.archive))}
        self.assertTrue(results[combined.name]["data_relocated"])
        self.assertTrue(results[location.name]["data_relocated"])
        shutil.copytree(combined,self.work/combined.name)
        self.assertFalse(history.inspect_run(self.work,combined.name)["data_relocated"])
        (old/"rows.csv").write_bytes(b"SIMULATED parent row changed")
        checked=history.inspect_run(self.archive,combined.name)
        self.assertTrue(checked["can_view"])
        self.assertFalse(checked["data_relocated"])
        self.assertTrue(checked["changed_pens"])

    def test_recheck_without_final_identity_never_claims_data_equality(self):
        self.old.write_text(CSV.read_text("utf8").replace("S3,标准,","S3,标准 ,"),"utf8")
        s=Studio(self.old,runs=self.archive)
        with self.assertRaises(ChoiceError) as err:
            s.offer(s.session_id,FIT)
        q=dict(FIT,acknowledge_similar_roles=True,similar_roles_sha256=err.exception.diagnostics[0]["similar_roles_sha256"])
        f=publish(s,q)
        shutil.copyfile(self.old,self.new)
        self.app.load(self.new)
        seed=history.relink(self.app,self.archive,f.name)
        self.assertTrue(seed["pending_roles"])
        self.assertIsNone(seed["rebinding"]["data_sha256"])
        self.assertFalse(seed["rebinding"]["data_relocated"])
        self.assertFalse(seed["rebinding"]["location_only"])

    def test_separate_fit_line_and_parent_error(self):
        prior=publish(Studio(CSV,runs=self.archive),dict(FIT,style_overrides={"fit_line":{"color":"#135749"}}))
        app=Studio(CSV,runs=self.work)
        args=binding(app,prior,dict(FIT,fit_reason="本次模拟方法规定全体标准按无权线性模型拟合。"))
        status=propose(app,self.archive,prior.name,**args)
        self.assertEqual(status["source_fit"]["color"],"#135749")
        result=apply(app,self.archive,prior.name,order=[1],**args)["choice"]
        self.assertEqual(result["fit_reason"],args["choice"]["fit_reason"])
        self.assertEqual(result["style_overrides"]["fit_line"]["color"],"#135749")
        p=ROOT/"examples/SIMULATED_dual_width.csv"
        q=read(p.with_suffix(".json"))
        prior=publish(Studio(p,runs=self.archive),dict(q,style_overrides={"y1":{"color":"#123456"}}))
        app.load(p)
        current=deepcopy(q)
        for k in ("labels","y","error_columns"):
            current[k].reverse()
        status=apply(app,self.archive,prior.name,order=[2,1],**binding(app,prior,current))
        output=app.preview(app.session_id,status["choice"])
        self.assertEqual(output["style"]["series"][1]["error_color"],"#123456")
        self.assertEqual(output["errors"][1]["header"],q["error_columns"][0]["header"])


if __name__=="__main__":
    unittest.main()
