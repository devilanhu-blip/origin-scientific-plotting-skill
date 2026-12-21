"""Serve only explicitly selected local workspaces and verified result records."""
from __future__ import annotations
import hashlib
import json
import re
import secrets

from .agent_entry import _unique_fields
from . import continuation
from .selection import ChoiceError, file_hash, require, redirected
from .result_index import FILE
from .workspace import JOB, VERSION, root_path, safe_job, startup_info

ACTIONS = {
    **continuation.ACTIONS,
    "environment": set(),
    "recent": {"scope","offset"},
    "inspect-run": {"scope","run_id","published_sha256"},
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


def _grant(app,runs,item,ref):
    path,digest=ref["path"],ref["sha256"]
    require(FILE.fullmatch(path) and re.fullmatch("[0-9a-f]{64}",digest),
            "记录中存在无法验证的文件")
    key="history-file/"+secrets.token_urlsafe(18)
    app.access[key]=(runs,item["run_id"],item["published_sha256"],path,digest)
    if len(app.access)>192:
        del app.access[next(iter(app.access))]
    return key


def requested_file(app,key):
    with app.lock:
        require(key in app.access and not app.closing,"历史查看已过期，请重新选择")
        root,run,expected,rel,digest=app.access[key]
        folder=root/run
        safe_job(root,folder)
        file=folder/rel
        marker=folder/"published.json"
        require(not redirected(marker) and file_hash(marker)==expected and
                not redirected(file) and not redirected(file.parent)
                and file.resolve(strict=True).is_relative_to(folder.resolve(strict=True)), "历史文件位置或记录发生变化")
        raw=file.read_bytes()
        require(hashlib.sha256(raw).hexdigest()==digest and file_hash(marker)==expected,
                "历史文件已被改动，未提供旧链接")
        return file,raw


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
        return visual_review.confirm(runs,verify(),request,verify)
    if key=="inspect-run":
        data=continuation.details(s,runs,run,expected)
        if data.get("action")=="native" and not data.get("read_only"):
            from . import visual_review
            data["local_review"]=visual_review.status(runs,data)
        data["directory"]=str(runs/run)
        data["files"]=[dict(item,url=_grant(app,runs,data,item)) for item in data["files"]]
        return data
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
