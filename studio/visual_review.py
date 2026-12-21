"""Local, explicit visual review of a verified native run. Published files stay immutable."""
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from .agent_entry import _unique_fields
from .selection import ChoiceError, redirected, require
from .workspace import JOB, root_path


def _entry(runs, run):
    require(isinstance(run,str) and JOB.fullmatch(run),"请核对任务编号。")
    path=root_path(runs,exists=True)
    directory=path/"reviews"
    require(not redirected(directory) and directory.resolve().parent==path and
            (not directory.exists() or directory.is_dir()),"本机目检目录不可用。")
    dst=directory/(run+".json")
    require(not redirected(dst) and dst.resolve().parent==directory,"目检记录不是正常本机文件。")
    return dst


def _identity(item):
    require(item.get("can_view") and item.get("status")=="verified" and
            not item.get("read_only") and item.get("action")=="native",
            "只能对可核对的原生交付记录完成目检。")
    return dict(schema="studio.visual-review/1",run_id=item["run_id"],plan_id=item["plan_id"],
                published_sha256=item["published_sha256"],graphics=True,source=True,files=True)


_STAMP=re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)")
_CLOCK_ISSUE="无法核实目检登记，请检查时间与记录。"


def _valid_time(item,stamp):
    """Compare instants. A missing time in a synthetic minimal row proves no lower bound."""
    try:
        if not isinstance(stamp,str) or not _STAMP.fullmatch(stamp):
            return False
        review=datetime.fromisoformat(stamp).astimezone(timezone.utc)
        if review>datetime.now(timezone.utc):
            return False
        if "confirmed" not in item:
            return True
        approved=datetime.fromisoformat(item["confirmed"])
        return approved.utcoffset() is not None and approved.astimezone(timezone.utc)<=review
    except (TypeError,ValueError,OverflowError):
        return False


def status(runs,item):
    """A review marker conveys no viewing or execution authority."""
    if not isinstance(item,dict):
        return dict(state="invalid",complete=False,issue="任务信息无法核实。")
    if item.get("read_only"):
        return dict(state="read_only",complete=False)
    if item.get("action")=="plan":
        return dict(state="not_applicable",complete=False)
    try:
        identity=_identity(item)
        dst=_entry(runs,item["run_id"])
        try:
            info=dst.stat()
        except FileNotFoundError:
            require(_entry(runs,item["run_id"])==dst and not dst.exists(),"目检记录发生变化。")
            return dict(state="missing",complete=False)
        require(dst.is_file() and 0<info.st_size<=4096,"目检记录无法验证。")
        with dst.open("rb") as stream:
            require(os.path.samestat(info,os.fstat(stream.fileno())),"目检记录已替换。")
            raw=stream.read(4097)
        require(len(raw)==info.st_size,"目检记录长度已变化。")
        rec=json.loads(raw,object_pairs_hook=_unique_fields)
        require(type(rec) is dict,"目检记录应为对象。")
        stamp=rec.pop("reviewed")
        require(rec==identity and all(rec[k] is True for k in ("source","graphics","files")),
                "目检记录与本次图件不一致。")
        if not _valid_time(item,stamp):
            return dict(state="invalid",complete=False,issue=_CLOCK_ISSUE)
        require(_entry(runs,item["run_id"])==dst and os.path.samestat(info,dst.stat()),
                "目检记录位置已变化。")
        with dst.open("rb") as stream:
            require(raw==stream.read(4097),"目检记录内容已变化。")
        return dict(state="verified",complete=True,reviewed=stamp,sha256=hashlib.sha256(raw).hexdigest())
    except (OSError,ValueError,ChoiceError,AttributeError,KeyError,TypeError,RecursionError,OverflowError):
        return dict(state="invalid",complete=False,issue="未能核实目检记录。请核对本机文件，不能据此认定交付完成。")


def confirm(runs,item,request,verify):
    """Accept one explicit acknowledgement after checking all files and the index."""
    run=item["run_id"]
    body=_identity(item)
    require(request["plan_id"]==body["plan_id"] and all(
            request[k] is True for k in ("source","graphics","files")),
            "请完成来源、图面和文件核对。")
    current=status(runs,item)
    require(not current.get("issue"),current.get("issue") or "目检记录异常，请核对本机工作区。")
    if current["complete"]:
        return current
    require(_valid_time(item,datetime.now(timezone.utc).isoformat()),_CLOCK_ISSUE)
    dst=_entry(runs,run)
    pending=owned=None
    accepted=False
    try:
        dst.parent.mkdir(exist_ok=True)
        identity=_identity(item)
        require(_entry(runs,run)==dst and _identity(verify())==identity,"目检目录或交付记录已变化。")
        body["reviewed"]=datetime.now(timezone.utc).isoformat()
        require(_valid_time(item,body["reviewed"]),_CLOCK_ISSUE)
        payload=json.dumps(body,ensure_ascii=False,sort_keys=True).encode("utf8")
        # No visible conclusion exists while the last file check is pending.
        with NamedTemporaryFile(prefix=".pending-",dir=dst.parent,delete=False) as stream:
            pending=Path(stream.name)
            owned=os.fstat(stream.fileno())
            require(stream.write(payload)==len(payload),"目检记录没有写完。")
        final=verify()
        require(_valid_time(final,body["reviewed"]),_CLOCK_ISSUE)
        require(_identity(final)==identity and _entry(runs,run)==dst and not dst.exists()
                and not redirected(pending) and os.path.samestat(owned,pending.stat())
                and pending.read_bytes()==payload,"最终核对时任务或目检记录发生了变化。")
        # Both operations are exclusive: a concurrent reviewer keeps their file.
        if os.name=="nt":
            pending.rename(dst)
        else:
            os.link(pending,dst)
        checked=status(runs,final)
        require(checked["complete"] and checked.get("reviewed")==body["reviewed"],
                "目检记录未通过复查。")
        accepted=True
        return checked
    except (OSError,ValueError) as exc:
        raise ChoiceError("未写入新的目检结论。请重新核对原生任务与工作区。") from exc
    finally:
        if pending is not None and owned is not None:
            for path in ([pending] if accepted else [pending,dst]):
                try:
                    if (_entry(runs,run)==dst and not redirected(path)
                            and os.path.samestat(owned,path.stat()) and path.read_bytes()==payload):
                        path.unlink()
                except (OSError,ChoiceError):
                    pass
