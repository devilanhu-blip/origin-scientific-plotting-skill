"""Local startup and storage policy. The browser never chooses a filesystem root."""
from __future__ import annotations
import os
from pathlib import Path
import re
import sys
import tempfile
from .selection import ChoiceError, ROOT, RUNS, require, redirected

VERSION = "v0.18.1-alpha.1"
JOB = re.compile(r"(?:SIMULATED|MEASURED|PROCESSED)_\d{8}_\d{6}_[0-9a-f]{8}")


def root_path(path, *, exists=False):
    """Resolve a local directory without accepting symlinks or Windows junctions."""
    try:
        p = Path(path).expanduser()
        require(bool(str(path).strip()) and not str(p).startswith(("\\\\","//")),
                "请选择普通本机目录，不支持网络路径或设备路径。")
        p = Path(os.path.abspath(p))
        require(p != Path(p.anchor), "请指定独立的结果目录，不要使用整个磁盘。")
        require(not any(redirected(q) for q in (p,*p.parents)),
                "结果路径含符号链接或目录联接，请选择普通本机目录。")
        p = p.resolve(strict=exists)
        require(not p.exists() or p.is_dir(), "结果目录不能是文件。")
        require(not any(JOB.fullmatch(q.name) for q in (p,*p.parents)),
                "请选择包含任务的工作区，不要使用单个任务目录。")
        require(not p.is_relative_to(ROOT) or p.is_relative_to(RUNS),
                "请选择发行目录之外的独立工作区，或者保留默认 runs。")
        return p
    except (OSError, RuntimeError) as exc:
        raise ChoiceError("无法核实目录，请检查位置和读写权限。") from exc


def check_pair(path, archive=None, *, write=False):
    """An optional old tree is never opened for writing."""
    live = root_path(path)
    old = root_path(archive,exists=True) if archive is not None else None
    if old is not None:
        require(not (live.is_relative_to(old) or old.is_relative_to(live)),
                "旧工作区与当前目录需要分开，两者不能相同或互相包含。")
    if write:
        try:
            live.mkdir(parents=True, exist_ok=True)
            require(root_path(live,exists=True)==live, "创建时目录已改变")
            with tempfile.TemporaryFile(prefix=".studio-check-",dir=live) as check:
                check.write(b"studio")
                check.flush()
        except OSError as exc:
            raise ChoiceError("这个目录无法写入。请用 --workspace 指定有写权限的本机结果目录。") from exc
    return live,old


def safe_job(root, folder):
    allowed=root_path(root,exists=True)
    require(JOB.fullmatch(folder.name) and folder.is_dir() and root_path(folder.parent,exists=True)==allowed and
            not redirected(folder) and folder.resolve(strict=True).parent==allowed,
            "本次任务不在指定的工作区。")
    return allowed


def startup_info(report):
    """Concise messages for the browser and the console, omitting private details."""
    sections=[]
    for key,name in (("offline","本机预览"),("native","Origin 工程"),("layout_85mm","单栏与宽屏")):
        group=report[key]
        problems=[item["reason"]+" "+item["action"] for item in group["blockers"]]
        if key=="layout_85mm":
            problems=[text for text in problems if text not in sections[1]["issues"]]
            if not problems and group["status"]=="BLOCKED":
                problems=["需先满足 Origin 工程的条件。"]
        sections.append(dict(name=name,status=group["status"],issues=problems))
    return dict(version=VERSION,sections=sections,python=report["python"],
                origin=report["origin"],dependencies=report["dependencies"],
                checked_license=False,native_execution="NOT_EXECUTED")


def start(path, archive, *, input_fn=None, output=None):
    """Choose a local result location before serving any page. No activation or installation."""
    from .diagnostics import doctor
    info=startup_info(doctor())
    output=output or sys.stderr
    def say(text):
        print(text,file=output,flush=True)
    def ask(question):
        say(question)
        try:
            return (input_fn or input)().strip().strip('"')
        except EOFError:
            return None
    say("Origin Studio　"+VERSION+"　·　本机启动")
    for section in info["sections"]:
        good=section["status"] in ("AVAILABLE","PRECHECK_OK")
        say("  "+section["name"]+"　"+("可预览" if section["status"]=="AVAILABLE" else
            "预检通过" if good else "条件未满足"))
        for problem in section["issues"]:
            say("    "+problem)
    require(info["sections"][0]["status"]=="AVAILABLE", "离线入口不可用，请先核对上方的解释器和发行包。")
    say("仅检查本机元数据。不会安装软件、检查许可或自动启动 Origin。")
    if path is None:
        path=ROOT.parent/"OriginStudio-workspace"
    while True:
        say("本机工作区　"+str(path))
        say("直接运行 launch.py 时请用 --workspace 指定同一目录。未指定时直接启动用包内 runs。")
        if archive is not None:
            say("只读旧目录　"+str(archive))
        say("选入的文件与整本工作簿副本保存在这里，建议使用个人专用目录。")
        answer=ask("按回车先离线打开，输入 2 启用原生确认，3 更换工作区，4 指定旧目录，Q 退出。")
        if answer is None or answer.lower()=="q":
            return None
        if answer in ("3","4"):
            value=ask("输入完整目录路径，回车返回。" if answer=="3" else
                      "输入旧版 runs 或工作区路径，回车取消旧目录。")
            if value is None:
                return None
            if answer=="3" and value:
                path=Path(value)
            if answer=="4":
                archive=Path(value) if value else None
            continue
        if answer not in ("","1","2"):
            continue
        try:
            live,old=check_pair(path,archive,write=True)
        except ChoiceError as exc:
            say(str(exc))
            continue
        native=answer=="2" and info["sections"][1]["status"]=="PRECHECK_OK"
        if answer=="2" and not native:
            say("原生条件未满足。保留输入与选项，先打开离线计划模式。")
        say("工作区　"+str(live)+"　·　请保留这个窗口，结束后按页面提示关闭会话。")
        return live,old,native,info
