"""Verify symmetric Y-error objects, worksheet values and their parent plots in Origin."""
from __future__ import annotations

import math
from .selection import require
from .source import UNIT_ALIASES

XY = "[StudioData]XYData"
GRAPH = "StudioGraph"
ERROR_PID = 231


def validate(data, chart, bindings):
    spec = data["error"]
    y_unit, h_unit = data["y"]["unit"], spec["unit"]
    require(not data.get("ys") and data["model"] == "none"
            and UNIT_ALIASES.get(y_unit, y_unit) == UNIT_ALIASES.get(h_unit, h_unit)
            and spec["kind"] == "symmetric_absolute_y_half_width" and spec["definition"].strip()
            and spec["source"].strip() and spec["column"] == chart["error_column"],
            "Expected documented, same-unit absolute Y half-widths")
    for row in data["rows"]:
        value, h = row["y"], row["h"]
        require(type(h) in (int, float) and math.isfinite(h) and h >= 0 and
                all(math.isfinite(v) for v in (value-h, value+h, row["lower"], row["upper"])),
                f"Invalid error magnitude at row {row['source_row']}")
        require(h == 0 or value-h < value < value+h,
                f"Half-width lost at worksheet precision at row {row['source_row']}")
        for actual, expected in ((row["lower"], value-h), (row["upper"], value+h)):
            require(math.isclose(actual, expected, rel_tol=1e-14,
                                 abs_tol=2*math.ulp(max(abs(value), h))), "Incorrect error endpoint")
    require(len(data["error_bindings"]) == len(bindings) == chart["series"], "Missing error object")
    for i, (item, (col, first, last)) in enumerate(zip(data["error_bindings"], bindings, strict=True), 1):
        source = [r["source_row"] for r in data["rows"][first-1:last]]
        parent = f"s{i}" if chart.get("segments") else "y1"
        require(col == 1 and item["id"] == f"e{i}" and item["parent_id"] == parent
                and item["parent_plot"] == i*2-1 and item["error_plot"] == i*2
                and [item["first"], item["last"]] == [first, last]
                and item["source_rows"] == source and [item["start"], item["end"]] == [source[0], source[-1]]
                and item["y_column"] == data["y"]["column"] and item["error_column"] == spec["column"],
                "The error column or phase binding changed")


def designate(op, sheet):
    """Set X, Y and metadata before assigning the error designation."""
    for i, role in ((0, "X"), (1, "Y"), (3, "N"), (2, "E")):
        require(sheet.obj.SetColDesignations(role, 0, i, i) is True, "Origin rejected a column designation")
    check_columns(op, sheet)


def check_columns(op, sheet):
    expected = [op.po.COLTYPE_X, op.po.COLTYPE_Y, op.po.COLTYPE_ERROR, op.po.COLTYPE_NONE]
    require(sheet.cols == 4 and [sheet.obj[i].GetType() for i in range(4)] == expected,
            "X, Y, error or source row column has the wrong Origin designation")


def slots(layer):
    plots = list(layer.plot_list())
    require(len(plots) in (2, 4, 6) and all(
        type(p.index()) is int and p.index() == i and p.obj.IsValid() is True
        for i, p in enumerate(plots)), "Missing or out-of-order native plots")
    return plots


def visibility(layer):
    result = []
    for p in slots(layer):
        value = p.obj.GetShow()
        require(type(value) in (bool, int) and value in (0, 1), "Cannot read plot visibility")
        result.append(bool(value))
    return result


def query(op, slot, option):
    ref = f"[StudioGraph]1!{slot}"
    require(op.lt_exec("stReading=-1;") and op.lt_float("stReading") == -1, "Cannot reset error query")
    require(op.lt_exec(f"range stCheck={ref}; get stCheck {option} stReading;"), "Error property query failed")
    return op.lt_float("stReading")


def child(node, name):
    value = node.firstChild
    while value is not None and value.IsValid():
        if value.GetName() == name:
            return value
        value = value.nextSibling
    raise ValueError("Missing ErrorBar2D setting " + name)


def read(op, layer, sheet):
    """Match each error object by its dataset ID, role and row range."""
    check_columns(op, sheet)
    names = [sheet.obj[i].GetDatasetName() for i in range(sheet.cols)]
    require(all(names) and len(set(names)) == len(names), "Ambiguous worksheet datasets")
    plots = slots(layer)
    require(all(visibility(layer)), "A parent or error object is hidden")
    results = []
    for i in range(0, len(plots), 2):
        main, error = plots[i:i+2]
        slot = i+2
        require(main.obj.GetDatasetName() == names[1] and error.obj.GetDatasetName() == names[2]
                and layer.get_float(f"plot{slot}.pid") == ERROR_PID, "Wrong Y-error dataset or plot type")
        first, last = query(op, slot, "-b"), query(op, slot, "-e")
        require(1 <= first <= last <= sheet.rows and first == int(first) and last == int(last),
                "Invalid error row range")
        first, last = int(first), int(last)
        theme = child(error.obj.GetTheme(), "ErrorBar2D")
        settings = {k: child(theme, k).GetIntValue() for k in ("DirectionPlus", "DirectionMinus", "EndVal")}
        skip, offset = query(op, slot-1, "-skip"), query(op, slot, "-os")
        require(query(op, slot, "-erdy") == 0, "Origin did not confirm a symmetric error plot")
        require(settings == dict(DirectionPlus=1, DirectionMinus=1, EndVal=0)
                and skip == offset == 0, f"Unsupported error settings {settings}, skip={skip}, offset={offset}")
        ys = sheet.to_list(1)[first-1:last]
        hs = sheet.to_list(2)[first-1:last]
        endpoints = [[y-h, y+h] for y, h in zip(ys, hs, strict=True)]
        results.append(dict(parent_plot=slot-1, error_plot=slot, plot_type=ERROR_PID,
                            source=XY+"!"+sheet.obj[2].GetName(), dataset=names[2],
                            unit=sheet.get_label(2, "U"), settings=settings, visible=True,
                            color="#%02X%02X%02X" % tuple(error.color),
                            skip=skip, offset=offset, range=[first,last],
                            h=hs, endpoints=endpoints, source_rows=sheet.to_list(3)[first-1:last]))
    return results


def verify_rows(data, edit=None, edited_h=None):
    rows = data["rows"]
    if edit is None and edited_h is None:
        return rows
    require(edit is not None and edited_h is not None, "Incomplete error edit")
    return [dict(rows[0], y=edit, h=edited_h, lower=edit-edited_h, upper=edit+edited_h), *rows[1:]]


def compare(observed, data, styles, edit=None, edited_h=None):
    rows = verify_rows(data, edit, edited_h)
    for current, expected, style in zip(observed, data["error_bindings"], styles, strict=True):
        a, b = expected["first"], expected["last"]
        expected_h = [r["h"] for r in rows[a-1:b]]
        endpoints = [[r["lower"], r["upper"]] for r in rows[a-1:b]]
        require(current["parent_plot"] == expected["parent_plot"] and current["error_plot"] == expected["error_plot"]
                and current["plot_type"] == ERROR_PID and current["source"] == XY+"!C"
                and current["range"] == [a,b] and current["source_rows"] == expected["source_rows"]
                and current["unit"] == data["error"]["unit"] and current["visible"] is True
                and current["h"] == expected_h and current["endpoints"] == endpoints
                and current["color"] == style["color"] and current["skip"] == current["offset"] == 0
                and current["settings"] == dict(DirectionPlus=1, DirectionMinus=1, EndVal=0),
                "The observed error values, style or parent range differ from the plan")


def prove_pairs(s, items, capture=None):
    """Exercise explicit two-object visibility on a verified, disposable copy.

    Origin may leave the child visible if only the main object is toggled.
    This proves managed switching, not manual propagation in every UI.
    """
    s.check("before-error-probe")
    op = s.op
    s.note("error-visibility", policy="managed_pair", EBSH=op.lt_float("@EBSH"))
    graph = op.find_graph(GRAPH)
    graph.activate()
    layer = graph[0]
    baseline = [True] * (2*len(items))
    records = []

    def observe(expected):
        s.check("inspect-error-visibility")
        require(visibility(layer) == expected, "Managed error state is inconsistent")
        records.append(expected)
        if capture is not None:
            capture(graph, len(records)-1)

    observe(baseline)
    for i, pair in enumerate(items):
        parent, child_slot = pair["parent_plot"], pair["error_plot"]
        require((parent, child_slot) == (2*i+1, 2*i+2), "Unverified error object order")
        for hide in (1, 0):
            s.check("toggle-error-parent")
            active = op.find_graph()
            require(active is not None and active.name == GRAPH and len(active) == 1,
                    "The active graph changed before the parent probe")
            previous = records[-1]
            require(visibility(layer) == previous, "Unexpected state before visibility test")
            for slot in (parent, child_slot):
                s.check("switch-pair-slot")
                require(op.find_graph().name == GRAPH and visibility(layer) == previous,
                        "The active pair changed")
                require(op.lt_exec(f"layer -hp {hide} {slot};"), "Cannot switch the current pair")
                current = visibility(layer)
                s.note("managed-visibility", parent=parent, slot=slot, hide=hide, observed=current)
                require(current[slot-1] == (not hide) and all(flag for n, flag in enumerate(current, 1)
                        if n not in (parent, child_slot)), "Another series changed during the error probe")
                previous = current
            expected = baseline.copy()
            expected[parent-1] = expected[child_slot-1] = not hide
            observe(expected)
    return records


def check_extent(limits, rows):
    lo, hi = limits
    require(lo < min(r["lower"] for r in rows) and max(r["upper"] for r in rows) < hi,
            "Y axis does not safely contain all error endpoints")


def ensure_extent(layer, rows):
    """Include error endpoints with a margin even when the native scale only used Y values."""
    axis = layer.axis("y")
    lo, hi, _ = axis.limits
    lower = min(row["lower"] for row in rows)
    upper = max(row["upper"] for row in rows)
    pad = max(upper-lower, hi-lo) * 0.04
    if lower - lo < pad or hi - upper < pad:
        axis.set_limits(min(lo, lower - pad), max(hi, upper + pad))
    check_extent(axis.limits[:2], rows)
