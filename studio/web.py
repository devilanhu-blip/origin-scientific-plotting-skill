"""One local, expiring selection session. POST bodies never carry source or output paths."""
from __future__ import annotations
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote
from .source import CSV_LIMIT, SourceError, inspect_csv
from .artifacts import generated_names
from . import preferences
from .result_index import document as result_index
from .workspace import VERSION, safe_job
from . import workspace_api, import_table, second_edition, pickup, receipt_notes
from .page_layout import dependency_issue
from .selection import ChoiceError, require, file_hash, ROOT, DEMO, STYLES, redirected, revalidate, persist
from .agent_entry import _unique_fields
from .plan import appearance, EXTRA_COLORS

HTML = ROOT / "studio/index.html"


def _restore_form_types(studio, session, choice):
    """Undo JSON number spelling loss only for a matching server-side seed.

    A JS form sends 1 for 1.0. Preserve a previously verified numeric type only
    at known method fields. No user value, identity, authorization, computed
    output or missing key is filled from a proposal.
    """
    prior = getattr(studio, "proposal", None)
    if (not prior or session != studio.session_id or prior[0] != session
            or not isinstance(choice, dict) or (prior[1].get("draft") and not prior[1].get("local_draft"))):
        return choice
    seed = prior[1].get("choice",{}) if prior[1].get("local_draft") else prior[1]
    result = choice.copy()

    def restore_number(sent, original):
        if (type(sent) is int and abs(sent) < 2**53 and type(original) is float
                and original == sent):
            return original
        return sent

    for section in ("inverse", "replicates", "job", "optical"):
        source, fields = seed.get(section), choice.get(section)
        if not isinstance(source, dict) or not isinstance(fields, dict):
            continue
        fields = result[section] = fields.copy()
        # A textarea exposes LF for both CRLF and CR. Preserve the line
        # endings of the server copy only if the complete text agrees.
        for key in ("reason", "species_basis"):
            old = source.get(key)
            if isinstance(old, str) and fields.get(key) == old.replace("\r\n", "\n").replace("\r", "\n"):
                fields[key] = old
        if section == "inverse":
            for key in ("min_abs_slope", "qc_tolerance", "dilution"):
                if key in fields:
                    fields[key] = restore_number(fields[key], source.get(key))
            old, sent = source.get("x_range"), fields.get("x_range")
            if isinstance(old, list) and isinstance(sent, list) and len(sent) == len(old) == 2:
                fields["x_range"] = [restore_number(v, u) for v, u in zip(sent, old)]
    return result


CHANNELS = ROOT / "examples/SIMULATED_sensor_channels.csv"
CYCLE = ROOT / "examples/SIMULATED_cycle.csv"
CALIBRATION = ROOT / "examples/SIMULATED_calibration.csv"
WIDTHS = ROOT / "examples/SIMULATED_half_width.csv"
EXPERIMENTS = {
    "phased": "SIMULATED_phased",
    "optical": "SIMULATED_optical",
    "cycles": "SIMULATED_partition",
    "repeat-wide": "SIMULATED_replicates_wide",
    "repeat-long": "SIMULATED_replicates_long",
    "inverse": "SIMULATED_inverse",
    "arrhenius": "SIMULATED_arrhenius",
    "arrhenius-si": "SIMULATED_arrhenius_si",
    "dual": "SIMULATED_dual_width",
    "grouped": "SIMULATED_interleaved",
    "paired": "SIMULATED_independent_grids",
}
GALLERY = {
    "gallery/jobraw":"SIMULATED-job-raw.png",
    "gallery/jobdelta":"SIMULATED-job-corrected.png",
    "gallery/dual": "SIMULATED-dual-width.png",
    "gallery/energy": "SIMULATED-arrhenius.png",
    "gallery/widths": "SIMULATED-cycle-widths.png",
    "gallery/calibration": "SIMULATED-linear-standards.png",
    "gallery/scatter": "SIMULATED-native-scatter.png",
    "gallery/mono": "SIMULATED-mono-cycle.png",
    "gallery/talk": "SIMULATED-talk-channels.png",
    "gallery/slide": "SIMULATED-presentation-page.png",
}


def channels_demo(studio):
    """Only prefill a bundled example selected explicitly, never a browser import."""
    return bool(
        studio.source
        and not studio.browser_import
        and studio.path.resolve() == CHANNELS.resolve()
        and studio.source["headers"] == ["编号", "时间 [s]", "通道 A [mV]", "通道 B [mV]", "通道 C [mV]"]
    )


LAUNCHER = ROOT / "launch.py"
LIMIT = 32768
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def local_source(runs, name, content, *, workbook):
    """Use the browser's basename and a content address, never a client path."""
    require(0 < len(content) <= CSV_LIMIT, "请选择非空且不超过 16 MiB 的文件")
    require(
        isinstance(name, str)
        and name == name.strip()
        and len(name) <= 100
        and not re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
        and not re.match(r"(?i)^(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[1-9¹²³]) *\.", name)
        and Path(name).suffix.casefold() == (".xlsx" if workbook else ".csv"),
        "请使用有效的表格文件名，不要传入路径",
    )
    if workbook:
        require(content.startswith(b"PK\x03\x04"), "请选择有效的 XLSX 工作簿")
    else:
        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ChoiceError("请选择 UTF-8 编码的 CSV") from exc
    key = hashlib.sha256(content).hexdigest()
    root = runs / "imports"
    folder = root / key
    path = folder / name
    for item in (runs, root, folder, path):
        require(not redirected(item), "不支持重定向目录或文件")
    require(path.resolve().parent == folder.resolve(), "无效的文件名")
    folder.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as f:
            f.write(content)
    except FileExistsError:
        require(path.is_file() and file_hash(path) == key, "已有文件副本发生变化，请检查本机目录")
    return path


def local_csv(runs, name, content):
    return local_source(runs, name, content, workbook=False)


def base_styles(offer, choices):
    """Render all baseline swatches with the same slot mapping as the planner."""
    count = len(offer["style"].get("series", [])) or 1
    profiles = {}
    for item in choices:
        key = item["id"]
        base = appearance(key, count, offer["kind"], bool(offer["segments"]))
        if "calibration" in offer or "arrhenius" in offer:
            base["fit_line"] = dict(color=EXTRA_COLORS[key][0], line="solid",
                                    line_width=2.5 if key == "talk" else 1.5)
        profiles[key] = base
    return profiles


def launch(folder, approved=None, *, workspace=None):
    command = [
        sys.executable,
        "-I",
        "-B",
        "-X",
        "utf8",
        str(LAUNCHER),
        *(["--workspace", str(workspace)] if workspace is not None else []),
        "--native",
        "--worker",
        folder.name,
    ]
    # Bind the worker to the specific receipt via a private, one-use stdin pipe.
    def selected_plan():
        return revalidate(folder) if workspace is None else revalidate(folder,runs=workspace)
    plan = selected_plan()
    confirmation = file_hash(folder / "confirmation.json")
    require(approved is None or approved == confirmation, "原生确认已改变，未启动")
    p = subprocess.run(command, cwd=ROOT, input=confirmation, capture_output=True, encoding="utf8")
    if p.returncode:
        with (folder / "worker-error.txt").open("x", encoding="utf8") as f:
            f.write(p.stderr)
        if (folder / "evidence.json").is_file():
            error = json.loads((folder / "evidence.json").read_text("utf8")).get("error")
            if error:
                raise ChoiceError(error)
        raise ChoiceError((p.stderr.strip().splitlines() or ["Origin 子进程失败"])[-1])
    evidence_bytes = (folder / "evidence.json").read_bytes()
    receipt = json.loads(evidence_bytes.decode("utf8"))
    expected = plan["delivery"]["files"]
    require(
        receipt.get("status") == "NATIVE_VERIFIED_VISUAL_PENDING"
        and receipt.get("native_execution") == "FINISHED"
        and receipt.get("plan_id") == plan["plan_id"]
        and receipt.get("project_sha256") == receipt["sha256"]["project.opju"]
        and receipt.get("generated_sha256")
        == {n: receipt["sha256"][n] for n in generated_names(plan)}
        and receipt.get("files") == expected
        and sorted(x.name for x in (folder / "delivery").iterdir()) == sorted(expected),
        "实绘回执或交付文件与已确认的计划不符",
    )
    require(
        confirmation == file_hash(folder / "confirmation.json") and selected_plan() == plan,
        "任务计划或原始数据已改变",
    )
    for name in (*generated_names(plan), "rows.csv"):
        require(file_hash(folder / name) == receipt["sha256"][name], "原生输出或计算表已改变")
    if plan["delivery"]["page"] == "16:9":
        from .versions import _verify_wide
        _verify_wide(folder,plan["delivery"]["layout"],receipt["generated_sha256"])
        if "corrected.png" in receipt["generated_sha256"]:
            _verify_wide(folder,plan["delivery"]["layout"],receipt["generated_sha256"],corrected=True)
    if plan["delivery"]["page"] == "85mm":
        from .versions import _verify_narrow
        _verify_narrow(folder,plan["delivery"]["layout"],receipt["generated_sha256"])
        if "corrected.png" in receipt["generated_sha256"]:
            _verify_narrow(folder,plan["delivery"]["layout"],receipt["generated_sha256"],corrected=True)
    for name in expected:
        require(
            file_hash(folder / "delivery" / name)
            == file_hash(folder / name)
            == receipt["sha256"][name],
            "交付文件与原生导出不一致",
        )
    return receipt, hashlib.sha256(evidence_bytes).hexdigest()


def picker_page(token):
    """Only load the shipped interface resources, never a requested filename."""
    from .choices import catalog
    page = HTML.read_text("utf8")
    for name in ("picker.css", "picker.js", "samples.js", "kinetics.js", "continuous.js", "checks.js",
                 "composition.css", "composition.js", "workspace.css", "workspace.js", "study.css", "study.js",
                 "inverse.css", "inverse.js", "instrument.js", "finish.js", "finish.css", "phase_picker.js",
                 "continue.js", "continue.css", "response.js", "optical.js", "optical.css",
                 "goals.js", "pairs.js", "edition.js", "goals.css", "pickup.js", "pickup.css"):
        text = HTML.with_name(name).read_text("utf8")
        flag = "/*__" + name.upper().replace(".", "_") + "__*/"
        require(page.count(flag) == 1 and text.strip(), "选图台组件不完整")
        page = page.replace(flag, text)
    design = catalog()
    require({v["source"] for v in design["gallery"].values()}==set(GALLERY),
            "样张目录不一致")
    encoded = json.dumps(design,ensure_ascii=False,allow_nan=False).replace("<","\\u003c")
    return page.replace("__STUDIO_TOKEN__", token).replace("/*__CHOICES__*/",encoded).encode("utf8")


def seal_publication(folder, action, plan_id, written, docs, execution, parent=None, *, additions=(), edition_of=None):
    """Record a completed choice only after files and the original approval agree."""
    hashes = dict(written)
    for doc in docs:
        require(hashes.setdefault(doc["path"], doc["sha256"]) == doc["sha256"], "同一路径的结果摘要不一致")
    marker = folder / "published.json"
    require(not marker.exists() and not redirected(marker), "本次交付记录已存在")
    tmp = folder / (".publication-" + secrets.token_hex(12))
    content = dict(schema="studio.published/1", status="done", action=action, plan_id=plan_id,
                   native_execution=execution, sha256=hashes)
    if parent:
        content["parent"] = parent
    if edition_of is not None:
        require(parent and parent["run"]==edition_of,"第二版需要已核对的首版依据。")
        content["edition_of"] = edition_of
    index = folder / "result.html"
    require(not index.exists() and not redirected(index), "本机索引已存在")
    page = result_index(folder, action, plan_id, written, docs, additions=additions)
    digest = hashlib.sha256(page).hexdigest()
    content.update(index_sha256=digest, studio_version=VERSION)
    expected = persist(tmp, content)
    require(all(not redirected(folder / name) and not redirected((folder / name).parent)
                and file_hash(folder / name) == check for name, check in hashes.items())
            and file_hash(tmp) == expected, "交付记录或产物发生了变化")
    with index.open("xb") as stream:
        require(stream.write(page) == len(page), "本机索引未写完整")
    require(not redirected(index) and file_hash(index) == digest, "本机索引发生变化")
    tmp.rename(marker)
    require(file_hash(marker) == expected and not redirected(marker)
            and file_hash(index) == digest and not redirected(index)
            and all(not redirected(folder / name) and not redirected((folder / name).parent)
                    and file_hash(folder / name) == check for name, check in hashes.items()), "交付摘要不一致")
    return dict(path="result.html", sha256=digest)


class App:
    def __init__(self, studio, once=False):
        self.studio = studio
        self.once = once
        self.lock = threading.RLock()
        self.card_checks = threading.BoundedSemaphore(2)
        self.files = {}
        self.access = {}
        self.job = {"status": "idle"}
        self.complete = False
        self.closing = False
        self.close_reply = threading.Event()
        self.last = time.monotonic()
        self.worker = None
        self.folder = None
        self.demo_book_digest = None
        self.demo_areas = {}
        self.token = secrets.token_urlsafe(32)
        self.prefix = "/" + secrets.token_urlsafe(18) + "/"
        self.page = picker_page(self.token)
        self.actual_image = None
        self.corrected_image = None
        self.table_preview = None
        self.prepared = None
        self.first_edition = self.pending_edition = self.edition_parent = None

    def publish(self, folder, action):
        approved_id, written = self.studio.verify_publication(folder, action)
        workspace_api.validate_parent(self.studio)
        second_edition.validate_parent(self,folder)
        self._verified_plan = approved_id
        if action == "native":
            # Do not infer whether Origin ran from a partial file or an unverified receipt.
            self._stage = "native_worker"
            workspace = getattr(self.studio, "workspace", None)
            worker_args = {} if workspace is None else {"workspace": workspace}
            receipt, written["evidence.json"] = launch(folder, written["confirmation.json"], **worker_args)
            self._stage = "publish"
            names = [("delivery/" + n, n) for n in receipt["files"]]
            if "optical.json" in receipt["generated_sha256"]:
                names.extend([("optical.txt","透光率与吸光度换算表"),("optical.json","原始读数、换算与公式核对")])
            if "calibration.json" in receipt["generated_sha256"]:
                names.append(("calibration.json", "拟合参数与残差"))
            if "inverse.json" in receipt["generated_sha256"]:
                names.extend([("inverse.txt","未知样反算和质控结果"),("inverse.json","标准、未知样和条件明细")])
            if "replicates.json" in receipt["generated_sha256"]:
                names.extend([("replicates.txt","重复与统计报告"),("replicates.json","原始记录与各水平明细")])
            if "arrhenius.json" in receipt["generated_sha256"]:
                names.extend([("arrhenius.txt", "Arrhenius 分析报告"),("arrhenius.json", "换算与拟合明细")])
            if "job.json" in receipt["generated_sha256"]:
                names.extend([("job.txt","连续变化法分析报告"),("job.json","配方与读数对应明细")])
                if "corrected-layout.json" in receipt["generated_sha256"]:
                    names.append(("corrected-layout.json","校正图页面尺寸与字号"))
                if "corrected-origin-original.pdf" in receipt["generated_sha256"]:
                    names.append(("corrected-origin-original.pdf","校正图原始 PDF"))
                for extra in ("corrected.png","corrected.pdf"):
                    if extra in receipt["generated_sha256"] and extra not in receipt["files"]:
                        names.append((extra,"核验校正图 "+extra[-3:].upper()))
            if "layout.json" in receipt["generated_sha256"]:
                names.append(("layout.json", "页面尺寸与字号"))
                if "origin-original.pdf" in receipt["generated_sha256"]:
                    names.append(("origin-original.pdf", "查看 Origin 原始 PDF"))
            names.extend(
                (name, "查看验收 " + name[-3:].upper())
                for name in ("graph.png", "graph.pdf")
                if name not in receipt["files"]
            )
        else:
            self._stage = "publish"
            names = []
            receipt = json.loads((folder / "evidence.json").read_text("utf8"))
            require(receipt["status"] == "OFFLINE_ONLY" and receipt["native_execution"] == "NOT_EXECUTED",
                    "离线计划的执行状态不符")
        require(receipt["plan_id"] == approved_id, "任务确认与返回的计划不一致")
        names.extend((n, n) for n in ("rows.csv", "plan.json", "evidence.json"))
        docs = []
        with self.lock:
            for rel, label in names:
                file = folder / rel
                require(file.resolve().is_relative_to(folder.resolve()) and file.is_file()
                        and not redirected(file) and not redirected(file.parent), "产物异常")
                uid = "result/" + secrets.token_urlsafe(12)
                sha = file_hash(file)
                if rel in written:
                    require(sha == written[rel], "交付记录已变化")
                if action == "native" and file.name in receipt["sha256"]:
                    require(sha == receipt["sha256"][file.name], "取用文件时检测到内容变化")
                purpose = ("delivery" if rel.startswith("delivery/") else
                           "review" if file.suffix in (".pdf", ".png") else "record")
                item = dict(name=label, path=rel, sha256=sha, purpose=purpose)
                if not self.once:
                    item["url"] = uid
                docs.append(item)
            self.studio.verify_publication(folder, action)
            workspace_api.validate_parent(self.studio)
            require(all(file_hash(folder / item["path"]) == item["sha256"] for item in docs),
                    "交付前检测到文件变化")
            prior=second_edition.validate_parent(self,folder)
            current_plan=json.loads((folder/"plan.json").read_text("utf8"))
            requirements=current_plan.get("requirements")
            parent = self.revision_source(folder, prior)
            same_inputs = False
            if parent and not prior:
                rebind = self.studio.proposal[1].get("rebinding") or {}
                if rebind.get("location_only") or rebind.get("data_relocated"):
                    same_inputs = rebind.get("data_sha256") == json.loads(
                        (folder / "plan.json").read_text("utf8"))["digests"]["data_analysis"]
            additions = receipt_notes.additions(self.studio, current_plan) if not prior else []
            # Pin immediate links to the same checked root as history, including Windows short names.
            grant_root = safe_job(self.studio.runs, folder)
            index = seal_publication(folder, action, approved_id, written, docs, receipt["native_execution"], parent,
                                     additions=additions, edition_of=prior["resumed_from"] if prior else None)
            pub_digest = file_hash(folder / "published.json")
            record = pickup.Reference(folder.name, pub_digest, "missing:" if action=="native" else "not_applicable:")
            self.files.update({entry["url"]:pickup.Grant("current", grant_root, record,
                                                        entry["path"], entry["sha256"])
                               for entry in docs if "url" in entry})
            self.actual_image = ((folder / "graph.png", receipt["sha256"]["graph.png"])
                                 if action == "native" else None)
            self.corrected_image = ((folder/"corrected.png",receipt["sha256"]["corrected.png"])
                                    if action=="native" and "corrected.png" in receipt["sha256"] else None)
            msg = "工程编辑和数据读回通过。请检查图件的裁切、单位、文字与图例。" if action == "native" else "计划已保存。本次未启动 Origin。"
            self.job = dict(status="done", stage="published", message=msg, action=action, folder=str(folder), files=docs,
                            index=index, studio_version=VERSION, plan_id=receipt["plan_id"], native_execution=receipt["native_execution"],
                            visual_review=receipt.get("visual_review","not_applicable"))
            if parent:
                self.job["parent"] = parent
                if same_inputs:
                    self.job["source_metadata_only"] = True
            self.first_edition=None
            if action=="native":
                self.job["published_sha256"]=pub_digest
                if not self.once:
                    self.job["collection"]=pickup.grant(self,pickup.Grant("current",grant_root,record))
            if additions:
                self.job["width_additions"]=additions
            if requirements:
                self.job["requirements"]=requirements
                changes=receipt_notes.requirement_change_text(requirements)
                if changes:
                    self.job["requirement_changes"]=changes
                target=requirements.get("next_edition")
                if target and not prior and not self.once:
                    self.first_edition=dict(edition=target,run_id=folder.name,plan_id=approved_id,
                        session=self.studio.session_id,action=action,published_sha256=file_hash(folder/"published.json"))
                    self.job["next_edition"]=target
            if prior:
                self.job["edition_of"]=prior["resumed_from"]
            print(json.dumps(self.job, ensure_ascii=False), flush=True)
            self.complete = self.once

    def revision_source(self, folder, prior=None):
        """Link a revision to the verified choice. Never copy execution authority."""
        proposal = getattr(self.studio, "proposal", None)
        if not prior and (not proposal or proposal[0] != self.studio.session_id):
            return None
        seed = prior or proposal[1]
        if not seed.get("resumed_from"):
            return None
        digests = json.loads((folder / "plan.json").read_text("utf8"))["digests"]
        previous = seed["resumed_digests"]
        if prior:
            require(all(digests[k]==previous[k] for k in second_edition.CORE),"第二版数据或图义与首版不同。")
        changed = sorted(k for k in digests.keys() | previous.keys() if previous.get(k) != digests.get(k))
        return dict(run=seed["resumed_from"], plan_id=seed["resumed_plan_id"],
                    published_sha256=seed["resumed_record_sha256"], changed=changed)

    def work(self, folder, action):
        self._stage = "verify_confirmation"
        self._verified_plan = (self.job.get("plan_id")
                               if self.job.get("status") == "running" and
                               self.job.get("folder") == str(folder) else None)
        try:
            self.publish(folder, action)
        except BaseException as exc:
            with self.lock:
                execution = "NOT_EXECUTED"
                if action == "native" and self._stage != "verify_confirmation":
                    execution = "FINISHED" if self._stage == "publish" else "UNKNOWN"
                self.job = dict(status="failed", action=action, plan_id=self._verified_plan,
                                native_execution=execution, stage=self._stage, folder=str(folder),
                                message=str(exc) or "任务未完成，请核对本次记录。", files=[])
                self.complete = self.once
                print(json.dumps(self.job, ensure_ascii=False), flush=True)

    def workbook_status(self, state):
        source = state.get("source")
        if (self.demo_book_digest and source and not state["browser_import"]
                and source.get("sha256") == self.demo_book_digest and source.get("format") == "xlsx"):
            state.update(workbook_demo=True, table_ranges=self.demo_areas.copy())
        return state

    @staticmethod
    def with_suggestions(data):
        if not data.get("source") or not data.get("session"):
            return data
        from .drafts import suggestions
        return dict(data, suggestions=suggestions(data["source"]))

    def preview_image(self, digest):
        with self.lock:
            item=next((v for v in (self.actual_image,self.corrected_image) if v and v[1]==digest),None)
            require(self.job["status"] == "done" and self.job.get("action") == "native"
                    and item, "没有对应的本次原生图")
            image = item[0]
            require(not redirected(image) and not redirected(image.parent), "图件位置已变化")
            raw = image.read_bytes()
            require(hashlib.sha256(raw).hexdigest() == digest, "图件已变化，未显示")
            return raw

    def import_csv(self, name, content):
        return self.import_source(name, content, workbook=False)

    def source_snapshot(self, session, browser_sha256=None):
        s = self.studio
        require(s.source and session == s.session_id, "当前表格已更换，无法查看旧行")
        if s.browser_import:
            require(browser_sha256 == s.source["sha256"], "请重新选择原始表格")
        if s.source.get("format") == "xlsx":
            from .xlsx_loader import inspect_xlsx
            require(s.source.get("cell_range"), "请先选择工作表区域")
            snapshot = inspect_xlsx(s.path, s.source["sheet"], s.source["cell_range"])
            require(snapshot.source["range_sha256"] == s.source["range_sha256"], "选区内容已更改")
        else:
            snapshot = inspect_csv(s.path)
        require(snapshot.source["sha256"] == s.source["sha256"], "文件已改变，请重新读取原表")
        return snapshot

    def group_options(self, session, header, browser_sha256=None):
        snapshot = self.source_snapshot(session, browser_sha256)
        require(isinstance(header, str) and header in snapshot.source["headers"], "请选择样品列")
        idx = snapshot.source["headers"].index(header)
        counts = {}
        for line, row in snapshot.records:
            value = row[idx]
            require(value.strip() and len(value) <= 500, f"第 {line} 行样品值为空或过长，请核对原表。")
            counts[value] = counts.get(value, 0) + 1
            require(len(counts) <= 3, "发现超过三个组值。请核实样品列及空格，当前支持两个或三个组。")
        require(len(counts) >= 2, "这列只有一个组值，可选择共用 X。")
        return dict(groups=[dict(value=v, count=n) for v,n in counts.items()])

    def source_page(self, session, page, browser_sha256=None):
        require(type(page) is int and page >= 1, "页码无效")
        s = self.studio
        snapshot = self.source_snapshot(session, browser_sha256)
        count = len(snapshot.records)
        pages = max(1, (count+39)//40)
        require(page <= pages, "页码超出记录范围")
        offset = (page-1)*40
        items = [[n, *row] for n, row in snapshot.records[offset:offset+40]]
        return dict(page=page, pages=pages, count=count, rows=items, sha256=s.source["sha256"])

    def import_source(self, name, content, *, workbook):
        with self.lock:
            self.check_location()
            require(
                not self.closing and not self.complete and self.job["status"] != "running",
                "当前会话不能更换文件",
            )
            self.studio.cancel()
            new = local_source(self.studio.runs, name, content, workbook=workbook)
            state = self.studio.load(new, browser_import=True)
            self.job = {"status": "idle"}
            return state

    def instrument(self, action, name, content, options, proof=None):
        """Preview in memory first. A confirmed copy is its own input, never the original."""
        with self.lock:
            self.check_location()
            require(not self.complete and not self.closing and self.job["status"] != "running",
                    "当前会话不能整理文件。")
            prior = self.table_preview
            self.table_preview = None
            s = self.studio
            if action == "preview-table":
                summary, _, _ = import_table.convert(name, content, options)
                self.table_preview = (s.session_id, summary["proof"])
                return summary
            require(action=="prepare-table" and type(proof) is str and prior==(s.session_id,proof),
                    "请先按当前选项查看整理预览，换表或更改读取方式后须重新核对。")
            s.cancel()
            result = import_table.create_copy(s.runs, name, content, options, proof)
            state = s.load(result["source"])
            require(s.source["sha256"] == result["files"][result["source"].name],"整理副本已变化。")
            result["session"] = s.session_id
            result["name"] = name
            self.prepared = result
            self.job = {"status":"idle"}
            self.add_preparation(state)
            return state

    def retain_goals(self, state, previous=None):
        """Keep only declared goals on re-read. Never carry evidence, row bindings or authority."""
        s=self.studio
        if not s.source or state.get("session")!=s.session_id:
            return state
        if previous and not state.get("proposal"):
            goal,pending=previous
            if goal or pending:
                s.bind_requirements({"draft":True,"requirements":goal,
                                     "missing":["error_columns[0].header"] if pending else []})
        goal=s.current_requirements()
        if goal or s.pending_widths():
            state["retained_requirements"]=goal
            state["pending_widths"]=s.pending_widths()
        return state

    def add_preparation(self, state):
        s=self.studio
        if not s.path or not state.get("session") or state["session"]!=s.session_id:
            return
        if (not self.prepared or self.prepared["source"]!=s.path) and (
                s.path.parent.parent.name.casefold()=="prepared"
                and re.fullmatch(r"values_[0-9a-f]{16}",s.path.parent.name,re.I)):
            with s.path.open("rb") as stream:
                self.prepared=import_table.verify_managed(s.path,stream.read(CSV_LIMIT+1))
        if self.prepared and self.prepared["source"]==s.path:
            self.prepared["session"]=s.session_id
            state["prepared"] = dict(name=self.prepared["name"],folder=str(self.prepared["source"].parent),
                                     sha256=self.prepared["files"]["original.bin"])

    def check_location(self):
        from .workspace import root_path
        workspace=getattr(self.studio,"workspace",None)
        if workspace is not None:
            require(root_path(workspace,exists=True)==workspace==self.studio.runs,"当前工作区位置发生变化")

    def dispatch(self, key, data):
        require(type(data) is dict, "请求必须为对象")
        keys = {
            "demo": set(),
            "channels": set(),
            "cycle": set(),
            "calibration": set(),
            "widths": set(),
            "workbook": set(),
            "job-demo": set(),
            "job-optical": set(),
            "recipe-area": {"session","sheet","cell_range"},
            "cancel": set(),
            "close": set(),
            "reload": set(),
            "range": {"session", "sheet", "cell_range"},
            "source-page": {"session", "page"},
            "group-options": {"session", "header"},
            "phase-options": {"session", "header"},
            "partition-options": {"session","sample_column","condition_column","cycle_column"},
            **{name: set() for name in EXPERIMENTS},
            "offer": {"session", "choice"},
            "check-widths": {"session","choice"},
            "preview": {"session", "choice", "known"},
            "refresh-look": {"session", "choice", "known"},
            "versions": {"session"},
            "resume": {"session", "run_id"},
            "list-styles": set(),
            "save-style": {"session", "plan_id", "name"},
            "save-finish": {"session", "plan_id", "name"},
            "read-style": {"ref"},
            "submit": {"token", "plan_id", "action"},
            "folder": set(),
            **{name: fields.copy() for name,fields in workspace_api.ACTIONS.items()},
            **{name: fields.copy() for name,fields in second_edition.ACTIONS.items()},
        }
        if key == "verify-card":
            # A slow historical snapshot must not monopolize the active selection.
            # No names or file links are issued until a complete, fresh verification.
            with self.card_checks:
                with self.lock:
                    require(set(data)==keys[key] and not self.closing and not self.complete
                            and self.job["status"]!="running","记录查看已失效。")
                    self.check_location()
                    root=workspace_api._root(self.studio,data["scope"])
                card=workspace_api.continuation._verified(
                    root,data["run_id"],data["published_sha256"],False)[0]
                with self.lock:
                    require(not self.closing and not self.complete and self.job["status"]!="running"
                            and root==workspace_api._root(self.studio,data["scope"]),
                            "工作区状态已变化。")
                    return card
        with self.lock:
            if (key in workspace_api.continuation.USES_FILE or key in ("check-widths","edition-preview","edition-confirm","submit", "range", "source-page", "group-options", "phase-options", "partition-options", "recipe-area", "resume", "versions", "relink")) and self.studio.browser_import:
                keys[key].add("browser_sha256")
            require(key in keys and set(data) == keys[key], "不支持的请求")
            require(not self.closing and not self.complete, "当前选择会话已结束")
            require(self.job["status"] != "running", "请等待本次任务完成")
            s = self.studio
            if key not in ("close","cancel","environment"):
                self.check_location()
            if (self.prepared and self.prepared["source"]==s.path and
                    (key in workspace_api.continuation.USES_FILE or key in ("check-widths","edition-preview","edition-confirm","offer","preview","refresh-look","submit","save-style","save-finish","source-page",
                            "resume","reload","group-options","phase-options","partition-options"))):
                try:
                    import_table.verify_copy(self.prepared)
                except (OSError, ChoiceError) as exc:
                    s.cancel()
                    raise ChoiceError("原件快照、整理规则或值表已变化，请重新整理。") from exc
            second_parent=None
            if key in second_edition.ACTIONS:
                prepared=second_edition.request(self,key,data)
                if key!="edition-confirm":
                    return prepared
                data,second_parent=prepared
                key="submit"
            elif key not in ("folder","environment","source-page"):
                self.pending_edition=None
            if key in workspace_api.ACTIONS:
                return workspace_api.dispatch(self,key,data)
            if key in ("versions", "resume"):
                from .versions import versions, resume
                require(s.source and data["session"] == s.session_id, "来源已切换")
                if s.browser_import:
                    require(s.source["sha256"] == data.get("browser_sha256"), "请重新选择当前原件")
                if key == "versions":
                    return dict(versions=versions(s))
                s.cancel()
                seed = resume(s, data["run_id"], browser_sha256=data.get("browser_sha256"))
                self.job = {"status": "idle"}
                state=self.workbook_status(s.state())
                self.add_preparation(state)
                return dict(proposal=seed, state=state)
            if key == "source-page":
                return self.source_page(**data)
            if key=="check-widths":
                from .drafts import _draft
                s.cancel()
                self.source_snapshot(data["session"],data.get("browser_sha256"))
                q=data["choice"]
                require(isinstance(q,dict) and "error_columns" in q,"请先选择两组响应与半宽。")
                s.check_requirements(q)
                try:
                    partial=_draft(s,q)
                except SourceError as exc:
                    raise ChoiceError(str(exc),diagnostics=[exc.diagnostic]) from exc
                return dict(missing=partial["missing"],error_tasks=partial.get("error_tasks",[]))
            if key == "phase-options":
                snap=self.source_snapshot(data["session"],data.get("browser_sha256"))
                require(isinstance(data["header"],str) and data["header"] in snap.source["headers"],
                        "请先选择实际阶段列。")
                index=snap.source["headers"].index(data["header"])
                phases=[]
                for line,cells in snap.records:
                    value=cells[index]
                    require(value.strip() and len(value)<=120, f"原行 {line} 的阶段空白或过长。")
                    if not phases or phases[-1]["value"]!=value:
                        require(len(phases)<3 and not any(t["value"]==value for t in phases),
                                f"原行 {line} 出现阶段回入或超过三段，请核实实际圈次或改用长表。")
                        phases.append(dict(value=value,first=line,count=0))
                    phases[-1].update(last=line,count=phases[-1]["count"]+1)
                require(len(phases)>=2,"需要两个或三个连续的原文阶段。")
                return dict(phases=phases)
            if key == "group-options":
                return self.group_options(**data)
            if key == "partition-options":
                from .partitions import enumerate_groups
                snap = self.source_snapshot(data["session"], data.get("browser_sha256"))
                fields={k:data[k] for k in ("sample_column","condition_column","cycle_column")}
                require(all(v is None or isinstance(v,str) and 0 < len(v) <= 500 for v in fields.values()),
                        "请使用样品、条件与循环的原始列名")
                try:
                    return dict(groups=enumerate_groups(snap,**fields))
                except SourceError as exc:
                    raise ChoiceError(exc.diagnostic["reason"], diagnostics=[exc.diagnostic]) from exc
            if key == "recipe-area":
                from .xlsx_loader import inspect_xlsx
                self.source_snapshot(data["session"],data.get("browser_sha256"))
                require(s.source.get("format")=="xlsx" and type(data["sheet"]) is str and
                        data["sheet"] != s.source["sheet"] and type(data["cell_range"]) is str,
                        "先选读数区域，再指定同一工作簿内另一张工作表的配方区域。")
                other=inspect_xlsx(s.path,data["sheet"],data["cell_range"]).source
                require(other["sha256"]==s.source["sha256"],"工作簿已改变，请重选原始文件")
                return {k:other[k] for k in ("sheet","cell_range","header_row","range_sha256","column_letters",
                                            "headers","columns","row_count","preview","preview_rows")}
            if key in ("job-demo","job-optical"):
                from .workbook_demo import job_workbook
                from .review import prefill
                optical=key=="job-optical"
                raw,_=job_workbook(optical=optical)
                filename="SIMULATED_job_fraction.xlsx" if optical else "SIMULATED_continuous.xlsx"
                path=local_source(s.runs,filename,raw,workbook=True)
                s.cancel()
                s.load(path)
                example="SIMULATED_job_fraction.json" if optical else "SIMULATED_job.json"
                req=json.loads((ROOT/"examples"/example).read_text("utf8"),object_pairs_hook=_unique_fields)
                require(req.get("data_kind")=="SIMULATED","模拟示例标记有误")
                seed=prefill(s,req)
                self.job={"status":"idle"}
                return dict(s.state(),proposal=seed,sample_review=True)
            if key in EXPERIMENTS:
                from .review import prefill
                sample = ROOT / "examples" / EXPERIMENTS[key]
                request = json.loads(sample.with_suffix(".json").read_text("utf8"), object_pairs_hook=_unique_fields)
                require(request.get("data_kind") == "SIMULATED", "示例必须标记模拟数据")
                s.cancel()
                state = s.load(sample.with_suffix(".csv"))
                state["proposal"] = prefill(s, request)
                state["sample_review"] = True
                self.job = {"status": "idle"}
                return state
            if key == "close":
                s.cancel()
                self.closing = True
                return {"closed": True}
            if key == "cancel":
                s.cancel()
                return {"cancelled": True}
            if key == "folder":
                require(hasattr(os, "startfile"), "请按结果路径打开目录")
                require(self.folder is not None and self.folder.is_dir(), "没有可用结果")
                os.startfile(self.folder)
                return {"opened": True}
            if key == "workbook":
                from .workbook_demo import BOOK_NAME, example_workbook
                s.cancel()
                content, areas = example_workbook()
                path = local_source(s.runs, BOOK_NAME, content, workbook=True)
                state = s.load(path)
                self.demo_book_digest = hashlib.sha256(content).hexdigest()
                self.demo_areas = areas
                self.job = {"status": "idle"}
                return self.workbook_status(state)
            if key in ("demo", "channels", "cycle", "calibration", "widths", "reload"):
                s.cancel()
                require(key != "reload" or not s.browser_import, "浏览器选入的文件必须重新选择原件")
                path = {"demo": DEMO, "channels": CHANNELS, "cycle":CYCLE, "calibration": CALIBRATION, "widths": WIDTHS, "reload": s.path}.get(key)
                if not path:
                    return s.state()
                goal=(s.current_requirements(),s.pending_widths()) if key=="reload" else None
                state = s.load(path)
                if goal:self.retain_goals(state,goal)
                self.add_preparation(state)
                state["channels_demo"] = channels_demo(s)
                state["cycle_demo"] = path.resolve()==CYCLE.resolve()
                state["calibration_demo"] = path.resolve() == CALIBRATION.resolve()
                state["widths_demo"] = path.resolve() == WIDTHS.resolve()
                self.job = {"status": "idle"}
                return self.workbook_status(state)
            if key == "range":
                s.cancel()
                require(s.source and s.source.get("format") == "xlsx", "请先选择一个工作簿")
                if s.browser_import:
                    require(data["browser_sha256"] == s.source["sha256"], "工作簿已变化，请重新选择原件")
                require(all(isinstance(data[k], str) for k in ("session", "sheet", "cell_range")),
                        "请核对工作表及单元格区域")
                seed = getattr(s, "proposal", None)
                carry = (seed[1] if seed and seed[0] == s.session_id and seed[1].get("draft")
                         and not s.source.get("cell_range") else None)
                goal=(s.current_requirements(),s.pending_widths())
                state = s.select_range(data["session"], data["sheet"], data["cell_range"])
                if carry:
                    from .drafts import draft
                    try:
                        options = dict(carry["choice"])
                        if carry.get("purpose"):
                            options.update(purpose=carry["purpose"],page=carry["delivery"]["page"])
                        state["proposal"] = draft(s, options)
                    except ChoiceError as exc:
                        state["draft_issue"] = str(exc)
                self.retain_goals(state,goal)
                self.job = {"status": "idle"}
                return self.workbook_status(state)
            if key == "list-styles":
                return {"styles": s.list_styles(), "issues": s.style_issues()}
            if key == "save-style":
                return s.save_style(**data)
            if key == "save-finish":
                # Save the same separately validated look. Keep the opt-in
                # delivery choices out of style replay and all scientific fields.
                saved = s.save_style(**data)
                try:
                    finish = preferences.remember(s.runs, saved["ref"], s.current["plan"]["delivery"])
                except (OSError, ChoiceError):
                    return dict(saved, finish_issue="外观已保存，图页与格式未能写入。")
                return dict(saved, finish=finish)
            if key == "read-style":
                return preferences.describe(s.runs, s.read_style(data["ref"]))
            if key in ("offer", "preview", "refresh-look"):
                params = dict(data)
                if "choice" in params:
                    params["choice"] = _restore_form_types(s, params.get("session"), params["choice"])
                known = params.pop("known", None)
                if key != "offer":
                    require(isinstance(known, list) and len(known) in (0, 2)
                            and all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in known),
                            "比较数据标识无效")
                offer = s.refresh_look(**params, known=known, preview=key=="preview") if known else None
                if offer is None:
                    offer = s.preview(**params) if key == "preview" else s.offer(**params)
                if key!="preview" and s.current and s.current["plan"]["plan_id"]==offer["plan_id"]:
                    supplied = receipt_notes.additions(s, s.current["plan"])
                    if supplied:
                        offer["width_additions"] = supplied
                    changes = receipt_notes.requirement_change_text(offer.get("requirements"))
                    if changes:
                        offer["requirement_changes"] = changes
                anchor=s.requirement_anchor()
                if anchor:
                    offer["requirement_anchor"]=anchor
                offer["baseline"] = base_styles(offer, ({"id":key} for key in STYLES))
                if offer["delivery"]["page"] in ("85mm", "16:9") and not offer["native_issue"]:
                    offer["native_issue"] = dependency_issue()
                if known and known == [offer["digests"][k] for k in ("data_analysis", "chart_semantics")]:
                    # The page may already hold the plotted rows. Never accept values from a page cache.
                    for field in ("rows", "cell_refs", "calibration", "standards", "error_bindings", "error_rows",
                                  "traces","arrhenius","source_rows","job","job_rows","corrected_rows","replicates","inverse","optical"):
                        offer.pop(field, None)
                    offer["reuse_rows"] = True
                else:
                    # Hints about membership must use the accepted rows of this
                    # request. Neither the old draft nor the file preview knows
                    # which observations survived the requested selection.
                    from .drafts import suggestions
                    offer["selection_guide"] = suggestions(s.source, params["choice"],
                                                          included={r[0] for r in offer["rows"]})
                return offer
            if data["action"] == "native" and s.current and s.current["plan"]["delivery"]["page"] in ("85mm", "16:9"):
                issue = dependency_issue()
                require(not issue, issue)
            try:
                workspace_api.validate_parent(s)
            except Exception:
                s.cancel()
                raise
            folder = s.confirm(**data)
            self.edition_parent=(folder,second_parent) if second_parent else None
            self.first_edition=None
            self.files.clear()
            self.access.clear()
            self.folder = folder
            self.actual_image = None
            self.corrected_image = None
            self.job = dict(status="running", folder=str(folder), action=data["action"],
                            plan_id=data["plan_id"], stage="confirmed")
            self.worker = threading.Thread(
                target=self.work, args=(folder, data["action"]), daemon=False
            )
            self.worker.start()
            return self.job


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, app):
        super().__init__(("127.0.0.1", 0), Handler)
        self.app = app
        self.host = "127.0.0.1:" + str(self.server_port)
        self.origin = "http://" + self.host
        self.url = self.origin + app.prefix
        self.timeout = 0.4


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def send(self, status, body, kind="application/json; charset=utf-8", download=None):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf8")
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        if download:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(download))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def process(self, post):
        app = self.server.app
        if self.headers.get("Host") != self.server.host or not self.path.startswith(app.prefix):
            return self.send(404, {})
        key = self.path[len(app.prefix) :]
        if post:
            if (
                self.headers.get("Origin") != self.server.origin
                or self.headers.get("X-Studio") != app.token
                or self.headers.get("Content-Type")
                != {"import": "text/csv", "import-xlsx": XLSX_MIME,
                    "preview-table":"application/octet-stream", "prepare-table":"application/octet-stream"}.get(key, "application/json")
            ):
                return self.send(403, {"error": "请求未来自本次选择页"})
            size = int(self.headers.get("Content-Length", "0"))
            if key in ("preview-table","prepare-table"):
                require(0 < size <= CSV_LIMIT, "请选择非空且不超过 16 MiB 的原表。")
                name = unquote(self.headers.get("X-CSV-Name",""), errors="strict")
                spec = self.headers.get("X-Table-Rules","")
                require(0 < len(spec) <= 4096,"读取选项无效。")
                rules = json.loads(unquote(spec, errors="strict"), object_pairs_hook=_unique_fields)
                content = self.rfile.read(size)
                require(len(content)==size, "未收到完整原件，请重新选入。")
                app.last = time.monotonic()
                result = app.instrument(key,name,content,rules,self.headers.get("X-Table-Proof"))
                return self.send(200, app.with_suggestions(result) if key=="prepare-table" else result)
            if key in ("import", "import-xlsx"):
                require(0 < size <= CSV_LIMIT, "表格为空或超过 16 MiB")
                workbook = key == "import-xlsx"
                field = "X-Workbook-Name" if workbook else "X-CSV-Name"
                name = unquote(self.headers.get(field, ""), errors="strict")
                data = self.rfile.read(size)
                require(len(data) == size, "CSV 未完整传入")
                app.last = time.monotonic()
                return self.send(200, app.with_suggestions(app.import_source(name, data, workbook=workbook)))
            require(0 < size <= LIMIT, "请求过长")
            payload = json.loads(self.rfile.read(size).decode("utf8"), object_pairs_hook=_unique_fields)
            app.last = time.monotonic()
            result = app.dispatch(key, payload)
            if key == "collect-run":
                download, raw = result
                return self.send(200, raw, "application/zip", download)
            if key == "close":
                # The main loop can see closing before this HTTP thread sends its response.
                try:
                    self.send(200, result)
                    self.wfile.flush()
                finally:
                    app.close_reply.set()
                return
            if key in ("resume","relink"):
                result["state"] = app.with_suggestions(result["state"])
            return self.send(200, app.with_suggestions(result))
        if not key:
            return self.send(200, app.page, "text/html; charset=utf-8")
        if key=="job-optical.xlsx":
            from .workbook_demo import job_workbook
            return self.send(200,job_workbook(optical=True)[0],XLSX_MIME,"SIMULATED_job_fraction.xlsx")
        if key=="job-example.xlsx":
            from .workbook_demo import job_workbook
            return self.send(200,job_workbook()[0],XLSX_MIME,"SIMULATED_continuous.xlsx")
        if key in GALLERY:
            directory = ROOT / "docs" / "gallery"
            sample = directory / GALLERY[key]
            require(sample.resolve().parent == directory.resolve() and not redirected(sample), "示例文件无效")
            return self.send(200, sample.read_bytes(), "image/png")
        if key == "state":
            with app.lock:
                state = dict(app.studio.state(), once=app.once, channels_demo=channels_demo(app.studio),
                             studio_version=VERSION, startup=getattr(app.studio,"startup",None),
                             has_archive=bool(getattr(app.studio,"archive",None)))
                state["cycle_demo"]=bool(app.studio.path and app.studio.path.resolve()==CYCLE.resolve())
                state["calibration_demo"] = bool(app.studio.path and app.studio.path.resolve() == CALIBRATION.resolve())
                state["widths_demo"] = bool(app.studio.path and app.studio.path.resolve() == WIDTHS.resolve())
                if state["browser_import"]:
                    state.update(source=None, session=None, requires_file=True)
                proposal = getattr(app.studio, "proposal", None)
                if proposal and state["session"] == proposal[0] and not state["browser_import"]:
                    state["proposal"] = proposal[1]
                if state.get("session") and not state.get("browser_import"):
                    app.retain_goals(state)
                    if state.get("proposal") and state.get("retained_requirements") and (
                            state["proposal"].get("requirements")!=state["retained_requirements"] and
                            not (state.get("pending_widths") and not state["proposal"].get("requirements"))):
                        state.pop("proposal")
                app.workbook_status(state)
                app.add_preparation(state)
            return self.send(200, app.with_suggestions(state))
        if key == "status":
            return self.send(200, app.job)
        if key.startswith("preview-image/"):
            return self.send(200, app.preview_image(key.split("/",1)[1]), "image/png")
        if key in app.files or key.startswith("history-file/"):
            file,raw=pickup.serve_file(app,key)
            kind = {
                ".png": "image/png",
                ".pdf": "application/pdf",
                ".json": "application/json; charset=utf-8",
                ".txt": "text/plain; charset=utf-8",
            }.get(file.suffix)
            return self.send(200, raw, kind or "application/octet-stream", None if kind else file.name)
        return self.send(404, {})

    def _handle(self, post):
        try:
            self.process(post)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except ChoiceError as exc:
            detail = {"error": str(exc) or "请核对选择"}
            if getattr(exc, "diagnostics", None):
                detail["diagnostics"] = [
                    {k: v for k, v in item.items() if k != "pending_seed"} for item in exc.diagnostics
                ]
            self.send(400, detail)
        except Exception as exc:
            self.send(400, {"error": str(exc) or "无法处理本次请求"})

    def do_GET(self):
        self._handle(False)

    def do_POST(self):
        self._handle(True)


def serve(studio, *, show=True, once=False):
    app = App(studio, once)
    with LocalServer(app) as server:
        print(server.url, flush=True)
        if show:
            webbrowser.open_new_tab(server.url)
        while not app.closing:
            server.handle_request()
            if app.complete or (app.job["status"] != "running" and time.monotonic() - app.last > 1800):
                break
        if app.worker:
            app.worker.join()
        if app.closing:
            app.close_reply.wait(timeout=2)
        if app.complete:
            # Let the submitting page receive the final status before this one-shot exits.
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                server.handle_request()
    if once and not app.complete:
        status = "cancelled" if app.closing else "expired"
        print(json.dumps(dict(status=status, action=None, stage="selection", plan_id=None,
                              folder=None, files=[], native_execution="NOT_EXECUTED")), flush=True)
    return int(app.job["status"] == "failed")
