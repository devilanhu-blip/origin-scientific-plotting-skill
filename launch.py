"""Open the local Studio planner. Native rendering requires explicit opt-in."""
import argparse
import json
import re
import sys
import sysconfig
from importlib.util import find_spec
from pathlib import Path

# Isolated mode (-I) omits the script directory from the module search path.
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

NATIVE_MODULES = ("originpro", "OriginExt", "numpy", "pandas")
RUN_NAME = re.compile(r"(?:SIMULATED|MEASURED|PROCESSED)_\d{8}_\d{6}_[a-f0-9]{8}")


def native_issue():
    """Check the current interpreter and module metadata without loading a backend."""
    if (
        sys.platform != "win32"
        or sysconfig.get_platform() != "win-amd64"
        or sys.version_info[:2] != (3, 12)
    ):
        return "原生绘图需要 Windows x64 和 64 位 Python 3.12。"
    missing = [name for name in NATIVE_MODULES if find_spec(name) is None]
    if missing:
        return "当前 Python 环境缺少 " + "、".join(missing) + "。"
    return ""


def main(argv=None):
    parser = argparse.ArgumentParser(description="选择数据、图型、风格和输出格式，预览并保存计划或确认 Origin 绘制。", allow_abbrev=False)
    parser.add_argument("csv", type=Path, nargs="?", help="本机 UTF-8 CSV 或 XLSX 工作簿")
    parser.add_argument("--sheet", help="指定工作簿中的一个可见工作表")
    parser.add_argument("--cell-range", help="含表头的明确矩形区域，如 C4:F12")
    handoff = parser.add_mutually_exclusive_group()
    handoff.add_argument("--review", type=Path, metavar="REQUEST.json",
                         help="预填完整绘图选项，仍需在页面确认")
    handoff.add_argument("--draft", type=Path, metavar="DRAFT.json",
                         help="带入部分选项，打开页面补齐缺项")
    handoff.add_argument("--resume", metavar="RUN_ID",
                         help="重新核对同一原件，取回本地已完成版本的选择，不沿用执行许可")
    parser.add_argument("--doctor", action="store_true", help="输出只读环境诊断并退出，不启动 Origin")
    parser.add_argument("--demo", action="store_true", help="打开随附的模拟传感器表")
    parser.add_argument("--no-browser", action="store_true", help="只输出本次选择页地址")
    parser.add_argument("--once", action="store_true", help="完成一份任务后退出")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan-only", action="store_true", help="仅预览和保存计划（默认）")
    mode.add_argument("--native", action="store_true", help="允许确认后调用本机 Origin，需安装原生依赖")
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    def blocked(message, stage, diagnostics=()):
        if args.once and not args.worker:
            details = [{k:v for k,v in row.items() if k != "pending_seed"} for row in diagnostics]
            print(json.dumps(dict(status="blocked", stage=stage, message=message,
                                  plan_id=None, action=None, folder=None, files=[],
                                  native_execution="NOT_EXECUTED", diagnostics=details),
                             ensure_ascii=False, allow_nan=False), flush=True)
        parser.error(message)
    if args.doctor:
        if any(v is not None and v is not False for k, v in vars(args).items() if k != "doctor"):
            parser.error("--doctor 须单独使用，不打开表格或浏览器")
        from studio.diagnostics import doctor
        print(json.dumps(doctor(), ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    from studio.selection import ChoiceError, DEMO, RUNS, Studio

    if any(a is not None for a in (args.review, args.draft, args.resume)) and (
            not args.csv or args.demo or args.worker is not None):
        parser.error("--review、--draft 或 --resume 需要单独提供本机 CSV 或 XLSX 数据路径")
    if args.resume is not None and not RUN_NAME.fullmatch(args.resume):
        parser.error("--resume 仅接受本机任务编号，请不要提供目录或路径")
    if args.sheet is not None or args.cell_range is not None:
        if not (args.sheet and args.cell_range and args.csv and args.csv.suffix.lower() == ".xlsx"):
            parser.error("工作簿的 --sheet 和 --cell-range 应配套使用，并提供 XLSX 文件。")
    if args.csv and args.demo:
        parser.error("请在自有表格和模拟案例中选择一种。")
    if args.worker is not None:
        if not args.native or not RUN_NAME.fullmatch(args.worker):
            parser.error("后台任务需要 --native 和有效的任务号。")
        if args.csv or args.demo or args.once or args.no_browser:
            parser.error("后台任务仅接受任务号与原生执行选项。")
    if args.native:
        issue = native_issue()
        if issue:
            blocked(issue + "仅需预览时可省略 --native。", "environment")
    if args.worker is not None:
        if sys.stdin is None or sys.stdin.isatty():
            parser.error("请从本次确认页提交任务。")
        expected = sys.stdin.read(65)
        if not re.fullmatch("[a-f0-9]{64}", expected):
            parser.error("无效的确认信息。")
        from studio.native import run

        run(RUNS / args.worker, expected)
        return 0

    from studio.web import serve

    studio = Studio(allow_native=args.native)
    if args.csv or args.demo:
        try:
            studio.load(DEMO if args.demo else args.csv)
            if args.sheet:
                studio.select_range(studio.session_id, args.sheet, args.cell_range)
            if args.review:
                from studio.review import prefill, read_request
                prefill(studio, read_request(args.review))
            if args.draft:
                from studio.drafts import draft
                from studio.review import read_request
                draft(studio, read_request(args.draft, draft=True))
            if args.resume is not None:
                from studio.versions import resume
                resume(studio, args.resume)
        except ChoiceError as exc:
            msg = str(exc)
            if args.review and "仅接受绘图选项" in msg:
                msg += "。只给用途或使用 purpose 字段时请用 --draft。"
            blocked(msg, "prepare", exc.diagnostics)
    return serve(studio, show=not args.no_browser, once=args.once)


if __name__ == "__main__":
    sys.exit(main())
