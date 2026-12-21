"""SIMULATED. Reconstruct inverse limits from the original text, no native imports."""
import csv
from copy import deepcopy
from decimal import Decimal
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio.agent_entry import prepare,revise_plan
from studio.inverse import optical_limits,recheck_optical
from studio.selection import Studio,ChoiceError
from studio.source import SourceError
from studio.workbook_demo import _workbook

Q=json.loads((ROOT/"examples/SIMULATED_optical.json").read_bytes())


class RangeTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"SIMULATED_bound.csv"
        self.runs=self.path.parent/"isolated"

    def model(self,reverse=False,fraction=False,geometric=False):
        q=deepcopy(Q)
        q["inverse"].update(x_range=[1,3],qc_tolerance=0.125)
        header=["角色","样号","浓度 [mg/L]","透光率 [%]","稀释倍数","波长 [nm]","参比","备注"]
        standards=["40","20","10","5","2.5"] if geometric else ["50","16","10","4","3.125"]
        a,b,s=("5","20","4") if reverse else ("20","5","16")
        if reverse:
            standards.reverse()
        rows=[["标准","S"+str(i),str(i),v,""] for i,v in enumerate(standards)]
        rows+=[["未知样","01","",a,"2"],["未知样","1","",b,"3"],["未知样","U","",s,"1"],
               ["质控","Q","2","10",""],["空白","B","","99",""]]
        if fraction:
            header[3]=q["y"]="透光率 [1]"
            q["optical"]["input"]="fraction"
            q["optical"]["reason"]="同波长和参比下比例透光率取十进制负对数，吸光度尺度独立同方差。"
            for row in rows:row[3]=str(Decimal(row[3])/100)
        for row in rows:row.extend(["520","纯水","SIMULATED"])
        return q,[header,*rows]

    def write(self,rows):
        with self.path.open("w",encoding="utf-8-sig",newline="") as f:csv.writer(f).writerows(rows)

    def test_residuals_exact_limits_and_neighbours(self):
        for reverse in (True,False):
            for fraction in (False,True):
                q,rows=self.model(reverse,fraction)
                self.write(rows)
                p=prepare(self.path,q)["plan"]
                d=p["data_analysis"]
                original=deepcopy(d)
                r=recheck_optical(d)
                self.assertEqual(d["inverse"],r)
                self.assertEqual([(t["x_measured"],t["x_original"]) for t in r["unknowns"][:2]],[(1,2),(3,9)])
                self.assertGreater(r["unknowns"][0]["u_measured"],0)
                self.assertNotEqual(r["unknowns"][2]["x_measured"],1)
                self.assertEqual(optical_limits(d)[7],"lower")
                self.assertEqual(optical_limits(d)[8],"upper")
                for i,bound in ((7,"below_range"),(8,"above_range")):
                    t=float(rows[i-1][3])
                    for up in (True,False):
                        edit={i:str(math.nextafter(t,math.inf if up else 0))}
                        outside=up==((i==7)!=reverse)
                        status=bound if outside else "in_range"
                        self.assertEqual(optical_limits(d,raw_by_row=edit)[i],status)
                        row=recheck_optical(d,raw_by_row=edit)["unknowns"][i-7]
                        self.assertEqual(row["status"],status)
                        for k in ("x_measured","x_original","u_measured","u_original"):
                            self.assertEqual(row[k] is None,outside)
                self.assertEqual(d,original)
                self.assertEqual(revise_plan(p,{"page":"16:9"})["plan"]["data_analysis"],d)

    def test_exact_powers_do_not_force_large_products(self):
        from studio.optical_range import _log_value
        for raw in ("1","0.100000","0.010","1e-20"):
            self.assertEqual(_log_value(Decimal(raw))[1],0)
        q,rows=self.model()
        rows[2][2]="1.000001"
        rows[6][3]="1.00000"
        self.write(rows)
        d=prepare(self.path,q)["plan"]["data_analysis"]
        self.assertEqual(optical_limits(d)[7],"above_range")
        self.assertIsNone(d["inverse"]["unknowns"][0]["x_original"])

    def test_qc_and_standard_edit(self):
        q,rows=self.model(geometric=True)
        self.write(rows)
        d=prepare(self.path,q)["plan"]["data_analysis"]
        self.assertEqual(recheck_optical(d)["uncertainty_status"],"not_estimable")
        for t in ("20.01","5","4.99"):
            edit={10:t}
            self.assertEqual(optical_limits(d,raw_by_row=edit)[7],"lower")
            with self.assertRaises(SourceError) as caught:recheck_optical(d,raw_by_row=edit)
            self.assertEqual(caught.exception.diagnostic["code"],"INVERSE_QC")
        rows[1][3]="39.8"
        self.write(rows)
        fresh=prepare(self.path,q)["plan"]["data_analysis"]
        self.assertEqual(recheck_optical(d,raw_by_row={2:"39.8"}),fresh["inverse"])
        self.assertEqual(optical_limits(d,raw_by_row={2:"39.8"}),optical_limits(fresh))
        for edit in ({1:"5"},{7:"0"},{7:"100.00000000000000001"}):
            with self.assertRaises(SourceError):recheck_optical(d,raw_by_row=edit)

    def test_qc_equality_and_original_addresses(self):
        q,rows=self.model()
        rows[9][2:4]=["1.125","20"]
        self.write(rows)
        d=prepare(self.path,q)["plan"]["data_analysis"]
        self.assertEqual(d["inverse"]["qc"][0]["abs_error"],0.125)
        self.assertEqual(optical_limits(d)[10],"lower")
        s=Studio(self.path,runs=self.runs)
        initial=s.offer(s.session_id,q)
        rows[9][3]="20.000000000000004"
        self.write(rows)
        with self.assertRaises(ChoiceError):s.confirm(initial["token"],initial["plan_id"],"plan")
        self.assertIsNone(s.current)
        book,areas=_workbook([("校准",rows,{0,1,6,7},"SIMULATED")])
        path=self.path.with_suffix(".xlsx")
        path.write_bytes(book)
        result=prepare(path,dict(q,sheet="校准",cell_range=areas["校准"]))
        self.assertIsNone(result["plan"])
        self.assertEqual(result["diagnostics"][0]["location"],"校准!F13")
