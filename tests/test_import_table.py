"""SIMULATED instrument text and explicit preparation decisions."""
from __future__ import annotations
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio.import_table import convert, create_copy, verify_copy, digest
from studio.selection import ChoiceError,Studio
from studio.web import App
from studio.agent_entry import prepare
from studio.source import inspect_csv

MEASUREMENT="""SIMULATED test
"two
description lines"
ID;电流;阶段;时间;备注
;mA;;s;
001;1,20;加载;0;"123,4"
002;1,25;加载;2;"line
break"
003;-0,15;卸载;3;unknown
004;0,00;卸载;4;zero
""".replace("\n","\r\n")
RAW=MEASUREMENT.encode('utf-8-sig')
OPTS=dict(header=4,units=True,decimal_columns=[2],separator="semicolon",encoding="utf8")
NAME="SIMULATED_meter.csv"
Q=dict(data_kind="SIMULATED",x="时间 [s]",y="电流 [mA]")


class InstrumentTable(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(prefix='SIMULATED_meter_')
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.ws=self.root/'results'
        self.s=Studio(runs=self.ws)
        self.app=App(self.s)

    def test_reading_is_explicit_and_row_origins_survive(self):
        seen=[]
        for enc,raw,delim in (("utf8",RAW,"semicolon"), ("gb18030",MEASUREMENT.encode('gb18030'),"semicolon"),
                              ("utf16",MEASUREMENT.replace(';','\t').encode('utf-16'),"tab")):
            opts=dict(OPTS,encoding=enc,separator=delim)
            facts,output,manifest=convert(NAME,raw,opts)
            self.assertEqual(facts["skipped"],2)
            self.assertEqual(facts['n'],4)
            self.assertEqual(facts["changed_decimal_marks"],4)
            self.assertEqual(manifest["rows"],[[6,2],[7,3],[9,5],[10,6]])
            self.assertEqual(facts['preview'][0]['after'],['001','1.20','加载','0','123,4'])
            self.assertTrue(facts['simulated'])
            self.assertFalse(self.ws.exists())
            seen.append(output)
        self.assertEqual(len(set(seen)),1)
        # Changing encoding or changing an excluded note changes the proof even for identical values.
        changed=MEASUREMENT.replace("description","declaration").encode("utf-8-sig")
        summary=convert(NAME,RAW,OPTS)[0]
        with self.assertRaises(ChoiceError):
            create_copy(self.ws,NAME,changed,OPTS,summary["proof"])
        self.assertFalse(self.ws.exists())

    def test_empty_and_censored_readings_remain_non_numeric(self):
        for text,code in [("", "MISSING_VALUE"),("<0,02", "NUMBER")]:
            raw=MEASUREMENT.replace('1,20',text).encode('utf8')
            settings=OPTS if not text else dict(OPTS,decimal_columns=[])
            note=convert(NAME,raw,settings)[0]
            self.assertEqual(note['preview'][0]['after'][1],text)
            r=create_copy(self.ws,NAME,raw,settings,note['proof'])
            result=prepare(r['source'],Q)
            self.assertIsNone(result['plan'])
            self.assertIn(code,[d["code"] for d in result["diagnostics"]])
        with self.assertRaises(ChoiceError):
            convert(NAME,MEASUREMENT.replace("1,20","<0,02").encode(),OPTS)

    def test_column_roles_and_invalid_rules(self):
        for change in (dict(header=3),dict(header=4.0),dict(header=True),dict(header=103),dict(units=1),
                       dict(decimal_columns='2'),dict(decimal_columns=[True]),dict(decimal_columns=[7]),
                       dict(decimal_columns=[2,2]),dict(separator="comma"),dict(encoding="utf16"),dict(unknown=True)):
            with self.subTest(change=change),self.assertRaises(ChoiceError):
                convert(NAME,RAW,dict(OPTS,**change))
        for before,after in (("ID;电流","阶段;电流"),("ID;电流","ID;电流 [V]"),
                             (";mA;;s;", ";mA;;"), (";mA;;s;", ";1;;;"),
                             ("卸载;3;unknown","卸载;3"),("004;0,00","004;0.00"),
                             ("ID;电流","原记录行;电流"),("001;","001;\x00")):
            with self.subTest(after=after),self.assertRaises(ChoiceError):
                convert(NAME,MEASUREMENT.replace(before,after).encode(),OPTS)
        for name in ("","/test.csv","folder/a.csv","a\\b.csv","source.xlsx","x.csv\n","x.sql"):
            with self.subTest(name=name),self.assertRaises(ChoiceError):
                convert(name,RAW,OPTS)

    def test_preview_proof_is_single_use_and_bound_to_bytes_and_rules(self):
        def preview():
            return self.app.instrument("preview-table",NAME,RAW,OPTS)["proof"]
        def save(token,raw=RAW,options=OPTS):
            return self.app.instrument("prepare-table",NAME,raw,options,token)
        with self.assertRaises(ChoiceError):
            save("0"*64)
        t=preview()
        with self.assertRaises(ChoiceError):
            save(t,RAW.replace(b"001",b"005"))
        with self.assertRaises(ChoiceError):
            save(t)
        with self.assertRaises(ChoiceError):
            save(preview(),options=dict(OPTS,decimal_columns=[]))
        pending=preview()
        self.s.load(ROOT/'examples/SIMULATED_cycle.csv')
        with self.assertRaises(ChoiceError):
            save(pending)
        t=preview()
        self.assertFalse(self.ws.exists())
        new=save(t)
        self.assertIsNone(self.s.current)
        self.assertIsNone(self.s.proposal)
        self.assertEqual(new["prepared"]["sha256"],digest(RAW))
        self.assertTrue(new["source"]["simulated"])
        with self.assertRaises(ChoiceError):
            save(t)
        copy=self.s.path
        # The temporary parent can be an alternate spelling of the same directory
        # (e.g. a Windows short name). Check the actual destination and its identity.
        self.assertEqual(copy.resolve(strict=True).parents[1],self.ws.resolve(strict=True)/"prepared")
        self.assertTrue(copy.parents[2].samefile(self.ws))
        self.assertEqual((copy.parent/"original.bin").read_bytes(),RAW)
        mapping=json.loads((copy.parent/"source-map.json").read_text('utf8'))
        self.assertEqual(mapping['values_sha256'],digest(copy.read_bytes()))
        self.assertEqual(inspect_csv(copy).records[2],(5,['003','-0.15','卸载','3','unknown','9']))
        moved=self.root/"renamed.csv"
        moved.write_bytes(copy.read_bytes())
        self.assertTrue(inspect_csv(moved).source["simulated"])
        self.assertEqual(prepare(moved,dict(Q,data_kind="MEASURED"))["status"],'REJECTED')
        self.assertFalse(any(a['header'].startswith('原记录行') for a in self.app.with_suggestions(new)['suggestions']['x']))
        save(preview())
        self.assertNotEqual(self.s.path,copy)
        self.assertEqual(copy.read_bytes(),self.s.path.read_bytes())

    def test_resolved_workspace_is_the_original_directory(self):
        marker=self.root/"other"
        marker.mkdir()
        alias=marker/".."/self.ws.name
        s=Studio(runs=alias)
        app=App(s)
        proof=app.instrument("preview-table",NAME,RAW,OPTS)["proof"]
        app.instrument("prepare-table",NAME,RAW,OPTS,proof)
        self.assertEqual(s.path.resolve(strict=True).parents[1],self.ws.resolve(strict=True)/"prepared")
        self.assertTrue(s.path.parents[2].samefile(alias))
        self.assertFalse(s.path.parents[2].samefile(marker))
        self.assertFalse(any(marker.iterdir()))
        self.assertEqual((s.path.parent/"original.bin").read_bytes(),RAW)
        verify_copy(app.prepared)

    def test_changes_to_any_of_the_three_files_invalidate_confirm(self):
        t=self.app.instrument("preview-table",NAME,RAW,OPTS)["proof"]
        self.app.instrument("prepare-table",NAME,RAW,OPTS,t)
        for file in self.s.path.parent.iterdir():
            entry=self.app.dispatch("offer",dict(session=self.s.session_id,choice=Q))
            content=file.read_bytes()
            file.write_bytes(content+b' ')
            with self.assertRaises(ChoiceError):
                self.app.dispatch('submit',dict(action="plan",plan_id=entry["plan_id"],token=entry["token"]))
            self.assertIsNone(self.s.current)
            file.write_bytes(content)
            verify_copy(self.app.prepared)
        self.assertFalse(list(self.ws.glob("SIMULATED_*")))

    def test_cli_preview_and_explicit_copy(self):
        raw=self.root/NAME
        raw.write_bytes(RAW)
        cmd=[sys.executable,"-I","-B","-X","utf8",str(ROOT/'tools/prepare_table.py'),str(raw),
             '--workspace',str(self.ws),'--separator','semicolon','--header','4','--units','--decimal-columns','2']
        preview=json.loads(subprocess.check_output(cmd,timeout=15))
        self.assertEqual(preview["status"],'PREVIEW')
        self.assertFalse(self.ws.exists())
        saved=json.loads(subprocess.check_output([*cmd,'--confirm',preview['proof']],timeout=15))
        self.assertEqual(saved['status'],'CREATED')
        self.assertEqual(len(saved['files']),3)
        self.assertEqual(raw.read_bytes(),RAW)
        out=prepare(Path(saved["source"]),Q)
        self.assertEqual(out['status'],'PLAN_READY')
        self.assertEqual([r['y'] for r in out['plan']['data_analysis']['rows']],[1.20,1.25,-0.15,0])

    def test_reload_revalidates_original_map_and_values_across_sessions(self):
        stamp=self.app.instrument("preview-table",NAME,RAW,OPTS)["proof"]
        state=self.app.instrument("prepare-table",NAME,RAW,OPTS,stamp)
        column=self.s.path
        for f in column.parent.iterdir():
            original=f.read_bytes()
            changed=original.replace(b"1.20",b"9.20") if f==column else original+b" "
            self.assertNotEqual(original,changed)
            for before in (True,False):
                pick=self.app.dispatch("offer",dict(session=self.s.session_id,choice=Q))
                self.assertTrue(pick["token"])
                if before:
                    f.write_bytes(changed)
                    with self.assertRaises(ChoiceError):
                        self.app.dispatch("reload",{})
                else:
                    current=self.app.dispatch("reload",{})
                    self.assertEqual(current["prepared"],state["prepared"])
                    self.assertNotEqual(current["session"],state["session"])
                    f.write_bytes(changed)
                self.assertIsNone(self.s.current)
                with self.assertRaises(ChoiceError):
                    self.app.dispatch("offer",dict(session=self.s.session_id,choice=Q))
                with self.assertRaises(ChoiceError):
                    Studio(column,runs=self.ws)
                self.assertIsNone(prepare(column,Q).get("plan"))
                f.write_bytes(original)
                current=self.app.dispatch("reload",{})
                self.assertEqual(current["prepared"],state["prepared"])
        s=Studio(column,runs=self.ws)
        output=s.state()
        App(s).add_preparation(output)
        self.assertEqual(output["prepared"],state["prepared"])
        self.assertFalse(list(self.ws.glob('SIMULATED_*')))

    def test_managed_spelling_only_when_same_file(self):
        token=self.app.instrument("preview-table",NAME,RAW,OPTS)["proof"]
        self.app.instrument("prepare-table",NAME,RAW,OPTS,token)
        p=self.s.path
        for alternate in (p.with_suffix(".CSV"),p.with_name(p.name.upper())):
            if alternate.is_file() and alternate.samefile(p):
                self.assertEqual(prepare(alternate,Q)["status"],"PLAN_READY")
                self.assertEqual(inspect_csv(alternate).records,inspect_csv(p).records)
            elif not alternate.exists():
                alternate.write_bytes(p.read_bytes())
                self.assertIsNone(prepare(alternate,Q)["plan"])
        renamed=p.with_name("SIMULATED_other.csv")
        renamed.write_bytes(p.read_bytes())
        self.assertIsNone(prepare(renamed,Q)["plan"])
        (p.parent/'original.bin').write_bytes(b"SIMULATED changed")
        self.assertIsNone(prepare(p.with_suffix(".CSV"),Q)["plan"])
