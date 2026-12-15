"""Guarded OriginSession for a single fresh, isolated Python worker.

Never import in an offline path. The wrapper is one-shot: no attachment, no
replacement server, no unverified cleanup, including from __del__ and atexit.
"""
from __future__ import annotations
from contextlib import contextmanager
import ctypes, gc, hashlib, json, os, re, sys, uuid
from pathlib import Path
from importlib.metadata import version

from .guard_windows import _ProcessTable, _same_process, _check, file_version

_active_lock = False


def registered_program():
    """Resolve the user's registered server without changing registration."""
    import winreg

    clsid = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, r"Origin.Application\CLSID")
    command = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\LocalServer32")
    match = re.match(r'^\s*"?(.+?\.exe)"?(?:\s|$)', command, re.I)
    _check(match, "Unable to identify Origin.Application")
    program = Path(os.path.expandvars(match.group(1)))
    _check(
        program.is_absolute() and program.name.casefold() == "origin64.exe" and program.is_file(),
        "Expected a locally installed 64-bit Origin server",
    )
    return program.resolve()


@contextmanager
def single_worker():
    """One local native worker per interactive Windows logon."""
    global _active_lock
    from ctypes import wintypes as w

    k = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x800)
    k.CreateMutexW.argtypes, k.CreateMutexW.restype = (w.LPVOID, w.BOOL, w.LPCWSTR), w.HANDLE
    k.CloseHandle.argtypes, k.CloseHandle.restype = (w.HANDLE,), w.BOOL
    handle = k.CreateMutexW(None, False, r"Local\OriginStudio_P1_SingleWorker")
    err = ctypes.get_last_error()
    _check(handle, f"无法取得 Origin 执行锁 ({err})")
    try:
        _check(err != 183, "已有 Studio 原生任务在执行，请稍后再试")
        _active_lock = True
        try:
            yield
        finally:
            _active_lock = False
    finally:
        k.CloseHandle(handle)


def idle_for_new(table):
    result = table.snapshot()
    _check(not result, "检测到正在使用的 Origin。现有工程保持原状，请保存并自行关闭后再试。")


def _deny(*args, **kwargs):
    raise RuntimeError("Studio 禁止隐式启动、附着和关闭 Origin")


def check_native_versions():
    """Apply the same tested package profile as the explicit diagnostic, before activation."""
    from .diagnostics import TESTED_PACKAGES
    for name, expected in TESTED_PACKAGES.items():
        if name != "pypdf":
            _check(version(name) == expected,
                   f"当前 {name} 版本未经验证。受测版本为 {expected}，请先运行 --doctor。")


class Host:
    """Only used in a disposable, isolated process. No changes on disk."""

    def prepare(self):
        _check(
            sys.flags.isolated
            and sys.dont_write_bytecode
            and sys.implementation.name == "cpython"
            and sys.version_info[:2] == (3, 12)
            and sys.platform == "win32"
            and sys.maxsize > 2**32,
            "Requires 64-bit Windows CPython 3.12 with -I -B",
        )
        _check(
            not any(m in sys.modules for m in ("originpro", "OriginExt", "PyOrigin")), "请使用新的 Python 进程"
        )
        self.program = registered_program()
        _check(
            file_version(self.program) == (10, 3, 5, 243),
            "Native support is limited to Origin 2026b build 10.3.5.243. No instance was started.",
        )
        check_native_versions()
        import OriginExt

        self.factory = OriginExt.Application
        OriginExt.Application = OriginExt.ApplicationSI = OriginExt.ApplicationCOMSI = _deny
        import originpro

        _check(originpro.oext and originpro.po._app is None, "需要未绑定的外部 Origin 实例")
        self.op = originpro
        # Hooks installed by originpro call these methods at shutdown.
        # They may release a reference but must never issue Exit, even Exit(True).
        self.op.po.Exit = self.op.po.Attach = _deny
        self.op.po.Detach = self.unbind

    def unbind(self):
        if hasattr(self, "op"):
            self.op.po._app = None

    def activate(self):
        factory, self.factory = self.factory, None
        raw = factory()
        # Native proxy lifetime is limited to the worker process. Neither SWIG
        # finalization nor wrapper finalization owns the right to close Origin.
        raw.thisown = False
        _check(not raw.thisown, "无法保护原生代理生命周期")
        return raw

    def server_pid(self, raw):
        # The COM server reports its own PID via a temporary session variable.
        _check(raw.LT_execute("sec -poc"), "Origin 未完成初始化")
        key = "stpid" + uuid.uuid4().hex[:12]
        try:
            _check(
                raw.LT_execute(
                    f"double {key}=0; Python.Exec(\"{key}=__import__('nt').getpid()\"); "
                    f"Python.GetReal({key},{key});"
                ),
                "无法查询服务器身份",
            )
            pid = raw.LT_get_var(key)
            _check(pid > 0 and pid == int(pid), "无效的 Origin 进程号")
            return int(pid)
        finally:
            try:
                _check(
                    raw.LT_execute(f"Python.Exec(\"globals().pop('{key}',None)\");"), "临时 Python 变量清理失败"
                )
            finally:
                _check(raw.LT_execute(f"del -al {key};"), "临时 LabTalk 变量清理失败")

    def bind(self, raw):
        _check(self.op.po._app is None, "Origin 代理已变化")
        self.op.po._app = raw
        return self.op


def startup(op):
    """Reject any non-default, named or populated startup project."""
    name = op.get_lt_str("%G")
    directory = op.path("p")
    _check(name.upper() in ("", "UNTITLED") and not directory, "检测到具名或恢复的工程，未改动")
    inventory = [(p.GetName(), int(p.GetType())) for p in op.po.GetPages()]
    books = list(op.pages("w"))
    _check(
        len(inventory) == len(books) <= 1 and all(t == op.po.OPT_WORKSHEET for _, t in inventory),
        "检测到非空初始工程，未做更改",
    )
    for book in books:
        _check(book.name == "Book1" and len(book) == 1, "初始工作簿不符合空白模板")
        sheet = book[0]
        _check(
            sheet.name == "Sheet1"
            and sheet.rows == 0
            and all(
                not sheet.to_list(i)
                and not sheet.obj[i].GetStrProp("formula")
                and all(not sheet.get_label(i, k) for k in ("L", "U", "C"))
                for i in range(sheet.cols)
            ),
            "初始工作表有内容，未做更改",
        )
    return {"name": name, "directory": directory, "pages": inventory}


def project_key(op):
    return (op.path("p").rstrip("\\/").casefold(), op.get_lt_str("%G").casefold())


class GuardedSession:
    """Restrict native actions and cleanup to one identified, newly created server."""

    def __init__(self, folder, *, table=None, host=None, enabled=False):
        self.op = None
        self.cleanup = {}
        self.live = table is None or host is None
        self.folder = Path(folder).resolve()
        self.table = table or _ProcessTable()
        self.host = host or Host()
        self.row = self.handle = self.raw = self.proxy = self.project = None
        self.done = self.used = False
        self.enabled = enabled
        self.events = []
        self.failure = None
        self.tag = "ST_" + uuid.uuid4().hex[:14]
        self.sheets = []
        self.graph = False
        self.series_count = 0
        self.corrected_count = None
        self.files = set()

    def revoke(self, stage, exc):
        if self.failure is None:
            self.failure = f"{stage}: {exc}"
            self.note("ownership-revoked", reason=self.failure)

    def note(self, event, **values):
        self.events.append(dict(event=event, **values))

    def _verify_image(self, row):
        _check(Path(row["executable_path"]).samefile(self.host.program), "Origin 可执行文件不符")

    def __enter__(self):
        _check(not self.used, "禁止重复使用会话")
        self.used = True
        try:
            _check(self.enabled, "原生能力未放行")
            _check(not self.live or _active_lock, "必须先取得独占执行权")
            idle_for_new(self.table)
            self.host.prepare()
            idle_for_new(self.table)
            start = self.table.clock()
            self.note("activate", start=start)
            self.raw = self.host.activate()
            rows = self.table.snapshot()
            _check(len(rows) == 1 and rows[0].get("creation_filetime", 0) >= start, "无法唯一识别新实例")
            candidate = rows[0]
            self._verify_image(candidate)
            pid = self.host.server_pid(self.raw)
            self.note("identity", reported=pid, observed=candidate, swig_owned=bool(self.raw.thisown))
            _check(pid == candidate["pid"], "COM 与进程身份不一致")
            again = self.table.snapshot()
            _check(len(again) == 1 and _same_process(candidate, again[0]), "实例归属发生变化")
            self.handle = self.table.pin(candidate, self._verify_image)
            self.row = candidate.copy()
            self.proxy = self.raw
            self.op = self.host.bind(self.raw)
            self._identity()
            _check(
                self.op.lt_float("@V") == 10.350243
                and Path(self.op.path("e")).samefile(self.host.program.parent),
                "Tested Origin build required (API 10.350243)",
            )
            self._accept_blank()
            self.owned_processes = [candidate.copy()]
            self.check("ready")
            return self
        except BaseException as exc:
            self.revoke("acquire", exc)
            self.note("blocked", reason=str(exc))
            self.close()
            raise

    def _identity(self):
        _check(
            self.row
            and self.handle
            and self.raw is self.proxy
            and self.op is not None
            and self.op.po._app is self.proxy
            and not self.table.exited(self.handle, 0),
            "Origin 实例归属未确认或已失效",
        )
        rows = self.table.snapshot()
        _check(len(rows) == 1 and _same_process(self.row, rows[0]), "Origin 进程归属发生变化")
        self._verify_image(rows[0])

    def _accept_blank(self):
        key = project_key(self.op)
        self.note("initial_project", name=key[1], directory=key[0])
        blank = startup(self.op)
        _check(
            key in {("", "untitled"), ("", "")}
            and key == project_key(self.op)
            and key[1] == blank["name"].casefold()
            and not blank["pages"],
            "仅接受无页面的全新空白工程",
        )
        self.project = key
        self.note("startup", **blank)

    def _contents(self):
        op = self.op
        if not self.sheets:
            _check(not startup(op)["pages"], "初始工程出现陌生页面")
            return
        actual = [(p.GetName(), int(p.GetType())) for p in op.po.GetPages()]
        expected = [("StudioData", op.po.OPT_WORKSHEET)]
        if self.graph:
            expected.append(("StudioGraph", op.po.OPT_GRAPH))
        if self.corrected_count is not None:
            expected.append(("Corrected", op.po.OPT_GRAPH))
        _check(sorted(actual) == sorted(expected), "工程出现未登记的页面或缺少已登记的页面")
        book = op.find_book("w", "StudioData")
        _check(
            book is not None and book.lname == self.tag and [sh.name for sh in book] == self.sheets,
            "本次工作簿的身份或工作表发生变化",
        )
        if self.graph:
            g = op.find_graph("StudioGraph")
            _check(
                g is not None
                and g.lname == self.tag + "_plot"
                and len(g) == 1
                and len(g[0].plot_list()) == self.series_count,
                "本次图页的身份或图层发生变化",
            )
        if self.corrected_count is not None:
            g = op.find_graph("Corrected")
            _check(self.graph and g is not None and g.lname == self.tag + "_corrected"
                   and len(g) == 1 and len(g[0].plot_list()) == self.corrected_count,
                   "校正图页的身份或对象数量发生变化")

    def check(self, stage):
        try:
            _check(not self.failure, self.failure)
            self._identity()
            _check(self.project is not None and project_key(self.op) == self.project, "当前项目已切换或不属于本次任务")
            self._contents()
            _check(self.project == project_key(self.op), "检查期间当前工程发生变化")
            self.note("checked", stage=stage, pid=self.row["pid"])
        except BaseException as exc:
            self.revoke(stage, exc)
            raise

    def workbook(self):
        self.check("new-sheet")
        _check(not self.sheets, "本轮只允许一个工作簿")
        sheet = self.op.new_sheet("w", lname=self.tag)
        _check(sheet is not None, "Origin could not create the data sheet")
        sheet.get_book().name = "StudioData"
        sheet.name = "XYData"
        self.sheets = ["XYData"]
        self.check("bind-sheet")
        return sheet

    def provenance(self):
        self.check("add-provenance")
        sheet = self.op.find_book("w", "StudioData").add_sheet("Provenance")
        self.sheets.append("Provenance")
        self.check("bind-provenance")
        return sheet

    def plot_xy(self, sheet, kind, bindings, *, half_width=False, corrected=False, partitioned=False):
        count=len(bindings)
        _check(kind in {"scatter","line","linesymbol"} and 1<=count<=(6 if partitioned else 3),
               "Unsupported XY graph")
        if partitioned:
            _check(not half_width and not corrected and count>=2 and (count<=3 or kind!="line")
                   and bindings[0][1]==1 and bindings[-1][2]==sheet.rows
                   and all(col==1 and first<=last and (kind!="line" or first<last)
                           for col,first,last in bindings)
                   and all(a[2]+1==b[1] for a,b in zip(bindings,bindings[1:])),
                   "Invalid sample or cycle boundaries")
        if corrected:
            _check(self.graph and self.series_count == 2 and not half_width and kind == "scatter"
                   and self.corrected_count is None and count == 2 and all(v[0]==3 for v in bindings),
                   "Unexpected secondary plot request")
        else:
            _check(not self.graph and self.corrected_count is None, "Duplicate primary plot request")
        name = "Corrected" if corrected else "StudioGraph"
        label = self.tag + ("_corrected" if corrected else "_plot")
        self.check("add-plot")
        graph=self.op.new_graph(template="scatter" if kind=="scatter" else "line",lname=label)
        _check(graph is not None,"Missing graph")
        graph.name=name
        graph.lname=label
        graph.activate()
        layer=graph[0]
        stride = 2 if half_width else 1
        if corrected:
            self.corrected_count = 0
        else:
            self.graph = True
        for sequence,(col,start,end) in enumerate(bindings):
            self._identity()
            i = sequence * stride + 1
            _check(1<=col<=3 and 1<=start<=end<=sheet.rows,"Unexpected plot range")
            if half_width:
                _check(col in (1,3) and col+1<sheet.cols-1,"Expected an adjacent reviewed Y-error column")
            options = {"colyerr": col+1} if half_width else {}
            plot = layer.add_plot(sheet, colx=0, coly=col, type=kind, **options)
            if corrected:
                self.corrected_count += 1
            else:
                self.series_count += stride
            self.check("register-plots")
            _check(plot is not None and plot.index()+1 == i, f"Unexpected main plot {i}")
            ref=f"[{name}]1!{i}"
            _check(self.op.lt_exec(f"range stP={ref};set stP -b {start};set stP -e {end};"),"Plot row range failed")
            if kind!="scatter":
                _check(self.op.lt_exec(f"range stP={ref}; set stP -l 1; StudioGraph!layer1.plot{i}.line.sortx=0;"),
                       "Cannot guarantee acquisition order")
            if half_width:
                _check(layer.get_float(f"plot{i+1}.pid") == 231,
                       "Expected a separate native Y-error plot")
                _check(self.op.lt_exec(
                    f"range stBase={ref}; set stBase -skip 0; range stErr=[StudioGraph]1!{i+1};"
                    f"set stErr -b {start}; set stErr -e {end}; set stErr -erdy 0; set stErr -os 0;"),
                    "Cannot set the error range or symmetry")
        layer.group(False)
        layer.rescale()
        _check((self.corrected_count if corrected else self.series_count) == count * stride, "Graph slot count changed")
        self.check("bind-plot")
        return graph


    def accept_fit(self):
        """Bind the two report sheets and the one graph just made by FitLinear."""
        try:
            self._identity()
            op = self.op
            _check(not self.failure and not self.graph and self.project == project_key(op),
                   "Origin changed during the fit")
            book = op.find_book("w", "StudioData")
            _check(book is not None and book.lname == self.tag, "Fit workbook changed")
            sheets = [sh.name for sh in book]
            added = ("FitLinear1", "FitLinearCurve1")
            _check(sorted(sheets) == sorted([*self.sheets, *added])
                   and [n for n in sheets if n not in added] == self.sheets, "Unexpected fit sheets")
            graphs = op.graph_list("p", True)
            _check(len(graphs) == 1 and len(graphs[0]) == 1 and len(graphs[0][0].plot_list()) == 2,
                   "Expected the data and fitted line in a single new graph")
            graph = graphs[0]
            actual = [(p.GetName(), int(p.GetType())) for p in op.po.GetPages()]
            _check(sorted(actual) == sorted([("StudioData", op.po.OPT_WORKSHEET),
                                             (graph.name, op.po.OPT_GRAPH)]), "Unexpected fit pages")
            _check(op.find_sheet("w", "[StudioData]FitLinearCurve1").rows >= 501, "Missing native fit curve")
            self._identity()
            _check(self.project == project_key(op), "Project switched before binding the fit")
            graph.name = "StudioGraph"
            graph.lname = self.tag + "_plot"
            self.sheets = sheets
            self.graph = True
            self.series_count = 2
            self.check("bind-fit")
            return graph
        except BaseException as exc:
            self.revoke("bind-fit", exc)
            raise

    def _owned_path(self, path):
        p = Path(path).resolve()
        _check(p.parent.is_relative_to(self.folder) and p.suffix.casefold() == ".opju", "工程路径不属于本次运行")
        return p

    def _adopt(self, path):
        self._identity()
        current = project_key(self.op)
        self.note("observed_location", directory=current[0], name=current[1])
        _check(
            current[0]
            and Path(current[0]).samefile(path.parent)
            and current[1] in (path.stem.casefold(), path.name.casefold())
            and self.op.get_lt_str("%@Q").lower().lstrip(".") == "opju",
            "工程实际位置与预期不一致",
        )
        self.project = current
        self.check("verified-path")
        self.note("project", path=str(path))

    def save(self, path):
        path = self._owned_path(path)
        self.check("save")
        _check(not path.exists(), "拒绝覆盖工程")
        self.project = None
        _check(
            self.op.save(str(path)) and path.is_file() and path.stat().st_size,
            "Origin could not save an editable project",
        )
        self._adopt(path)
        self.files.add(hashlib.sha256(path.read_bytes()).hexdigest())
        return path

    def reopen(self, path):
        path = self._owned_path(path)
        _check(
            path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() in self.files,
            "仅可重开本次保存的工程或其逐字节副本",
        )
        self.check("reopen")
        self.project = None
        _check(self.op.open(str(path), readonly=False, asksave=False), "无法重开工程")
        self._adopt(path)

    def __exit__(self, exc_type, exc, tb):
        result = self.close()
        if exc_type is None:
            _check(result.get("api_close") == "passed", "Could not verify native session cleanup")
        return False

    def close(self):
        if self.done:
            return self.cleanup
        self.done = True
        info = self.cleanup = {"api_close": "not_requested", "exit_attempts": 0, "owned": self.row}
        try:
            if self.failure is not None:
                info.update(api_close="blocked", reason=self.failure)
            elif self.row is not None:
                self.check("before-exit")
                info["exit_attempts"] = 1
                self.note("exit", pid=self.row["pid"])
                result = self.proxy.Exit(False)
                _check(result is None or result == 1, "Origin 退出回执异常")
                _check(self.table.exited(self.handle, 15000), "Origin 未确认退出，不强退")
                info["api_close"] = "passed"
        except BaseException as exc:
            info.update(api_close="blocked" if not info["exit_attempts"] else "failed", reason=str(exc))
        finally:
            self.host.unbind()
            self.op = self.raw = self.proxy = None
            gc.collect()
            if self.handle is not None:
                self.table.release(self.handle)
                self.handle = None
            try:
                info["remaining"] = [p["pid"] for p in self.table.snapshot()]
            except Exception as exc:
                info.update(api_close="failed", reason=str(exc))
            self.note("closed", **info)
            with (self.folder / "session.json").open("x", encoding="utf8") as f:
                json.dump(self.events, f, ensure_ascii=False, indent=2)
        return info
