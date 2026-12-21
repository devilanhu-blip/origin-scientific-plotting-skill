"""Explicit local continuity. These operations cannot draw, submit or execute stored content."""
from __future__ import annotations

import hashlib
from copy import deepcopy
from pathlib import Path

from . import draft_store, history
from .selection import CSV_LIMIT, ChoiceError, RUNS, Studio, file_hash, redirected, require, snapshot_name
from .source import is_managed_csv
from .workspace import root_path

RECORD = {"scope", "run_id", "published_sha256"}
MATCH = RECORD | {"session", "choice", "known"}
ACTIONS = {
    "locations": set(),
    "timing-log": {"session", "view", "samples", "first_ms"},
    "browse": {"scope", "offset"},
    "verify-card": RECORD,
    "draft-list": {"scope", "offset"},
    "draft-info": {"scope", "draft_id"},
    "save-draft": {"session", "choice", "note"},
    "restore-draft": {"session", "scope", "draft_id"},
    "from-snapshot": RECORD | {"replacement_preset", "session", "use_snapshot"},
    "map-look": MATCH,
    "apply-map": MATCH | {"order"},
}
USES_FILE = {"save-draft", "restore-draft", "map-look", "apply-map"}


def locations(studio):
    current = root_path(studio.runs)
    classic = RUNS.resolve()
    wizard = (RUNS.parent.parent / "OriginStudio-workspace").resolve()
    archive = getattr(studio, "archive", None)
    if current == classic:
        name = "当前解压目录内的 runs"
    elif current == wizard:
        name = "启动向导默认工作区"
    else:
        name = "启动时指定的工作区"
    return dict(label=name, workspace=str(current), archive=str(archive) if archive else None,
                mode="native" if studio.enabled() else "plan",
                origin="wizard" if getattr(studio, "startup", None) else "direct")


def _verified(runs, run, expected, details):
    from .page_layout import PageFrameError
    from .workspace_api import _assert_id
    _assert_id(run, expected)
    try:
        row, folder, _, plan, check = history._inspect(runs, run, details)
        require(row["published_sha256"] == expected, "最新记录已改变，请刷新后重新选择。")
        return row, folder, plan, check
    except PageFrameError as exc:
        raise ChoiceError("原生 PDF 图页未通过核对。请检查原页有无缩放或裁切，保留记录并从原表重新生成。") from exc
    except history.FAILURES as exc:
        raise ChoiceError("本版文件有缺失或变化，未开放查看与复用。请重新核对。") from exc


def _managed(data):
    return is_managed_csv(Path(data["source_ref"])) or any(
        h.split(" · ")[0] == "原记录行" for h in data.get("headers", ())
    )


def details(studio, runs, run, expected):
    from .style_presets import StyleLibrary
    row, folder, plan, _ = _verified(runs, run, expected, True)
    data = plan["data_analysis"]
    prepared = _managed(data)
    style = row["style_ref"]
    missing_here = False
    if style:
        try:
            StyleLibrary(studio.runs).read(style)
        except (ValueError, KeyError, TypeError, OSError, ChoiceError):
            missing_here = True
    row.update(directory=str(folder), can_use_snapshot=row["can_relink"] and not prepared,
               prepared_source=prepared, source_digest=data["sha256"],
               source_format=data.get("format","csv"), missing_here=missing_here)
    return row


def _snapshot(app, runs, data):
    """A deliberate choice of the verified input, never a read of the old external path."""
    from .web import local_source
    s = app.studio
    s.cancel()
    s._look = None
    s.proposal = s.linked_record = None
    require(data["session"] == s.session_id and data["use_snapshot"] is True,
            "请明确选择本版输入快照。")
    run, expected = data["run_id"], data["published_sha256"]
    row, folder, plan, checked = _verified(runs, run, expected, True)
    source = plan["data_analysis"]
    require(row["can_relink"] and not _managed(source),
            "此记录不可按快照续用。整理表请同时核对原始导出文件和整理目录。")
    path = folder / snapshot_name(source)
    try:
        require(not redirected(path) and path.resolve(strict=True).parent == folder,
                "输入快照位置已改变，请重新核对。")
        with path.open("rb") as f:
            raw = f.read(CSV_LIMIT + 1)
        require(hashlib.sha256(raw).hexdigest() == source["sha256"] == checked[path.name],
                "输入快照已变化。")
        history._check_again(folder, checked)
        name = source["name"]
        if source["data_kind"] == "SIMULATED" and not name.upper().startswith("SIMULATED"):
            name = "SIMULATED_" + name
        if len(name) > 100:
            name = ("SIMULATED_" if source["data_kind"] == "SIMULATED" else "") + path.name
        new_path = local_source(root_path(s.runs), name, raw, workbook=path.suffix == ".xlsx")
        fresh = Studio(new_path, runs=s.runs)
        seed = history.relink(fresh, runs, run, replacement_preset=data["replacement_preset"],
                              expected_published_sha256=expected)
        require(file_hash(new_path) == source["sha256"], "归档副本已变，请重新选择。")
        history._check_again(folder, checked)
        seed["from_snapshot"] = True
        seed["rebinding"]["notice"] = ("已按归档输入快照复核。外部原表可能已有更新。"
             "旧版许可和手工编辑不沿用。"+("已明确替换预设，请核对各组点线。" if data["replacement_preset"] else ""))
        s._confirmed = None
        s.source, s.path, s.session_id, s.browser_import = fresh.source, fresh.path, fresh.session_id, False
        s.proposal = (s.session_id, deepcopy(seed))
        s.linked_record = (s.session_id, runs, run, expected)
        app.prepared = None
        app.job = {"status":"idle"}
        return dict(proposal=seed, state=app.workbook_status(s.state()))
    except ChoiceError:
        raise
    except history.FAILURES as exc:
        raise ChoiceError("输入快照或工作区不完整，无法创建新的复核草稿。") from exc


def dispatch(app, key, data):
    from .workspace_api import _root
    s = app.studio
    if key == "timing-log":
        from .timing import record
        return record(s, **data)
    if key == "locations":
        return locations(s)
    if key in USES_FILE or key == "from-snapshot":
        s.cancel()
    if key == "save-draft":
        from .web import _restore_form_types
        checked = _restore_form_types(s, data["session"], data["choice"])
        return draft_store.save(s, **dict(data, choice=checked))
    runs = _root(s, data["scope"])
    if key == "draft-info":
        return draft_store.detail(runs, data["draft_id"])
    if key == "draft-list":
        return draft_store.recent(runs, offset=data["offset"], limit=8)
    if key == "restore-draft":
        seed = draft_store.restore(s, runs, data["draft_id"], session=data["session"],
                                   browser_sha256=data.get("browser_sha256"))
        state = app.workbook_status(s.state())
        app.add_preparation(state)
        app.job = {"status":"idle"}
        return dict(state=state, proposal=seed)
    if key in ("map-look","apply-map"):
        from .look_transfer import propose, apply
        from .web import _restore_form_types
        options = {k:v for k,v in data.items() if k not in ("scope", "run_id")}
        options["choice"] = _restore_form_types(s, data["session"], options["choice"])
        return (apply if key == "apply-map" else propose)(s, runs, data["run_id"], **options)
    if key == "from-snapshot":
        return _snapshot(app, runs, data)
    if key == "browse":
        offset = data["offset"]
        require(type(offset) is int and 0 <= offset <= 1000000, "请核对页码。")
        rows = history.browse(runs, limit=9, offset=offset) if runs.exists() else []
        return dict(entries=rows[:8], more=len(rows)>8, offset=offset)
    raise ChoiceError("未识别的续用操作。")
