"""SIMULATED sample selectors and independent worker checks. No Origin activation."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from studio import native, native_errors
from studio.web import App
from studio.selection import Studio, ChoiceError
from test_p6a_offline import workbook, parts, REGION

EXAMPLES = {"dual":"dual_width", "grouped":"interleaved", "paired":"independent_grids"}


def read(file):
    return json.loads(file.read_text("utf-8"))


class SampleWorker(unittest.TestCase):
    def setUp(self):
        parent = tempfile.TemporaryDirectory(prefix="SIMULATED_multi_")
        self.addCleanup(parent.cleanup)
        self.folder = Path(parent.name)
        self.studio = Studio(runs=self.folder/"runs")
        self.app = App(self.studio)

    def sample(self, kind):
        file = ROOT / "examples" / ("SIMULATED_" + EXAMPLES[kind] + ".json")
        state = self.app.dispatch(kind, {})
        self.assertEqual(state["source"]["sha256"], native.file_hash(file.with_suffix(".csv")))
        self.assertTrue(state["sample_review"] and state["source"]["simulated"])
        self.assertIsNone(self.studio.current)
        return read(file), state["proposal"]

    def planned(self, request):
        s = self.studio
        offer = s.offer(s.session_id, request)
        plan = deepcopy(s.current["plan"])
        s.confirm(offer["token"], offer["plan_id"], "plan")
        return plan, Path(offer["target"])

    def test_native_ranges_from_canonical_rows(self):
        wanted = {"paired":[(1,1,4),(1,5,10)],"grouped":[(1,1,3),(1,4,6)],"dual":[(1,1,6),(3,1,6)]}
        for mode, ranges in wanted.items():
            req, _ = self.sample(mode)
            plan, folder = self.planned(req)
            native.validate_xy(plan,folder)
            self.assertEqual(native.bindings(plan),ranges)
            self.assertTrue(read(folder/"validation.json")["passed"])
            self.assertEqual(read(folder/"task.json")["fit"],{"model":"none"})
            if mode=="dual":
                d = plan["data_analysis"]
                self.assertEqual(native.vectors(d["rows"][0],True), ["0","-0.10","0.25","0.20","0.05"])
                self.assertEqual([a["column"] for a in native.input_axes(d)], [1,4,5,2,3])
                edited = native_errors.verify_rows(d, edited_h=.125)
                self.assertEqual([edited[0]["h"],edited[0]["y"],edited[6]["h"]],[.125,-.1,.05])
                self.assertEqual(native.legend_text(native.display_legend(plan)), "\\l(1) 乙样\n\\l(3) 甲样")

    def test_bad_mappings_before_activation(self):
        for mode, path, value in [
            ("grouped",["chart_semantics","traces",0,"source_rows",0],2),
            ("grouped",["data_analysis","source_rows",0,"cells",0],"乙"),
            ("grouped",["data_analysis","rows",0,"trace_id"],"y2"),
            ("paired",["chart_semantics","x_columns",0],1),
            ("paired",["chart_semantics","traces",0,"blank_rows"],[6]),
            ("paired",["chart_semantics","traces",1,"first"],4),
            ("paired",["data_analysis","rows",0,"x_text"],"0.0"),
            ("dual",["data_analysis","error_bindings",0,"error_plot"],4),
            ("dual",["data_analysis","error_bindings",1,"y_column"],4),
            ("dual",["data_analysis","rows",0,"uppers",1],0),
            ("dual",["data_analysis","rows",1,"hs",0],-1),
        ]:
            with self.subTest(path=path):
                plan, folder = self.planned(self.sample(mode)[0])
                edit = plan
                for name in path[:-1]:
                    edit = edit[name]
                edit[path[-1]] = value
                with self.assertRaises(ChoiceError):
                    native.validate_xy(plan,folder)

    def test_plot_end_is_checked_against_stacked_sheet(self):
        op, layer, plot = MagicMock(), MagicMock(), MagicMock()
        sheet = op.find_sheet.return_value
        sheet.rows = 100002
        sheet.to_list.return_value = list(range(100002))
        op.get_lt_str.side_effect = {"stXS": native.XY+"!A", "stYS": native.XY+"!B"}.__getitem__
        layer.get_float.return_value = 201
        plot.color = (0, 0, 0)
        values = {"stB":50002.0, "stE":100002.0}
        op.lt_float.side_effect = lambda name: values.get(name,0)
        read_plot = lambda: native.read_plot(op,layer,plot,2,1)
        result = read_plot()
        self.assertEqual(result["range"],[50002,100002])
        self.assertEqual(len(result["y"]),50001)
        self.assertEqual(result["y"][-1],100001)
        for first,last in [(50002,100003), (50002,100001.5), (0,100002), (6,5)]:
            values.update(stB=first,stE=last)
            with self.assertRaises(ChoiceError):
                read_plot()

    def test_independent_excel_mapping(self):
        content = parts()
        content["xl/sharedStrings.xml"] = content["xl/sharedStrings.xml"].replace("半宽 [N]","位移乙 [mm]")
        source = self.folder/"SIMULATED_pairs.xlsx"
        source.write_bytes(workbook(content))
        q, _ = self.sample("paired")
        self.studio.load(source)
        self.studio.select_range(self.studio.session_id, **REGION)
        q.update(x=["位移 [mm]","位移乙 [mm]"],y=["力 [N]","复测 [N]"],x_quantity="位移",y_quantity="力")
        plan, folder = self.planned(q)
        native.validate_xy(plan,folder)
        self.assertEqual(read(folder/"task.json")["chart"]["traces"][1]["x"]["header_cell"],"H4")
        plan["chart_semantics"]["traces"][1]["x"]["header_cell"]="C4"
        with self.assertRaises(ChoiceError):
            native.validate_xy(plan,folder)

if __name__ == "__main__":
    unittest.main()
