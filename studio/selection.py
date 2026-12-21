"""Plan selection and confirmation. No Origin import, registry or COM access."""
from __future__ import annotations
import csv
import hashlib
import json
import os
import re
import secrets
import time
import uuid
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from .agent_entry import prepare
from .calibration import FIELDS
from .half_width import FIELDS as ERROR_FIELDS
from .plan import PRESETS, validate_options
from .quick_look import VerifiedScatter, header as compact_header
from .source import CSV_LIMIT, SourceError
from .style_presets import StyleLibrary, redirected

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples/SIMULATED_sensor_response.csv"
RUNS = ROOT / "runs"
STYLES = {"clean": "清晰", "mono": "单色", "talk": "汇报"}
KEYS = {"requirements","x", "y", "x_unit", "y_unit", "y_quantity", "labels", "data_kind", "formats", "preset",
        "kind", "connect", "connect_reason", "segments", "fit", *FIELDS, *ERROR_FIELDS,
        "style_ref", "style_overrides", "style_order", "page", "error_columns","group_by","group_values","x_quantity",
        "same_reaction","reaction_order","transform","all_temperatures","temperature_range_k","job","partition","replicates","inverse","phases","optical"}


class ChoiceError(ValueError):
    def __init__(self, message, *, diagnostics=None):
        super().__init__(message)
        self.diagnostics = diagnostics or []


def require(ok, message):
    if not ok:
        raise ChoiceError(message)


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class _Written:
    """Bind publication to bytes emitted by the writer, not a later read of the output."""

    def __init__(self, raw):
        self.raw = raw
        self.sha = hashlib.sha256()

    def write(self, text):
        block = text.encode("utf8")
        require(self.raw.write(block) == len(block), "文件未写完整")
        self.sha.update(block)
        return len(text)


def persist(path, obj):
    with path.open("xb") as raw:
        writer = _Written(raw)
        json.dump(obj, writer, ensure_ascii=False, indent=2, allow_nan=False)
    return writer.sha.hexdigest()


def request_for(source, choice):
    require(type(choice) is dict and not set(choice) - KEYS, "请求含未登记的选项，请重新选择")
    for k, v in choice.items():
        if k in ("style_ref", "style_overrides","job","partition","replicates","inverse","phases","optical","requirements"):
            require(type(v) is dict, f"{k} 需要明确的字段对象")
        elif k=="style_order":
            require(isinstance(v,list),"画笔位置需要由整数构成的列表")
        elif k in ("connect", "all_standards", "acknowledge_similar_roles", "standards_only",
                   "same_reaction","all_temperatures"):
            require(type(v) is bool, f"{k} 必须为布尔值")
        elif k=="temperature_range_k":
            require(isinstance(v,list) and len(v)==2,"请明确给出温度范围的下限与上限")
        elif k == "error_columns":
            require(isinstance(v,list) and len(v)==2,"需要逐一指定两组半宽")
        elif k == "segments":
            require(isinstance(v, list) and 2 <= len(v) <= 3, "请指定两个或三个分段")
        elif k in ("x","y", "labels","group_values") and isinstance(v, list):
            require(
                2 <= len(v) <= 3 and all(type(s) is str and len(s) <= 500 for s in v),
                "请按选列顺序提供两至三个 Y 和对应图例",
            )
        elif k != "formats":
            require(type(v) is str and len(v) <= 500, "列名或单位无效")
    if source.get("simulated") or source["name"].upper().startswith("SIMULATED"):
        require(choice.get("data_kind") == "SIMULATED", "模拟文件须保留模拟数据标记")
    request = dict(**deepcopy(choice), expected_sha256=source["sha256"])
    if source.get("format") == "xlsx":
        require(source["sheet"] and source["cell_range"], "请先选择工作表和包含表头的矩形区域")
        request.update(sheet=source["sheet"], cell_range=source["cell_range"],
                       expected_range_sha256=source["range_sha256"])
    return request


def native_issue(plan):
    if not plan or not plan["execution"]["row_requirement_met"]:
        return "至少需要两条有效的观测才能用 Origin 绘图"
    calibration = plan["data_analysis"].get("calibration") or plan["data_analysis"].get("arrhenius")
    if calibration and calibration["r_squared"] is None:
        return calibration["r_squared_reason"] + "本次仅支持离线复算。"
    for k in ("x", "y"):
        col = plan["data_analysis"][k]
        label = col["quantity"] + " / " + col["unit"]
        if len(label) > 44 or re.search(r"[\x00-\x1f\\]|[%$]\(", label):
            return f"{k.upper()} 轴标签过长或含 Origin 特殊标记，请另存列名简短的表格副本"
    return ""


def compile_checked(path, request, *, runs=None, preview=False):
    comparing=preview and "requirements" in request
    checked={k:v for k,v in request.items() if k!="requirements"} if comparing else request
    r = prepare(path, checked, runs=runs)
    if not r["plan"] or r["status"] not in ("PLAN_READY", "OFFLINE_ONLY"):
        raise ChoiceError(
            "；".join(f"{e['location']}　{e['reason']}" for e in r["diagnostics"][:5]) or "请检查列、单位与数据来源",
            diagnostics=r["diagnostics"],
        )
    if comparing:
        from .requirements import attach
        try:
            attach(r["plan"],request["requirements"])
        except SourceError as exc:
            raise ChoiceError(str(exc),diagnostics=[exc.diagnostic]) from exc
    return r["plan"]


def snapshot_name(data):
    return "input_snapshot.xlsx" if data.get("format") == "xlsx" else "input_snapshot.csv"


def snapshot(plan, folder):
    """Only consume the reviewed bytes. Preserve exact tokens plus their row mapping."""
    data = plan["data_analysis"]
    with Path(data["source_ref"]).open("rb") as f:
        raw = f.read(CSV_LIMIT + 1)
    require(hashlib.sha256(raw).hexdigest() == data["sha256"], "原表已变化，任务停止")
    with (folder / snapshot_name(data)).open("xb") as f:
        f.write(raw)
    with (folder / "rows.csv").open("xb") as binary:
        f = _Written(binary)
        write_rows(plan, f)
    plan_hash = persist(folder / "plan.json", plan)
    return {snapshot_name(data): data["sha256"], "rows.csv": f.sha.hexdigest(), "plan.json": plan_hash}


class _RowDigest:
    def __init__(self):
        self.sha = hashlib.sha256()

    def write(self,text):
        self.sha.update(text.encode("utf8"))
        return len(text)


def rows_digest(plan):
    """Reproduce the exact CSV encoding and quoting without writing another file."""
    out = _RowDigest()
    write_rows(plan,out)
    return out.sha.hexdigest()


def write_rows(plan, stream):
    """Use the identical original text and row mapping for saving and replay."""
    data = plan["data_analysis"]
    stream.write("\ufeff")
    writer = csv.writer(stream)
    if "replicates" in data:
        width="error" in data
        writer.writerow(["source_row","x","y",*(["h"] if width else []),"level","n","df","unit_id","column","source_rows"])
        for row in data["rows"]:
            writer.writerow([row["source_row"],row["x_text"],row["y_text"],*([row["h_text"]] if width else []),
                             row["level"],row["n"],row["df"],row.get("unit_id",""),row.get("column",""),
                             " ".join(map(str,row["source_rows"]))])
        return
    if "job" in data:
        fields=["trace_id","recipe_row","group","sample","metal_mol","ligand_mol","total_mol","baseline","corrected"]
        writer.writerow(["source_row","x","y",*fields])
        for row in data["rows"]:
            writer.writerow([row["source_row"],row["x_text"],row["y_text"],*(row[k] for k in fields)])
        return
    multiple = "ys" in data
    keys = [entry["id"] for entry in plan["chart_semantics"]["legend"]] if multiple else ["y"]
    if "error" in data:
        keys.append("h")
    if "errors" in data:
        keys = ["y1","h1","y2","h2"]
    if "traces" in plan["chart_semantics"]:
        keys.append("trace_id")
    if "arrhenius" in data:
        keys.extend(["temperature","rate","temperature_k","rate_s"])
    writer.writerow(["source_row","x",*keys])
    for row in data["rows"]:
        tokens = list(row["ys_text"]) if multiple else [row["y_text"]]
        if "error" in data:
            tokens.append(row["h_text"])
        if "errors" in data:
            tokens = [v for pair in zip(tokens,row["hs_text"],strict=True) for v in pair]
        if "trace_id" in row:
            tokens.append(row["trace_id"])
        if "arrhenius" in data:
            tokens.extend([row["temperature_text"],row["rate_text"],row["temperature_k"],row["rate_s"]])
        writer.writerow([row["source_row"],row["x_text"],*tokens])


class Studio:
    """Single source per page session. Browser supplies choices, never filesystem paths."""

    def __init__(self, path=None, *, runs=RUNS, allow_native=False):
        self.runs = Path(runs)
        self.library = StyleLibrary(self.runs)
        self.allow_native = allow_native
        self.current = None
        self._confirmed = None
        self._look = None
        self.path = self.source = None
        self._goal=None
        self._pending_widths=None
        self.browser_import = False
        self.session_id = secrets.token_urlsafe(18)
        if path is not None:
            self.load(path)

    def load(self, path, *, browser_import=False):
        self.current = None
        self._look = None
        self.proposal = None
        p = Path(path).absolute()
        r = prepare(p, {})
        if not r["source"] or r["status"] == "REJECTED":
            raise ChoiceError("；".join(i["reason"] for i in r["diagnostics"]) or "无法读取此文件")
        self.path = p
        self.browser_import = browser_import
        self.source = r["source"]
        self.session_id = secrets.token_urlsafe(18)
        return self.state()

    def select_range(self, session, sheet, cell_range):
        require(session == self.session_id and self.source, "当前来源已更换，请重新核对")
        self.cancel()
        self._look = None
        self.proposal = None
        require(self.source.get("format") == "xlsx", "仅 XLSX 支持选择工作表和区域")
        require(isinstance(sheet, str) and isinstance(cell_range, str) and sheet.strip() and cell_range.strip(),
                "请提供明确的工作表名称和矩形区域")
        result = prepare(self.path, dict(sheet=sheet, cell_range=cell_range, expected_sha256=self.source["sha256"]))
        if not result["source"] or result["status"] == "REJECTED":
            raise ChoiceError("；".join(f"{i['location']}　{i['reason']}" for i in result["diagnostics"]))
        self.source = result["source"]
        self.session_id = secrets.token_urlsafe(18)
        return self.state()

    def bind_requirements(self,seed):
        """Start from the loaded intent until a valid offer replaces it."""
        goal=seed.get("requirements")
        # An explicit delivery or color requirement is independent of unfinished
        # Y-error evidence. Keep this safeguard out of the serialized goal.
        self._pending_widths=(self.session_id if seed.get("draft") and any(
            k.startswith("error_columns[") for k in seed.get("missing",[])) else None)
        implicit=not goal and seed.get("draft") and "error_columns" in seed.get("choice",{})
        if implicit:
            goal={"errors":"dual"}
        self._goal=(self.session_id,deepcopy(goal),bool(implicit)) if goal else None

    def current_requirements(self):
        """A display-only copy; never includes an offer, source path or token."""
        if not self._goal or self._goal[0]!=self.session_id:
            return None
        return deepcopy(self._goal[1])

    def pending_widths(self):
        return self._pending_widths==self.session_id

    def requirement_anchor(self):
        goal=self.current_requirements()
        if goal is not None:
            goal.pop("previous",None)
        return goal

    def check_width_intent(self,choice):
        """Do not lose a pending pair when changing a chart or saving a partial choice."""
        if not self.pending_widths() or "error_columns" in choice:
            return
        goal=choice.get("requirements") or {}
        if isinstance(goal,dict) and (goal.get("errors")=="dual" or (
                goal.get("errors")=="none" and goal.get("origin")=="user"
                and goal.get("previous")==self.requirement_anchor())):
            return
        self.cancel()
        message="这份草稿还有两组半宽待核。请补齐原列、来源和定义，或明确确认改为不加误差棒。"
        raise ChoiceError(message,diagnostics=[dict(code="REQUIREMENT_CHANGE",location="requirements.errors",
                          field="requirements.errors",expected="dual",reason=message)])

    def check_draft_intent(self,choice):
        self.check_width_intent(choice)
        if self.requirement_anchor() and not self._goal[2]:
            self.check_requirements(choice)

    def check_requirements(self,choice):
        from .requirements import validate
        goal=choice.get("requirements")
        if "requirements" in choice:
            try:
                goal=validate(goal)
            except SourceError as exc:
                self.cancel()
                raise ChoiceError(str(exc),diagnostics=[exc.diagnostic]) from exc
        before=self.requirement_anchor()
        self.check_width_intent(choice)
        if not before or goal==self._goal[1]:
            return
        if self._goal[2] and "error_columns" in choice and (not goal or goal.get("errors","dual")=="dual"):
            return
        if goal and goal.get("origin")=="user" and goal.get("previous")==before:
            return
        self.cancel()
        message="本次明确要求已变。请先确认更改并保留上次要求，不能直接移除。"
        raise ChoiceError(message,diagnostics=[dict(code="REQUIREMENT_CHANGE",location="requirements.previous",
                                                  reason=message,expected=before)])

    def enabled(self):
        if callable(self.allow_native):
            return bool(self.allow_native(source=self.source))
        return bool(self.allow_native)

    def state(self):
        src = None
        if self.source:
            src = deepcopy({k: v for k, v in self.source.items() if k != "source_ref"})
            src["simulated"] = src.get("simulated", False) or src["name"].upper().startswith("SIMULATED")
            src["demo"] = self.path.resolve() == DEMO.resolve()
        return dict(
            source=src,
            session=self.session_id,
            native=self.enabled(),
            browser_import=self.browser_import,
            can_open_folder=hasattr(os, "startfile"),
            styles=[dict(id=k, name=STYLES[k], color=v[0], size=v[1]) for k, v in PRESETS.items()],
        )

    def _rejected_preview(self,choice,exc):
        # A cache miss is not a refusal. This runs only after validation has failed.
        if (self.requirement_anchor() or (isinstance(choice,dict) and "requirements" in choice)
                or any(d.get("level")=="conflict" or d.get("code","").startswith(
                    ("INVERSE_","OPTICAL_","SAMPLE_","PARTITION_","CYCLE_","TRACE_","ERROR_",
                     "NUMBER","SOURCE_","MISSING_VALUE","RANGE_CHANGED","PREPARED_CHANGED"))
                       for d in exc.diagnostics or [])):
            self.cancel()
            self._look=None
            self.proposal=None

    def preview(self, session, choice, *, _loading=False):
        """Read-only comparison; withdraw a previous offer on scientific conflict."""
        require(session == self.session_id and self.source, "当前表格已更换，请刷新")
        try:
            request = request_for(self.source, choice)
            self.check_width_intent(request)
            if not _loading and "requirements" not in request and self.requirement_anchor() and not self._goal[2]:
                request["requirements"]=deepcopy(self._goal[1])
            plan = compile_checked(self.path, request, runs=self.runs,preview=True)
        except ChoiceError as exc:
            self._rejected_preview(choice,exc)
            raise
        self._look = VerifiedScatter.capture(session,self.path,self.browser_import,request,plan,time.monotonic())
        response=self._display(plan)
        if not response.get("requirement_check",{}).get("matched",True):
            self.cancel()
        return response

    def offer(self, session, choice):
        require(session == self.session_id and self.source, "当前表格已更换，请刷新")
        self.current = None
        self._look = None
        request = request_for(self.source, choice)
        self.check_requirements(request)
        plan = compile_checked(self.path, request, runs=self.runs)
        self._look = VerifiedScatter.capture(session,self.path,self.browser_import,request,plan,time.monotonic())
        return self._authorize(request,plan,self._display(plan))

    def refresh_look(self,session,choice,known,*,preview=False):
        """Repaint an exact server-verified scope, or signal that a full compile is needed."""
        if preview is not True:
            self.cancel()
        require(type(preview) is bool,"请选择明确的预览或确认模式")
        require(session==self.session_id and self.source,"当前表格已更换，请刷新")
        try:
            return self._refresh_verified(session,choice,known,preview)
        except ChoiceError as exc:
            if preview:
                self._rejected_preview(choice,exc)
            raise

    def _refresh_verified(self,session,choice,known,preview):
        cache=self._look
        if cache is None:
            return None
        if cache.session!=session or time.monotonic()>=cache.until:
            self._look=None
            return None
        request=request_for(self.source,choice)
        self.check_width_intent(request)
        if preview and "requirements" not in request and self.requirement_anchor() and not self._goal[2]:
            request["requirements"]=deepcopy(self._goal[1])
        if not preview:
            self.check_requirements(request)
        if not cache.matches(self.path,self.source,self.browser_import,request,known):
            return None
        try:
            with self.path.open("rb") as stream:
                current=hashlib.sha256(stream.read(CSV_LIMIT+1)).hexdigest()
            if current!=cache.sha256 or str(self.path.resolve(strict=True))!=cache.resolved:
                self._look=None
                self.cancel()
                raise ChoiceError("原表已变化，请重新选择本次来源")
            problems=list(validate_options(request))
            if problems:
                raise ChoiceError(problems[0]["reason"],diagnostics=problems)
            plan=cache.refresh(request,self.runs)
        except SourceError as exc:
            raise ChoiceError(str(exc),diagnostics=[exc.diagnostic]) from exc
        except OSError as exc:
            self._look=None
            self.cancel()
            raise ChoiceError("无法重读原件或样式，请重新核对") from exc
        response=self._display(plan,reuse_rows=True)
        if not response.get("requirement_check",{}).get("matched",True):
            self.cancel()
        return response if preview else self._authorize(request,plan,response,compact=True)

    def _authorize(self,request,plan,response,*,compact=False):
        if "requirements" in request:
            from .requirements import evaluate,diagnostics
            require(plan.get("requirements")==request["requirements"],"要求已经改变，请重新核对。")
            errors=diagnostics(evaluate(plan))
            if errors:
                self.cancel()
                raise ChoiceError(errors[0]["reason"],diagnostics=errors)
        data = plan["data_analysis"]
        if "job" in data:
            request["job"]["expected_recipe_sha256"]=data["job"]["recipe_range_sha256"]
        if not response["native_issue"] and not self.enabled():
            response["native_issue"] = "本次仅支持离线计划，未启动 Origin"
        nonce = secrets.token_urlsafe(24)
        name = data["data_kind"] + "_" + datetime.now().strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:8]
        self.current = dict(
            plan=plan, request=request, token=nonce, until=time.monotonic() + 600, run=name
        )
        if "requirements" in request:
            # Only a successfully authorized selection advances the previous
            # intent. Previews, failed edits and cache misses never reach here.
            self._goal=(self.session_id,deepcopy(request["requirements"]),False)
        self._pending_widths=None
        if compact:
            self.current["compact"]=True
        return dict(response,token=nonce,run=name,target=str(self.runs / name))

    def _display(self, plan, *, reuse_rows=False):
        data = plan["data_analysis"]
        chart = plan["chart_semantics"]
        response = dict(
            plan_id=plan["plan_id"],
            digests=plan["digests"],
            x=data["x"],
            y=data["y"],
            data_kind=data["data_kind"],
            style=plan["appearance"],
            delivery=plan["delivery"],
            native_issue=native_issue(plan) or ("" if self.allow_native else "本次仅支持离线计划，未启动 Origin"),
            csv_rows=chart["row_range"],
            kind=chart["kind"],
            connect=chart["connect"],
            connect_reason=chart.get("connect_reason", ""),
            segments=chart.get("segments", []),
        )
        if "requirements" in plan:
            from .requirements import evaluate
            response.update(requirements=deepcopy(plan["requirements"]),requirement_check=evaluate(plan))
        if "legend" in chart:
            response["legend"] = chart["legend"]
        if reuse_rows:
            if "ys" in data:
                response["ys"]=data["ys"]
            return deepcopy(dict(response,reuse_rows=True))
        if "traces" in chart:
            response.update(trace_mode=chart["trace_mode"],traces=chart["traces"])
        if "partition" in data:
            response["partition"]=data["partition"]
        if "phases" in data:
            response["phases"]=data["phases"]
        if "optical" in data:
            response.update(optical=data["optical"],source_rows=data["source_rows"])
        if "replicates" in data:
            response["replicates"]=data["replicates"]
        if "group_by" in data:
            response.update(group_by=data["group_by"],group_values=data["group_values"])
        if data.get("format") == "xlsx":
            response.update(sheet=data["sheet"], cell_range=data["cell_range"], format="xlsx",
                            range_sha256=data["range_sha256"], column_letters=data["column_letters"],
                            cell_refs=[row["cell_refs"] for row in data["rows"]])
        if "calibration" in data:
            response["calibration"] = deepcopy(data["calibration"])
            if "inverse" in data:
                response.update(inverse=data["inverse"],source_rows=data["source_rows"])
        if "arrhenius" in data:
            response.update(arrhenius=data["arrhenius"],temperature=data["temperature"],rate=data["rate"],
                            source_rows=data["source_rows"])
        if "job" in data:
            response.update(job=data["job"],job_rows=data["rows"])
            if data["job"]["baseline"]=="endpoints":
                response["corrected_rows"]=[[r["source_row"],r["x"],r["corrected"]] for r in data["rows"]]
        if "standards" in data:
            response["standards"] = deepcopy(data["standards"])
        if "errors" in data:
            response.update(errors=data["errors"],error_bindings=data["error_bindings"],
                            error_rows=[[v for triple in zip(r["hs"],r["lowers"],r["uppers"],strict=True)
                                         for v in triple] for r in data["rows"]])
        if "error" in data:
            response.update(
                error=deepcopy(data["error"]),
                error_bindings=deepcopy(data["error_bindings"]),
                rows=[[r["source_row"], r["x"], r["y"], r["h"], r["lower"], r["upper"]] for r in data["rows"]],
            )
        elif "ys" in data:
            response.update(
                ys=data["ys"],
                rows=[[r["source_row"], r["x"], *r["ys"]] for r in data["rows"]],
            )
        else:
            response["rows"] = [[r["source_row"], r["x"], r["y"]] for r in data["rows"]]
        return deepcopy(response)

    def list_styles(self):
        try:
            return self.library.list()
        except (SourceError, OSError) as exc:
            raise ChoiceError(f"无法读取本机预设，{exc}") from exc

    def style_issues(self):
        try:
            return self.library.scan()[1]
        except (SourceError,OSError) as exc:
            raise ChoiceError("无法核对本机预设目录") from exc

    def read_style(self, ref):
        try:
            return self.library.read(ref)
        except (SourceError, OSError) as exc:
            raise ChoiceError(f"本机预设不可用，{exc}") from exc

    def save_style(self, session, plan_id, name):
        item = self.current
        require(session == self.session_id and item and time.monotonic() < item["until"],
                "当前预览已失效，请重新选择")
        plan = compile_checked(self.path, item["request"], runs=self.runs)
        require(plan["plan_id"]==plan_id and self._matches(item,plan), "请从当前预览保存风格")
        try:
            return self.library.save(plan, name)
        except (SourceError, OSError) as exc:
            raise ChoiceError(f"无法保存风格，{exc}") from exc

    def cancel(self):
        self.current = None

    @staticmethod
    def _matches(item,plan):
        # A compact preview never replaces the independently recompiled full plan.
        return (compact_header(plan) if item.get("compact") else plan)==item["plan"]

    def confirm(self, token, plan_id, action, browser_sha256=None):
        item = self.current
        require(
            item and type(token) is str and secrets.compare_digest(token, item["token"]),
            "选择已撤销、已使用或来自旧页面，请重新预览",
        )
        self.current = None
        self._look = None
        if self.browser_import:
            require(browser_sha256 == self.source["sha256"], "请重新选择原始表格，不能用缓存的副本代替本次文件核对")
        else:
            require(browser_sha256 is None, "当前数据源已切换")
        require(time.monotonic() < item["until"], "确认已过期，请重新预览")
        require(action in ("plan", "native"), "请选择导出计划或调用 Origin")
        plan = compile_checked(self.path, item["request"], runs=self.runs)
        require(plan["plan_id"]==plan_id and self._matches(item,plan), "计划或预设已变化，请重新核对")
        if action == "native":
            require(self.enabled(), "本次为离线模式，未启动 Origin")
            require(not native_issue(plan), native_issue(plan))
        folder = self.runs / item["run"]
        require(folder.resolve().parent == self.runs.resolve() and not redirected(self.runs), "结果目录异常")
        try:
            folder.mkdir(parents=True, exist_ok=False)
        except FileExistsError as exc:
            raise ChoiceError("输出目录已存在，未覆盖。请重新预览") from exc
        self._confirmed = None
        written = snapshot(plan, folder)
        receipt = dict(
            schema="origin-studio/confirmation-1",
            run=folder.name,
            action=action,
            plan_id=plan_id,
            request=item["request"],
            source_sha256=plan["data_analysis"]["sha256"],
            rows_sha256=written["rows.csv"],
            plan_sha256=written["plan.json"],
            source_mode="browser" if self.browser_import else "path",
            browser_sha256=browser_sha256,
            target=str(folder.resolve()),
            selected=plan["delivery"]["files"],
            confirmed=datetime.now().astimezone().isoformat(timespec="seconds"),
            native_authorized=action == "native",
        )
        written["confirmation.json"] = persist(folder / "confirmation.json", receipt)
        if action == "plan":
            written["evidence.json"] = persist(
                folder / "evidence.json",
                dict(status="OFFLINE_ONLY", native_execution="NOT_EXECUTED", plan_id=plan_id),
            )
        self._confirmed = (receipt, written, self.path)
        return folder

    def verify_publication(self, folder, action):
        """Use the in-memory approval for the current app, including offline jobs."""
        require(self._confirmed is not None, "没有可用于交付的本次确认")
        receipt, written, source = self._confirmed
        canonical = folder.resolve(strict=True)
        require(not redirected(self.runs) and not redirected(folder.parent) and not redirected(folder)
                and canonical.parent == self.runs.resolve(strict=True)
                and receipt["run"] == folder.name and str(canonical) == receipt["target"]
                and receipt["action"] == action and receipt["native_authorized"] is (action == "native"),
                "交付目录或确认动作不匹配")
        for name, digest in written.items():
            p = folder / name
            require(not redirected(p) and p.is_file() and file_hash(p) == digest,
                    f"确认后文件已改变，未交付 {name}")
        require(source == self.path and file_hash(source) == receipt["source_sha256"],
                "确认后来源已改变，请重新选择原件")
        return receipt["plan_id"], written.copy()


def revalidate(folder, *, runs=None):
    """Recompile just before isolated activation. Never trust a serialized plot alone."""
    if runs is None:
        root = RUNS
    else:
        from .workspace import safe_job
        root = safe_job(runs, folder)
    # A Windows temporary directory may be given as an 8.3 alias. Compare
    # canonical paths on both sides, retaining the original reparse checks.
    require(
        root.is_dir() and folder.is_dir()
        and not redirected(root)
        and not redirected(folder.parent)
        and not redirected(folder)
        and folder.parent.resolve(strict=True) == root.resolve(strict=True),
        "本次输出路径无效",
    )
    canonical = folder.resolve(strict=True)
    require(canonical.parent == root.resolve(strict=True), "本次输出位置发生变化")
    receipt = json.loads((folder / "confirmation.json").read_text("utf8"))
    plan = json.loads((folder / "plan.json").read_text("utf8"))
    data = plan["data_analysis"]
    require(
        (receipt["source_mode"] == "path" and receipt["browser_sha256"] is None)
        or (receipt["source_mode"] == "browser" and receipt["browser_sha256"] == data["sha256"]),
        "原表核对记录无效",
    )
    require(
        receipt["action"] == "native"
        and receipt["native_authorized"] is True
        and receipt["run"] == folder.name
        and receipt["target"] == str(canonical)
        and receipt["plan_id"] == plan["plan_id"]
        and receipt["plan_sha256"] == file_hash(folder / "plan.json")
        and receipt["selected"] == plan["delivery"]["files"]
        and receipt["source_sha256"] == data["sha256"] == file_hash(folder / snapshot_name(data))
        and receipt["rows_sha256"] == file_hash(folder / "rows.csv"),
        "确认与文件不匹配",
    )
    request = receipt.get("request")
    require(isinstance(request,dict) and request.get("expected_sha256")==data["sha256"]
            and (data.get("format")!="xlsx" or
                 (request.get("expected_range_sha256")==data["range_sha256"]
                  and "sheet" in request and "cell_range" in request)),
            "原件或主表选区的确认摘要缺失或不一致")
    if "job" in data:
        require(isinstance(request.get("job"),dict)
                and request["job"].get("expected_recipe_sha256")==data["job"]["recipe_range_sha256"],
                "配方选区的确认摘要已失效")
    now = compile_checked(Path(data["source_ref"]), request, runs=root)
    require(rows_digest(now)==receipt["rows_sha256"]==file_hash(folder/"rows.csv"),
            "历史行表与原件重新计算的逐行内容不一致")
    require(plan == now and not native_issue(now), "重新核对未通过")
    return now
