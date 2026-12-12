"""Compile a single-series scatter plan without importing any rendering backend."""
import hashlib
import json

from .source import UNIT_ALIASES, UNKNOWN_UNITS, issue, selected_rows

VERSION = "P1"
MIN_ROWS = 2
# Applicable attributes of the first data-point slot in Alpha clean, mono and 汇报.
PRESETS = {"clean": ("#0072B2", 5.0), "mono": ("#000000", 5.0), "talk": ("#174C80", 8.0)}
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
ALLOWED = {"x", "y", "x_unit", "y_unit", "data_kind", "preset", "formats", "expected_sha256"}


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
        diagnostics.append(issue("SINGLE_AXIS", role, "本版每个轴只支持一个列名。"))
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
    y = select_axis(source, request, "y", diagnostics)
    if x and y and x["column"] == y["column"]:
        diagnostics.append(issue("SAME_COLUMN", "y", "X 和 Y 需要选择两个不同的列。"))
    if diagnostics:
        pending = {"DATA_KIND_REQUIRED", "AXIS_REQUIRED", "UNIT_REQUIRED"}
        status = "NEEDS_CONFIRMATION" if all(d["code"] in pending for d in diagnostics) else "REJECTED"
        return status, None, diagnostics

    rows = list(selected_rows(snapshot, x, y))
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
        series=1,
        x_column=x["column"],
        y_column=y["column"],
        row_range=source["row_range"],
        order="source",
        kind="scatter",
        connect=False,
        x_scale="linear",
        y_scale="linear",
    )
    preset = request.get("preset", "clean")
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
    style["preset_sha256"] = digest(style)
    formats = [f for f in ("png", "pdf") if f in request.get("formats", ["png", "pdf"])]
    delivery = dict(
        page="origin_default",
        opju_required=True,
        formats=formats,
        files=["project.opju", *[f"graph.{f}" for f in formats]],
        attachments=["rows.csv", "plan.json", "evidence.json"],
    )
    groups = dict(data_analysis=data, chart_semantics=chart, appearance=style, delivery=delivery)
    execution = dict(
        target_engine="origin",
        capability_version=VERSION,
        min_rows=MIN_ROWS,
        row_requirement_met=enough,
        pending=[],
        native_authorized=False,
        native_status="REQUIRES_OPT_IN_AND_CONFIRMATION",
        native_execution="NOT_EXECUTED",
    )
    plan = dict(schema_version="studio.plan/1", compiler_version=VERSION, **groups, execution=execution)
    identity = digest(plan)
    plan["digests"] = {name: digest(group) for name, group in groups.items()}
    plan["plan_id"] = identity
    return "PLAN_READY" if enough else "OFFLINE_ONLY", plan, diagnostics
