"""Inspect CSV or a selected XLSX rectangle and compile an offline plan."""
import argparse
import json
from pathlib import Path
import re
import sys

from .plan import compile_plan, digest, validate_kind, validate_options
from .source import SourceError, inspect_csv, issue
from .xlsx_loader import inspect_xlsx
from .continuous import original_request
from .replicates import original as replicate_request
from .inverse import original as inverse_request
from .optical import original as optical_request


def _receipt(status, diagnostics, source=None, plan=None):
    result=dict(
        status=status, native_execution="NOT_EXECUTED", source=source, diagnostics=diagnostics, plan=plan
    )
    if plan and "requirements" in plan:
        from .requirements import evaluate
        result["requirement_check"]=evaluate(plan)
    return result


def _cell_locations(issues, source):
    if not source or source.get("format") != "xlsx" or not source.get("sheet"):
        return issues
    for diagnostic in issues:
        column = re.search(r"column\[(\d+)\]", diagnostic["location"])
        if column:
            row = re.search(r"row\[(\d+)\]", diagnostic["location"])
            line = int(row[1]) if row else source["header_row"]
            letter = source["column_letters"][int(column[1])-1]
            diagnostic["location"] = f"{source['sheet']}!{letter}{line} {diagnostic['location']}"
    return issues


def prepare(path, request=None, *, runs=None):
    """Return a JSON-compatible receipt from one read of the local file."""
    if request is None:
        request = {}
    if not isinstance(request, dict):
        return _receipt("REJECTED", [issue("REQUEST", "request", "请求必须是字段对象。")])
    source = None
    try:
        if Path(path).suffix.lower() == ".xlsx":
            snapshot = inspect_xlsx(path, request.get("sheet"), request.get("cell_range"))
        else:
            snapshot = inspect_csv(path)
        source = snapshot.source
        if source.get("format") == "xlsx" and source["sheet"] is None:
            issues = list(validate_options(request))
            if problem := validate_kind(source, request):
                issues.append(problem)
            if request.get("expected_sha256", source["sha256"]) != source["sha256"]:
                issues.append(issue("SOURCE_CHANGED", "expected_sha256", "工作簿内容已改变，请重新读取。"))
            if "expected_range_sha256" in request:
                issues.append(issue("RANGE_CHANGED", "expected_range_sha256", "请先重新选择原工作表和区域。"))
            if issues and not all(i["code"] in ("JOB_REQUIRED","INVERSE_REQUIRED","PHASE_REQUIRED","OPTICAL_REQUIRED") for i in issues):
                return _receipt("REJECTED", issues, source)
            return _receipt("NEEDS_CONFIRMATION", [
                issue("RANGE_REQUIRED", "sheet/cell_range", "请选择可见工作表和包含表头的矩形区域。"),*issues
            ], source)
        status, plan, diagnostics = compile_plan(snapshot, request, runs=runs)
        return _receipt(status, _cell_locations(diagnostics, source), source, plan)
    except SourceError as exc:
        return _receipt("REJECTED", _cell_locations([exc.diagnostic], source), source)
    except OSError as exc:
        return _receipt("REJECTED", [issue("SOURCE_IO", "source", f"无法读取文件，{exc.strerror}。")])


def revise_plan(plan, choice, *, runs=None):
    """Recheck the source and reconstruct the original plan before applying a style or format."""
    editable = {"preset", "formats", "style_overrides", "style_ref", "style_order", "page", "reset_style","requirements"}
    if not isinstance(choice, dict) or not choice or set(choice) - editable:
        return _receipt("REJECTED", [issue("REVISION", "choice", "仅可修改风格、局部属性、图件格式或 PDF 页宽。")])
    try:
        data = plan["data_analysis"]
        request = dict(
            x=data["x"].get("header"),
            data_kind=data["data_kind"],
            expected_sha256=data["sha256"],
            preset=plan["appearance"]["preset"],
            formats=plan["delivery"]["formats"],
        )
        if plan["delivery"]["page"] != "origin_default":
            request["page"] = plan["delivery"]["page"]
        if data.get("format") == "xlsx":
            request.update(sheet=data["sheet"], cell_range=data["cell_range"],
                           expected_range_sha256=data["range_sha256"])
        for key in ("style_ref", "style_overrides", "style_order"):
            if key in plan["appearance"]:
                request[key] = plan["appearance"][key]
        chart = plan["chart_semantics"]
        original_x=data["x"]
        if "replicates" in data:
            spec=data["replicates"]
            request["replicates"]=replicate_request(spec)
            first_y=spec["axes"][0]
            request["y"]=[c["header"] for c in spec["axes"]] if spec["layout"]=="wide" else first_y["header"]
            if data["y"]["quantity_source"]=="request":
                request["y_quantity"]=data["y"]["quantity"]
            if "labels" in spec:
                request["labels"]=spec["labels"]
        elif "job" in data:
            request.pop("x")
            request["job"]=original_request(data["job"])
            first_y=data["y"]
        elif "arrhenius" in data:
            fit=data["arrhenius"]
            original_x,first_y=data["temperature"],data["rate"]
            request.update(x=original_x["header"],y=first_y["header"],fit="arrhenius",
                           fit_reason=fit["reason"],same_reaction=fit["same_reaction"],
                           reaction_order=fit["reaction_order"],transform=fit["transform"])
            if fit["all_temperatures"]:
                request["all_temperatures"]=True
            else:
                request["temperature_range_k"]=fit["temperature_range_k"]
        elif "phases" in data:
            spec=data["phases"]
            request.update(y=[a["header"] for a in spec["axes"]],labels=spec["samples"],y_quantity=data["y"]["quantity"],
                           phases={k:spec[k] for k in ("column","values","labels")})
            first_y=spec["axes"][0]
        elif chart.get("trace_mode")=="paired":
            first_y = data["y"]
            for role in ("x","y"):
                request[role]=[t[role]["header"] for t in chart["traces"]]
                request[role+"_quantity"]=data[role]["quantity"]
        elif "ys" in data:
            request["y"] = [axis["header"] for axis in data["ys"]]
            request["y_quantity"] = data["y"]["quantity"]
            request["labels"] = [entry["label"] for entry in plan["chart_semantics"]["legend"]]
            first_y = data["ys"][0]
        else:
            first_y = data["y"]
            request["y"] = first_y["header"]
        if "optical" in data:
            request["optical"]=optical_request(data["optical"])
            if "job" not in data:
                first_y=data["optical"]["source_axis"]
        for key, axis in (("x", original_x), ("y", first_y)):
            if axis["unit_source"] == "request":
                request[key + "_unit"] = axis["unit"]
        if "partition" in data:
            request["partition"]=data["partition"]
        elif "traces" in chart and "phases" not in data:
            request["labels"]=[t["label"] for t in chart["traces"]]
            if "group_by" in data:
                request.update(group_by=data["group_by"],group_values=data["group_values"])
        if "errors" in data:
            request["error_columns"] = []
            for item in data["errors"]:
                spec = dict(header=item["header"],source=item["source"],definition=item["definition"])
                if item["unit_source"]=="request":
                    spec["unit"]=item.get("input_unit",item["unit"])
                request["error_columns"].append(spec)
        if "error" in data and "replicates" not in data:
            error = data["error"]
            request.update(error_column=error["header"], error_source=error["source"],
                           error_definition=error["definition"])
            if error["unit_source"] == "request":
                request["error_unit"] = error.get("input_unit", error["unit"])
        if "standards" in data:
            scope = data["standards"]
            request.update(standards_only=True, role_column=scope["role_column"], standard_value=scope["standard_value"])
            if scope.get("acknowledge_similar_roles") is True:
                request.update(acknowledge_similar_roles=True, similar_roles_sha256=scope["similar_roles_sha256"])
        if "calibration" in data:
            fit = data["calibration"]
            request.update(fit="calibration", fit_reason=fit["reason"])
            if "inverse" in data:
                request["inverse"]=inverse_request(data["inverse"])
            if fit["all_standards"]:
                request["all_standards"] = True
            else:
                request.update(role_column=fit["role_column"], standard_value=fit["standard_value"])
                if fit.get("acknowledge_similar_roles") is True:
                    request.update(acknowledge_similar_roles=True, similar_roles_sha256=fit["similar_roles_sha256"])
        if chart["connect"]:
            request.update(kind=chart["kind"], connect=True, connect_reason=chart["connect_reason"])
        if "segments" in chart:
            request["segments"] = [
                {key: part[key] for key in ("start", "end", "label")} for part in chart["segments"]
            ]
        if "requirements" in plan:
            request["requirements"]=plan["requirements"]
        path = data["source_ref"]
    except (KeyError, TypeError, IndexError, AttributeError):
        return _receipt("REJECTED", [issue("INVALID_PLAN", "plan", "请提供完整候选计划。")])
    original = prepare(path, request, runs=runs)
    if original["plan"] is None:
        return original
    if digest(original["plan"]) != digest(plan):
        return _receipt("REJECTED", [issue("PLAN_CHANGED", "plan", "候选计划已改变，请重新核对。")])
    choice = dict(choice)
    if "requirements" in choice and "requirements" in request and choice["requirements"]!=request["requirements"]:
        before={k:v for k,v in request["requirements"].items() if k!="previous"}
        if not isinstance(choice["requirements"],dict) or choice["requirements"].get("previous")!=before:
            return _receipt("REJECTED",[issue("REQUIREMENT_CHANGE","requirements.previous","更改目标请保留上一版明确要求。")])
    if "reset_style" in choice:
        if choice.pop("reset_style") is not True or {"style_ref", "style_overrides", "style_order"} & choice.keys():
            return _receipt("REJECTED", [issue("REVISION","reset_style","恢复基准请单独指定 true，不要同时传入预设引用或局部微调。")])
        request.pop("style_overrides", None)
        request.pop("style_order", None)
        request.pop("style_ref", None)
    if choice.get("page") == "origin_default":
        choice.pop("page")
        request.pop("page", None)
    if "style_ref" in choice:
        request.pop("preset", None)
        if choice["style_ref"] != request.get("style_ref"):
            request.pop("style_overrides", None)
            request.pop("style_order", None)
    elif "preset" in choice and choice["preset"] != request["preset"]:
        request.pop("style_ref", None)
    changes = choice.get("style_overrides")
    if isinstance(changes, dict) and changes and "style_overrides" in request:
        combined = dict(request["style_overrides"])
        for target, values in changes.items():
            if not isinstance(values, dict) or not values:
                return _receipt("REJECTED", [issue("STYLE_INVALID", "style_overrides", "局部修改需要外观属性。")])
            combined[target] = {**combined.get(target, {}), **values}
        choice = {**choice, "style_overrides": combined}
    return prepare(path, {**request, **choice}, runs=runs)


def _unique_fields(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"重复字段 {key}")
        obj[key] = value
    return obj


class ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def parse_args(argv):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False, argument_default=argparse.SUPPRESS)
    parser.add_argument("path", nargs="?", help="UTF-8 CSV 或 XLSX 文件路径")
    parser.add_argument("--sheet", help="XLSX 中完整的工作表名称")
    parser.add_argument("--cell-range", help="包含首行表头的矩形区域，如 C4:F12")
    parser.add_argument("--expected-range-sha256", help="已核对的工作表选区摘要")
    parser.add_argument("--style-overrides", help="按逻辑系列编号指定的外观 JSON 对象")
    parser.add_argument("--style-ref", help="已保存的本机风格 ID、版本、摘要 JSON 对象")
    parser.add_argument("--style-order",nargs="+",help="按当前系列顺序指定原画笔位置，如 2 1")
    parser.add_argument("--data-kind", help="SIMULATED 模拟、MEASURED 实测、PROCESSED 使用者已整理或计算的真实实验列。仅使用给定值，不核定原计算。")
    parser.add_argument("--fit-reason", help="给出拟合方法和范围的实验依据")
    parser.add_argument("--same-reaction",action="store_true",help="明确全表是同一反应")
    parser.add_argument("--reaction-order",help="Arrhenius 动力学级数，限 first")
    parser.add_argument("--transform",help="指定 ln_k_over_1s_vs_1_over_T")
    parser.add_argument("--all-temperatures",action="store_true",help="明确使用全部温度")
    parser.add_argument("--temperature-range-k",nargs=2,type=float,metavar=("MIN","MAX"),help="闭区间，单位 K")
    parser.add_argument("--all-standards", action="store_true", help="明确全表均为标准样")
    parser.add_argument("--standards-only", action="store_true", help="只绘制逐字匹配的标准散点，不进行拟合")
    parser.add_argument("--role-column", help="混表中样品角色列的完整表头")
    parser.add_argument("--standard-value", help="与角色列精确匹配的标准样值")
    parser.add_argument("--acknowledge-similar-roles", action="store_true", help="核对近似角色后明确保留排除")
    parser.add_argument("--similar-roles-sha256", help="与本次原表、选区、标准角色及近似名单绑定的确认摘要")
    parser.add_argument("--error-column", help="逐行对称绝对 Y 半宽列的完整表头")
    parser.add_argument("--error-columns", help="按两个 Y 的顺序指定两个半宽对象的 JSON 数组，含 header、source、definition 与可选 unit")
    parser.add_argument("--error-unit", help="半宽列的单位，须与 Y 一致")
    parser.add_argument("--error-source", help="原始半宽数值的材料出处")
    parser.add_argument("--error-definition", help="材料给出的对称绝对半宽定义")
    for key in ("x-unit", "y-unit", "expected-sha256", "preset", "kind", "fit"):
        parser.add_argument("--" + key)
    parser.add_argument("--x",nargs="+",help="一个共同 X 列或按样品顺序的两个至三个独立 X 列")
    parser.add_argument("--x-quantity",help="独立坐标共用的 X 轴量名")
    parser.add_argument("--y", nargs="+", help="按图例顺序选择 1–3 个完整表头")
    parser.add_argument("--y-quantity", help="多个 Y 共用的物理量名")
    parser.add_argument("--group-by", help="明确分组所用的样品列表头")
    parser.add_argument("--group-values", nargs="+", help="按原文指定全部样品组及次序")
    parser.add_argument("--labels", nargs="+", help="与多列 Y 一一对应的图例标签")
    parser.add_argument("--connect", action="store_true", help="确认仅按系列或段内原序连接相邻点")
    parser.add_argument("--connect-reason", help="按原序连线的依据")
    parser.add_argument("--segments", help="原始起止行与图例标签组成的 JSON 数组，每段含 start、end、label")
    parser.add_argument("--formats", nargs="+", help="png pdf")
    parser.add_argument("--page", help="可选 85mm 单栏（需 PDF）或 16:9 宽屏，省略时使用原生默认页")
    parser.add_argument("--request", help="完整 JSON 请求，单独使用")
    parser.add_argument("--job",help="连续变化法的读数与配方双表映射 JSON 对象")
    parser.add_argument("--partition",help="长表样品、条件或循环列与全部组合的 JSON 对象")
    parser.add_argument("--phases",help="双 Y 按阶段原列、阶段值和每轨图例分轨的 JSON 对象")
    parser.add_argument("--replicates",help="重复读数布局、水平与统计口径 JSON 对象")
    parser.add_argument("--inverse",help="明确指定线性校准反算的身份、条件、报告范围和稀释规则 JSON 对象")
    parser.add_argument("--optical",help="明确从透光率到吸光度的换算口径、参比和依据 JSON 对象")
    parser.add_argument("--requirements",help="本次明确的结构、点线和交付要求 JSON 对象")
    args = sys.argv[1:] if argv is None else argv
    seen = set()
    for argument in args:
        key = argument.partition("=")[0]
        if key.startswith("--") and key in seen:
            raise ValueError(f"重复选项 {key}，多个 Y 列名请在同一 --y 后依次给出。")
        seen.add(key)
    options = vars(parser.parse_args(args))
    path = options.pop("path", None)
    if path is None:
        # A variable-length option can consume the following positional CSV.
        # Keep explicit positionals authoritative, even for headers ending in .csv.
        candidates = []
        for key in ("x", "y", "labels", "formats", "group_values", "style_order"):
            values = options.get(key, [])
            if len(values) > 1 and values[-1].casefold().endswith((".csv", ".xlsx")):
                candidates.append(values)
        if len(candidates) != 1:
            parser.error("请提供唯一的数据文件路径，存在歧义时将路径放在选项之前。")
        path = candidates[0].pop()
    if "style_order" in options:
        order=options["style_order"]
        if len(order)==1 and order[0].startswith("["):
            options["style_order"]=json.loads(order[0])
        else:
            if not all(re.fullmatch("[1-6]",x) for x in order):
                parser.error("画笔位置必须为从 1 起的整数。")
            options["style_order"]=list(map(int,order))
    for role in ("x","y"):
        if role in options and len(options[role])==1:
            options[role]=options[role][0]
    for field in ("segments", "style_overrides", "style_ref", "error_columns","job","partition","replicates","inverse","phases","optical","requirements"):
        if field in options:
            options[field] = json.loads(options[field], object_pairs_hook=_unique_fields)
    if "request" in options:
        if len(options) != 1:
            raise ValueError("--request 与单项选项不可混用。")
        options = json.loads(options["request"], object_pairs_hook=_unique_fields)
        if not isinstance(options, dict):
            raise ValueError("--request 需要 JSON 对象。")
    return path, options


def main(argv=None):
    try:
        path, request = parse_args(argv)
        result = prepare(path, request)
    except ValueError as exc:
        result = _receipt("REJECTED", [issue("CLI_ARGUMENT", "argv", str(exc))])
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    return 2 if result["status"] == "REJECTED" else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
