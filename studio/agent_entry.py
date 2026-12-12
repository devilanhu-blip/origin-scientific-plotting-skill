"""Inspect CSV data and plan ordered scatter, line or line-and-symbol plots offline."""
import argparse
import json
import sys

from .plan import compile_plan, digest
from .source import SourceError, inspect_csv, issue


def _receipt(status, diagnostics, source=None, plan=None):
    return dict(
        status=status, native_execution="NOT_EXECUTED", source=source, diagnostics=diagnostics, plan=plan
    )


def prepare(path, request=None):
    """Return a JSON-compatible receipt. This function reads only the supplied CSV."""
    if request is None:
        request = {}
    if not isinstance(request, dict):
        return _receipt("REJECTED", [issue("REQUEST", "request", "请求必须是字段对象。")])
    source = None
    try:
        snapshot = inspect_csv(path)
        source = snapshot.source
        status, plan, diagnostics = compile_plan(snapshot, request)
        return _receipt(status, diagnostics, source, plan)
    except SourceError as exc:
        return _receipt("REJECTED", [exc.diagnostic], source)
    except OSError as exc:
        return _receipt("REJECTED", [issue("SOURCE_IO", "source", f"无法读取 CSV，{exc.strerror}。")])


def revise_plan(plan, choice):
    """Recheck the source and reconstruct the original plan before applying a style or format."""
    if not isinstance(choice, dict) or not choice or set(choice) - {"preset", "formats"}:
        return _receipt("REJECTED", [issue("REVISION", "choice", "仅可修改 preset 或 formats。")])
    try:
        data = plan["data_analysis"]
        request = dict(
            x=data["x"]["header"],
            data_kind=data["data_kind"],
            expected_sha256=data["sha256"],
            preset=plan["appearance"]["preset"],
            formats=plan["delivery"]["formats"],
        )
        if "ys" in data:
            request["y"] = [axis["header"] for axis in data["ys"]]
            request["y_quantity"] = data["y"]["quantity"]
            request["labels"] = [entry["label"] for entry in plan["chart_semantics"]["legend"]]
            first_y = data["ys"][0]
        else:
            first_y = data["y"]
            request["y"] = first_y["header"]
        for key, axis in (("x", data["x"]), ("y", first_y)):
            if axis["unit_source"] == "request":
                request[key + "_unit"] = axis["unit"]
        chart = plan["chart_semantics"]
        if "error" in data:
            error = data["error"]
            request.update(error_column=error["header"], error_source=error["source"],
                           error_definition=error["definition"])
            if error["unit_source"] == "request":
                request["error_unit"] = error.get("input_unit", error["unit"])
        if "calibration" in data:
            fit = data["calibration"]
            request.update(fit="calibration", fit_reason=fit["reason"])
            if fit["all_standards"]:
                request["all_standards"] = True
            else:
                request.update(role_column=fit["role_column"], standard_value=fit["standard_value"])
        if chart["connect"]:
            request.update(kind=chart["kind"], connect=True, connect_reason=chart["connect_reason"])
        if "segments" in chart:
            request["segments"] = [
                {key: part[key] for key in ("start", "end", "label")} for part in chart["segments"]
            ]
        path = data["source_ref"]
    except (KeyError, TypeError, IndexError):
        return _receipt("REJECTED", [issue("INVALID_PLAN", "plan", "请提供完整候选计划。")])
    original = prepare(path, request)
    if original["plan"] is None:
        return original
    if digest(original["plan"]) != digest(plan):
        return _receipt("REJECTED", [issue("PLAN_CHANGED", "plan", "候选计划已改变，请重新核对。")])
    return prepare(path, {**request, **choice})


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
    parser.add_argument("path", nargs="?", help="UTF-8 CSV 文件路径")
    parser.add_argument("--data-kind", help="SIMULATED 或 MEASURED")
    parser.add_argument("--fit-reason", help="标准范围内采用线性模型的实验依据")
    parser.add_argument("--all-standards", action="store_true", help="明确全表均为标准样")
    parser.add_argument("--role-column", help="混表中样品角色列的完整表头")
    parser.add_argument("--standard-value", help="与角色列精确匹配的标准样值")
    parser.add_argument("--error-column", help="逐行对称绝对 Y 半宽列的完整表头")
    parser.add_argument("--error-unit", help="半宽列的单位，须与 Y 一致")
    parser.add_argument("--error-source", help="原始半宽数值的材料出处")
    parser.add_argument("--error-definition", help="材料给出的对称绝对半宽定义")
    for key in ("x", "x-unit", "y-unit", "expected-sha256", "preset", "kind", "fit"):
        parser.add_argument("--" + key)
    parser.add_argument("--y", nargs="+", help="按图例顺序选择 1–3 个完整表头")
    parser.add_argument("--y-quantity", help="多个 Y 共用的物理量名")
    parser.add_argument("--labels", nargs="+", help="与多列 Y 一一对应的图例标签")
    parser.add_argument("--connect", action="store_true", help="确认仅按系列或段内原序连接相邻点")
    parser.add_argument("--connect-reason", help="按原序连线的依据")
    parser.add_argument("--segments", help="原始起止行与图例标签组成的 JSON 数组，每段含 start、end、label")
    parser.add_argument("--formats", nargs="+", help="png pdf")
    parser.add_argument("--request", help="完整 JSON 请求，单独使用")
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
        for key in ("y", "labels", "formats"):
            values = options.get(key, [])
            if len(values) > 1 and values[-1].casefold().endswith(".csv"):
                candidates.append(values)
        if len(candidates) != 1:
            parser.error("请提供唯一的 CSV 路径，存在歧义时将路径放在选项之前。")
        path = candidates[0].pop()
    if "y" in options and len(options["y"]) == 1:
        options["y"] = options["y"][0]
    if "segments" in options:
        options["segments"] = json.loads(options["segments"], object_pairs_hook=_unique_fields)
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
