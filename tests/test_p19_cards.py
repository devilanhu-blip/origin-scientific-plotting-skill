"""SIMULATED: candidate structures and privacy-safe draft descriptors."""
from pathlib import Path
import json
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio.drafts import draft
from studio.selection import Studio,ChoiceError
from studio import draft_store
from test_p9_dual import DUAL,Q,Offline


class Cards(Offline):
    def test_explicit_scatter_is_not_a_group_choice(self):
        s=Studio(ROOT/"examples/SIMULATED_partition.csv",runs=self.runs)
        cards=[]
        for q in ({},{"kind":"scatter"},{"kind":"scatter","connect":False}):
            seed=draft(s,dict(q,purpose="paper"))
            self.assertNotIn("partition",seed["choice"])
            self.assertNotIn("token",seed)
            self.assertFalse(s.current)
            cards.append(seed["suggestions"]["structures"])
        self.assertEqual(cards[0],cards[1])
        self.assertEqual(cards[0],cards[2])
        self.assertEqual([c["mode"] for c in cards[0]],["partitioned","raw"])
        combined=cards[0][0]
        self.assertEqual(sum(t["n"] for t in combined["tracks"]),11)
        self.assertEqual(sum(len(t["source_rows"])-1 for t in combined["tracks"]),7)
        self.assertNotIn("connect",combined["choice"])
        q=dict(seed["choice"],**combined["choice"])
        self.assertTrue(all(not t["edges"] for t in s.preview(s.session_id,q)["traces"]))
        self.assertFalse(draft(s,q)["suggestions"]["structures"])

    def test_cards_without_names_or_notes(self):
        s=Studio(DUAL,runs=self.runs)
        plain={k:v for k,v in Q.items() if k!="error_columns"}
        choices=(Q,plain,dict(Q,formats=["png"]),dict(Q,formats=["pdf"]))
        ids=[draft_store.save(s,s.session_id,c,note="勿公开")["draft_id"] for c in choices]
        info=draft_store.recent(self.runs)["entries"]
        self.assertEqual(len(info),4)
        self.assertEqual(len({(i["error_mode"],tuple(i["formats"])) for i in info}),4)
        for card in info:
            self.assertEqual(card["series"],2)
            for value in ("甲","乙","勿公开",DUAL.name,"mV",str(ROOT)):
                self.assertNotIn(value,json.dumps(card,ensure_ascii=False))
        copy=self.folder/"SIMULATED_renamed.csv"
        copy.write_bytes(DUAL.read_bytes())
        s.load(copy)
        for name,c in zip(ids,choices,strict=True):
            z=draft_store.restore(s,self.runs,name,session=s.session_id)
            self.assertEqual(z["choice"],c)
            self.assertFalse(s.current)
        copy.write_bytes(copy.read_bytes()+b"\n")
        with self.assertRaises(ChoiceError):
            draft_store.restore(s,self.runs,ids[-1],session=s.session_id)

    def test_only_explicit_purpose_is_named(self):
        s=Studio(DUAL,runs=self.runs)
        a=draft_store.save(s,s.session_id,dict(purpose="paper"))
        b=draft_store.save(s,s.session_id,dict(preset="mono",page="85mm",formats=["pdf"]))
        self.assertEqual((a["page"],a["formats"],a["purpose"]),("85mm",["pdf"],"paper"))
        self.assertIsNone(b["purpose"])
        self.assertTrue(a["pending"])
        self.assertIsNone(a["series"])

    def test_saved_style_overrides_purpose_and_missing_style_is_isolated(self):
        s=Studio(DUAL,runs=self.runs)
        first=s.offer(s.session_id,dict(Q,preset="mono"))
        ref=s.save_style(s.session_id,first["plan_id"],"SIMULATED_private")["ref"]
        draft_store.save(s,s.session_id,Q)
        for purpose in (None,"talk","paper"):
            q=dict(Q,style_ref=ref)
            if purpose:q["purpose"]=purpose
            saved=draft_store.save(s,s.session_id,q)
            ident=saved["draft_id"]
            card=draft_store.recent(self.runs,limit=1)["entries"][0]
            self.assertEqual(card["purpose"],purpose)
            self.assertEqual(saved["preset"],"mono")
            self.assertEqual(card["preset"],"mono")
            self.assertEqual(draft_store.detail(self.runs,ident)["preset"],"mono")
            self.assertNotIn("private",str(card))
            recovered=draft_store.restore(s,self.runs,ident,session=s.session_id)
            self.assertEqual(recovered["choice"]["preset"],"mono")
            self.assertFalse(s.current)
        file,=self.runs.rglob("00000001.json")
        file.write_bytes(b"SIMULATED corrupt")
        self.assertEqual([x["status"] for x in draft_store.recent(self.runs)["entries"]],["invalid"]*3+["draft"])
        with self.assertRaises(ChoiceError):draft_store.detail(self.runs,ident)
        with self.assertRaises(ChoiceError):draft_store.restore(s,self.runs,ident,session=s.session_id)
