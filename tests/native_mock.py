"""No COM activation. Test the public native worker at both trust boundaries."""
from __future__ import annotations

from contextlib import nullcontext
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio import guard, native, selection


class FakeHost:
    """Owns a fake server only. No native runtime or registry access."""

    def __init__(self):
        self.program = Path(sys.executable)
        self.exits = 0
        self.alive = False
        self.pid = 110
        self.competing = False
        self.project = "UNTITLED"
        self.proxy = SimpleNamespace(thisown=False, Exit=self.exit)
        self.op = SimpleNamespace(
            po=SimpleNamespace(_app=None, GetPages=lambda: []),
            path=lambda kind: str(self.program.parent) if kind == "e" else "",
            get_lt_str=lambda _: self.project,
            pages=lambda _: [],
            lt_float=lambda _: 10.350243,
        )

    def prepare(self):
        pass

    def activate(self):
        self.alive = True
        return self.proxy

    def server_pid(self, raw):
        return self.pid

    def bind(self, raw):
        self.op.po._app = raw
        return self.op

    def unbind(self):
        self.op.po._app = None

    def exit(self, release):
        self.exits += 1
        self.alive = False

    def clock(self):
        return 9

    def snapshot(self):
        row = dict(pid=110, creation_filetime=10, executable_path=str(self.program))
        if self.competing:
            return [row, dict(row, pid=111)]
        return [row] if self.alive else []

    def pin(self, row, verify):
        verify(row)
        return 3

    def exited(self, handle, timeout):
        return not self.alive

    def release(self, handle):
        pass


class NativeContract(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="SIMULATED-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.host = FakeHost()
        self.session = guard.GuardedSession(self.root, table=self.host, host=self.host, enabled=True)

    def test_exit_exactly_once(self):
        with self.session as session:
            session.check("test")
        self.session.close()
        self.assertEqual(self.host.exits, 1)

    def test_native_versions_match_the_diagnostic(self):
        from studio.diagnostics import TESTED_PACKAGES
        tested = {k:v for k,v in TESTED_PACKAGES.items() if k != "pypdf"}
        with patch.object(guard, "version", side_effect=tested.__getitem__):
            guard.check_native_versions()
            for name in tuple(tested):
                with self.subTest(package=name), patch.dict(tested, {name:"0.0.1"}):
                    with self.assertRaisesRegex(RuntimeError, name):
                        guard.check_native_versions()
        self.assertEqual(self.host.exits, 0)

    def test_existing_project_untouched(self):
        self.host.alive = True
        with self.assertRaises(RuntimeError):
            self.session.__enter__()
        self.assertEqual(self.host.exits, 0)
        self.assertFalse(any(e["event"] == "activate" for e in self.session.events))

    def test_wrong_proxy_is_never_closed(self):
        self.host.pid = 111
        with self.assertRaises(RuntimeError):
            self.session.__enter__()
        self.assertEqual(self.host.exits, 0)

    def test_transient_identity_failure_stays_revoked(self):
        with self.assertRaises(RuntimeError):
            with self.session as session:
                self.host.competing = True
                with self.assertRaises(RuntimeError):
                    session.check("before-mutation")
                self.host.competing = False
                session.check("retry")
        self.assertEqual(self.host.exits, 0)

    def test_wrong_project_not_closed(self):
        with self.assertRaises(RuntimeError):
            with self.session:
                self.host.project = "SomeOtherProject"
        self.assertEqual(self.host.exits, 0)

    def test_source_reconciliation_precedes_activation(self):
        s = selection.Studio(selection.DEMO, runs=self.root)
        h = s.source["headers"]
        offer = s.offer(s.session_id, dict(x=h[1], y=h[2], data_kind="SIMULATED"))
        out = s.confirm(offer["token"], offer["plan_id"], "plan")
        plan = json.loads((out / "plan.json").read_text(encoding="utf8"))
        plan["data_analysis"]["rows"][0]["x"] += 1
        with self.assertRaises(ValueError):
            native.validate_xy(plan, out)

    def test_replacement_during_close_never_reaches_delivery(self):
        # The placeholders below are temporary bytes, never Origin artifacts.
        for name in ("project.opju", "graph.png", "graph.pdf"):
            with self.subTest(name=name):
                s = selection.Studio(selection.DEMO, runs=self.root, allow_native=True)
                h = s.source["headers"]
                offer = s.offer(s.session_id, dict(x=h[1], y=h[2], data_kind="SIMULATED"))
                out = s.confirm(offer["token"], offer["plan_id"], "native")
                receipt = selection.file_hash(out / "confirmation.json")

                class Worker:
                    used = False
                    cleanup = dict(api_close="passed", exit_attempts=1)
                    op = SimpleNamespace(lt_float=lambda _: 10.350243)

                    def __enter__(self):
                        return self

                    def __exit__(self, *_):
                        (out / name).write_bytes(b"changed")

                def fake_exercise(session, folder, plan):
                    generated = {}
                    for path in ("project.opju", "graph.png", "graph.pdf"):
                        (folder / path).write_bytes(b"SIMULATED")
                        generated[path] = selection.file_hash(folder / path)
                    return dict(generated_sha256=generated, project_sha256=generated["project.opju"])

                with patch.object(selection, "RUNS", self.root), patch.object(
                    guard, "single_worker", nullcontext
                ), patch.object(native, "checked_session", return_value=Worker()), patch.object(
                    native, "exercise", fake_exercise
                ):
                    with self.assertRaisesRegex(ValueError, "文件变化"):
                        native.run(out, receipt)
                self.assertFalse((out / "delivery").exists())
                self.assertEqual(json.loads((out / "evidence.json").read_text("utf8"))["status"], "failed")


class SharedXContract(unittest.TestCase):
    """Exercise the same multi-series reconciliation used before COM activation."""
    def setUp(self):
        tmp = TemporaryDirectory(prefix="SIMULATED_multi_")
        self.addCleanup(tmp.cleanup)
        s = selection.Studio(
            ROOT / "examples/SIMULATED_sensor_channels.csv", runs=Path(tmp.name)
        )
        headers = s.source["headers"]
        choice = dict(
            x=headers[1], y=[headers[4], headers[2], headers[3]],
            labels=["C","A","B"], y_quantity="电压", data_kind="SIMULATED",
            preset="mono", formats=["png","pdf"],
        )
        offer = s.offer(s.session_id, choice)
        self.out = s.confirm(offer["token"], offer["plan_id"], "plan")
        self.plan = json.loads((self.out / "plan.json").read_text("utf8"))

    def test_validate_selected_order(self):
        native.validate_xy(self.plan, self.out)
        task = json.loads((self.out / "task.json").read_text("utf8"))
        self.assertEqual([c["source_column"] for c in task["columns"]], [2,5,3,4])
        self.assertEqual(task["y"], ["y1","y2","y3"])

    def test_block_replaced_last_series(self):
        self.plan["data_analysis"]["rows"][1]["ys"][2] = 12345.0
        with self.assertRaises(ValueError):
            native.validate_xy(self.plan, self.out)

    def test_block_reordered_legend(self):
        self.plan["chart_semantics"]["legend"].reverse()
        with self.assertRaises(ValueError):
            native.validate_xy(self.plan, self.out)

    def test_compare_each_plot_and_edited_column(self):
        from copy import deepcopy

        d = self.plan["data_analysis"]
        xs, *ys = native.table_vectors(d)
        plots = []
        for i, y in enumerate(ys):
            plots.append(dict(
                sources=["[StudioData]XYData!A", "[StudioData]XYData!"+"BCD"[i]],
                range=[1,12], plot_type=201, point_color="#000000", point_size=5,
                shape=[2,1,3][i], fill=[0,1,0][i], y=y,
                plot_trace=[[row,xx,yy] for row,(xx,yy) in enumerate(zip(xs,y),1)],
            ))
        obj = dict(
            x=xs,plots=plots,labels=["时间","C","A","B"],source_rows=list(range(2,14)),
            units=["s","mV","mV","mV"],title="电压与时间的关系（模拟数据）",
            titles=["时间 / s","电压 / mV"],legend="\\l(1) C\n\\l(2) A\n\\l(3) B",
        )
        native.compare(obj,self.plan)
        for field,bad in (("shape",1),("fill",1),("point_color","#FF0000"),
                          ("sources",["[StudioData]XYData!A","[StudioData]XYData!C"]),
                          ("range",[1,11]),("plot_type",202)):
            with self.subTest(field=field):
                changed=deepcopy(obj)
                changed["plots"][2][field]=bad
                with self.assertRaises(ValueError):
                    native.compare(changed,self.plan)
        obj["titles"][0]="Studio edit check"
        plots[0]["y"][0]=0.0
        plots[0]["plot_trace"][0][-1]=0.0
        native.compare(obj,self.plan,0.0)
        plots[1]["y"][0]=9.0
        with self.assertRaises(ValueError):
            native.compare(obj,self.plan,0.0)


class StandardCurveContract(unittest.TestCase):
    """Synthetic values exercise the native readback checks without starting Origin."""
    def test_unapproved_role_and_source_changes(self):
        from copy import deepcopy
        from studio import web
        with TemporaryDirectory() as tmp:
            app = web.App(selection.Studio(runs=Path(tmp)))
            state = app.dispatch("calibration", {})
            self.assertTrue(state["calibration_demo"])
            request = dict(x="浓度 [mg/L]", y="吸光度 [1]", data_kind="SIMULATED", fit="calibration",
                           role_column="角色", standard_value="标准", fit_reason="模拟方法指明线性范围")
            offer = app.dispatch("offer", dict(session=state["session"], choice=request))
            out = app.studio.confirm(offer["token"], offer["plan_id"], "plan")
            plan = json.loads((out / "plan.json").read_text(encoding="utf8"))
            rows = [3, 4, 6, 8, 9, 10, 11]
            self.assertEqual(offer["calibration"]["standard_rows"], rows)
            self.assertIn("calibration.json", native.generated_names(plan))
            native.validate_xy(plan, out)
            for i, update in [(0, {"included": True}), (1, {"role": "质控"}),
                              (5, {"cells": ["U1", "未知样", "0", "0.296"]})]:
                data = deepcopy(plan["data_analysis"])
                data["source_rows"][i].update(update)
                with (out / "input_snapshot.csv").open(encoding="utf-8-sig", newline="") as f:
                    import csv
                    reader = csv.reader(f)
                    headers = next(reader)
                    with self.assertRaises(ValueError):
                        native.native_fit.validate_source(data, plan["chart_semantics"], headers, reader)

    def test_compare_independent_operation_and_line(self):
        from copy import deepcopy
        from studio import native_fit as fit
        x, y = [0, 2, 1, 3], [0.02, 0.39, 0.23, 0.62]
        calc = dict(slope=0.196, intercept=0.021, r_squared=9604/9645,
                    residuals=[-0.001, -0.023, 0.013, 0.011])
        data = dict(rows=[dict(x=a, y=b) for a, b in zip(x, y)], calibration=dict(x_range=[0, 3], **calc))
        fx = [i * 3 / 500 for i in range(501)]
        fy = [0.021 + 0.196 * v for v in fx]
        result = dict(engine="Origin FitLinear", uid=101, update=2, report=fit.REPORT, curve=fit.CURVE,
                      sources=[fit.XY+"!A", fit.XY+"!B", ""], curve_x=fx, curve_y=fy, n=4, dof=2,
                      settings=dict(YWeight=0, XWeight=0, FixIntercept=0, FixSlope=0, ApparentFit=0),
                      residual_x=x, **calc)
        line = dict(plot_type=200, range=[1, 501], connect=1, sources=[fit.CURVE+"!A", fit.CURVE+"!B"],
                    point_color="#0072B2", line=1, line_width=1.5, y=fy, plot_trace=[[1, fx[0], fy[0]]])
        style = dict(color=line["point_color"], line="solid", line_width=1.5)
        fit.compare(result, line, data, style)
        for part in [dict(uid=0), dict(n=6), dict(dof=3), dict(slope=0.192), dict(r_squared=1),
                     dict(residuals=[0]*4), dict(residual_x=sorted(x)), dict(sources=line["sources"]),
                     dict(settings=dict(result["settings"], YWeight=1)), dict(curve_x=fx[:-1]+[3.01])]:
            with self.subTest(case=next(iter(part))), self.assertRaises(ValueError):
                fit.compare({**deepcopy(result), **part}, line, data, style)
        for part in [dict(plot_type=201), dict(range=[2, 501]), dict(sources=result["sources"][:2]),
                     dict(y=fy[:-1]), dict(plot_trace=[[1, 0, 0]])]:
            with self.subTest(case=next(iter(part))), self.assertRaises(ValueError):
                fit.compare(result, {**line, **part}, data, style)


class PairedErrorContract(unittest.TestCase):
    def setUp(self):
        from studio import web
        ctx = TemporaryDirectory(prefix="SIMULATED_widths_")
        self.addCleanup(ctx.cleanup)
        app = web.App(selection.Studio(runs=Path(ctx.name)))
        state = app.dispatch("widths", {})
        self.assertTrue(state["widths_demo"])
        choice = dict(x="温度 [K]", y="电压 [mV]", data_kind="SIMULATED", error_column="半宽 [mV]",
                      error_source="模拟仪器逐条记录的电压绝对半宽列", error_definition="与电压同单位的对称绝对半宽",
                      segments=[dict(start=2, end=6, label="升温"), dict(start=7, end=11, label="降温")])
        offer = app.dispatch("offer", dict(session=state["session"], choice=choice))
        self.assertEqual(offer["rows"][0], [2, 290, 1.05, 0.04, 1.01, 1.09])
        self.folder = app.studio.confirm(offer["token"], offer["plan_id"], "plan")
        self.plan = json.loads((self.folder/"plan.json").read_text("utf8"))
        self.data = self.plan["data_analysis"]
        self.styles = native.series_styles(self.plan)

    def test_source_and_slots(self):
        native.validate_xy(self.plan, self.folder)
        self.assertEqual([entry["plot"] for entry in native.display_legend(self.plan)], [1, 3])
        self.assertEqual(native.legend_text(native.display_legend(self.plan)), "\\l(1) 升温\n\\l(3) 降温")
        validate = native.native_errors.validate
        with patch.dict(self.data["error"], unit="℃"), patch.dict(self.data["y"], unit="°C"):
            validate(self.data, self.plan["chart_semantics"], native.bindings(self.plan))
        with patch.dict(self.data, error_bindings=[]), self.assertRaises(ValueError):
            validate(self.data, self.plan["chart_semantics"], native.bindings(self.plan))
        actions = [(self.data["error_bindings"][1], "parent_plot", 2),
                   (self.data["error_bindings"][0], "error_plot", 4),
                   (self.data["rows"][1], "upper", 2.0), (self.data["rows"][1], "h", -0.03),
                   (self.data["error"], "unit", "V")]
        for obj, field, invalid in actions:
            with self.subTest(field=field), patch.dict(obj, {field:invalid}), self.assertRaises(ValueError):
                validate(self.data, self.plan["chart_semantics"], native.bindings(self.plan))

    def test_error_readback_and_modified_copy(self):
        errors = native.native_errors
        observed = []
        for pair, style in zip(self.data["error_bindings"], self.styles, strict=True):
            rows = self.data["rows"][pair["first"]-1:pair["last"]]
            observed.append(dict(**pair, range=[pair["first"], pair["last"]], unit="mV", plot_type=231,
                                 source="[StudioData]XYData!C", h=[r["h"] for r in rows],
                                 endpoints=[[r["lower"], r["upper"]] for r in rows], color=style["color"],
                                 visible=True, skip=0, offset=0, settings=dict(DirectionPlus=1, DirectionMinus=1, EndVal=0)))
        errors.compare(observed, self.data, self.styles)
        for key, value in dict(h=[0]*5, endpoints=[], visible=False, color="#FFFFFF", skip=1, offset=1,
                               settings={}, source="[StudioData]XYData!B", range=[5, 10], error_plot=2).items():
            with self.subTest(key=key), patch.dict(observed[1], {key:value}), self.assertRaises(ValueError):
                errors.compare(observed, self.data, self.styles)
        with self.assertRaises(ValueError):
            errors.compare(observed, self.data, self.styles, 0.0, 0.125)
        observed[0]["h"][0] = 0.125
        observed[0]["endpoints"][0] = [-0.125, 0.125]
        errors.compare(observed, self.data, self.styles, 0.0, 0.125)
        with self.assertRaises(ValueError):
            errors.check_extent([0, 2], errors.verify_rows(self.data, 0.0, 0.125))

    def test_managed_visibility_is_not_automatic_propagation(self):
        errors = native.native_errors
        class Page(list):
            name = "StudioGraph"
            def activate(self):
                pass
        flags = [True]*4
        page = Page([object()])
        def toggle(cmd):
            a, b = cmd.rstrip(";").split()[-2:]
            flags[int(b)-1] = a == "0"
            return True
        op = SimpleNamespace(find_graph=lambda *_:page, lt_exec=toggle, lt_float=lambda *_:1)
        session = SimpleNamespace(op=op, check=lambda *_:None, note=lambda *a, **k:None)
        with patch.object(errors, "visibility", side_effect=lambda *_:flags.copy()):
            states = errors.prove_pairs(session, self.data["error_bindings"])
            self.assertEqual(states, [[1]*4, [0,0,1,1], [1]*4, [1,1,0,0], [1]*4])
            def wrong_target(cmd):
                flags[3] = False
                return toggle(cmd)
            op.lt_exec = wrong_target
            with self.assertRaises(ValueError):
                errors.prove_pairs(session, self.data["error_bindings"])


class WorkbookContract(unittest.TestCase):
    """Read the real workbook bytes independently of the saved row table."""
    def setUp(self):
        from studio import web
        tmp = TemporaryDirectory(prefix="SIMULATED_xlsx_")
        self.addCleanup(tmp.cleanup)
        self.app = web.App(selection.Studio(runs=Path(tmp.name)))

    def make_plan(self):
        state = self.app.dispatch("workbook", {})
        area = self.app.dispatch("range", dict(session=state["session"], sheet="升降温", cell_range="C4:F14"))
        choice = dict(data_kind="SIMULATED", x="温度 [K]", y="电压 [mV]", error_column="半宽 [mV]",
                      error_source="模拟仪器记录", error_definition="电压的对称绝对半宽")
        offer = self.app.dispatch("offer", dict(session=area["session"], choice=choice))
        out = self.app.studio.confirm(offer["token"], offer["plan_id"], "plan")
        return out, json.loads((out/"plan.json").read_text("utf8"))

    def test_native_sheet_reconciliation(self):
        out, plan = self.make_plan()
        native.validate_xy(plan, out)
        task = json.loads((out/"task.json").read_text("utf8"))
        self.assertEqual(task["sheet"], "升降温")
        self.assertEqual(task["cell_range"], "C4:F14")
        self.assertEqual([c["header_cell"] for c in task["columns"]], ["D4", "E4", "F4"])

    def test_workbook_refuses_altered_cell_or_snapshot(self):
        for case in ("sheet", "range", "cell", "rows", "bytes"):
            out, plan = self.make_plan()
            data = plan["data_analysis"]
            if case == "sheet":
                data["sheet"] = "标准曲线"
            if case == "range":
                data["cell_range"] = "C4:F13"
            if case == "cell":
                data["rows"][0]["cell_refs"][2] = "F5"
            if case == "rows":
                f = out/"rows.csv"
                f.write_bytes(f.read_bytes().replace(b"0.04", b"0.4"))
            if case == "bytes":
                f = out/"input_snapshot.xlsx"
                f.write_bytes(f.read_bytes()+b"SIMULATED")
            with self.subTest(case=case), self.assertRaises(ValueError):
                native.validate_xy(plan, out)


class OutputSizeContract(unittest.TestCase):
    def test_measured_page_gate(self):
        from studio import page_layout
        raw = dict(width_mm=255, height_mm=180, vector_ops={"l":154,"S":34}, glyph_count=82)
        scaled = dict(raw, width_mm=85.01, height_mm=60, min_font_pt=7.25,
                      text_margins_pt={"left":3.1,"top":6.0,"right":2.0,"bottom":7.0})
        self.assertAlmostEqual(page_layout.verify_dimensions(raw, scaled), 1/3)
        cases = [dict(min_font_pt=6.99),dict(width_mm=85.15),dict(height_mm=61),
                 dict(text_margins_pt={"left": -1}),dict(glyph_count=81),dict(vector_ops={})]
        for case in cases:
            with self.subTest(change=case), self.assertRaises(ValueError):
                page_layout.verify_dimensions(raw, {**scaled, **case})

    def test_require_layout_inputs_before_native_work(self):
        from studio import page_layout
        expected = dict(page="85mm",formats=["pdf"],layout=page_layout.PROFILE)
        with patch.object(page_layout, "dependency_issue", return_value=""):
            page_layout.check_request(expected)
            for values in (dict(layout={}), dict(page="90mm"), dict(formats=["png"]),dict(page="origin_default")):
                with self.subTest(change=values), self.assertRaises(ValueError):
                    page_layout.check_request({**expected, **values})
        with patch.object(page_layout, "dependency_issue", return_value="missing pypdf"):
            page_layout.check_request(dict(page="origin_default", formats=["png"]))
            with self.assertRaisesRegex(ValueError, "missing pypdf"):
                page_layout.check_request(expected)


if __name__ == "__main__":
    unittest.main()
