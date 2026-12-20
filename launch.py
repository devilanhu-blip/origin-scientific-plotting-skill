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
    handoff.add_argument("--resume-draft", metavar="DRAFT_ID",
                         help="核对原件后取回本机未完成草稿。可从 --archive 查找。")
    handoff.add_argument("--resume", metavar="RUN_ID",
                         help="重新核对同一原件，取回本地已完成版本的选择，不沿用执行许可")
    handoff.add_argument("--relink", metavar="RUN_ID",
                         help="显式以同内容原件重建工作区或 --archive 中的旧选择，须重新确认")
    parser.add_argument("--workspace", type=Path, help="本机独立结果目录，包含任务、导入副本与样式")
    parser.add_argument("--archive", type=Path, help="只读查看另一工作区或旧版的 runs 目录")
    parser.add_argument("--doctor", action="store_true", help="输出只读环境诊断并退出，不启动 Origin")
    parser.add_argument("--demo", action="store_true", help="打开随附的模拟传感器表")
    parser.add_argument("--no-browser", action="store_true", help="只输出本次选择页地址")
    parser.add_argument("--once", action="store_true", help="完成一份任务后退出")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--start",action="store_true",help="先检查本机环境，再选择工作区与运行模式")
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

    if any(a is not None for a in (args.review, args.draft, args.resume, args.relink, args.resume_draft)) and (
            not args.csv or args.demo or args.worker is not None):
        parser.error("--review、--draft、--resume、--resume-draft 或 --relink 需要单独提供本机 CSV 或 XLSX 数据路径")
    if any(a is not None and not RUN_NAME.fullmatch(a) for a in (args.resume,args.relink)):
        parser.error("--resume 和 --relink 仅接受本机任务编号，请不要提供目录或路径")
    if args.sheet is not None or args.cell_range is not None:
        if not (args.sheet and args.cell_range and args.csv and args.csv.suffix.lower() == ".xlsx"):
            parser.error("工作簿的 --sheet 和 --cell-range 应配套使用，并提供 XLSX 文件。")
    if args.csv and args.demo:
        parser.error("请在自有表格和模拟案例中选择一种。")
    if args.worker is not None:
        if not args.native or not RUN_NAME.fullmatch(args.worker):
            parser.error("后台任务需要 --native 和有效的任务号。")
        if args.csv or args.demo or args.once or args.no_browser or args.archive:
            parser.error("后台任务仅接受任务号与原生执行选项。")
    from studio.workspace import check_pair, root_path, start
    workspace, archive, report = None, None, None
    try:
        if args.start:
            configured=start(args.workspace,args.archive)
            if not configured:
                if args.once:
                    print(json.dumps(dict(status="cancelled",stage="startup",action=None,plan_id=None,
                                          folder=None,files=[],native_execution="NOT_EXECUTED")))
                return 0
            workspace,archive,args.native,report=configured
        elif args.worker is not None and args.workspace is not None:
            workspace=root_path(args.workspace,exists=True)
        elif args.workspace is not None or args.archive is not None:
            location,archive=check_pair(args.workspace or RUNS,args.archive,write=True)
            if args.workspace is not None:
                workspace=location
    except ChoiceError as exc:
        blocked(str(exc),"workspace")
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

        if workspace is None:
            run(RUNS / args.worker, expected)
        else:
            run(workspace / args.worker, expected, workspace=workspace)
        return 0

    from studio.web import serve

    studio = Studio(runs=workspace or RUNS,allow_native=args.native)
    studio.workspace = workspace
    studio.archive = archive
    studio.startup = report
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
            if args.resume_draft is not None:
                from studio.draft_store import restore
                restore(studio, archive or studio.runs, args.resume_draft, session=studio.session_id)
            if args.resume is not None:
                from studio.versions import resume
                resume(studio, args.resume)
            if args.relink is not None:
                from studio.history import relink
                linked = relink(studio, archive or studio.runs, args.relink)
                studio.linked_record = (studio.session_id,archive or studio.runs,args.relink,
                                        linked["resumed_record_sha256"])
        except ChoiceError as exc:
            msg = str(exc)
            if args.review and "仅接受绘图选项" in msg:
                msg += "。只给用途或使用 purpose 字段时请用 --draft。"
            blocked(msg, "prepare", exc.diagnostics)
    if not args.start:
        where = "明确指定的工作区" if workspace else "本次解压目录中的 runs。启动向导默认用另一目录"
        print("结果保存在" + where + "。可在页面的“最近工作”核对所在位置。",file=sys.stderr,flush=True)
    return serve(studio, show=not args.no_browser, once=args.once)


if __name__ == "__main__":
    sys.exit(main())
