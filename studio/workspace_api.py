"""Serve only explicitly selected local workspaces and verified result records."""
from __future__ import annotations
import json
import re

from .agent_entry import _unique_fields
from . import continuation, pickup
from .selection import ChoiceError, require
from .result_index import FILE
from .workspace import JOB, VERSION, root_path, startup_info

ACTIONS = {
    **continuation.ACTIONS,
    "environment": set(),
    "recent": {"scope","offset"},
    "inspect-run": {"scope","run_id","published_sha256"},
    "open-record": {"scope","run_id","published_sha256","review","via"},
    "related-editions": {"scope","run_id","published_sha256","review"},
    "collect-run": {"collection"},
    "review-delivery": {"scope","run_id","published_sha256","plan_id","source","graphics","files"},
    "scope-styles": {"scope"},
    "portable-style": {"scope","ref","include_finish"},
    "relink": {"scope","run_id","published_sha256","replacement_preset","session"},
    "export-style": {"ref","include_finish"},
    "inspect-style": {"text"},
    "import-style": {"text","name","include_finish"},
}

def _root(s,scope):
    require(scope in ("current","archive"), "请选择当前或只读旧工作区")
    root=s.runs if scope=="current" else getattr(s,"archive",None)
    require(root is not None,"本次未指定只读旧目录")
    return root_path(root,exists=scope=="archive")


def _assert_id(name, expected):
    require(type(name) is str and JOB.fullmatch(name)
            and type(expected) is str and re.fullmatch("[a-f0-9]{64}",expected),
            "需要有效任务编号与刚刚核对的记录摘要")


def _checked(runs,run,expected):
    from .history import inspect_run
    _assert_id(run,expected)
    info=inspect_run(runs,run,details=True)
    require(info.get("can_view") and info.get("published_sha256")==expected,
            "旧版记录已变化或不完整，请刷新后检查")
    return info


def _grant(app, scope, runs, item, ref, via=None):
    path, digest = ref["path"], ref["sha256"]
    require(FILE.fullmatch(path) and re.fullmatch("[0-9a-f]{64}", digest),
            "记录中存在无法验证的文件")
    return pickup.grant(app, pickup.Grant(scope, runs, pickup.Reference.from_view(item),
                                          path, digest, via))


def requested_file(app,key):
    require(isinstance(key,str) and key.startswith("history-file/"), pickup.STALE)
    return pickup.serve_file(app,key)


def detail_view(app, scope, runs, run, expected, *, selection=None):
    via = None
    data = continuation.details(app.studio, runs, run, expected)
    if selection is not None:
        pickup.Reference(run, expected, selection["review"]).check(data)
        if selection["via"] is not None:
            via = pickup.related_source(runs, run, expected, selection["via"])
            data = continuation.details(app.studio, runs, run, expected)
            pickup.Reference(run, expected, selection["review"]).check(data)
    data["directory"] = str(runs/run)
    data["files"] = [dict(item, url=_grant(app, scope, runs, data, item, via))
                     for item in data["files"]]
    if pickup.can_collect(data):
        data["collection"] = pickup.grant(app, pickup.Grant(
            scope, runs, pickup.Reference.from_view(data), via=via))
    return data


def validate_parent(studio):
    pending=getattr(studio,"linked_record",None)
    proposal=getattr(studio,"proposal",None)
    if not pending or not proposal or pending[0]!=studio.session_id or proposal[0]!=studio.session_id:
        return
    _,runs,run,expected=pending
    if proposal[1].get("rebinding") is not None:
        require(proposal[1].get("resumed_from")==run and proposal[1].get("resumed_record_sha256")==expected,
                "重关联的版本依据发生了变化")
        _checked(runs,run,expected)


def _style_blob(text):
    def reject_constant(_):
        raise ValueError("Non-finite style value")
    try:
        require(type(text) is str and 0<len(text.encode("utf8"))<=16384,"请选择有效的样式 JSON 文件")
        return json.loads(text,object_pairs_hook=_unique_fields,parse_constant=reject_constant)
    except (ValueError,RecursionError,OverflowError) as exc:
        raise ChoiceError("样式文件无效。请检查格式、字段与文件大小。") from exc


def dispatch(app,key,request):
    s=app.studio
    if key in continuation.ACTIONS:
        return continuation.dispatch(app,key,request)
    if key=="collect-run":
        return pickup.bundle(app, request["collection"])
    if key=="environment":
        from .diagnostics import doctor
        return dict(startup=startup_info(doctor()), workspace=str(s.runs.absolute()),
                    archive=str(s.archive) if getattr(s,"archive",None) else None)
    if key in ("scope-styles","portable-style"):
        from .style_presets import StyleLibrary
        from .style_exchange import export_style
        from .preferences import describe
        root=_root(s,request["scope"])
        if key=="portable-style":
            return export_style(root,request["ref"],include_finish=request["include_finish"])
        try:
            items,issues=StyleLibrary(root).scan()
            return dict(styles=[describe(root,item) for item in items],isolated=len(issues))
        except (OSError, ValueError) as exc:
            raise ChoiceError("未能读取预设目录，请核对工作区。") from exc
    if key in ("export-style","inspect-style","import-style"):
        from .style_exchange import export_style, inspect_style, import_style
        if key=="export-style":
            return export_style(s.runs,request["ref"],include_finish=request["include_finish"])
        payload=_style_blob(request["text"])
        if key=="inspect-style":
            return inspect_style(payload)
        return import_style(s.runs,payload,request["name"],include_finish=request["include_finish"])

    from .history import recent, relink
    runs=_root(s,request["scope"])
    if key=="recent":
        offset=request["offset"]
        require(type(offset) is int and 0<=offset<=1000000,"无效的历史起点")
        rows=recent(runs,limit=7,offset=offset) if runs.exists() else []
        return dict(entries=rows[:6],offset=offset,more=len(rows)>6,
                    version=VERSION,archive=bool(getattr(s,"archive",None)))
    run=request["run_id"]
    expected=request["published_sha256"]
    _assert_id(run,expected)
    if key=="review-delivery":
        from . import visual_review
        require(request["scope"]=="current","只在当前工作区登记目检，旧工作区保持只读。")
        def verify():
            return _checked(runs,run,expected)
        result = visual_review.confirm(runs,verify(),request,verify)
        pickup.retire(app, runs, pickup.Reference(run, expected, "missing:"))
        return result
    if key in ("related-editions", "open-record", "inspect-run"):
        try:
            if key=="related-editions":
                return pickup.associated(runs, run, expected, request["review"])
            return detail_view(app, request["scope"], runs, run, expected,
                               selection=request if key=="open-record" else None)
        except ChoiceError:
            pickup.failed_view(app, runs, run, expected, request)
            raise
    if key=="relink":
        s.cancel()
        s.proposal=None
        require(s.source and s.session_id==request["session"],"请重新选择当前的原表")
        seed=relink(s,runs,run,browser_sha256=request.get("browser_sha256"),
                    replacement_preset=request["replacement_preset"],expected_published_sha256=expected)
        s.linked_record=(s.session_id,runs,run,expected)
        app.job={"status":"idle"}
        return dict(proposal=seed,state=app.workbook_status(s.state()))
    raise ChoiceError("不支持的工作区操作")
