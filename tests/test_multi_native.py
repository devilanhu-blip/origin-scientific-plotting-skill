"""SIMULATED sample selectors and independent worker checks. No Origin activation."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from studio.web import App
from studio.selection import Studio, ChoiceError, file_hash

EXAMPLES = {"dual":"dual_width", "grouped":"interleaved", "paired":"independent_grids"}


def read(file):
    return json.loads(file.read_text("utf-8"))


class SamplePicker(unittest.TestCase):
    def setUp(self):
        parent = tempfile.TemporaryDirectory(prefix="SIMULATED_multi_")
        self.addCleanup(parent.cleanup)
        self.folder = Path(parent.name)
        self.studio = Studio(runs=self.folder/"runs")
        self.app = App(self.studio)

    def sample(self, kind):
        file = ROOT / "examples" / ("SIMULATED_" + EXAMPLES[kind] + ".json")
        state = self.app.dispatch(kind, {})
        self.assertEqual(state["source"]["sha256"], file_hash(file.with_suffix(".csv")))
        self.assertTrue(state["sample_review"] and state["source"]["simulated"])
        self.assertIsNone(self.studio.current)
        return read(file), state["proposal"]

    def test_sample_cards_preview_and_refresh(self):
        for mode in EXAMPLES:
            with self.subTest(mode=mode):
                req, seed = self.sample(mode)
                args = dict(session=self.studio.session_id, choice=req)
                view = self.app.dispatch("preview", dict(args, known=[]))
                self.assertNotIn("token", view)
                self.assertEqual(view["plan_id"], seed["plan_id"])
                known = [view["digests"][k] for k in ("data_analysis","chart_semantics")]
                changed = dict(req, preset="talk" if req["preset"]!="talk" else "mono")
                refresh = self.app.dispatch("refresh-look",dict(args, choice=changed, known=known))
                self.assertTrue(refresh["reuse_rows"])
                self.assertFalse(set(refresh).intersection(("rows", "traces", "error_rows")))
                self.assertNotEqual(refresh["plan_id"], view["plan_id"])
                if mode == "dual":
                    self.assertEqual(view["error_rows"][0][:4], [.25, -.35, .15, .05])
                else:
                    self.assertEqual(view["traces"], seed["traces"])
                    self.assertEqual(view["trace_mode"], mode)

    def test_exact_group_menu_rechecks_source(self):
        s = self.studio
        path = self.folder / "SIMULATED_literal.csv"
        path.write_text("样品,X,Y\n甲,0,1\n乙,1,2\n乙 ,2,3\n乙,1,3\n","utf8")
        s.load(path, browser_import=True)
        params = dict(session=s.session_id, header="样品", browser_sha256=s.source["sha256"])
        def options(**options):
            return self.app.dispatch("group-options", {**params,**options})
        self.assertEqual([(d["value"],d["count"]) for d in options()["groups"]],
                         [("甲",1),("乙",2),("乙 ",1)])
        for bad in [dict(session="old"),dict(header="missing"),dict(browser_sha256=None),dict(page=1)]:
            with self.assertRaises(ChoiceError):
                options(**bad)
        path.write_text("样品,X,Y\n甲,0,1\n甲,1,2\n","utf8")
        with self.assertRaises(ChoiceError):
            options()
        self.assertIsNone(s.current)

    def test_group_limit_and_blanks(self):
        for groups in (["甲","乙","丙","丁"],["甲","甲"],["甲","乙",""]):
            path=self.folder/"SIMULATED_others.csv"
            path.write_text("样品,X\n"+"".join(f"{v},0\n" for v in groups),"utf8")
            self.studio.load(path)
            with self.assertRaises(ChoiceError):
                self.app.dispatch("group-options",dict(session=self.studio.session_id,header="样品"))


if __name__ == "__main__":
    unittest.main()
