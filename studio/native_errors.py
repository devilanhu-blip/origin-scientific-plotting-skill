"""Verify symmetric Y-error objects, worksheet values and their parent plots in Origin."""
from __future__ import annotations

import math
from .selection import require
from .source import unit_key

XY = "[StudioData]XYData"
GRAPH = "StudioGraph"
ERROR_PID = 231


def validate(data, chart, bindings):
    if "errors" in data:
        _validate_dual(data,chart,bindings)
        return
    spec = data["error"]
    y_unit, h_unit = data["y"]["unit"], spec["unit"]
    require(not data.get("ys") and data["model"] == "none"
            and unit_key(y_unit) == unit_key(h_unit)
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


def series_rows(data,index):
    if "errors" not in data:
        return data["rows"]
    return [
        dict(source_row=r["source_row"],x=r["x"],y=r["ys"][index],h=r["hs"][index],
             lower=r["lowers"][index],upper=r["uppers"][index])
        for r in data["rows"]
    ]


def _validate_dual(data,chart,bindings):
    require(len(data["ys"])==len(data["errors"])==len(bindings)==chart["series"]==2
            and len(data["error_bindings"])==2 and not chart.get("segments") and not chart.get("traces")
            and "error" not in data and data["model"]=="none", "Invalid paired half-width request")
    used = [data["x"]["column"],*[y["column"] for y in data["ys"]]]
    require(chart["error_columns"] == [e["column"] for e in data["errors"]]
            and len(set(used+chart["error_columns"])) == 5, "Reused data or error column")
    for j,(axis,spec,binding) in enumerate(zip(data["ys"],data["errors"],data["error_bindings"],strict=True)):
        rows=series_rows(data,j)
        require(axis["unit"] and unit_key(axis["unit"])==unit_key(data["y"]["unit"])==unit_key(spec["unit"])
                and spec["kind"]=="symmetric_absolute_y_half_width"
                and spec["source"].strip() and spec["definition"].strip(), "Missing half-width meaning or unit")
        require(bindings[j]==(2*j+1,1,len(rows)) and binding["id"]==f"e{j+1}"
                and binding["parent_id"]==f"y{j+1}" and binding["parent_plot"]==2*j+1
                and binding["error_plot"]==2*j+2 and binding["y_column"]==axis["column"]
                and binding["error_column"]==spec["column"]
                and [binding["first"],binding["last"]]==[1,len(rows)]
                and [binding["start"],binding["end"]]==[rows[0]["source_row"],rows[-1]["source_row"]]
                and binding["source_rows"]==[r["source_row"] for r in rows], "Paired error association changed")
        for r in rows:
            y,h=r["y"],r["h"]
            require(type(h) in (float,int) and h>=0 and all(math.isfinite(v) for v in (h,y,y-h,y+h))
                    and (not h or y-h<y<y+h) and r["lower"]==y-h and r["upper"]==y+h,
                    "Incorrect paired half-width or endpoint")


def designate(op, sheet, dual=False):
    """Set X, Y and metadata before assigning the error designation."""
    columns = ((0,"X"),(1,"Y"),(3,"Y"),(5,"N"),(2,"E"),(4,"E")) if dual else (
        (0,"X"),(1,"Y"),(3,"N"),(2,"E"))
    for i, role in columns:
        require(sheet.obj.SetColDesignations(role, 0, i, i) is True, "Origin rejected a column designation")
    check_columns(op, sheet, dual)


def check_columns(op, sheet, dual=False):
    expected = [op.po.COLTYPE_X]+[op.po.COLTYPE_Y,op.po.COLTYPE_ERROR]*(2 if dual else 1)+[op.po.COLTYPE_NONE]
    require(sheet.cols == len(expected) and [sheet.obj[i].GetType() for i in range(sheet.cols)] == expected,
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


def read(op, layer, sheet, dual=False, *, statistics=False):
    """Match each error object by its dataset ID, role and row range."""
    if statistics:
        require(not dual and sheet.cols>=9 and
                [sheet.obj[i].GetType() for i in range(sheet.cols)]==
                [op.po.COLTYPE_X,op.po.COLTYPE_Y,op.po.COLTYPE_ERROR]+[op.po.COLTYPE_NONE]*(sheet.cols-3),
                "统计工作表的均值和误差列未绑定")
    else:
        check_columns(op, sheet, dual)
    names = [sheet.obj[i].GetDatasetName() for i in range(sheet.cols)]
    require(all(names) and len(set(names)) == len(names), "Ambiguous worksheet datasets")
    plots = slots(layer)
    require(all(visibility(layer)), "A parent or error object is hidden")
    results = []
    for i in range(0, len(plots), 2):
        main, error = plots[i:i+2]
        slot = i+2
        col = i+1 if dual else 1
        require(main.obj.GetDatasetName() == names[col] and error.obj.GetDatasetName() == names[col+1]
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
        ys = sheet.to_list(col)[first-1:last]
        hs = sheet.to_list(col+1)[first-1:last]
        endpoints = [[y-h, y+h] for y, h in zip(ys, hs, strict=True)]
        results.append(dict(parent_plot=slot-1, error_plot=slot, plot_type=ERROR_PID,
                            source=XY+"!"+sheet.obj[col+1].GetName(), dataset=names[col+1],
                            unit=sheet.get_label(col+1, "U"), settings=settings, visible=True,
                            color="#%02X%02X%02X" % tuple(error.color),
                            skip=skip, offset=offset, range=[first,last],
                            h=hs, endpoints=endpoints, source_rows=sheet.to_list(sheet.cols-1)[first-1:last]))
    return results


def verify_rows(data, edit=None, edited_h=None):
    rows = (series_rows(data,0)+series_rows(data,1)) if "errors" in data else data["rows"]
    if edit is None and edited_h is None:
        return rows
    if edit is None and edited_h is not None and "errors" in data:
        edit=rows[0]["y"]
    require(edit is not None and edited_h is not None, "Incomplete error edit")
    return [dict(rows[0], y=edit, h=edited_h, lower=edit-edited_h, upper=edit+edited_h), *rows[1:]]


def compare(observed, data, styles, edit=None, edited_h=None):
    rows = verify_rows(data, edit, edited_h)
    for i,(current, expected, style) in enumerate(zip(observed, data["error_bindings"], styles, strict=True)):
        dual = "errors" in data
        spec = data["errors"][i] if dual else data["error"]
        a, b = expected["first"], expected["last"]
        if dual:
            a+=i*len(data["rows"])
            b+=i*len(data["rows"])
        expected_h = [r["h"] for r in rows[a-1:b]]
        endpoints = [[r["lower"], r["upper"]] for r in rows[a-1:b]]
        require(current["parent_plot"] == expected["parent_plot"] and current["error_plot"] == expected["error_plot"]
                and current["plot_type"] == ERROR_PID and current["source"] == XY+("!E" if dual and i else "!C")
                and current["range"] == [expected["first"],expected["last"]] and current["source_rows"] == expected["source_rows"]
                and current["unit"] == spec["unit"] and current["visible"] is True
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
