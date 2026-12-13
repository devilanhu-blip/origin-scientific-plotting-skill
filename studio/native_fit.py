"""Native unweighted Origin FitLinear on a reviewed pair of worksheet columns."""
from __future__ import annotations

import math

from .selection import require

XY = "[StudioData]XYData"
REPORT = "[StudioData]FitLinear1"
CURVE = "[StudioData]FitLinearCurve1"
SAMPLES = 501


def create(s, sheet):
    """All LabTalk code is fixed. User strings never enter a command."""
    s.check("fit-input")
    op = s.op
    sheet.activate()
    require(op.lt_exec(
        "page.xlcolname=0; tree stGUI; xop execute:=init classname:=FitLinear iotrgui:=stGUI;"
    ), "Cannot initialize FitLinear")
    settings = [
        "InputData.Range1.X$=col(A)", "InputData.Range1.Y$=col(B)", "AutoUpdate=2",
        "Fit.FixIntercept=0", "Fit.FixSlope=0", "Fit.ApparentFit=0", "Fit.XWeight=0", "Fit.YWeight=0",
        "Quantities.Statistics.RSqCOD=1", "Quantities.Statistics.RMSESD=1",
        "ResAnalysis.Regular=1", "Graph1.DoPlot=1", "Graph1.PlotFit=1",
        "Graph1.ReportCurvePlots=0", "Graph1.ShowInfoLabel=0", "Graph1.XDataType.N=501",
        "Graph1.XDataType.Range=0", "Graph1.XDataType.RangeMargin=0",
        "Graph1.ConfBands=0", "Graph1.PredBands=0",
        *(f"Residuals.Graph{n}=0" for n in range(2, 8)),
    ]
    params = "".join("stGUI.GUI." + item + ";" for item in settings)
    require(op.lt_exec(params + "xop execute:=run iotrgui:=stGUI otrresult:=stOut;"), "FitLinear failed")
    result = op.lt_tree_to_dict("stOut")
    require(result and "Parameters" in result, "The native model did not converge")
    s.check("fit-report")
    require(op.lt_exec("xop execute:=report iotrgui:=stGUI;"), "Cannot create native fit report")
    require(op.lt_exec("xop execute:=cleanup;"), "Cannot finalize the native analysis")
    return s.accept_fit()


def operation(s):
    s.check("read-fit")
    op = s.op
    require(op.lt_exec("op_change ir:=[StudioData]FitLinear1! tr:=stSaved;"),
            "The native fit operation is not available")
    saved = op.lt_tree_to_dict("stSaved")
    require(saved and saved["Operation"]["UID"] > 0, "Invalid native operation identifier")
    return saved


def validate_source(data, chart, headers, reader):
    """Rebuild the reviewed row set from the unchanged mixed table."""
    filtered = "standards" in data
    fit = data["standards"] if filtered else data["calibration"]
    require(chart["kind"] == "scatter" and not chart.get("segments")
            and "ys" not in data and not data.get("error_bindings")
            and fit["n"] == len(data["rows"]), "Invalid standards or chart geometry")
    if filtered:
        require(data["model"] == "none" and "calibration" not in data and fit["n"] >= 2
                and not fit.get("all_standards") and fit["standard_value"].strip(),
                "A standards preview needs an explicit role value and no fit")
    else:
        require(fit["weights"] == "none" and fit["fixed_intercept"] is False and fit["reason"].strip()
                and fit["n"] >= 3 and fit["r_squared"] is not None,
                "Expected one unweighted standard curve with a free intercept")
    col = None if fit.get("all_standards") else headers.index(fit["role_column"])
    included, excluded = [], []
    for src in data["source_rows"]:
        line = reader.line_num + 1
        cells = next(reader)
        role = cells[col] if col is not None else None
        selected = role == fit["standard_value"] if col is not None else True
        require(line == src["source_row"] and cells == src["cells"] and src["included"] is selected
                and (col is None or src["role"] == role), "The role or inclusion of a row changed")
        if selected:
            included.append((line, cells))
        else:
            require(src.get("exclusion_reason"), "Missing exclusion record")
            excluded.append(line)
    require([n for n, _ in included] == chart["standard_rows"] == fit["standard_rows"]
            == [r["source_row"] for r in data["rows"]]
            and excluded == [r["source_row"] for r in fit["excluded_rows"]]
            and len(data["source_rows"]) == data["row_count"], "Different standard set")
    return iter(included)


def observe(s):
    saved = operation(s)
    gui, result = saved["GUI"], saved["Calculation"]
    fit, inputs = gui["Fit"], gui["InputData"]["Range1"]
    stats, parameters = result["RegStats"]["C1"], result["Parameters"]
    curve = s.op.find_sheet("w", CURVE)
    require(curve is not None and s.op.find_sheet("w", REPORT) is not None,
            "FitLinear sheets were not preserved")
    return dict(engine="Origin FitLinear", report=REPORT, curve=CURVE,
                uid=saved["Operation"]["UID"], update=saved["Operation"]["AutoUpdate"],
                settings={k: fit[k] for k in ("YWeight", "XWeight", "FixIntercept", "FixSlope", "ApparentFit")},
                sources=[inputs[k].split('"', 1)[0] for k in ("X", "Y", "ED")],
                n=stats["N"], dof=stats["DOF"], r_squared=stats["RSqCOD"],
                slope=parameters["Slope"]["Value"], intercept=parameters["Intercept"]["Value"],
                curve_x=curve.to_list(0), curve_y=curve.to_list(1),
                residual_x=curve.to_list(2), residuals=curve.to_list(3))


def recompute(xs, ys):
    """Centered sums over the actual rows, also used after an edit to the copy."""
    n = len(xs)
    mx, my = math.fsum(xs) / n, math.fsum(ys) / n
    xx = math.fsum((x - mx)**2 for x in xs)
    yy = math.fsum((y - my)**2 for y in ys)
    require(xx > 0 and yy > 0, "A standard curve needs varying X and Y")
    slope = math.fsum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / xx
    intercept = my - slope * mx
    differences = [y - (slope * x + intercept) for x, y in zip(xs, ys, strict=True)]
    r2 = 1.0 - math.fsum(r*r for r in differences) / yy
    require(all(math.isfinite(v) for v in (intercept, slope, r2, *differences)), "Unstable linear fit")
    return dict(intercept=intercept, slope=slope, r_squared=r2, residuals=differences)


def compare(fit, line, data, style, edit=None, *, observed=None, changed_inputs=False):
    """Verify native report settings, saved results, line data and every residual."""
    rows = data["rows"]
    if "arrhenius" in data:
        require(observed is not None, "Missing linked worksheet values")
        xs, ys, plan = observed["x"], observed["y"], data["arrhenius"]
    else:
        xs, ys = [r["x"] for r in rows], [r["y"] for r in rows]
        plan = data["calibration"]
    if edit is not None and observed is None:
        ys[0] = edit
    require(fit["uid"] > 0 and fit["update"] == 2 and fit["engine"] == "Origin FitLinear"
            and fit["report"] == REPORT and fit["curve"] == CURVE
            and fit["sources"] == [XY + "!A", XY + "!B", ""]
            and fit["settings"] == dict(YWeight=0, XWeight=0, FixIntercept=0, FixSlope=0, ApparentFit=0)
            and fit["n"] == len(rows) and fit["dof"] == len(rows) - 2, "Different fit settings or input rows")
    require(line["plot_type"] == 200 and line["range"] == [1, SAMPLES] and line["connect"] == 1
            and line["sources"] == [CURVE + "!A", CURVE + "!B"] and line["point_color"] == style["color"]
            and line["line"] == 1 and style["line"] == "solid"
            and math.isclose(line["line_width"], style["line_width"], rel_tol=1e-6), "Wrong native fit line")
    recalc = recompute(xs, ys)
    scale = max(map(abs, ys))
    lo, hi = min(xs), max(xs)

    def check(a, b, absolute, message):
        require(math.isfinite(a) and math.isfinite(b)
                and math.isclose(a, b, rel_tol=1e-8, abs_tol=absolute), message)

    for result in ([fit] if edit is not None or changed_inputs else [fit, plan]):
        check(result["slope"], recalc["slope"], 1e-10 * scale / (hi-lo), "Slope mismatch")
        check(result["intercept"], recalc["intercept"], 1e-10 * scale, "Intercept mismatch")
        check(result["r_squared"], recalc["r_squared"], 1e-9, "R² mismatch")
        for actual, target in zip(result["residuals"], recalc["residuals"], strict=True):
            check(actual, target, 1e-9 * scale, "Observed minus fitted residual mismatch")
    require(fit["residual_x"] == xs, "Residual X values are not in standard row order")
    require(len(fit["curve_x"]) == SAMPLES and line["y"] == fit["curve_y"]
            and all(math.isclose(a,b,rel_tol=1e-12 if observed else 0.0)
                    for a,b in zip(plan["x_range"], (lo,hi), strict=True)), "Incomplete fit line")
    for i, (x, y) in enumerate(zip(fit["curve_x"], fit["curve_y"], strict=True)):
        check(x, lo + (hi-lo) * i / (SAMPLES - 1), (hi-lo)*1e-10, "Curve exceeds the calibrated range")
        check(y, recalc["intercept"] + recalc["slope"] * x, 1e-9 * scale, "Curve does not follow the fit")
    for n, x, y in line["plot_trace"]:
        require(x == fit["curve_x"][n-1] and y == fit["curve_y"][n-1], "Detached calibration line")
    return recalc


def recalculate_copy(s):
    """Force an explicit run. A changed cell alone need not refresh the report immediately."""
    previous = operation(s)["Operation"]["UID"]
    require(s.op.lt_exec("op_change ir:=[StudioData]FitLinear1! tr:=stSaved op:=run;doc -uw;"),
            "Cannot recalculate the edited fit")
    require(operation(s)["Operation"]["UID"] == previous, "Recalculation replaced the operation")


def probe_parameter(s, uid):
    """Temporarily fix the intercept in memory, only in the disposable edited project."""
    saved = operation(s)
    require(saved["Operation"]["UID"] == uid and saved["GUI"]["Fit"]["FixIntercept"] == 0,
            "Unexpected fit before edit check")
    require(s.op.lt_exec("stSaved.GUI.Fit.FixIntercept=1;stSaved.GUI.Fit.FixInterceptAt=0;"
                         "op_change ir:=[StudioData]FitLinear1! tr:=stSaved op:=run;doc -uw;"),
            "Cannot change the native analysis settings on the verification copy")
    changed = operation(s)
    require(changed["Operation"]["UID"] == uid and changed["GUI"]["Fit"]["FixIntercept"] == 1
            and changed["Calculation"]["Parameters"]["Intercept"]["Value"] == 0, "Fit setting did not change")
    return dict(uid=uid, verification_copy_only=True, fixed_intercept=1, temporary_intercept=0,
                temporary_slope=changed["Calculation"]["Parameters"]["Slope"]["Value"])


def summary(data, fit, edit_check):
    plan = data["calibration"]
    return dict(model="y = intercept + slope * x", method=plan["reason"], source_sha256=data["sha256"],
                standard_rows=plan["standard_rows"], excluded_rows=plan["excluded_rows"],
                slope_unit=plan["slope_unit"], intercept_unit=plan["intercept_unit"], x_range=plan["x_range"],
                independent=recompute([r["x"] for r in data["rows"]], [r["y"] for r in data["rows"]]),
                parameter_probe=edit_check, native=fit, observations=[
                    dict(source_row=r["source_row"], x=r["x"], y=r["y"], fitted=r["y"] - residual,
                         residual=residual) for r, residual in zip(data["rows"], fit["residuals"], strict=True)
                ])
