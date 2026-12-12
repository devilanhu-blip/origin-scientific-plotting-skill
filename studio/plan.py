"""Compile single or shared-X scatter plans without importing a rendering backend."""
import hashlib
import json
import re
import unicodedata

from .source import UNIT_ALIASES, UNKNOWN_UNITS, describe, issue, selected_rows

VERSION = "P2"
MIN_ROWS = 2
PRESETS = {"clean": ("#0072B2", 5.0), "mono": ("#000000", 5.0), "talk": ("#174C80", 8.0)}
EXTRA_COLORS = {
    "clean": ("#D55E00", "#009E73"),
    "mono": ("#000000", "#000000"),
    "talk": ("#B54E12", "#49753A"),
}
MARKERS = (("circle", "solid"), ("square", "open"), ("triangle", "solid"))
UNSUPPORTED = {
    "weight": "暂不支持权重",
    "weights": "暂不支持权重",
    "fix_intercept": "暂不支持固定截距",
    "intercept": "暂不支持截距设置",
    "x_range": "暂不支持拟合区间",
    "range": "暂不支持区间选择",
    "fit_range": "暂不支持拟合区间",
    "y_error": "暂不支持误差棒",
    "error_bars": "暂不支持误差棒",
    "segments": "暂不支持分段",
    "branch_by": "暂不支持分段",
    "group_by": "暂不支持分组",
    "sort": "本版仅保留原始行序",
    "connect": "连线改变图形语义，本版仅支持散点",
    "kind": "本版仅支持散点",
    "fit": "本版仅支持无拟合",
    "model": "本版仅支持无拟合",
}
ALLOWED = {
    "x",
    "y",
    "x_unit",
    "y_unit",
    "y_quantity",
    "labels",
    "data_kind",
    "preset",
    "formats",
    "expected_sha256",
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
    for key, value in request.items():
        if key in ALLOWED:
            continue
        if key == "kind" and value == "scatter":
            continue
        if key == "connect" and value is False:
            continue
        if key == "fit":
            if value == "none" or value == {"model": "none"}:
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
    if "data_kind" in request and request["data_kind"] not in ("SIMULATED", "MEASURED"):
        yield issue("DATA_KIND", "data_kind", "数据类别应为 SIMULATED 或 MEASURED。")


def select_axis(source, request, role, diagnostics):
    header = request.get(role)
    if header is None or header == "":
        diagnostics.append(issue("AXIS_REQUIRED", role, f"请按表头确认 {role.upper()} 轴。"))
        return
    if isinstance(header, list):
        diagnostics.append(issue("SINGLE_AXIS", role, "每个绑定需要一个完整列名。"))
        return
    if header not in source["headers"]:
        diagnostics.append(issue("COLUMN_MISSING", role, f"表中找不到完整列名「{header}」。"))
        return
    column = source["columns"][source["headers"].index(header)]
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
    if explicit is not None:
        for observed in column.get("header_units", []):
            if UNIT_ALIASES.get(observed, observed) != UNIT_ALIASES.get(explicit, explicit):
                diagnostics.append(
                    issue("UNIT_CONFLICT", location, f"表头单位 {observed} 与指定单位 {explicit} 冲突。")
                )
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
            location = f"labels[{index}]"
            if not valid_label(label):
                diagnostics.append(issue("INVALID_LABEL", location, "请填写明确的单行图例，并去除占位词或 Origin 特殊标记。"))
                continue
            width = sum(2 if unicodedata.east_asian_width(c) in ("F", "W") else 1 for c in label.strip())
            if width > 20:
                diagnostics.append(issue("LABEL_WIDTH", location, "图例最多 10 个汉字或 20 个半角字符，请手动缩短。"))
            key = unicodedata.normalize("NFKC", " ".join(label.split()))
            if key in seen:
                diagnostics.append(issue("DUPLICATE_LABEL", location, f"与 labels[{seen[key]}] 的图例重名。"))
            seen[key] = index
    if not axes:
        return
    first = axes[0]
    for axis in axes[1:]:
        unit, reference = axis["unit"], first["unit"]
        if UNIT_ALIASES.get(unit, unit) != UNIT_ALIASES.get(reference, reference):
            diagnostics.append(
                issue(
                    "UNIT_MISMATCH",
                    f"y_unit column[{axis['column']}] {axis['header']}",
                    f"单位 {unit} 与第 {first['column']} 列的 {reference} 不一致，共轴散点不进行换算。",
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


def appearance(preset, count):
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
                id=f"y{i+1}",
                role="data_points",
                color=colors[i],
                symbol=symbol,
                fill=fill,
                symbol_size=size,
            )
            for i, (symbol, fill) in enumerate(MARKERS[:count])
        ]
    style["preset_sha256"] = digest(style)
    return style


def compile_plan(snapshot, request):
    source = snapshot.source
    diagnostics = list(validate_options(request))
    if "expected_sha256" in request and request["expected_sha256"] != source["sha256"]:
        diagnostics.append(issue("SOURCE_CHANGED", "expected_sha256", "来源摘要不一致，请重新核对 CSV。"))
    if not snapshot.records:
        diagnostics.append(issue("NO_DATA", "row[2]", "只有表头，实际观测数为 0。"))
    if "data_kind" not in request:
        diagnostics.append(issue("DATA_KIND_REQUIRED", "data_kind", "请确认模拟数据或实测数据。"))
    x = select_axis(source, request, "x", diagnostics)
    ys, y = select_y_axes(source, request, x, diagnostics)
    if diagnostics:
        pending = {
            "DATA_KIND_REQUIRED",
            "AXIS_REQUIRED",
            "UNIT_REQUIRED",
            "Y_QUANTITY_REQUIRED",
            "LABELS_REQUIRED",
        }
        status = "NEEDS_CONFIRMATION" if all(d["code"] in pending for d in diagnostics) else "REJECTED"
        return status, None, diagnostics

    rows = list(selected_rows(snapshot, x, ys))
    enough = len(rows) >= MIN_ROWS
    if not enough:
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
        series=len(ys),
        x_column=x["column"],
        row_range=source["row_range"],
        order="source",
        kind="scatter",
        connect=False,
        x_scale="linear",
        y_scale="linear",
    )
    if len(ys) == 1:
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
    style = appearance(request.get("preset", "clean"), len(ys))
    formats = [f for f in ("png", "pdf") if f in request.get("formats", ["png", "pdf"])]
    delivery = dict(
        page="origin_default",
        opju_required=True,
        formats=formats,
        files=["project.opju", *[f"graph.{f}" for f in formats]],
        attachments=["rows.csv", "plan.json", "evidence.json"],
    )
    groups = dict(data_analysis=data, chart_semantics=chart, appearance=style, delivery=delivery)
    version = VERSION if len(ys) > 1 else "P1"
    execution = dict(
        target_engine="origin",
        capability_version=version,
        min_rows=MIN_ROWS,
        row_requirement_met=enough,
        pending=[],
        native_authorized=False,
        native_status="REQUIRES_OPT_IN_AND_CONFIRMATION",
        native_execution="NOT_EXECUTED",
    )
    schema = "studio.plan/2" if len(ys) > 1 else "studio.plan/1"
    plan = dict(schema_version=schema, compiler_version=version, **groups, execution=execution)
    identity = digest(plan)
    plan["digests"] = {name: digest(group) for name, group in groups.items()}
    plan["plan_id"] = identity
    return "PLAN_READY" if enough else "OFFLINE_ONLY", plan, diagnostics
