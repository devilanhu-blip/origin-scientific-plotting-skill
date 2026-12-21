"""SIMULATED choices, stale approvals and actual row identities."""
import csv
from copy import deepcopy
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio.agent_entry import prepare
from studio.drafts import draft
from studio.review import prefill
from studio.selection import Studio,ChoiceError
from studio.workbook_demo import _workbook
from test_p9_dual import Offline
from test_p14_partition import write
from test_p18_optical import H,Q,TABLE


def sensor(a,b):
    q=dict(data_kind="SIMULATED",x="时间 [s]",y_quantity="电压",labels=[a,b],
           y=[v+"响应 [mV]" for v in (a,b)],
           error_columns=[dict(header=v+"半宽 [mV]",source="来自"+v+"探头逐行读数",
                               definition=v+"探头响应电压逐点对称绝对 Y 半宽") for v in (a,b)])
    return q,[[q["x"],q["error_columns"][1]["header"],q["y"][0],q["y"][1],q["error_columns"][0]["header"]],
              ["0",".7","5","3",".05"],["1",".9","4","3",".04"],["2",".6","3","4","0"]]


class Bindings(Offline):
    def test_dual_evidence_not_positions(self):
        path=self.folder/"SIMULATED_B1.csv"
        for a,b in [("左","右"),("入口","出口"),("南池","东池"),("反应前","反应后"),("进样01","进样1")]:
            q,rows=sensor(a,b)
            write(path,rows[0],rows[1:])
            p=self.cli(path,q)["plan"]
            self.assertEqual([(r["y_column"],r["error_column"]) for r in p["data_analysis"]["error_bindings"]],[(3,5),(4,2)])
            for field in ("header","source","definition","label"):
                wrong=deepcopy(q)
                if field=="label":
                    wrong["labels"].reverse()
                else:
                    wrong["error_columns"][0][field]=wrong["error_columns"][1][field]
                    if field=="header":wrong["error_columns"][1][field]=q["error_columns"][0][field]
                issues=self.denied(path,wrong)
                self.assertEqual(issues[0]["field"],"labels[0]" if field=="label" else "error_columns[0]."+field)
            ordered={**q,**{k:list(reversed(q[k])) for k in ("y","labels","error_columns")}}
            self.assertTrue(self.cli(path,ordered)["plan"])
            self.assertTrue(self.cli(path,dict(q,labels=["参照","处理"],style_order=[2,1]))["plan"])
            alias=deepcopy(q)
            alias["error_columns"][0]["source"]="不是"+b+"探头，来自"+a+"探头"
            self.assertTrue(self.cli(path,alias)["plan"])

    def test_preview_conflict_revokes_but_new_selection_can_save(self):
        q,rows=sensor("左","右")
        path=self.folder/"SIMULATED_B4.csv"
        write(path,rows[0],rows[1:])
        s=Studio(path,runs=self.runs)
        for action in ("preview","offer","draft","prefill"):
            prior=s.offer(s.session_id,q)
            bad=dict(q,error_columns=q["error_columns"][::-1])
            with self.assertRaises(ChoiceError):
                if action=="draft":draft(s,bad)
                elif action=="prefill":prefill(s,bad)
                else:getattr(s,action)(s.session_id,bad)
            self.assertIsNone(s.current)
            with self.assertRaises(ChoiceError):s.confirm(prior["token"],prior["plan_id"],"plan")
        fresh=s.offer(s.session_id,q)
        self.assertNotEqual(fresh["token"],prior["token"])
        self.assertEqual(fresh["plan_id"],prior["plan_id"])
        s.verify_publication(s.confirm(fresh["token"],fresh["plan_id"],"plan"),"plan")

    def test_true_edges_in_cross_line_and_shifted_xlsx(self):
        path=self.folder/"SIMULATED_B2.csv"
        grouped=dict(data_kind="SIMULATED",x="时间 [s]",y="电压 [mV]",group_by="样品",
                     group_values=["甲","乙"],labels=["甲","乙"],kind="linesymbol",
                     connect=True,connect_reason="只在同一探头内连接，不同探头之间不连接。")
        for title in ("圈次","扫描圈次","Cycle No.","循环"):
            rows=[["样品",title,grouped["x"],grouped["y"],"备注"],
                  ["甲","01","0","1","SIMULATED\n续行"],["乙","01","0","2",""],
                  ["甲","01","1","3",""],["乙","01","1","4",""],
                  ["甲","1","0","3",""],["乙","1","0","2",""],
                  ["甲","1","1","2",""],["乙","1","1","4",""]]
            write(path,rows[0],rows[1:])
            self.assertEqual([d["source_rows"] for d in self.denied(path,grouped)],[[5,7],[6,8]])
            self.assertEqual([d["blocked_edges"] for d in self.denied(path,grouped)],[[[5,7]],[[6,8]]])
            s=Studio(path,runs=self.runs)
            card=draft(s,{})["suggestions"]["structures"][0]
            self.assertEqual(card["choice"]["partition"]["cycle_column"],title)
            request=dict(card["choice"],data_kind="SIMULATED",kind="linesymbol",connect=True,
                         connect_reason="同一探头同圈按原始采集顺序连接，不同探头之间不连接。")
            traces=self.cli(path,request)["plan"]["chart_semantics"]["traces"]
            self.assertEqual(sorted(t["edges"][0] for t in traces),[[2,5],[4,6],[7,9],[8,10]])
            self.denied(path,dict(request,connect_reason="不同探头之间也连接。"))
            b,areas=_workbook([("观测",rows,{0,1,4},"SIMULATED")])
            excel=path.with_suffix(".xlsx")
            excel.write_bytes(b)
            bad=self.cli(excel,dict(grouped,sheet="观测",cell_range=areas["观测"]))
            self.assertEqual(bad["diagnostics"][0]["cells"],["观测!D7","观测!D9"])

    def test_wavelength_and_response_roles(self):
        path=self.folder/"SIMULATED_B3.csv"
        for title in ("采样波长 [nm]","读数波长 [nm]","Sampling wavelength [nm]"):
            h=H[:];h[5]=title
            rows=deepcopy(TABLE)
            rows[1][5]="520.0"
            write(path,h,rows)
            self.assertTrue(self.cli(path,Q)["plan"])
            rows[1][5]="620"
            write(path,h,rows)
            self.assertEqual(self.denied(path,Q)[0]["source_rows"],[3])
            h[5]="波长编号"
            write(path,h,rows)
            self.assertTrue(self.cli(path,Q)["plan"])
        for title in ("透光率SD","透光率标准偏差","透光率变化量","透光率最小值","平均透光率"):
            h=H[:];h[3]=title+" [%]"
            write(path,h,TABLE)
            self.denied(path,dict(Q,y=h[3]))
        write(path,H,TABLE)
        for text,expected in (("本列是反射率。",False),("这列不是反射率。",True),
                              ("仅用吸光度在 0.5 至 1.0 之间的标准拟合。",False),
                              ("不按吸光度筛选标准。",True)):
            q=deepcopy(Q)
            q["optical"]["reason"]+=text
            self.assertEqual(bool(self.cli(path,q)["plan"]),expected)

    def test_negated_deletion_and_count(self):
        path=self.folder/"SIMULATED_scope.csv"
        write(path,H,TABLE)
        for clause,ok in (("不得按吸光度范围删除标准点。",True),("不允许按吸光度范围删除标准点。",True),
                          ("只拟合前四个标准点。",True),("仅使用前 3 个标准点。",False),
                          ("只拟合前五个标准点。",False),("不允许只拟合前三个标准点。",True),
                          ("禁止删除标准点，但只拟合前三个标准点。",False),
                          ("不得按吸光度范围删除标准点。需要删除标准点。",False)):
            q=deepcopy(Q)
            q["inverse"]["reason"]+=clause
            res=self.cli(path,q)
            self.assertEqual(bool(res["plan"]),ok,clause)
            if ok:self.assertEqual(res["plan"]["data_analysis"]["calibration"]["standard_rows"],[2,4,6,9])

    def test_channel_and_all_blocked_edges(self):
        path=self.folder/"SIMULATED_channels.csv"
        h=["通道","扫描圈次","时间 [s]","电压 [mV]"]
        rows=[[s,c,str(i),str(v)] for i,(s,c,v) in enumerate(
            [("北","01",1),("南","01",2),("南","1",3),("北","1",4),("南","01",5)])]
        write(path,h,rows)
        s=Studio(path,runs=self.runs)
        self.assertEqual(draft(s,{})["suggestions"]["structures"][0]["mode"],"partitioned")
        q=dict(data_kind="SIMULATED",x=h[2],y=h[3],group_by=h[0],group_values=["北","南"],labels=["北","南"],
               kind="linesymbol",connect=True,connect_reason="按原行顺序连接各个通道，不跨圈。")
        self.assertEqual([d["blocked_edges"] for d in self.denied(path,q)],[[[2,5]],[[3,4],[4,6]]])
