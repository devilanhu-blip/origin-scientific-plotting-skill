"""Origin Studio | one accepted plan, one isolated worker, one new project."""
from __future__ import annotations
import csv, json, shutil, math
from contextlib import contextmanager

from . import native_fit, native_errors, native_inverse, native_kinetics, native_replicates, native_optical, page_layout
from .artifacts import generated_names
from .selection import file_hash, persist, require, revalidate
from .source import unit_key

XY = "[StudioData]XYData"
GRAPH = "StudioGraph"


SHAPES = {"circle": 2, "square": 1, "triangle": 3}
FILLS = {"solid": 0, "open": 1}
KINDS = {"scatter":201, "line":200, "linesymbol":202}
LINES = {"solid":1, "dash":2, "dot":3}


def bindings(plan):
    d=plan["data_analysis"]
    chart=plan["chart_semantics"]
    if "traces" in chart:
        items = chart["traces"]
        partitioned=chart.get("trace_mode") in ("partitioned","phased")
        require(2 <= len(items) <= (6 if partitioned else 3) and chart["series"] == len(items),
                "Unexpected sample count")
        start, result = 1, []
        for i, (part, legend, pen) in enumerate(zip(items, chart["legend"], series_styles(plan), strict=True), 1):
            end = part["last"]
            require(part["first"] == start <= end <= len(d["rows"]) and
                    (chart["kind"] == "scatter" or start < end or
                     (partitioned and chart["kind"]=="linesymbol")), "Invalid sample range")
            require(part["id"] == legend["id"] == pen["id"] == f"y{i}" and
                    part["label"] == legend["label"] and part["y"]["column"] == legend["column"] and
                    part["y"]["header"] == legend["header"], "Sample identity or source changed")
            result.append((1, start, end))
            start = end + 1
        require(start == len(d["rows"]) + 1, "Incomplete sample coverage")
        return result
    if "errors" in d:
        require(len(d["ys"])==len(d["errors"])==2, "Expected two separate response/width pairs")
        return [(1,1,len(d["rows"])), (3,1,len(d["rows"]))]
    segments=chart.get("segments") or []
    if not segments:
        return [(i,1,len(d["rows"])) for i in range(1,len(y_columns(d))+1)]
    require("ys" not in d and 2<=len(segments)<=3,"Expected a single segmented Y")
    result=[]
    nextrow=1
    for index,(part,legend,style) in enumerate(zip(segments,chart["legend"],series_styles(plan),strict=True),1):
        first,last=part["first"],part["last"]
        require(first==nextrow and first<last<=len(d["rows"]) and
                part["start"]==d["rows"][first-1]["source_row"] and
                part["end"]==d["rows"][last-1]["source_row"],"Segment boundaries changed")
        require(legend["id"]==part["id"]==style["id"]==f"s{index}" and
                legend["label"]==part["label"] and legend["column"]==d["y"]["column"] and
                legend["header"]==d["y"]["header"],"Segment legend mismatch")
        result.append((1,first,last))
        nextrow=last+1
    require(nextrow==len(d["rows"])+1,"Not all observations are included")
    return result


def y_columns(data):
    return data["ys"] if "ys" in data else [data["y"]]


def series_styles(plan):
    style = plan["appearance"]
    return style["series"] if "series" in style else [style]


def vectors(row, raw=False):
    suffix = "_text" if raw else ""
    if "hs" in row:
        return [row["x"+suffix], *[val for pair in zip(row["ys"+suffix],row["hs"+suffix],strict=True) for val in pair]]
    y = row["ys" + suffix] if "ys" in row else [row["y" + suffix]]
    return [row["x" + suffix], *y] + ([row["h" + suffix]] if "h" in row else [])


def input_axes(data):
    if "arrhenius" in data:
        return native_kinetics.axes(data)
    if "errors" in data:
        return [data["x"],*[a for pair in zip(data["ys"],data["errors"],strict=True) for a in pair]]
    return [data["x"], *y_columns(data)] + ([data["error"]] if "error" in data else [])


def table_vectors(data):
    if "arrhenius" in data:
        return [[row[key] for row in data["rows"]] for key in native_kinetics.FIELDS]
    return [list(column) for column in zip(*(vectors(row) for row in data["rows"]), strict=True)]


@contextmanager
def checked_source(data, out):
    if data.get("format") == "xlsx":
        from .xlsx_loader import inspect_xlsx, sheet_reader
        book = out / "input_snapshot.xlsx"
        require(file_hash(book) == data["sha256"], "Workbook snapshot changed")
        snap = inspect_xlsx(book, data["sheet"], data["cell_range"])
        fields = ("sha256", "headers", "sheet", "cell_range", "header_row", "column_letters", "range_sha256")
        require(all(snap.source[key] == data[key] for key in fields), "Worksheet selection changed")
        axes = ([data["x"],*data["replicates"]["axes"]] if "replicates" in data else input_axes(data))
        for axis in axes:
            if "column" not in axis:  # Individual X/Y headers are checked per sample below.
                continue
            letter = data["column_letters"][axis["column"]-1]
            require(axis["excel_column"] == letter and axis["header_cell"] == letter+str(data["header_row"]),
                    "Wrong workbook column mapping")
        yield snap.source["headers"], sheet_reader(snap)
    else:
        with (out / "input_snapshot.csv").open(encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, strict=True)
            yield next(reader), reader


def phase_bindings(data, chart):
    """Check each original Y, stage and row before allowing a wide-to-long plot."""
    spec = data["phases"]
    x, axes = data["x"], spec["axes"]
    samples, values, labels = spec["samples"], spec["values"], spec["labels"]
    stage_index = data["headers"].index(spec["column"])
    y_columns = [axis["column"] for axis in axes]
    require(len(axes) == len(samples) == len(set(samples)) == 2
            and len({x["column"], stage_index + 1, *y_columns}) == 4
            and chart["x_column"] == x["column"] and chart["y_columns"] == y_columns
            and chart["kind"] in ("scatter", "linesymbol")
            and not {"partition", "replicates", "arrhenius", "group_by"}.intersection(data),
            "Two distinct measurements, one shared X and one phase column are required")
    phases = []
    for row in data["source_rows"]:
        token = row["cells"][stage_index]
        require(bool(token.strip()), "Empty phase key")
        if not phases or phases[-1] != token:
            phases.append(token)
    require(phases == values and 2 <= len(phases) == len(set(phases)) <= 3
            and len(set(labels)) == len(labels) == chart["series"] == 2 * len(phases)
            and len(data["rows"]) == 2 * len(data["source_rows"]),
            "Phase order, sample coverage or legend changed")
    # A paired trace MUST correspond to the same measurement column in every phase.
    for i, trace in enumerate(chart["traces"]):
        sample, j = divmod(i, len(phases))
        require(trace["x"] == x and trace["y"] == axes[sample]
                and trace["key"] == {"sample":samples[sample], "phase":phases[j]}
                and trace["label"] == labels[i], "Phase identity or measurement column changed")
    return stage_index


def validate_traces(plan, out):
    """Reconstruct each trace from source cells, independently of the planned worksheet order."""
    data, chart = plan["data_analysis"], plan["chart_semantics"]
    mode = chart["trace_mode"]
    grouped = mode == "grouped"
    partitioned = mode == "partitioned"
    phased = mode == "phased"
    require(phased == ("phases" in data) and mode in ("grouped", "paired", "partitioned", "phased")
            and chart["order"] == "source_within_trace" and
            data["model"] == "none" and not data["transformations"] and not data["error_bindings"] and
            not chart.get("segments") and not set(data).intersection(
                ("calibration", "standards", "error", "errors", "ys")) and
            chart["kind"] in KINDS and chart["connect"] is (chart["kind"] != "scatter") and
            (not chart["connect"] or chart.get("connect_reason", "").strip()), "Invalid trace request")
    ranges = bindings(plan)
    excel = data.get("format") == "xlsx"
    if not excel:
        require(file_hash(out / "input_snapshot.csv") == data["sha256"], "CSV snapshot changed")
    with checked_source(data, out) as (headers, reader):
        require(headers == data["headers"] and len(data["source_rows"]) == data["row_count"],
                "Original columns or row count changed")
        for raw in data["source_rows"]:
            line, cells = reader.line_num + 1, next(reader)
            require(raw["source_row"] == line and raw["cells"] == cells and len(cells) == len(headers),
                    f"Source text changed at row {line}")
        require(next(reader, None) is None, "Unaccounted source observations")
    samples = chart["traces"]
    if phased:
        stage_index = phase_bindings(data, chart)
    elif partitioned:
        spec = data["partition"]
        roles = [k for k in ("sample","condition","cycle") if k+"_column" in spec]
        keys = {k:headers.index(spec[k+"_column"]) for k in roles}
        require("sample" in keys and 2 <= len(keys) <= 3 and len(set(keys.values()))==len(keys)
                and (chart["kind"]!="line" or len(samples)<=3)
                and len(samples)==len(spec["groups"]) and chart["y_column"]==data["y"]["column"]
                and chart["x_column"]==data["x"]["column"], "Invalid partition or axis binding")
        signatures = [tuple(t["key"][k] for k in roles) for t in samples]
        original = {tuple(r["cells"][i] for i in keys.values()) for r in data["source_rows"]}
        require(len(set(signatures))==len(signatures) and original==set(signatures),
                "Some sample, condition or cycle is missing or repeated")
        for t,g in zip(samples,spec["groups"],strict=True):
            require({**t["key"],"label":t["label"]}==g and set(t["key"])==set(keys)
                    and all(t["key"][k].strip() for k in keys), "Trace label or exact identity changed")
    elif grouped:
        key = data["group_column"] - 1
        groups = data["group_values"]
        require(chart["x_column"] == data["x"]["column"] and chart["y_column"] == data["y"]["column"] and
                0 <= key < len(headers) and headers[key] == data["group_by"] and
                [t["group_value"] for t in samples] == groups and len(set(groups)) == len(groups) and
                {r["cells"][key] for r in data["source_rows"]} == set(groups), "Incomplete sample partition")
    else:
        for k in ("x","y"):
            require(chart[k+"_columns"] == [t[k]["column"] for t in samples],
                    "Independent-pair column order changed")
    used = set()
    with (out / "rows.csv").open(encoding="utf-8-sig", newline="") as table:
        saved = csv.reader(table, strict=True)
        require(next(saved) == ["source_row", "x", "y", "trace_id"], "Wrong trace table fields")
        for trace, (_, start, end) in zip(samples, ranges, strict=True):
            indices = []
            for name in ("x", "y"):
                axis = trace[name]
                index = axis["column"] - 1
                require(0 <= index < len(headers) and axis["header"] == headers[index] and
                        unit_key(axis["unit"]) == unit_key(data[name]["unit"]), "Mismatched trace column or unit")
                if excel:
                    letter = data["column_letters"][index]
                    require(axis["excel_column"] == letter and axis["header_cell"] == letter+str(data["header_row"]),
                            "Wrong source column in workbook")
                if phased:
                    require(index != stage_index, "Phase key overlaps a measurement")
                elif partitioned:
                    require(axis==data[name] and index not in keys.values(), "Partition columns overlap axes")
                elif grouped:
                    require(axis == data[name] and index != key, "Shared axes changed")
                else:
                    require(index not in used, "Repeated X or Y column")
                    used.add(index)
                indices.append(index)
            x, y = indices
            require(x != y, "X and Y cannot share a column")
            position, seen, blanks = start-1, [], []
            for r in data["source_rows"]:
                line, cells = r["source_row"], r["cells"]
                if phased and cells[stage_index] != trace["key"]["phase"]:
                    continue
                if partitioned and any(cells[i]!=trace["key"][k] for k,i in keys.items()):
                    continue
                if grouped and cells[key] != trace["group_value"]:
                    continue
                a, b = cells[x], cells[y]
                if mode=="paired" and a == b == "":
                    blanks.append(line)
                    continue
                require(a.strip() and b.strip() and position < end, f"Incomplete observation at {line}")
                if chart["connect"] and blanks and seen:
                    require(blanks[-1] < seen[0], "Connection over an internal missing pair")
                row = data["rows"][position]
                require(row["trace_id"] == trace["id"] and row["source_row"] == line and
                        [row["x_text"], row["y_text"]] == [a, b] and
                        all(math.isfinite(row[k]) and row[k] == float(s) for k,s in (("x",a),("y",b))) and
                        next(saved) == [str(line), a, b, trace["id"]], f"Trace or values changed at row {line}")
                if excel:
                    require(row["cell_refs"] == [letter + str(line) for letter in data["column_letters"]],
                            f"Cell coordinates changed at {line}")
                seen.append(line)
                position += 1
            require(seen == trace["source_rows"] and position == end and
                    (mode!="paired" or blanks == trace["blank_rows"]), "Trace membership changed")
            if partitioned or phased:
                edges=[[first,last] for first,last in zip(seen,seen[1:])] if chart["connect"] else []
                require(trace["edges"]==edges, "A connection skips a row or crosses a trace boundary")
        require(next(saved, None) is None, "Unexpected observations in trace table")
    task = dict(schema_version="studio.xy/3", name="Studio XY", mode=mode, data_kind=data["data_kind"],
                source_sha256=data["sha256"], data_file="rows.csv", x="x", y=["y"], chart=chart,
                plot_kind=chart["kind"], fit={"model":"none"})
    if excel:
        task.update(sheet=data["sheet"], cell_range=data["cell_range"], range_sha256=data["range_sha256"])
    if grouped:
        task.update(group_by=data["group_by"], group_column=data["group_column"])
    if partitioned:
        task.update(partition=spec)
    if phased:
        task.update(phases=data["phases"])
    if "layout" in plan["delivery"]:
        task["layout"] = plan["delivery"]["layout"]
    persist(out / "task.json", task)
    persist(out / "validation.json", dict(passed=True, rows=len(data["rows"]), ranges=ranges,
                                          columns=["x","y","trace_id"]))


def validate_xy(plan, out):
    """Independently map every planned series to the same physical source row."""
    page_layout.check_request(plan["delivery"])
    if "job" in plan["data_analysis"]:
        from .native_job import validate
        return validate(plan,out)
    if "arrhenius" in plan["data_analysis"]:
        return native_kinetics.validate(plan, out, checked_source)
    if "replicates" in plan["data_analysis"]:
        return native_replicates.validate(plan,out,checked_source)
    if "traces" in plan["chart_semantics"]:
        return validate_traces(plan, out)
    data = plan["data_analysis"]
    optical = native_optical.validate(plan,out) if "optical" in data else None
    axes = input_axes(data)
    count = len(y_columns(data))
    chart = plan["chart_semantics"]
    require(
        1 <= count <= 3 and len(bindings(plan)) == chart["series"] == len(series_styles(plan)), "Invalid series count"
    )
    require(
        len(data["rows"]) >= 2
        and data["model"] == ("linear" if "calibration" in data else "none")
        and bool(data["error_bindings"]) == ("error" in data or "errors" in data)
        and data["transformations"]==(["transmittance_to_absorbance"] if optical else [])
        and chart["kind"] in KINDS
        and chart["connect"] is (chart["kind"]!="scatter")
        and (not chart["connect"] or bool(chart.get("connect_reason","").strip()))
        and chart["order"] == "source",
        "Requires confirmed XY plots in source order",
    )
    series = ["y"] if count == 1 else [f"y{n+1}" for n in range(count)]
    names = ["x", *series]
    if "errors" in data:
        native_errors.validate(data, chart, bindings(plan))
        names = ["x", "y1","h1","y2","h2"]
    if "error" in data:
        native_errors.validate(data, chart, bindings(plan))
        names.append("h")
    columns = [
        dict(
            key=key,
            unit=axis["unit"],
            label=axis["quantity"],
            source_column=axis["column"],
            role="y_error" if key.startswith("h") else "x" if key=="x" else "y",
        )
        for key, axis in zip(names, axes, strict=True)
    ]
    task = dict(
        schema_version="studio.xy/2",
        name="Studio XY",
        mode="quick",
        data_kind=data["data_kind"],
        source_sha256=data["sha256"],
        columns=columns,
        data_file="rows.csv",
        x="x",
        y=series,
        plot_kind=chart["kind"], chart=chart,
        fit={"model": data["model"]},
    )
    if optical:
        task["optical"]=data["optical"]
    if "calibration" in data:
        task.update(mode="standards", fit={"model":"linear", **data["calibration"]})
        if "inverse" in data:
            task.update(mode="inverse",inverse=data["inverse"])
    if "standards" in data:
        require("calibration" not in data and data["model"]=="none" and not data["error_bindings"],
                "Screening standards cannot enable a fit or error bars")
        task.update(mode="standards_only", standards=data["standards"])
    if "error" in data:
        task.update(error=data["error"], error_bindings=data["error_bindings"])
    if "errors" in data:
        task.update(errors=data["errors"], error_bindings=data["error_bindings"])
    if plan["delivery"]["page"] in ("85mm", "16:9"):
        task["layout"] = plan["delivery"]["layout"]
    if data.get("format") == "xlsx":
        task.update(sheet=data["sheet"], cell_range=data["cell_range"], range_sha256=data["range_sha256"])
        for column, axis in zip(columns, axes, strict=True):
            column["header_cell"] = axis["header_cell"]
    persist(out / "task.json", task)
    with checked_source(data, out) as (headers, reader), (
        out / "rows.csv"
    ).open(encoding="utf-8-sig", newline="") as table:
        saved = csv.reader(table, strict=True)
        require(next(saved) == ["source_row", *names], "Parsed table columns changed")
        indices = [headers.index(a["header"]) for a in axes]
        require(
            len(set(indices)) == len(axes) and [i + 1 for i in indices] == [a["column"] for a in axes],
            "Aliased or misidentified columns",
        )
        if count > 1:
            require(
                chart["y_columns"] == [a["column"] for a in data["ys"]] and len(chart["legend"]) == count,
                "Legend and source counts differ",
            )
            for i, (item, slot) in enumerate(zip(chart["legend"], series_styles(plan), strict=True), 1):
                require(
                    item["id"] == slot["id"] == f"y{i}"
                    and item["column"] == data["ys"][i-1]["column"]
                    and item["header"] == data["ys"][i-1]["header"],
                    "Legend binding differs from the request",
                )
        reviewed = (native_fit.validate_source(data, chart, headers, reader)
                    if "calibration" in data or "standards" in data else None)
        for row in data["rows"]:
            if reviewed is not None:
                line, cells = next(reviewed)
            else:
                line = reader.line_num + 1
                cells = next(reader)
            if data.get("format") == "xlsx":
                require(row["cell_refs"] == [letter + str(line) for letter in data["column_letters"]],
                        f"Wrong source cell at row {line}")
            actual = [cells[i] for i in indices]
            if optical:
                require("calibration" in data and len(actual)==2 and
                        actual[1]==optical[line]["raw_text"]==row["raw_y_text"] and
                        row["y"]==optical[line]["absorbance"], "Wrong transmittance for this standard")
                actual[1]=row["y_text"]
            require(
                line == row["source_row"]
                and actual == vectors(row, True)
                and next(saved) == [str(line), *actual]
                and all(
                    math.isfinite(v) and float(cell) == v
                    for cell, v in zip(actual, vectors(row), strict=True)
                ),
                f"Source and canonical table differ at source row {line}",
            )
        require(next(reader, None) is None and next(saved, None) is None, "Extra observations in input")
    validation=dict(passed=True, rows=len(data["rows"]), columns=names)
    if optical:
        validation["optical_rows"]=len(optical)
    if "inverse" in data:
        validation["inverse_recheck"]=native_inverse.validate(plan,out,headers)
    persist(out / "validation.json", validation)


def axis_text(c):
    if c.get("job_axis"):
        return c["quantity"]
    if c["quantity"] == "ln[k/(1 s⁻¹)]" and c["unit"] == "1":
        return c["quantity"]
    if c["quantity"] == "1/T" and c["unit"] == "K⁻¹":
        return "(1/T) / K⁻¹"
    unit = c["unit"]
    if "/" in unit and not (unit.startswith("(") and unit.endswith(")")):
        unit = "(" + unit + ")"
    return c["quantity"] + " / " + unit


def title_for(d, wide=False):
    if "job_plot" in d:
        from .native_job import title
        return title(d)
    label = d["y"]["quantity"] + "与" + d["x"]["quantity"] + "的关系"
    if "replicates" in d:
        label = native_replicates.LABELS[d["replicates"]["mode"]]
    elif "arrhenius" in d:
        label = "Arrhenius 线性拟合"
    elif "calibration" in d:
        label = d["y"]["quantity"] + "标准曲线" if len(d["y"]["quantity"]) <= 18 else "线性标准曲线"
    elif "standards" in d:
        label = "标准样观测点（未拟合）"
    elif len(label) > 24:
        y = d["y"]["quantity"]
        # Use the measured response rather than a generic heading when the
        # combined axis names would crowd the legend or extend off the page.
        label = y if len(y) <= (22 if wide else 16) else "实验数据"
    suffix = {"SIMULATED": "（模拟数据）", "PROCESSED": "（已处理数据）"}
    return label + suffix.get(d["data_kind"], "")


def checked_session(folder, plan):
    if "job" in plan["data_analysis"]:
        from .native_job import checked_session as sample_session
        return sample_session(folder,plan)
    from .guard import GuardedSession

    class PlotSession(GuardedSession):
        """Check the planned values again before export, project switches and cleanup."""

        protected = False
        y_override = None
        h_override = None
        kinetic_edits = None
        notes = None
        expected = table_vectors(plan["data_analysis"])

        def _adopt(self, path):
            if getattr(self, "restore_values", False):
                self.y_override = None
                self.h_override = None
                self.kinetic_edits = None
                self.prediction_edit = None
                self.optical_edit = None
                if hasattr(self,"stats_base"):
                    self.stats_edit=None
                    self.stats_expected=self.stats_base
                self.restore_values = False
            super()._adopt(path)

        def _contents(self):
            super()._contents()
            if not self.protected:
                return
            sheet = self.op.find_sheet("w", XY)
            data = plan["data_analysis"]
            if "replicates" in data:
                native_replicates.inspect_sheet(self,sheet)
            else:
                extra=1+len(native_optical.standard_columns(data)[0]) if "optical" in data else 1
                require(sheet.cols == len(self.expected) + extra and sheet.rows == len(data["rows"]),
                        "已登记工作表的范围发生变化")
                if "arrhenius" in data:
                    native_kinetics.inspect_sheet(sheet,data,self.kinetic_edits)
                elif "optical" in data:
                    native_optical.standards(self,sheet)
                else:
                    self._check_values(sheet,data)
                if "error" in data or "errors" in data:
                    native_errors.check_columns(self.op, sheet, "errors" in data)
                units = [c["unit"] for c in input_axes(data)]
                require(sheet.get_labels("U")[: len(units)] == units, "工作表单位变化")
            if getattr(self,"prediction_ready",False):
                native_inverse.inspect_sheet(self,source_only=True)
            if self.notes is not None:
                notes = self.op.find_sheet("w", "[StudioData]Provenance")
                require(
                    notes.cols == 2
                    and notes.rows == len(self.notes)
                    and notes.to_list(0) == list(self.notes)
                    and notes.to_list(1) == list(self.notes.values()),
                    "来源工作表内容变化",
                )

        def _check_values(self, sheet, data):
            for i, column in enumerate([*self.expected, [r["source_row"] for r in data["rows"]]]):
                expected = column.copy()
                if i == 1 and self.y_override is not None:
                    expected[0] = self.y_override
                if i == 2 and self.h_override is not None:
                    expected[0] = self.h_override
                require(
                    sheet.to_list(i) == expected and not sheet.obj[i].GetStrProp("formula"),
                    "已登记工作表的数据或公式发生变化，已停止",
                )

    return PlotSession(folder, enabled=True)


def build(s, plan):
    s.check("build")
    op = s.op
    d = plan["data_analysis"]
    x, y = d["x"], d["y"]
    rows = d["rows"]
    s.arrhenius = "arrhenius" in d
    if s.arrhenius:
        s.kinetic_data = d
    s.linear_fit = "calibration" in d or s.arrhenius
    s.column_width = plan["delivery"]["page"] == "85mm"
    s.wide_page = plan["delivery"]["page"] == "16:9"
    legend = display_legend(plan)
    s.dual_errors = "errors" in d
    s.half_width = "error" in d or s.dual_errors
    s.repeated = "replicates" in d
    axes = [] if s.repeated else input_axes(d)
    sheet = s.workbook()
    if s.repeated:
        native_replicates.configure(s,sheet,d)
    else:
        sheet.cols = len(axes) + 1
    for index, axis in enumerate(axes):
        text=axis["quantity"]
        if s.arrhenius:
            text=native_kinetics.NAMES[index]
        elif s.dual_errors and index:
            text=legend[(index-1)//2]["label"] + (" h" if index%2==0 else "")
        elif "ys" in d and index:
            text=legend[index-1]["label"]
        sheet.from_list(
            index, s.expected[index], lname=text, units=axis["unit"],
            axis="" if s.half_width else ("N" if s.arrhenius and index>=2 else "Y" if index else "X")
        )
    workbook = d.get("format") == "xlsx"
    origin_label = "Excel row" if workbook else "CSV source row"
    if not s.repeated:
        sheet.from_list(len(axes), [r["source_row"] for r in rows], lname=origin_label, axis="N")
    if s.arrhenius:
        native_kinetics.configure(s,sheet,d)
    if "optical" in d:
        native_optical.configure_standards(s,sheet,d)
    if s.half_width and not s.repeated:
        native_errors.designate(op, sheet, s.dual_errors)
    s.protected = True
    s.check("xy-written")
    notes = s.provenance()
    notes.cols = 2
    traces = plan["chart_semantics"].get("traces", [])
    s.partitioned = "partition" in d or "phases" in d
    xcols = [t["x"] for t in traces] if traces else [x]
    ycols = [t["y"] for t in traces] if traces else y_columns(d)
    if s.arrhenius:
        xcols,ycols=[d["temperature"]],[d["rate"]]
    if s.repeated:
        ycols=d["replicates"]["axes"]
    info = {
        "Data kind": d["data_kind"],
        "SHA-256": d["sha256"],
        "Plan": plan["plan_id"],
        "X column": "CSV " + ", ".join(str(c["column"]) for c in xcols),
        "Y columns": "CSV " + ", ".join(str(c["column"]) for c in ycols),
        "Style": plan["appearance"]["preset"],
        "Method": plan["chart_semantics"]["kind"]+" / source order / no fit",
    }
    if s.column_width:
        info["PDF format"] = "85 mm page / vector scaling of original Origin PDF"
    if s.wide_page:
        info["Page format"] = "16:9 presentation / 2400 x 1350 PNG / native vector PDF"
    if workbook:
        info.update({"Worksheet": d["sheet"], "Cells": d["cell_range"], "Range SHA-256": d["range_sha256"],
                     "X column": "Excel " + ", ".join(c["header_cell"] for c in xcols),
                     "Y columns": "Excel " + ", ".join(c["header_cell"] for c in ycols)})
    if s.arrhenius:
        info.update(native_kinetics.metadata(d))
    elif s.repeated:
        info.update(native_replicates.metadata(d))
    elif s.linear_fit:
        fit = d["calibration"]
        info["Method"] = "Origin FitLinear / unweighted / free intercept"
        info["Scope"] = f"{fit['n']} standards from {d['row_count']} records / no extrapolation"
        info["Residual"] = "Observed Y minus fitted Y"
        if "inverse" in d:
            info.update(native_inverse.metadata(d))
    elif traces:
        info["Method"] = plan["chart_semantics"]["kind"] + " / source order per sample / no fit"
        if "phases" in d:
            info["Method"] = plan["chart_semantics"]["kind"] + " / two original Y columns / original order in phase"
            info["Phase column"] = d["phases"]["column"]
        elif s.partitioned:
            info["Method"] = plan["chart_semantics"]["kind"] + " / sample and condition or cycle / source order inside each key"
            for role, header in d["partition"].items():
                if role.endswith("_column"):
                    info[role]="Exact header "+header
        if "group_by" in d:
            info["Group column"] = d["group_by"] + " / exact match"
        for i, t in enumerate(traces, 1):
            origin = [str(c["header_cell"] if workbook else c["column"]) for c in (t["x"],t["y"])]
            info[f"Series {i}"] = f"{t['label']} / XYData rows {t['first']}–{t['last']} / X,Y " + ", ".join(origin)
            if "key" in t:
                info[f"Identity {i}"] = "Key " + json.dumps(t["key"],ensure_ascii=False)
                info[f"Adjacency {i}"] = f"{len(t['edges'])} pairs inside this trace / no cross-group line"
            elif "group_value" in t:
                info[f"Group {i}"] = "Exact value " + json.dumps(t["group_value"], ensure_ascii=False)
            else:
                info[f"Blank pairs {i}"] = str(len(t["blank_rows"])) + " / no interpolation"
    else:
        for i, item in enumerate(legend, 1):
            origin = "Excel " + d["column_letters"][item["column"]-1] if workbook else f"CSV {item['column']}"
            info[f"Series {i}"] = f"{origin} / {item['label']}"
    if s.dual_errors:
        info["Y errors"] = "Two independent symmetric absolute half-width columns / not weights"
        for n,e in enumerate(d["errors"],1):
            prefix=f"Y{n} error"
            info[prefix+" column"]="Excel "+e["header_cell"] if workbook else "CSV "+str(e["column"])
            info[prefix+" source"]=e["source"]
            info[prefix+" meaning"]=e["definition"]
    elif s.half_width and not s.repeated:
        info["Y error column"] = ("Excel " + d["error"]["header_cell"] if workbook else
                                  "CSV " + str(d["error"]["column"]))
        info["Y error semantics"] = "Symmetric absolute half-width / not a fitting weight"
        info["Y error source"] = d["error"]["source"]
        info["Y error definition"] = d["error"]["definition"]
    if "optical" in d:
        info.update(native_optical.metadata(d))
    notes.from_list(0, list(info), lname="Item")
    notes.from_list(1, list(info.values()), lname="Value")
    s.notes = info
    s.check("graph")
    chart=plan["chart_semantics"]
    kind=chart["kind"]
    s.plot_bindings=bindings(plan)
    if s.linear_fit:
        graph = native_fit.create(s, sheet)
        s.plot_bindings.append((1, 1, native_fit.SAMPLES))
        if "inverse" in d:
            native_inverse.configure(s,d)
            graph.activate()
    else:
        options={"partitioned":True} if s.partitioned else {}
        graph = s.plot_xy(sheet, kind, s.plot_bindings, half_width=s.half_width, **options)
        if s.half_width:
            native_errors.ensure_extent(graph[0], native_errors.verify_rows(d))
    return style_graph(s, plan, graph)


def style_graph(s, plan, graph):
    s.check("style-native-graph")
    d = plan["data_analysis"]
    op = s.op
    x, y = d["x"], d["y"]
    title, legend = title_for(d,s.wide_page), display_legend(plan)
    kind = plan["chart_semantics"]["kind"]
    styles = series_styles(plan)
    if s.linear_fit:
        styles = [*styles, plan["appearance"]["fit_line"]]
    multi = len(styles) > 1
    graph.activate()
    layer = graph[0]
    if s.wide_page:
        page_layout.set_presentation_page(op)
    if s.linear_fit:
        layer.group(False)
        require(op.lt_exec("range stFit=[StudioGraph]1!2; set stFit -l 1;"), "Cannot draw the fitted line")
    if s.arrhenius:
        native_kinetics.set_scale(s,layer)
    for name in (["_PTITLE", "OA_Title"] if multi else ["_PTITLE", "Legend", "OA_Title"]):
        label = layer.label(name)
        if label is not None:
            label.remove()
    font = op.lt_float("font(微软雅黑)")
    require(font > 1, "需要本地中文字体")
    # The exported native page is larger than the requested PDF width. Enlarge labels first.
    if s.wide_page:
        left, top, width, height = 13, 15, (64 if multi else 82), 66
        tick_pt, axis_pt, title_pt, legend_pt = 16, 18, 22, 16
    elif s.column_width:
        left, top, width, height = 20, 16, (51 if multi else 73), 62
        tick_pt, axis_pt, title_pt, legend_pt = 24, 25, 28, 24
    else:
        left, top, width, height = 17, 14, (56 if multi else 76), 69
        tick_pt, axis_pt, title_pt, legend_pt = 13, 14, 16, 11
    require(
        op.lt_exec(
            "page.basecolor=color(white);layer.color=color(white);layer.unit=1;"
            f"layer.left={left};layer.top={top};layer.width={width};layer.height={height};"
            f"layer.x.label.font={font};layer.y.label.font={font};"
            f"layer.x.label.pt={tick_pt};layer.y.label.pt={tick_pt};"
        ),
        "绘图样式设置失败",
    )
    # Only send fixed LabTalk commands. User-supplied strings are label data.
    for axis,col in (("xb",x),("yl",y)):
        require(op.lt_exec(f"label -{axis} Axis;"),"Cannot set axis label")
        layer.label(axis).text=axis_text(col)
    require(
        layer.lt_exec("label -j 1 -p 50 5 -n OA_Title Studio;") is not False, "Cannot add the title"
    )
    obj = layer.label("OA_Title")
    require(obj is not None, "Origin did not create a title")
    obj.text = title
    if not s.column_width and not s.wide_page:
        for key, position in [("x", 0.5), ("y", 1.05)]:
            low, high, _ = layer.axis(key).limits
            obj.set_float(key, low + (high - low) * position)
    for name, sz in [("OA_Title", title_pt), ("XB", axis_pt), ("YL", axis_pt)]:
        label = layer.label(name)
        require(label is not None, "缺少图形标题或轴题")
        label.set_float("font", font)
        label.set_float("fsize", sz)
    plots = native_errors.slots(layer) if s.half_width else list(layer.plot_list())
    mains = plots[::2] if s.half_width else plots
    for i, (plot, style) in enumerate(zip(mains, styles, strict=True)):
        plot.color = style["color"]
        if s.half_width:
            plots[2*i+1].color = style["color"]
        plot_kind = "line" if s.linear_fit and i == 1 else kind
        if plot_kind!="line":
            plot.symbol_kind = SHAPES[style["symbol"]]
            plot.symbol_interior = FILLS[style["fill"]]
            plot.symbol_size = float(style["symbol_size"])
        if plot_kind!="scatter":
            key=f"plot{plot.index()+1}.line."
            plot.layer.SetNumProp(key+"width",style["line_width"])
            plot.layer.SetNumProp(key+"type",LINES[style["line"]])
    if multi:
        if layer.label("Legend") is None:
            layer.lt_exec("legend;")
        box = layer.label("Legend")
        require(box is not None, "未创建原生图例")
        box.text = legend_text(legend)
        box.set_float("font", font)
        box.set_float("fsize", legend_pt)
        box.set_float("background", 0)
        box.set_float("show", 1)
        box.color = "#20262B"
        for k, position in [("x", 1.27 if s.column_width else 1.23), ("y", 0.77 if s.column_width else 0.80)]:
            lo, hi, _ = layer.axis(k).limits
            box.set_float(k, lo + (hi - lo) * position)
    require(op.lt_exec("doc -uw;"), "刷新失败")
    if s.column_width or s.wide_page:
        page_layout.position(op, layer, obj, box if multi else None, left, top, width, height, wide=s.wide_page)
    return graph


def display_legend(plan):
    if "arrhenius" in plan["data_analysis"]:
        return [{"label":"观测点"},{"label":"线性拟合"}]
    if "calibration" in plan["data_analysis"]:
        return [{"label": "标准点"}, {"label": "线性拟合"}]
    legend = plan["chart_semantics"].get("legend", [])
    if "error" in plan["data_analysis"] or "errors" in plan["data_analysis"]:
        return [dict(item, plot=2*i+1) for i, item in enumerate(legend)]
    return legend


def legend_text(items):
    return "\n".join(f"\\l({item.get('plot', n)}) {item['label']}" for n, item in enumerate(items, 1))


def observe(s):
    """Query the Plot references, not just the worksheet that we intended to bind."""
    s.check("inspect-graph")
    op = s.op
    g = op.find_graph(GRAPH)
    require(g is not None and len(g) == 1, "图页或图层数不符")
    g.activate()
    layer = g[0]
    plots = layer.plot_list()
    require(len(plots) == s.series_count, "原生 Plot 数量不符")
    stride = 2 if s.half_width else 1
    bound = [read_plot(op, layer, p, 1+i*stride, s.plot_bindings[i][0],
                       native_fit.CURVE if s.linear_fit and i == 1 else XY)
             for i, p in enumerate(plots[::stride])]
    sheet = op.find_sheet("w", XY)
    require(sheet is not None, "找不到原生数据页")
    count = len(bound)
    box = layer.label("Legend")
    legend = None
    if count > 1:
        require(box is not None and box.get_float("show") == 1, "原生图例不可见")
        legend = box.text.replace("\r\n", "\n")
    last=2 if getattr(s,"optical_data",None) else sheet.cols-1
    result = dict(
        workbooks=[w.name for w in op.pages("w")],
        graph=g.name,
        titles=[layer.axis(a).title for a in ("x", "y")],
        units=sheet.get_labels("U")[:last],
        labels=sheet.get_labels("L")[:last],
        title=layer.label("OA_Title").text,
        x=sheet.to_list(0),
        source_rows=sheet.to_list(last),
        legend=legend,
    )
    result["page_geometry"] = page_layout.geometry(op, wide=s.wide_page)
    if s.column_width or s.wide_page:
        result["page_fonts"] = {
            name: layer.label(name).get_float("fsize")
            for name in (["XB", "YL", "OA_Title", "Legend"] if count > 1 else ["XB", "YL", "OA_Title"])
        }
    if getattr(s,"optical_data",None):
        result["optical"]=native_optical.standards(s,sheet)
    if getattr(s,"repeated",False):
        result["statistics"]=native_replicates.inspect_sheet(s,sheet)
    if s.half_width:
        result["errors"] = native_errors.read(op, layer, sheet, s.dual_errors,
                                              statistics=getattr(s,"repeated",False))
        result["y_limits"] = list(layer.axis("y").limits[:2])
    if s.linear_fit:
        result["fit"] = native_fit.observe(s)
        if getattr(s,"prediction_ready",False):
            result["prediction"]=native_inverse.inspect_sheet(s)
    if s.arrhenius:
        result["kinetics"] = native_kinetics.inspect_sheet(sheet,s.kinetic_data,s.kinetic_edits)
        result["physical"] = native_kinetics.physical(result["fit"])
        result["reciprocal_scale"] = list(layer.axis("x").limits)
        native_kinetics.verify_scale(result["reciprocal_scale"], result["x"],
                                     3 if s.column_width else 6 if s.wide_page else 5)
    if count == 1:
        result.update(bound[0])
    else:
        result["plots"] = bound
    if getattr(s,"partitioned",False):
        routes=[]
        for observed in bound:
            first,last=observed["range"]
            numbers=result["source_rows"][first-1:last]
            joined=observed.get("connect")==1 and observed.get("sort_x")==0
            routes.append(dict(source_rows=numbers,edges=[
                [a,b] for a,b in zip(numbers,numbers[1:])] if joined else []))
        result["routes"]=routes
    return result


def read_plot(op, layer, p, i, col, source=XY, *, graph_name=GRAPH):
    require(graph_name in (GRAPH,"Corrected"), "Unknown native page")
    ref = f"[{graph_name}]1!{i}"
    require(op.lt_exec('stB=0; stE=0; string stXS$=""; string stYS$="";'), "重置读回变量失败")
    require(
        op.lt_exec(
            f"range stP={ref}; range -wx stX={ref}; range -wy stY={ref}; "
            "string stXS$=%(stX);string stYS$=%(stY);get stP -b stB;get stP -e stE;"
        ),
        "无法读回 Plot 来源",
    )
    xref, yref = [op.get_lt_str(k).split('"', 1)[0] for k in ("stXS", "stYS")]
    b, e = op.lt_float("stB"), op.lt_float("stE")
    require((xref, yref) == (source + "!A", source + "!" + chr(65 + col)), f"第 {i} 个系列绑定错误 {xref} {yref}")
    sheet = op.find_sheet("w", source)
    require(sheet is not None, "找不到数据页")
    # Independent grids stack up to three observations per input record.
    # Validate against the bound sheet and compare the exact trace range below.
    require(1 <= b <= e <= sheet.rows and int(e) == e and int(b) == b, "绘图行域无效")
    b,e=int(b),int(e)
    idx = range(b,e+1) if e-b<200 else (b,(b+e)//2,e)
    pid=layer.get_float(f"plot{i}.pid")
    connection={}
    if pid!=201:
        require(op.lt_exec(f"stConn=-1;stSort=-1;range stP={ref};get stP -l stConn; stSort={graph_name}!layer1.plot{i}.line.sortx;"),
                "Cannot query connection and sort order")
        connection=dict(connect=op.lt_float("stConn"),sort_x=op.lt_float("stSort"),
                        line=p.layer.GetNumProp(f"plot{i}.line.type"),
                        line_width=p.layer.GetNumProp(f"plot{i}.line.width"))
    trace = [[n, op.lt_float(f"stX[{n}]"), op.lt_float(f"stY[{n}]")] for n in idx]
    return dict(
        plot_type=layer.get_float(f"plot{i}.pid"),
        range=[b, e],
        sources=[xref, yref],
        point_color="#%02X%02X%02X" % tuple(p.color),
        point_size=p.symbol_size,
        shape=p.symbol_kind,
        fill=p.symbol_interior,
        y=sheet.to_list(col)[b-1:e],
        **connection,
        plot_trace=trace,
    )


def compare(o, plan, edit=None, h_edit=None, *, temperature_swap=False, reading_edit=None, center_only=False):
    data = plan["data_analysis"]
    repeated = "replicates" in data
    if repeated:
        data=native_replicates.verified_values(o,data,edit is not None)
    rows = data["rows"]
    ys = y_columns(data)
    styles = series_styles(plan)
    kinetic = "arrhenius" in data
    if kinetic or "calibration" in data:
        points, line = o["plots"]
        plots = [points]
        if kinetic:
            require(native_kinetics.compare(o, data, edit is not None or temperature_swap)==o["physical"],
                    "Arrhenius physical result changed")
        native_fit.compare(o["fit"], line, data, plan["appearance"]["fit_line"], edit,
                           observed=o.get("kinetics"),changed_inputs=temperature_swap)
        if "inverse" in data:
            native_inverse.verify(o,data,edit,reading_edit)
    else:
        plots = o["plots"] if len(styles) > 1 else [o]
    if "error" in data or "errors" in data:
        native_errors.compare(o["errors"], data, styles, edit, h_edit)
        native_errors.check_extent(o["y_limits"], native_errors.verify_rows(data, edit, h_edit))
    titles = [axis_text(data[k]) for k in ("x", "y")]
    if edit is not None and not center_only:
        titles[0] = "Studio edit check"
    require(
        o["units"] == (native_replicates.layout(data)[1][:-1] if repeated else
                       [axis["unit"] for axis in input_axes(data)])
        and o["titles"] == titles
        and o["title"] == title_for(data,plan["delivery"]["page"]=="16:9"),
        "坐标、标题或单位不符",
    )
    require(o["source_rows"] == [r["source_row"] for r in rows], "原行映射不符")
    if "partition" in data or "phases" in data:
        require(o["routes"]==[dict(source_rows=t["source_rows"],edges=t["edges"])
                              for t in plan["chart_semantics"]["traces"]],
                "重读的样品、阶段、条件或循环连接与确认选择不符")
    legend = display_legend(plan)
    if legend:
        require(o["legend"] == legend_text(legend), "图例和系列顺序不符")
    if len(ys)>1:
        labels=[item["label"] for item in legend]
        if "errors" in data:
            labels = [name for label in labels for name in (label,label+" h")]
        require(o["labels"][1:] == labels, "工作表系列名不符")
    values = table_vectors(data)
    if kinetic:
        values = [o["kinetics"][k] for k in ("x","y")]
    if "optical" in data:
        actual=o["optical"]
        lines=actual["source_rows"]
        overrides={lines[0]:actual["input_edit"]["after"]} if edit is not None else {}
        native_optical.validate_series(data,lines,[actual[k] for k in ("raw","fraction","valid")],
                                       actual["absorbance"],overrides)
        require(lines==o["source_rows"] and actual["formulas"]==native_optical.formulas(data,"standards")
                and all(native_optical.close(u,edit if j==0 and edit is not None else rows[j]["y"])
                        for j,u in enumerate(actual["absorbance"])), "Standard formula outputs changed")
        values=[values[0],actual["absorbance"]]
    require(o["x"] == values[0], "X 值或行序不符")
    kind=plan["chart_semantics"]["kind"]
    for i,(actual,style,(col,first,last)) in enumerate(zip(plots,styles,bindings(plan),strict=True),1):
        require(actual["range"]==[first,last] and actual["plot_type"]==KINDS[kind],"图型或行域不符")
        require(actual["sources"]==[XY+"!A",XY+"!"+chr(65+col)],"系列指向错误数据列")
        require(actual["point_color"]==style["color"],"颜色未正确应用")
        if kind!="line":
            require((actual["point_size"],actual["shape"],actual["fill"])==
                    (style["symbol_size"],SHAPES[style["symbol"]],FILLS[style["fill"]]),"点形属性不符")
        if kind!="scatter":
            require(actual["connect"]==1 and actual["sort_x"]==0 and actual["line"]==LINES[style["line"]]
                    and math.isclose(actual["line_width"],style["line_width"],rel_tol=1e-6),
                    "连线顺序、线型或宽度不符")
        expected=values[col][first-1:last]
        if i==1 and edit is not None and not kinetic:
            expected[0]=edit
        require(actual["y"]==expected,f"第 {i} 个系列值或顺序不符")
        for n,x,y in actual["plot_trace"]:
            require(first<=n<=last and x==values[0][n-1] and y==expected[n-first],"曲线与原行不符")


def check_width_edit(s, plan, probes, pristine, reopened):
    """Save and reopen one modification to C1 alone; verify the other sample stays fixed."""
    s.check("probe-one-error-column")
    old=reopened["errors"][0]["h"][0]
    value=0.125 if old!=0.125 else 0.25
    sheet=s.op.find_sheet("w",XY)
    sheet.activate()
    require(s.op.lt_exec(f"col(C)[1]={value};"), "Cannot edit the first documented half-width")
    s.h_override=value
    s.check("verify-one-error-column")
    graph=s.op.find_graph(GRAPH)
    graph.activate()
    native_errors.ensure_extent(graph[0],native_errors.verify_rows(plan["data_analysis"],edited_h=value))
    del sheet,graph
    changed=s.save(probes/"width-only.opju")
    s.reopen(changed)
    saved=observe(s)
    compare(saved,plan,h_edit=value)
    require(saved["plots"]==reopened["plots"] and saved["errors"][1:]==reopened["errors"][1:],
            "A half-width edit affected a data plot or the other error series")
    persist(probes/"width-only.json",saved)
    s.restore_values=True
    s.reopen(pristine)
    require(observe(s)==reopened,"Original changed after the independent width edit")
    return dict(first_half_width=[old,value],edited_column="C",row=1,other_pair_unchanged=True,
                edited_sha256=file_hash(changed))


def check_center_edit(s, plan, probes, pristine, reopened):
    """Keep both half-width inputs intact while shifting only B1 on a fresh copy."""
    s.check("probe-single-center")
    old=reopened["plots"][0]["y"][0]
    value=0.125 if old==0 else 0.
    width=reopened["errors"][0]["h"][0]
    sheet=s.op.find_sheet("w",XY)
    sheet.activate()
    require(s.op.lt_exec(f"col(B)[1]={value};"),"Cannot edit the first response alone")
    s.y_override=value
    s.check("verify-single-center")
    graph=s.op.find_graph(GRAPH)
    graph.activate()
    native_errors.ensure_extent(graph[0],native_errors.verify_rows(plan["data_analysis"],value,width))
    del sheet,graph
    changed=s.save(probes/"center-only.opju")
    s.reopen(changed)
    observed=observe(s)
    compare(observed,plan,edit=value,h_edit=width,center_only=True)
    require(observed["plots"][1:]==reopened["plots"][1:] and observed["errors"][1:]==reopened["errors"][1:]
            and observed["errors"][0]["h"]==reopened["errors"][0]["h"]
            and observed["errors"][0]["endpoints"][1:]==reopened["errors"][0]["endpoints"][1:],
            "A response edit changed a width, another row or another sample")
    persist(probes/"center-only.json",observed)
    s.restore_values=True
    s.reopen(pristine)
    require(observe(s)==reopened,"Original changed after the single response edit")
    return dict(first_response=[old,value],edited_column="B",row=1,other_pair_unchanged=True,
                edited_sha256=file_hash(changed))


def check_temperature_edit(s, plan, probes, pristine, reopened):
    """Swap two distinct temperatures on a copy, keeping input rates and the fitted interval."""
    t = reopened["kinetics"]["temperature"]
    j = next(i for i in range(1,len(t)) if t[i] != t[0])
    s.check("probe-temperature")
    sheet = s.op.find_sheet("w",XY)
    sheet.activate()
    require(s.op.lt_exec(f"stTemp0=col(C)[1];col(C)[1]=col(C)[{j+1}];"
                         f"col(C)[{j+1}]=stTemp0;run -p au;doc -uw;"),"Cannot edit source temperatures")
    s.kinetic_edits = {("temperature",0):t[j], ("temperature",j):t[0]}
    native_fit.recalculate_copy(s)
    graph=style_graph(s, plan, s.op.find_graph(GRAPH))
    del sheet,graph
    target=s.save(probes/"temperature-only.opju")
    s.reopen(target)
    replay=observe(s)
    compare(replay,plan,temperature_swap=True)
    a,b=reopened["kinetics"],replay["kinetics"]
    require(a["rate"]==b["rate"] and a["y"]==b["y"] and
            a["x"][0]==b["x"][j] and a["x"][j]==b["x"][0] and a["x"][0]!=b["x"][0]
            and replay["fit"]["uid"]==reopened["fit"]["uid"],"Temperature-only probe failed")
    persist(probes/"temperature-only.json",replay)
    s.restore_values=True
    s.reopen(pristine)
    require(observe(s)==reopened, "Restoration after temperature edit failed")
    return dict(worksheet_rows=[1,j+1],swapped_column="C",changed_axes=["X"],
                unchanged_rates=True,edited_sha256=file_hash(target),physical=replay["physical"])


def check_prediction_edit(s,plan,probes,pristine,reopened,*,qc=False,edge=None):
    """Edit a response without touching the standards, then restore from the immutable copy."""
    inv=plan["data_analysis"]["inverse"]
    test=native_inverse.change_response(s,inv,qc=qc,edge=edge)
    name="limit" if edge is not None else "qc" if qc else "unknown"
    changed=s.save(probes/(name+".opju"))
    s.reopen(changed)
    state=observe(s)
    persist(probes/(name+".json"),state)
    compare(state,plan,reading_edit=test)
    require(state["fit"]==reopened["fit"] and state["plots"]==reopened["plots"],
            "A nonstandard sample changed the fit")
    before=reopened["prediction"]["columns"]
    after=state["prediction"]["columns"]
    if qc:
        require(set(after["E"])=={3} and all(v is None for k in "FGHI" for v in after[k]),
                "A failing quality control left reportable unknown values")
    else:
        i=after["J"].index(test["source_row"])
        if edge is not None:
            require(after["AF"][i]==0 and after["E"][i]==4 and all(after[k][i] is None for k in "FGHI"),
                    "An edited limiting transmittance requires a fresh source check")
        else:
            require(after["F"][i] is not None and after["F"][i]!=before["F"][i],
                    "Editing this reading did not update the concentration")
        require(all(before[k][j]==after[k][j] for k in before for j in range(len(before[k])) if i!=j),
                "Changing a sample failed to update its own result in isolation")
    s.restore_values=True
    s.reopen(pristine)
    require(observe(s)==reopened,"Unmodified predictions failed to restore")
    return dict(**test,sha256=file_hash(changed),checked=True)


def exercise(s, out, plan):
    if "job" in plan["data_analysis"]:
        from .native_job import exercise as sample_exercise
        return sample_exercise(s,out,plan)
    g = build(s, plan)
    before = observe(s)
    persist(out / "before.json", before)
    compare(before, plan)
    project = s.save(out / "project.opju")
    sha = file_hash(project)
    generated = {"project.opju": sha}
    if s.column_width or s.wide_page:
        expected = ({"XB": 18, "YL": 18, "OA_Title": 22} if s.wide_page else
                    {"XB": 25, "YL": 25, "OA_Title": 28})
        if "plots" in before:
            expected["Legend"] = 16 if s.wide_page else 24
        require(before["page_fonts"] == expected, f"Native font readback differs {before['page_fonts']}")
    pdf_name = page_layout.ORIGIN_PDF if s.column_width else "graph.pdf"
    for name in ("graph.png", pdf_name):
        s.check("export " + name)
        destination = out / name
        require(not destination.exists(), "Output already exists")
        result = page_layout.export_figure(s, g, destination)
        require(
            result and destination.is_file() and destination.stat().st_size > 0, "Origin export failed"
        )
        generated[name] = file_hash(out / name)
    frame = page_layout.verify_original(out/pdf_name, generated[pdf_name], before["page_geometry"])
    if s.column_width:
        generated.update(page_layout.finish(out, generated[page_layout.ORIGIN_PDF]))
    elif s.wide_page:
        generated.update(page_layout.finish_wide(out, generated, before["page_geometry"]))
    del g
    probes = out / "reopen"
    probes.mkdir()
    copy = probes / "original.opju"
    shutil.copyfile(project, copy)
    s.reopen(copy)
    reopened = observe(s)
    persist(probes / "readback.json", reopened)
    compare(reopened, plan)
    if s.column_width or s.wide_page:
        require(reopened["page_fonts"] == before["page_fonts"], "Reopening changed the label sizes")
    require(before["page_geometry"] == reopened["page_geometry"], "重新打开图页时布局改变")
    checks = {}
    if s.half_width:
        states = native_errors.prove_pairs(s, reopened["errors"])
        checks.update(error_parent_states=states, error_pairs=len(reopened["errors"]),
                      visibility_policy="managed_pair_on_verification_copy")
        persist(probes / "error-parents.json", states)
        require(observe(s) == reopened, "Plot changed after restoring error parent visibility")
    if s.dual_errors:
        checks["width_only_edit"] = check_width_edit(s,plan,probes,copy,reopened)
        checks["center_only_edit"] = check_center_edit(s,plan,probes,copy,reopened)
    if s.arrhenius:
        checks["temperature_edit"]=check_temperature_edit(s,plan,probes,copy,reopened)
    if "inverse" in plan["data_analysis"]:
        checks["inverse_unknown"]=check_prediction_edit(s,plan,probes,copy,reopened)
        edge=native_inverse.limit_probe(plan["data_analysis"])
        if edge is not None:
            checks["inverse_limit"]=check_prediction_edit(s,plan,probes,copy,reopened,edge=edge)
        if plan["data_analysis"]["inverse"]["qc"]:
            checks["inverse_qc"]=check_prediction_edit(s,plan,probes,copy,reopened,qc=True)
    s.check("probe")
    op = s.op
    graph = op.find_graph(GRAPH)
    first = (reopened["plots"][0] if "plots" in reopened else reopened)["y"][0]
    changed = 0.125 if first == 0 else 0.0
    if s.linear_fit and not s.arrhenius:
        others = reopened["plots"][0]["y"][1:]
        if all(y == changed for y in others):
            changed = 0.25 if first != 0.25 else 0.5
    if "inverse" in plan["data_analysis"]:
        changed=native_inverse.changed_standard(plan["data_analysis"])
    sheet = op.find_sheet("w", XY)
    s.check("edit-copy")
    sheet.activate()
    changed_h = None
    if s.repeated:
        changed,changed_h=native_replicates.edit_input(s,sheet)
        checks["raw_input_edit"]=s.stats_edit
    elif s.arrhenius:
        changed=native_kinetics.edit_rate(s,sheet,plan["data_analysis"])
    elif "optical" in plan["data_analysis"]:
        changed=native_optical.edit_standard(s,sheet,changed)
        checks["transmittance_edit"]=dict(s.optical_edit)
    else:
        require(op.lt_exec(f"col(B)[1]={changed};"), "副本数值编辑失败")
        s.y_override = changed
    if s.half_width:
        s.check("edit-half-width-copy")
        first_h = reopened["errors"][0]["h"][0]
        if not s.repeated:
            changed_h = 0.125 if first_h != 0.125 else 0.25
            require(op.lt_exec(f"col(C)[1]={changed_h};"), "副本半宽编辑失败")
            s.h_override = changed_h
        checks["modified_first_h"] = [first_h, changed_h]
        s.check("adjust-edited-extent")
        graph.activate()
        graph[0].rescale()
        native_errors.ensure_extent(graph[0], native_errors.verify_rows(plan["data_analysis"], changed, changed_h))
        graph = style_graph(s, plan, graph)
    if s.linear_fit:
        native_fit.recalculate_copy(s)
        if "inverse" in plan["data_analysis"]:
            native_inverse.recalculate(s)
        # FitLinear owns the auto-generated legend. Re-apply the chosen style after running it.
        graph = style_graph(s, plan, op.find_graph(GRAPH))
    graph[0].axis("x").title = "Studio edit check"
    del sheet, graph
    edited = s.save(probes / "edited.opju")
    s.reopen(edited)
    check = observe(s)
    persist(probes / "edited.json", check)
    compare(check, plan, changed, changed_h)
    if s.repeated:
        require(check["y"][1:]==reopened["y"][1:] and check["y"][0]!=first and
                check["statistics"]["mapping"]==reopened["statistics"]["mapping"],
                "修改原始读数影响了其他水平或原始映射")
        if s.half_width:
            require(check["errors"][0]["h"][1:]==reopened["errors"][0]["h"][1:]
                    and check["errors"][0]["h"][0]!=reopened["errors"][0]["h"][0],
                    "修改后统计误差未按独立水平更新")
    if s.wide_page:
        require(check["page_fonts"] == reopened["page_fonts"] and
                check["page_geometry"]["ratio"] == reopened["page_geometry"]["ratio"],
                "编辑副本后宽屏比例或字号发生变化")
    if s.half_width:
        checks["edited_pair_states"] = native_errors.prove_pairs(s, check["errors"])
        require(observe(s) == check, "The edited error copy changed during visibility verification")
    if s.linear_fit:
        if "inverse" in plan["data_analysis"]:
            prior=reopened["prediction"]["columns"]
            after=check["prediction"]["columns"]
            require(prior["C"]==after["C"] and (prior["R"]!=after["R"] or prior["S"]!=after["S"]),
                    "Updating the standard did not refresh the inverse model")
            checks["inverse_standard"]=dict(cell="XYData!D1" if "optical" in plan["data_analysis"] else "XYData!B1",
                before=first,after=changed,
                status_before=prior["E"],status_after=after["E"],checked=True)
        if s.arrhenius:
            a,b=reopened["kinetics"],check["kinetics"]
            require(a["x"]==b["x"] and a["temperature"]==b["temperature"] and
                    a["rate"][0]!=b["rate"][0] and a["rate"][1:]==b["rate"][1:] and
                    a["y"][0]!=b["y"][0] and a["y"][1:]==b["y"][1:] and b["y"][0]==changed,
                    "The source rate edit did not propagate in isolation")
            checks["rate_edit"]=dict(worksheet_row=1,column="D",raw=[a["rate"][0],b["rate"][0]],
                                     unchanged_temperatures=True, physical=check["physical"])
        uid = reopened["fit"]["uid"]
        require(uid == before["fit"]["uid"] == check["fit"]["uid"], "Analysis identifier changed")
        probe = native_fit.probe_parameter(s, uid)
        persist(probes / "parameter.json", probe)
    elif "plots" in check:
        require(check["plots"][1:] == reopened["plots"][1:], "非目标系列发生变化")
    s.check("before-restore")
    # Verify edited state up to the project switch, then require the original values.
    s.restore_values = True
    s.reopen(copy)
    restored = observe(s)
    persist(probes / "restored.json", restored)
    compare(restored, plan)
    require(reopened == restored and file_hash(copy) == sha == file_hash(project), "原工程或核验副本变化")
    if s.repeated:
        generated.update(native_replicates.reports(plan,restored,check,out))
    elif s.arrhenius:
        report=native_kinetics.summary(plan["data_analysis"],restored,probe,checks)
        persist(out / "arrhenius.json", report)
        generated["arrhenius.json"] = file_hash(out / "arrhenius.json")
        with (out / "arrhenius.txt").open("x",encoding="utf-8",newline="\n") as f:
            f.write(native_kinetics.report_text(report))
        generated["arrhenius.txt"]=file_hash(out/"arrhenius.txt")
    elif s.linear_fit:
        persist(out / "calibration.json", native_fit.summary(plan["data_analysis"], restored["fit"], probe))
        generated["calibration.json"] = file_hash(out / "calibration.json")
        if "inverse" in plan["data_analysis"]:
            generated.update(native_inverse.reports(plan,restored,checks,out))
    if "optical" in plan["data_analysis"]:
        generated.update(native_optical.reports(plan,restored,checks,out))
    return dict(
        project_sha256=sha,
        generated_sha256=generated,
        pdf_frames={pdf_name: frame},
        edited_sha256=file_hash(edited),
        readback=True,
        modified_first_y=[first, changed],
        saved_and_reopened=True,
        original_restored=True,
        plot_row_count=len(reopened["x"]),
        series_count=len(bindings(plan)),
        edited_series=1,
        untouched_series=list(range(2, len(bindings(plan)) + 1)),
        type="Origin FitLinear" if s.linear_fit else "Origin "+plan["chart_semantics"]["kind"],
        inputs_preserved=True,
        **checks,
    )


def run(folder, expected_receipt, *, workspace=None):
    from .guard import single_worker
    if workspace is not None:
        from .workspace import safe_job
        safe_job(workspace,folder)
    def selected_plan():
        return revalidate(folder) if workspace is None else revalidate(folder,runs=workspace)

    require(
        (folder / "confirmation.json").is_file()
        and file_hash(folder / "confirmation.json") == expected_receipt,
        "确认摘要已改变",
    )
    evidence = dict(status="blocked", native_execution="NOT_EXECUTED", visual_review="pending")
    try:
        with (folder / "started").open("x", encoding="utf8") as f:
            f.write(expected_receipt)
    except FileExistsError:
        raise ValueError("此回执已使用") from None
    try:
        with single_worker():
            plan = selected_plan()
            evidence["plan_id"] = plan["plan_id"]
            row_sha = file_hash(folder / "rows.csv")
            validate_xy(plan, folder)
            require(file_hash(folder / "confirmation.json") == expected_receipt, "确认已变化")
            require(plan == selected_plan(), "启动前计划有变更")
            session = checked_session(folder, plan)
            try:
                with session as s:
                    evidence.update(native_execution="STARTED", origin_version=s.op.lt_float("@V"))
                    require(plan == selected_plan(), "激活期间源数据有变化")
                    facts = exercise(s, folder, plan)
                    evidence.update(facts)
                    # Capture immediately after each Origin operation, before closing the session.
                    generated = dict(facts["generated_sha256"])
                    require(
                        set(generated) == set(generated_names(plan))
                        and facts["project_sha256"] == generated["project.opju"],
                        "原生生成摘要缺失或不一致",
                    )
                    hashes = {**generated, "rows.csv": row_sha}

                    def verify_sources():
                        require(
                            file_hash(folder / "confirmation.json") == expected_receipt
                            and all(file_hash(folder / n) == h for n, h in hashes.items()),
                            "生成、验证与交付之间检测到文件变化，已停止发布",
                        )

                    verify_sources()
            finally:
                evidence["cleanup"] = session.cleanup
                if session.used and any(e["event"] == "activate" for e in session.events):
                    evidence["native_execution"] = "ATTEMPTED"
            require(
                session.cleanup.get("api_close") == "passed"
                and session.cleanup.get("exit_attempts") == 1,
                "未确认自有会话正常退出",
            )
            verify_sources()
            require(plan == selected_plan(), "运行期间源数据有变化")
            files = plan["delivery"]["files"]
            stage = folder / "selected.tmp"
            stage.mkdir()
            for name in files:
                with (folder / name).open("rb") as source, (stage / name).open("xb") as output:
                    shutil.copyfileobj(source, output)
                require(file_hash(stage / name) == hashes[name], "交付复制失败")
            verify_sources()
            require(all(file_hash(stage / n) == hashes[n] for n in files), "发布前暂存文件变化")
            stage.rename(folder / "delivery")
            verify_sources()
            require(all(file_hash(folder / "delivery" / n) == hashes[n] for n in files), "发布后文件变化")
            evidence.update(
                status="NATIVE_VERIFIED_VISUAL_PENDING",
                native_execution="FINISHED",
                files=files,
                sha256=hashes,
            )
    except BaseException as exc:
        evidence.update(status="failed", error=str(exc) or type(exc).__name__)
        raise
    finally:
        persist(folder / "evidence.json", evidence)
