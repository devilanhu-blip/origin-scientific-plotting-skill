"""Read-only publication evidence, strictly inside one explicitly selected root."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import re

from . import history
from .agent_entry import _unique_fields
from .requirements import evaluate
from .selection import ChoiceError, require, redirected
from .visual_review import status

# Use historical contracts instead of invoking an edition builder or rendering backend.
_TARGETS={"paper":("85mm","pdf","mono"),"talk":("16:9","png","talk")}
_CORE=("data_analysis","chart_semantics")
_UNPROVEN="本工作区的资料不足以确认另一版成品。仅凭另版要求或相同图件不能认定已生成。"
_STALE="记录或文件已经变化，请重新核对。"


def _load(root,run,expected):
    require(history._digest(expected),_STALE)
    card,folder,receipt,plan,checked=history._inspect(root,run,False)
    require(card["published_sha256"]==expected,_STALE)
    marker=history._read(folder/"published.json",expected)
    return card,folder,marker,receipt,plan,checked


def _eligible(item):
    row,_,marker,_,_,_=item
    return (row["can_view"] and not row.get("read_only") and row["action"]=="native"
            and marker["native_execution"]=="FINISHED" and "project.opju" in row["delivery_names"])


def _still_current(item):
    card,folder,_,_,_,checked=item
    history._check_again(folder,checked)
    require(status(folder.parent,card)==card["local_review"],_STALE)


def _proof(parent,child):
    """Verify a direct relationship, including the actual destination version and artifacts."""
    a,_,ma,ra,pa,_=parent
    b,_,mb,rb,pb,_=child
    require(_eligible(parent) and _eligible(child) and a["run_id"]!=b["run_id"],_UNPROVEN)
    version=mb.get("studio_version","")
    match=re.fullmatch(r"v?(\d+)\.(\d+)\.\d+(?:-[a-zA-Z0-9]+(?:[.-][a-zA-Z0-9]+)*)?",version)
    require(match and ma.get("studio_version")==version,_UNPROVEN)
    release=(int(match[1]),int(match[2]))
    if release==(0,19):
        require("edition_of" not in mb,_UNPROVEN)
        basis="p19_parent"
    else:
        require(release>=(0,20) and mb.get("edition_of")==a["run_id"],_UNPROVEN)
        basis="edition_of"
    require(not ma.get("edition_of") and (ma.get("parent") or {}).get("run")!=b["run_id"],_UNPROVEN)
    changed=sorted(k for k in history.GROUPS if pa["digests"][k]!=pb["digests"][k])
    require(mb.get("parent")==dict(run=a["run_id"],plan_id=a["plan_id"],
            published_sha256=a["published_sha256"],changed=changed),_UNPROVEN)
    # Dates can contradict a verified parent reference, never establish one.
    first=datetime.fromisoformat(ra["confirmed"])
    second=datetime.fromisoformat(rb["confirmed"])
    require(first.utcoffset() is not None and second.utcoffset() is not None
            and first.astimezone(timezone.utc)<=second.astimezone(timezone.utc),_UNPROVEN)
    require("delivery" in changed and not set(changed).intersection(_CORE)
            and ra["source_sha256"]==rb["source_sha256"] and ra["rows_sha256"]==rb["rows_sha256"],_UNPROVEN)
    original=deepcopy(pa.get("requirements") or {})
    original.pop("previous",None)
    target=original.get("next_edition")
    require(target in _TARGETS,_UNPROVEN)
    page,fmt,preset=_TARGETS[target]
    expected={k:v for k,v in original.items() if k not in ("page","formats","black","origin","next_edition")}
    expected.update(previous=original,page=page,formats=[fmt],black=target=="paper",origin="user")
    require(pb.get("requirements")==expected and evaluate(pa)["matched"] and evaluate(pb)["matched"],_UNPROVEN)
    require((a["page"],a["formats"])!=(page,[fmt]) and (b["page"],b["formats"])==(page,[fmt])
            and b["preset"]==preset and not {"style_ref","style_order","style_overrides"}.intersection(pb["appearance"]),
            _UNPROVEN)
    return basis,target


def _card(current,other):
    if (other[2].get("parent") or {}).get("run")==current[0]["run_id"]:
        basis,target=_proof(current,other)
        relation="child"
    else:
        basis,target=_proof(other,current)
        relation="parent"
    row=other[0]
    result={k:deepcopy(row[k]) for k in ("run_id","plan_id","published_sha256","page","formats",
            "delivery_names","review_names","local_review","pages","preset","title","summary")}
    result.update(relation=relation,evidence=basis,edition=target)
    return result


def verify_related(runs,run_id,expected,other_run,other_expected):
    """Recheck the two exact records before navigation. No discovery scan or file grants."""
    try:
        current=_load(runs,run_id,expected)
        other=_load(runs,other_run,other_expected)
        result=_card(current,other)
        _still_current(other)
        _still_current(current)
        return result
    except history.FAILURES as exc:
        raise ChoiceError("对应版本无法核实或已变化，请刷新后重新选择。") from exc


def _children(root,card):
    """Scan bounded publication headers only, once on demand, never when listing cards."""
    for path in root.iterdir():
        if not history._run(path.name) or path.name==card["run_id"]:
            continue
        try:
            folder=history._folder(root,path.name)
            marker=folder/"published.json"
            require(not redirected(marker) and marker.is_file(),_UNPROVEN)
            with marker.open("rb") as stream:
                raw=stream.read(65537)
            if len(raw)>65536:
                continue
            obj=json.loads(raw.decode("utf8"),object_pairs_hook=_unique_fields)
            if not isinstance(obj,dict) or obj.get("action")!="native":
                continue
            parent=obj.get("parent")
            if (isinstance(parent,dict) and parent.get("run")==card["run_id"]
                    and parent.get("plan_id")==card["plan_id"]
                    and parent.get("published_sha256")==card["published_sha256"]):
                yield path.name,hashlib.sha256(raw).hexdigest()
        except history.FAILURES:
            continue


def related_editions(runs,run_id,expected):
    """Find verified peers only. Unrelated damaged publications do not invalidate this one."""
    try:
        current=_load(runs,run_id,expected)
        card,folder,marker,_,plan,_=current
        if not _eligible(current):
            return dict(state="not_applicable",items=[],issue="仅计划或受限记录不能作为成品配套取件。")
        spec=plan.get("requirements") or {}
        if spec.get("next_edition"):
            candidates=list(_children(folder.parent,card))
        elif (spec.get("previous") or {}).get("next_edition"):
            direct=marker.get("parent") or {}
            candidates=[(direct.get("run"),direct.get("published_sha256"))]
        else:
            candidates=[]
        results=[]
        for name,checksum in sorted(candidates):
            try:
                other=_load(folder.parent,name,checksum)
                item=_card(current,other)
                _still_current(other)
                results.append(item)
            except history.FAILURES:
                continue
        _still_current(current)
        return dict(state="verified" if results else "insufficient",items=results,
                    issue="" if results else _UNPROVEN)
    except history.FAILURES as exc:
        raise ChoiceError(_STALE) from exc
