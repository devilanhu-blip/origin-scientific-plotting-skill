"""Compile ordered, shared-X plots without importing a rendering backend."""
import hashlib
import json
import re
import unicodedata
from . import arrhenius, continuous, inverse, optical, partitions, phases, replicates
from .scientific_checks import check_selection, _original_checks, _published_checks

from .calibration import FIELDS, MIN_STANDARDS, calibrate, filter_standards, validate_calibration
from .half_width import FIELDS as ERROR_FIELDS, bind_error, validate_error, bind_dual, dual_options
from .source import UNKNOWN_UNITS, describe, issue, selected_rows, unit_key
from .style_presets import StyleLibrary, apply_style, check as check_style, valid_order
from .traces import (grouped, grouped_axes, trace_options, collect_grouped, map_traces,
                     paired, paired_axes, collect_paired)

VERSION = "P3"
MIN_ROWS = 2
PRESETS = {"clean": ("#0072B2", 5.0), "mono": ("#000000", 5.0), "talk": ("#174C80", 8.0)}
EXTRA_COLORS = {
    "clean": ("#D55E00", "#009E73","#AA4499","#8C6D31","#336633"),
    "mono": ("#000000",)*5,
    "talk": ("#B54E12", "#49753A","#763D8D","#945126","#166A72"),
}
MARKERS = (("circle", "solid"), ("square", "open"), ("triangle", "solid"),
           ("circle","open"),("square","solid"),("triangle","open"))
KINDS = ("scatter", "line", "linesymbol")
LINE_PATTERNS = ("solid", "dash", "dot")
UNSUPPORTED = {
    "weight": "暂不支持权重",
    "weights": "暂不支持权重",
    "fix_intercept": "暂不支持固定截距",
    "intercept": "暂不支持截距设置",
    "x_range": "暂不支持拟合区间",
    "range": "暂不支持区间选择",
    "fit_range": "暂不支持拟合区间",
    "y_error": "请用 error_column、error_source 和 error_definition 指定绝对 Y 半宽",
    "error_bars": "请用 error_column、error_source 和 error_definition 指定绝对 Y 半宽",
    "branch_by": "请使用明确的原行分段范围",
    "sort": "本版仅保留原始行序",
    "fit": "仅支持无拟合、显式标准曲线或一级 Arrhenius 分析",
    "model": "请使用 fit=calibration 明确选择标准曲线",
    "extrapolate": "标准曲线只覆盖选中标准的 X 范围",
    "exclude": "不得从已选标准中删点",
}
ALLOWED = {
    "optical",
    "phases",
    "inverse",
    "replicates",
    "partition",
    "job",
    *arrhenius.FIELDS,
    *FIELDS,
    *ERROR_FIELDS,
    "error_columns",
    "group_by",
    "group_values",
    "x",
    "y",
    "x_unit",
    "x_quantity",
    "y_unit",
    "y_quantity",
    "labels",
    "data_kind",
    "preset",
    "style_overrides",
    "style_order",
    "style_ref",
    "formats",
    "page",
    "expected_sha256",
    "expected_range_sha256",
    "sheet",
    "cell_range",
    "kind",
    "connect",
    "connect_reason",
    "segments",
}


def digest(value):
    encoded = json.dumps(
        value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def unsupported(key, location):
    reason = UNSUPPORTED.get(key)
    if reason:
        return issue("UNSUPPORTED_OPTION", location, reason + "。")
    return issue("UNKNOWN_FIELD", location, f"未登记的请求字段「{key}」。")


def validate_options(request):
    if "requirements" in request:
        from .requirements import validate
        try:
            validate(request["requirements"])
        except SourceError as exc:
            yield exc.diagnostic
        request={k:v for k,v in request.items() if k!="requirements"}
    yield from optical.options(request)
    yield from phases.options(request,check_label)
    yield from inverse.options(request)
    yield from replicates.options(request)
    yield from partitions.options(request,check_label)
    if "style_order" in request and (not valid_order(request["style_order"])
            or (not {"partition","phases"}.intersection(request) and len(request["style_order"])>3)):
        yield issue("STYLE_ORDER","style_order","画笔顺序须为从 1 起的完整整数排列，不得重复或遗漏。")
    yield from continuous.options(request,check_label)
    yield from arrhenius.options(request)
    yield from dual_options(request)
    yield from trace_options(request)
    for key, value in request.items():
        if key in ALLOWED:
            continue
        if key == "fit":
            if value in ("none", "calibration","arrhenius") or value == {"model": "none"}:
                continue
            if isinstance(value, dict) and value:
                for field, option in value.items():
                    if field != "model" or option != "none":
                        yield unsupported(field, f"fit.{field}")
                continue
        yield unsupported(key, str(key))
    preset = request.get("preset", "clean")
    if not isinstance(preset, str) or preset not in PRESETS:
        yield issue("PRESET", "preset", "可选 clean、mono 或 talk。")
    formats = request.get("formats", ["png", "pdf"])
    if (
        not isinstance(formats, list)
        or not formats
        or any(f not in ("png", "pdf") for f in formats)
        or len(set(formats)) != len(formats)
    ):
        yield issue("FORMATS", "formats", "请选择 PNG、PDF 或两者，每种格式仅列一次。")
    elif "page" in request:
        if request["page"] not in ("85mm","16:9"):
            yield issue("PAGE", "page", "请选择 85mm 单栏或 16:9 宽屏，使用原生默认页请省略此选项。")
        elif request["page"]=="85mm" and "pdf" not in formats:
            yield issue("PAGE_REQUIRES_PDF", "formats", "85 mm 为 PDF 页面宽度，请选择 PDF 或两种图件。")
    if "data_kind" in request and request["data_kind"] not in ("SIMULATED", "MEASURED", "PROCESSED"):
        yield issue("DATA_KIND", "data_kind", "数据类别应为 SIMULATED、MEASURED 或 PROCESSED。")


def validate_kind(source, request):
    if source.get("simulated") and request.get("data_kind") in ("MEASURED", "PROCESSED"):
        return issue("SIMULATED_SOURCE", "data_kind", "已标注的模拟材料或随附示例必须保留 SIMULATED 类别。")


def unit_evidence(source, request, diagnostics):
    """Expose all selected headers with their original spellings and physical coordinates."""
    for diagnostic in diagnostics:
        if "columns" in diagnostic:
            continue
        if diagnostic["code"] not in {"UNIT_REQUIRED", "UNIT_INVALID", "UNIT_CONFLICT",
                                      "UNIT_MISMATCH", "UNIT_UNCONFIRMED", "ERROR_UNIT"}:
            continue
        role = diagnostic["location"].split("_", 1)[0]
        field = "error_column" if role == "error" else role
        selected = request.get(field)
        headers = list(selected) if isinstance(selected, list) else [selected]
        if role == "error":
            headers.insert(0, request.get("y"))
        diagnostic["requested_unit"] = request.get(role + "_unit")
        diagnostic["columns"] = [
            {k: v for k, v in source["columns"][source["headers"].index(header)].items()
             if k != "segment_candidates"}
            for header in headers if header in source["headers"]
        ]


def select_axis(source, request, role, diagnostics):
    field = "error_column" if role == "error" else role
    header = request.get(field)
    if role == "error" and (not isinstance(header, str) or header not in source["headers"]):
        diagnostics.append(issue("ERROR_COLUMN", field, "请指定本表内半宽列的完整表头。"))
        return
    if header is None or header == "":
        diagnostics.append(issue("AXIS_REQUIRED", role, f"请按表头确认 {role.upper()} 轴。"))
        return
    if isinstance(header, list):
        diagnostics.append(issue("SINGLE_AXIS", role, "每个绑定需要一个完整列名。"))
        return
    if header not in source["headers"]:
        diagnostics.append(issue("COLUMN_MISSING", role, f"表中找不到完整列名「{header}」。"))
        return
    column = source["columns"][source["headers"].index(header)].copy()
    # Suggestions are inspected separately. Only an explicit selection enters the plan.
    column.pop("segment_candidates", None)
    hints = column.pop("unit_hints", [])
    column.pop("unit_key", None)
    location = f"{role}_unit column[{column['column']}] {header}"
    if column.get("unit_conflict"):
        units = "、".join(column["unit_conflict"])
        diagnostics.append(issue("UNIT_CONFLICT", location, f"表头有多个冲突单位 {units}，请核对原表及量级。"))
        return
    embedded = column["unit"]
    specified = request.get(f"{role}_unit")
    if specified is not None and not isinstance(specified, str):
        diagnostics.append(issue("UNIT_INVALID", location, "单位必须是文字。"))
        return
    explicit = specified.strip() if specified is not None else None
    unit = explicit if explicit is not None else embedded
    if unit is None or unit.casefold() in UNKNOWN_UNITS:
        diagnostics.append(issue("UNIT_REQUIRED", location, "请确认单位，无量纲请明确填写 1。"))
        return
    compare = arrhenius.canonical if request.get("fit")=="arrhenius" else unit_key
    if explicit is not None:
        for observed in column.get("header_units", []):
            if compare(observed) != compare(explicit):
                diagnostics.append(
                    issue("UNIT_CONFLICT", location,
                          f"表头单位 {observed} 与指定单位 {explicit} 冲突。请逐列核对或先按依据换算后另存。")
                )
                return
    if any(compare(v) != compare(unit) for v in hints):
        diagnostics.append(issue("UNIT_UNCONFIRMED", location,
                                 f"标注「{'、'.join(hints)}」含义待核对，不能直接指定为 {unit}。"
                                 "若为样品或批号，请在列标题中写明后再选。"))
        return
    return {
        **column,
        "unit": unit,
        "unit_source": "request" if explicit is not None else "header",
        "role_source": "request",
    }


def valid_label(value):
    return (
        isinstance(value, str)
        and value.strip().casefold() not in UNKNOWN_UNITS
        and len(value.splitlines()) == 1
        and not any(unicodedata.category(char).startswith("C") for char in value)
        and not re.search(r"\\|[%$]\(|%[\[$@A-Za-z]", value)
    )


def check_label(label, location, seen, diagnostics):
    if not valid_label(label):
        diagnostics.append(issue("INVALID_LABEL", location, "请填写明确的单行图例，并去除占位词或 Origin 特殊标记。"))
        return
    width = sum(2 if unicodedata.east_asian_width(c) in ("F", "W") else 1 for c in label.strip())
    if width > 20:
        diagnostics.append(issue("LABEL_WIDTH", location, "图例最多 10 个汉字或 20 个半角字符，请手动缩短。"))
    key = unicodedata.normalize("NFKC", " ".join(label.split()))
    if key in seen:
        diagnostics.append(issue("DUPLICATE_LABEL", location, f"与 {seen[key]} 的图例重名。"))
    seen[key] = location


def shared_axis(request, axes, diagnostics):
    quantity = request.get("y_quantity")
    if not valid_label(quantity):
        diagnostics.append(issue("Y_QUANTITY_REQUIRED", "y_quantity", "请确认各系列表示同一物理量并填写共同 Y 量名。"))
    elif describe(quantity, 0).get("header_units"):
        diagnostics.append(issue("Y_QUANTITY_UNIT", "y_quantity", "共同量名与单位请分别填写。"))
    labels = request.get("labels")
    if labels is None:
        diagnostics.append(issue("LABELS_REQUIRED", "labels", "请按选列顺序确认各系列的图例标签。"))
    elif not isinstance(labels, list) or len(labels) != len(request["y"]):
        diagnostics.append(issue("LABEL_COUNT", "labels", "每个 Y 必须恰好对应一个图例标签。"))
    else:
        seen = {}
        for index, label in enumerate(labels):
            check_label(label, f"labels[{index}]", seen, diagnostics)
    if not axes:
        return
    first = axes[0]
    for axis in axes[1:]:
        unit, reference = axis["unit"], first["unit"]
        if unit_key(unit) != unit_key(reference):
            diagnostics.append(
                issue(
                    "UNIT_MISMATCH",
                    f"y_unit column[{axis['column']}] {axis['header']}",
                    f"单位 {unit} 与第 {first['column']} 列的 {reference} 不一致，共轴绘图不进行换算。",
                )
            )
    if not diagnostics:
        return dict(quantity=quantity.strip(), unit=first["unit"], quantity_source="request")


def select_y_axes(source, request, x, diagnostics):
    headers = request.get("y")
    multiple = isinstance(headers, list)
    if multiple and not 2 <= len(headers) <= 3:
        diagnostics.append(issue("SERIES_COUNT", "y", "多系列需要两个或三个不同的 Y 列，单系列请用一个列名。"))
        return [], None
    if not multiple:
        for key in ("y_quantity", "labels"):
            if key in request:
                diagnostics.append(issue("MULTI_ONLY", key, "该字段只适用于多个 Y 列。"))
        headers = [headers]
    axes = []
    for index, header in enumerate(headers):
        location = f"y[{index}]" if multiple else "y"
        if multiple and (not isinstance(header, str) or not header.strip()):
            diagnostics.append(issue("INVALID_COLUMN", location, "需要一个完整的 Y 列名。"))
            continue
        if header in headers[:index]:
            diagnostics.append(issue("DUPLICATE_Y", location, f"重复绑定 Y 列「{header}」。"))
            continue
        if x and header == x["header"]:
            diagnostics.append(issue("SAME_COLUMN", location, f"X 和 Y 不能共用列「{header}」。"))
            continue
        axis = select_axis(source, {**request, "y": header}, "y", diagnostics)
        if axis:
            axes.append(axis)
    if multiple:
        return axes, shared_axis(request, axes, diagnostics)
    return axes, axes[0] if axes else None


def conflicting_reason(reason):
    """Catch literal contradictions, without guessing the scientific intent of a sentence."""
    text = unicodedata.normalize("NFKC", reason).casefold().strip(" \t\r\n。.!?,;:！？")
    if text in {"true", "false", "yes", "no", "on", "off", "0", "1", "是", "否", "无", "暂无", "待填写"}:
        return "请说明相邻观测为何可以连接，布尔值或占位词不能作为依据。"
    for part in re.split(r"[,;。!?:\r\n]+", text):
        clause = "".join(part.split())
        # Scope matters: “跨段不连线” and “不按 X 排序” preserve the requested behaviour.
        if re.fullmatch(
            r"(?:请|要求|明确要求)?(?:不|不要|不应|不得|不能|不允许|不需要|禁止|无需|请勿|勿|拒绝)"
            r"(?:进行)?(?:连线|连接|连结|相连|连点|画线)(?:全部|相邻|各个|所有)?"
            r"(?:观测点|数据点|采样点|测量点|实验点|点|观测值|数据|各点)?",
            clause,
        ) or clause in {"只画散点", "仅散点", "仅画散点", "donotconnect", "noconnection", "nolines"}:
            return "依据明确排除了连线，请改为散点或重新核对连接依据。"
        if re.match(
            r"^(?:请|要求)?(?:先)?(?:按|按照|根据|依)?(?:x轴?|横轴|横坐标|自变量)?(?:值)?(?:的)?"
            r"(?:从小到大|从大到小|由小到大|由大到小|升序|降序|倒序|逆序|反向)?"
            r"(?:(?:重新)?排序|重排|sortbyx)(?:$|后|再|并|然后|连|画|绘)",
            clause,
        ) or re.fullmatch(
            r"(?:请)?(?:按|按照|根据|依)(?:x轴?|横轴|横坐标|自变量)(?:值)?"
            r"(?:从小到大|从大到小|由小到大|由大到小|升序|降序|倒序|逆序)(?:依次)?(?:连线|连接|连点|画线).*",
            clause,
        ):
            return "依据要求改变观测顺序，本版仅按原始采集顺序连接。"
    return None


def check_connection(request, diagnostics):
    kind = request.get("kind", "scatter")
    if kind not in KINDS:
        diagnostics.append(issue("CHART_KIND", "kind", "请选择 scatter、line 或 linesymbol。"))
    elif kind == "scatter":
        if request.get("connect", False) is not False:
            diagnostics.append(issue("UNSUPPORTED_OPTION", "connect", "散点图不连线，请先选择折线或点线。"))
        if "connect_reason" in request:
            diagnostics.append(issue("CONNECTION_CONFLICT", "connect_reason", "散点请求不能附带连线依据。"))
    else:
        if request.get("connect") is not True:
            field = "connect" if "connect" in request else "kind"
            diagnostics.append(issue("CONNECT_REQUIRED", field, "折线或点线须显式确认 connect=true，按原始观测顺序连接。"))
        reason = request.get("connect_reason")
        if (not isinstance(reason, str) or reason.strip().casefold() in UNKNOWN_UNITS
                or len(reason) > 500 or not any(char.isalnum() for char in reason)):
            diagnostics.append(issue("REASON_REQUIRED", "connect_reason", "请给出按原始观测顺序连线的明确依据，最多 500 字。"))
        elif conflict := conflicting_reason(reason):
            diagnostics.append(issue("CONNECTION_CONFLICT", "connect_reason", conflict))
    return kind


def compile_segments(request, lines, diagnostics):
    """Map physical CSV record starts to one-based inclusive worksheet rows."""
    if "segments" not in request:
        return []
    parts = request["segments"]
    if isinstance(request.get("y"), list):
        diagnostics.append(issue("UNSUPPORTED_OPTION", "segments", "仅单个 Y 列可以分段。"))
        return []
    if not isinstance(parts, list) or not 2 <= len(parts) <= 3:
        diagnostics.append(issue("SEGMENT_COUNT", "segments", "请指定两个或三个完整的连续分段。"))
        return []
    positions = {line: number for number, line in enumerate(lines, 1)}
    result = []
    labels = {}
    next_row = 1
    for index, part in enumerate(parts):
        field = f"segments[{index}]"
        if not isinstance(part, dict) or set(part) != {"start", "end", "label"}:
            diagnostics.append(issue("SEGMENT_FIELDS", field, "每段只需且必须提供 start、end、label。"))
            return []
        check_label(part["label"], field + ".label", labels, diagnostics)
        for boundary in ("start", "end"):
            value = part[boundary]
            if type(value) is not int or value not in positions:
                diagnostics.append(issue("SEGMENT_BOUNDARY", f"{field}.{boundary}", "边界必须是 CSV 中一条观测的物理起始行号。"))
                return []
        first = positions[part["start"]]
        last = positions[part["end"]]
        if first != next_row:
            diagnostics.append(issue("SEGMENT_ORDER", field + ".start", "分段应按原始行序覆盖全部观测，不能跳过或重用观测。"))
            return []
        if last <= first:
            diagnostics.append(issue("SEGMENT_LENGTH", field + ".end", "每段至少两条观测，结束行须在起始行之后。"))
            return []
        result.append(dict(id=f"s{index+1}", label=part["label"], start=part["start"],
                           end=part["end"], first=first, last=last))
        next_row = last + 1
    if next_row != len(lines) + 1:
        diagnostics.append(issue("SEGMENT_COVERAGE", field + ".end", "最后一段须覆盖最后一条观测。"))
        return []
    return result


def appearance(preset, count, kind, segmented):
    color, size = PRESETS[preset]
    style = dict(
        preset=preset,
        revision=1,
        role="data_points",
        color=color,
        symbol="circle",
        fill="solid",
        symbol_size=size,
    )
    if count > 1:
        colors = (color, *EXTRA_COLORS[preset])
        style["series"] = [
            dict(
                id=("s" if segmented else "y") + str(i+1),
                role="data_points",
                color=colors[i],
                symbol=symbol,
                fill=fill,
                symbol_size=size,
            )
            for i, (symbol, fill) in enumerate(MARKERS[:count])
        ]
    if kind != "scatter":
        width = 2.5 if preset == "talk" else 1.5
        style.update(line=LINE_PATTERNS[0], line_width=width)
        for index, slot in enumerate(style.get("series", [])):
            slot.update(line=LINE_PATTERNS[index%len(LINE_PATTERNS)], line_width=width)
    return style


def compile_plan(snapshot, request, *, runs=None):
    if "requirements" not in request:
        return _assemble(snapshot,request,runs,check_selection)
    from .requirements import attach, diagnostics, evaluate, validate
    spec=validate(request["requirements"])
    choice={k:v for k,v in request.items() if k!="requirements"}
    status,plan,issues=_assemble(snapshot,choice,runs,check_selection)
    if plan:
        check=evaluate(plan,spec)
        if not check["matched"]:
            return "REJECTED",None,diagnostics(check)
        attach(plan,spec)
    return status,plan,issues


def _assemble(snapshot,request,runs,checks):
    source = snapshot.source
    diagnostics = list(validate_options(request))
    is_excel = source.get("format") == "xlsx"
    if is_excel:
        if request.get("expected_range_sha256", source["range_sha256"]) != source["range_sha256"]:
            diagnostics.append(issue("RANGE_CHANGED", "expected_range_sha256", "工作表选区已改变，请重新核对。"))
    else:
        for field in ("sheet", "cell_range", "expected_range_sha256"):
            if field in request:
                diagnostics.append(issue("CSV_RANGE", field, "工作表与区域选项只用于 XLSX。"))
    if "expected_sha256" in request and request["expected_sha256"] != source["sha256"]:
        diagnostics.append(issue("SOURCE_CHANGED", "expected_sha256", "来源摘要不一致，请重新核对数据文件。"))
    if not snapshot.records:
        diagnostics.append(issue("NO_DATA", "row[2]", "只有表头，实际观测数为 0。"))
    if "data_kind" not in request:
        diagnostics.append(issue("DATA_KIND_REQUIRED", "data_kind", "请确认模拟、实验测量或已处理实验数据。"))
    elif problem := validate_kind(source, request):
        diagnostics.append(problem)
    if "job" in request:
        return _assemble_job(snapshot,request,diagnostics,runs,checks)
    stats="replicates" in request
    if stats:
        if any(d["code"].startswith("REPLICATE_") for d in diagnostics):
            pending=all(d["code"] in ("DATA_KIND_REQUIRED","REPLICATE_REQUIRED") for d in diagnostics)
            return "NEEDS_CONFIRMATION" if pending else "REJECTED",None,diagnostics
        x,y,ys=replicates.axes(snapshot,request,diagnostics,select_axis,valid_label)
    elif grouped(request):
        x,y = grouped_axes(source,request,diagnostics,select_axis,check_label)
        ys = [y]
    elif paired(request):
        x,y,pairs = paired_axes(source,request,diagnostics,select_axis,check_label,valid_label)
        ys = pairs["y"]
    else:
        x = select_axis(source, request, "x", diagnostics)
        ys, y = select_y_axes(source, request, x, diagnostics)
    kind = check_connection(request, diagnostics)
    segments = compile_segments(request, source["record_lines"], diagnostics)
    kinetic = request.get("fit")=="arrhenius"
    if kinetic:
        diagnostics.extend(arrhenius.validate_axes(x,y))
    else:
        diagnostics.extend(validate_calibration(request, source))
    error = None
    if any(key in request for key in ERROR_FIELDS):
        error = select_axis(source, request, "error", diagnostics)
        diagnostics.extend(validate_error(request, error, y))
    dual = []
    if "error_columns" in request and not list(dual_options(request)):
        for i,item in enumerate(request["error_columns"]):
            local = dict(x=request.get("x"),y=request["y"][i],error_column=item["header"],
                         error_source=item["source"],error_definition=item["definition"])
            if "unit" in item:
                local["error_unit"]=item["unit"]
            problems = []
            column = select_axis(source,local,"error",problems)
            problems.extend(validate_error(local,column,ys[i] if len(ys)==2 else None))
            unit_evidence(source,local,problems)
            for problem in problems:
                field, sep, detail = problem["location"].partition(" ")
                attribute = "header" if field=="error_column" else field.removeprefix("error_")
                problem["location"]=f"error_columns[{i}].{attribute}{sep}{detail}"
            diagnostics.extend(problems)
            dual.append(column)
    if not diagnostics or (all(d["code"].endswith("_REQUIRED") for d in diagnostics)
                           and not any(d["code"]=="PHASE_REQUIRED" for d in diagnostics)):
        diagnostics.extend(checks(snapshot,request))
    if diagnostics:
        unit_evidence(source, request, diagnostics)
        pending = {
            "DATA_KIND_REQUIRED",
            "AXIS_REQUIRED",
            "UNIT_REQUIRED",
            "UNIT_UNCONFIRMED",
            "Y_QUANTITY_REQUIRED",
            "X_QUANTITY_REQUIRED",
            "LABELS_REQUIRED",
            "GROUP_REQUIRED",
            "ARRHENIUS_REQUIRED",
            "PARTITION_REQUIRED",
            "PHASE_REQUIRED",
            "INVERSE_REQUIRED",
            "OPTICAL_REQUIRED",
        }
        status = "NEEDS_CONFIRMATION" if all(d["code"] in pending or d.get("level")=="needs_review"
                                              for d in diagnostics) else "REJECTED"
        return status, None, diagnostics

    calibration = standards = analysis = None
    traces = []
    minimum = MIN_ROWS
    if stats:
        specification,rows,source_rows=replicates.calculate(snapshot,request,x,y,ys)
    elif kinetic:
        rows,source_rows,analysis=arrhenius.analyze(snapshot,request,x,y)
        minimum=3
    elif "partition" in request:
        rows,source_rows,traces=partitions.collect(snapshot,request,x,y)
    elif "phases" in request:
        rows,source_rows,traces=phases.collect(snapshot,request,x,ys)
    elif grouped(request):
        rows, source_rows, traces = collect_grouped(snapshot,request,x,y)
    elif paired(request):
        rows, source_rows, traces = collect_paired(snapshot,request,pairs)
    elif request.get("fit") == "calibration":
        measurements=snapshot
        if "optical" in request:
            measurements,y,optics=optical.convert(snapshot,request,y)
        if "inverse" in request:
            observations=inverse.read_table(measurements,request,x,y)
        rows, source_rows, calibration = calibrate(measurements, request, x, y)
        if "optical" in request:
            optical.restore(snapshot,request,optics,rows,source_rows)
        minimum = MIN_STANDARDS
    elif request.get("standards_only"):
        rows, source_rows, standards = filter_standards(snapshot, request, x, y)
    else:
        rows = list(selected_rows(snapshot, x, ys))
    enough = len(rows) >= minimum
    if not enough and not calibration:
        diagnostics.append(issue("NATIVE_MIN_ROWS", "source.row_count", "仅供离线核对，原生写表至少需要两条观测。"))
    data = {
        key: source[key] for key in ("name", "source_ref", "sha256", "encoding", "headers", "row_count")
    }
    data.update(
        data_kind=request["data_kind"],
        x=x,
        y=y,
        rows=rows,
        model="none",
        transformations=[],
        error_bindings=[],
    )
    chart = dict(
        layers=1,
        series=len(segments) or len(ys),
        **({"x_column":x["column"]} if "column" in x else {}),
        row_range=source["row_range"],
        order="source",
        kind=kind,
        connect=kind != "scatter",
        x_scale="linear",
        y_scale="linear",
    )
    if stats:
        replicates.attach(data,chart,specification,source_rows)
    elif "partition" in request:
        partitions.attach(data,chart,source_rows,traces,request)
    elif "phases" in request:
        phases.attach(data,chart,source_rows,traces,request,ys)
    elif traces:
        map_traces(request,data,chart,source_rows,traces)
    elif len(ys) == 1:
        chart["y_column"] = y["column"]
    else:
        data["ys"] = ys
        chart["y_columns"] = [axis["column"] for axis in ys]
        chart["legend"] = [
            dict(
                id=f"y{i+1}",
                label=request["labels"][i].strip(),
                column=axis["column"],
                header=axis["header"],
            )
            for i, axis in enumerate(ys)
        ]
    if chart["connect"]:
        chart["connect_reason"] = request["connect_reason"].strip()
    if segments:
        for part in segments:
            part["label"] = part["label"].strip()
        chart["segments"] = segments
        chart["legend"] = [
            dict(id=part["id"], label=part["label"], column=y["column"], header=y["header"])
            for part in segments
        ]
    style,saved = base_appearance(chart,request,runs)
    if error:
        bind_error(snapshot, request, error, data, chart)
    if dual:
        bind_dual(snapshot,request,dual,data,chart)
    if "error" in data or dual:
        style["error_color"] = style["color"]
        for slot in style.get("series", []):
            slot["error_color"] = slot["color"]
    if standards:
        data.update(source_rows=source_rows, standards=standards)
        chart.update(standard_rows=standards["standard_rows"], source_rows=standards["standard_rows"],
                     row_range=[rows[0]["source_row"],rows[-1]["source_row"]] if rows else [])
    if analysis:
        data.update(model="linear",temperature=x,rate=y,source_rows=source_rows,arrhenius=analysis,
                    transformations=["temperature_k","rate_s",arrhenius.TRANSFORM])
        for axis,label,unit in (("x","1/T","K⁻¹"),("y","ln[k/(1 s⁻¹)]","1")):
            data[axis]=dict(quantity=label,unit=unit,unit_source="derived",role_source="transform")
        chart.update(fit_rows=analysis["included_rows"],row_range=[rows[0]["source_row"],rows[-1]["source_row"]])
    if calibration:
        data.update(model="linear", source_rows=source_rows, calibration=calibration)
        if "inverse" in request:
            data["inverse"]=inverse.calculate(request,observations,data,
                optics=optics if "optical" in request and checks not in (_original_checks,_published_checks) else None)
            chart["inverse"]=True
        if "optical" in request:
            optical.attach(data,chart,optics)
        chart.update(standard_rows=calibration["standard_rows"],
                     row_range=[rows[0]["source_row"], rows[-1]["source_row"]] if rows else [])
    if calibration or analysis:
        style["fit_line"] = dict(color=EXTRA_COLORS[style["preset"]][0], line="solid",
                                 line_width=2.5 if style["preset"] == "talk" else 1.5)
    if is_excel:
        for field in ("format", "sheet", "cell_range", "range_sha256", "header_row", "column_letters"):
            data[field] = source[field]
        for group in (rows, data.get("source_rows", [])):
            for row in group:
                row["cell_refs"] = [f"{col}{row['source_row']}" for col in source["column_letters"]]
    apply_style(style, chart, request, saved)
    style["preset_sha256"] = digest(style)
    delivery = delivery_for(request)
    if stats:
        delivery["attachments"].extend(["replicates.json","replicates.txt"])
    if "inverse" in data:
        delivery["attachments"].extend(["calibration.json","inverse.json","inverse.txt"])
    if "optical" in data:
        delivery["attachments"].extend(optical.REPORTS)
    scope = calibration or standards
    if scope and scope.get("acknowledge_similar_roles") is False:
        # The picker may display the choices, but this partial state has no fit,
        # plan identity, submission token, or permission to execute.
        warning = issue("SIMILAR_ROLES", "standard_value",
                        "有近似角色未按原文匹配。请核对原行，确认保持排除或更正角色后再继续。")
        for key in ("standard_value", "role_column", "standard_rows", "excluded_rows",
                    "similar_roles", "similar_roles_sha256"):
            warning[key] = scope[key]
        warning["pending_seed"] = dict(
            data_kind=data["data_kind"], x=x, y=y, ys=None, kind=kind, connect=False,
            connect_reason="", segments=[], legend=[], error=None, style=style, delivery=delivery,
            plan_id=None, pending_roles=True,
        )
        warning["pending_seed"]["fit" if calibration else "standards"] = scope
        if "optical" in data:
            warning["pending_seed"]["optical"]=optical.original(data["optical"])
        return "NEEDS_CONFIRMATION", None, [warning]
    groups = dict(data_analysis=data, chart_semantics=chart, appearance=style, delivery=delivery)
    version = "P2" if len(ys) > 1 else "P1"
    if segments or chart["connect"]:
        version = VERSION
    if calibration:
        version = "P4"
    if error:
        version = "P5"
    if is_excel:
        version = "P6a"
    if standards:
        version = "P8"
    if dual:
        version = "P9a"
    if traces:
        version = "P9b" if grouped(request) else "P9c"
    if analysis:
        version = "P10"
    if "partition" in request:
        version = "P14a"
    if "phases" in request:
        version = "P16"
    if stats:
        version = "P14b"
    if "inverse" in data:
        version = "P15"
    if "optical" in data:
        version = "P18"
    execution = dict(
        target_engine="origin",
        capability_version=version,
        min_rows=minimum,
        row_requirement_met=enough,
        pending=[],
        native_authorized=False,
        native_status="REQUIRES_OPT_IN_AND_CONFIRMATION",
        native_execution="NOT_EXECUTED",
    )
    fitted = calibration or analysis
    if fitted and fitted["r_squared"] is None:
        execution["native_status"] = "OFFLINE_ONLY"
        diagnostics.append(issue("R_SQUARED_UNDEFINED", "fit", fitted["r_squared_reason"]))
    return seal_plan(version,groups,execution,diagnostics)


def seal_plan(version,groups,execution,diagnostics):
    schema = "studio.plan/" + version[1:]
    plan = dict(schema_version=schema, compiler_version=version, **groups, execution=execution)
    identity = digest(plan)
    plan["digests"] = {name: digest(group) for name, group in groups.items()}
    plan["plan_id"] = identity
    return "PLAN_READY" if not diagnostics else "OFFLINE_ONLY", plan, diagnostics


def base_appearance(chart,request,runs):
    saved = None
    preset = request.get("preset", "clean")
    if "style_ref" in request:
        saved = StyleLibrary(runs).read(request["style_ref"])
        check_style("preset" not in request or preset == saved["preset"],
                    "preset", "内置风格与指定的本机预设版本不一致。")
        preset = saved["preset"]
    style = appearance(preset, chart["series"], chart["kind"], bool(chart.get("segments")))
    return style,saved


def delivery_for(request):
    formats = [f for f in ("png", "pdf") if f in request.get("formats", ["png", "pdf"])]
    delivery = dict(
        page="origin_default",
        opju_required=True,
        formats=formats,
        files=["project.opju", *[f"graph.{f}" for f in formats]],
        attachments=["rows.csv", "plan.json", "evidence.json"],
    )
    if request.get("page") == "85mm":
        delivery.update(
            page="85mm",
            layout=dict(width_mm=85, tolerance_mm=0.1, min_font_pt=7.0, purpose="tested single-column request"),
        )
    elif request.get("page") == "16:9":
        delivery.update(
            page="16:9",
            layout=dict(width_px=2400, height_px=1350, pdf_ratio_tolerance=0.005,
                        min_font_pt=12.0, purpose="presentation"),
        )
    return delivery


def compile_job(snapshot,request,diagnostics,runs):
    return _assemble_job(snapshot,request,diagnostics,runs,check_selection)


def _assemble_job(snapshot,request,diagnostics,runs,checks):
    source=snapshot.source
    if source.get("format")!="xlsx":
        diagnostics.append(issue("JOB_WORKBOOK","source","连续变化法须选择同一 XLSX 内两张可见表。"))
    if diagnostics:
        pending=all(d["code"] in {"DATA_KIND_REQUIRED","JOB_REQUIRED","OPTICAL_REQUIRED"} for d in diagnostics)
        return "NEEDS_CONFIRMATION" if pending else "REJECTED",None,diagnostics
    conversion={}
    result,traces,problems=continuous._build(snapshot,request,checks,conversion=conversion)
    if problems:
        pending=all(d["code"]=="JOB_SPECIES_REQUIRED" or d.get("level")=="needs_review" for d in problems)
        return "NEEDS_CONFIRMATION" if pending else "REJECTED",None,problems
    job,rows=result
    corrected=job["baseline"]=="endpoints"
    name="配体物质的量分数" if job["fraction"]=="ligand" else "金属物质的量分数"
    x=dict(quantity=name,unit="1",unit_source="derived",role_source="transform")
    y=conversion.get("axis") or dict(quantity="A",unit="1",unit_source="header",role_source="request")
    data={k:source[k] for k in ("name","source_ref","sha256","encoding","headers","row_count",
                                "format","sheet","cell_range","range_sha256","header_row","column_letters")}
    data.update(x=x,y=y,data_kind=request["data_kind"],model="none",rows=rows,job=job,
                source_rows=job["reading_source"]["source_rows"],error_bindings=[],
                transformations=["mole_fraction"]+(["endpoint_baseline"] if corrected else []))
    chart=dict(layers=1,series=2,kind="scatter",connect=False,x_scale="linear",y_scale="linear",
               trace_mode="job",order="source_within_trace",row_range=source["row_range"],traces=traces,
               legend=[dict(id=t["id"],label=t["label"]) for t in traces],
               fraction=job["fraction"],baseline=job["baseline"],graphs=["graph"]+(["corrected"] if corrected else []))
    if conversion:
        optical.attach(data,chart,conversion["block"])
    style,saved=base_appearance(chart,request,runs)
    apply_style(style,chart,request,saved)
    style["preset_sha256"]=digest(style)
    delivery=delivery_for(request)
    delivery["attachments"].extend(["job.json","job.txt"])
    if conversion:
        delivery["attachments"].extend(optical.REPORTS)
    if corrected:
        delivery["files"].extend("corrected."+f for f in delivery["formats"])
    groups=dict(data_analysis=data,chart_semantics=chart,appearance=style,delivery=delivery)
    version="P18" if conversion else "P11"
    execution=dict(target_engine="origin",capability_version=version,min_rows=6,row_requirement_met=True,
                   pending=[],native_authorized=False,native_status="REQUIRES_OPT_IN_AND_CONFIRMATION",
                   native_execution="NOT_EXECUTED")
    return seal_plan(version,groups,execution,[])
