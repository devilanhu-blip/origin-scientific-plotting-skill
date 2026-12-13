"""SIMULATED A/B comparisons never allocate a submission."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio.selection import Studio,ChoiceError
from studio.drafts import suggestions


class Preview(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(tmp.cleanup)
        folder=Path(tmp.name)
        self.path=folder/"SIMULATED_channels.csv"
        self.path.write_bytes((ROOT/"examples/SIMULATED_sensor_channels.csv").read_bytes())
        self.app=Studio(self.path,runs=folder/"runs")
        self.q=dict(data_kind="SIMULATED",**suggestions(self.app.source)["groups"][0]["choice"])

    def test_no_submit_or_probe(self):
        app=self.app
        app.allow_native=lambda **kw:self.fail("Unexpected probe")
        with patch("studio.selection.secrets.token_urlsafe",side_effect=AssertionError):
            a=app.preview(app.session_id,self.q)
            b=app.preview(app.session_id,dict(self.q,preset="mono",formats=["pdf"],page="85mm"))
            self.assertFalse({"target","run","token"} & set(a))
            self.assertEqual(a["rows"],b["rows"])
            for group in ("data_analysis","chart_semantics"):
                self.assertEqual(a["digests"][group],b["digests"][group])
            for group in ("appearance","delivery"):
                self.assertNotEqual(a["digests"][group],b["digests"][group])
            self.assertIsNone(app.current)
            with self.assertRaises(ChoiceError):
                app.confirm("",a["plan_id"],"plan")
        self.assertFalse(app.runs.exists())

    def test_prior_offer_unchanged(self):
        app=self.app
        final=app.offer(app.session_id,self.q)
        before=app.current
        look=dict(self.q,style_overrides={"y2":{"symbol":"triangle","fill":"open"}})
        b=app.preview(app.session_id,look)
        b["rows"][0][1]=90
        self.assertEqual(app.preview(app.session_id,self.q)["rows"],final["rows"])
        self.assertIs(app.current,before)
        with self.assertRaises(ChoiceError):
            app.preview(app.session_id,dict(look,y_unit="K"))
        self.assertIs(app.current,before)
        app.cancel()
        with self.assertRaises(ChoiceError):
            app.confirm(final["token"],final["plan_id"],"plan")
        self.path.write_bytes(self.path.read_bytes()+b"\n")
        with self.assertRaises(ChoiceError):
            app.preview(app.session_id,self.q)


if __name__=="__main__":
    unittest.main()
