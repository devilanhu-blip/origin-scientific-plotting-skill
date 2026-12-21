"""Optional, independently confirmed paper or presentation copy of a successful run."""
from copy import deepcopy
import secrets
import time
from .calibration import ROLE_ACK
from .selection import ChoiceError, require
from .versions import INVALID, _verified, _recheck, resume
from .page_layout import dependency_issue


COMMON = {"session","run_id","plan_id","edition"}
ACTIONS = {"edition-preview":COMMON, "edition-confirm":COMMON|{"second_id","action","preview_id"},
           "edition-cancel":{"session"}}
PURPOSES = {"paper": ("85mm","pdf","mono"), "talk": ("16:9","png","talk")}
CORE = ("data_analysis","chart_semantics")


def variant(choice, edition):
    """Use a fresh visual baseline. Do not pass the first version's drawing authority."""
    require(type(edition) is str and edition in PURPOSES, "请选择论文单栏或组会宽屏。")
    page,fmt,preset=PURPOSES[edition]
    original=deepcopy(choice.get("requirements") or {})
    require(original.get("next_edition")==edition, "第一版未明确要求这份附加成品，请从原表另行核对。")
    require(not any(k in choice for k in ROLE_ACK),
            "这张表曾核实近似角色。请重新选择原表并再次核对角色。")
    require((choice.get("page"),choice.get("formats"))!=(page,[fmt]),
            "这一规格已在第一版选用，请核对是否只需要一版。")
    skip={"expected_sha256","expected_range_sha256","sheet","cell_range","style_ref",
          "style_order","style_overrides","requirements","preset","formats","page"}
    result={k:deepcopy(v) for k,v in choice.items() if k not in skip}
    original.pop("previous",None)
    req={k:deepcopy(v) for k,v in original.items()
         if k not in ("page","formats","black","origin","next_edition")}
    req.update(page=page,formats=[fmt],black=edition=="paper",origin="user",previous=original)
    result.update(preset=preset,page=page,formats=[fmt],requirements=req)
    return result


def _source(app, data):
    s=app.studio
    s.cancel()
    first=app.first_edition
    require(not app.once and first and app.job["status"]=="done" and app.folder and
            first["session"]==data["session"]==s.session_id and
            first["run_id"]==data["run_id"]==app.folder.name and
            first["plan_id"]==data["plan_id"]==app.job["plan_id"] and
            first["edition"]==data["edition"], "第一版或当前来源已经改变，请重新核对。")
    require(s.source and data.get("browser_sha256")==(
        s.source["sha256"] if s.browser_import else None), "所选原表已经变化，不能沿用第一版。")
    info,request,provenance,files=_verified(s,first["run_id"])
    require(info["plan_id"]==first["plan_id"] and info["action"]==first["action"] and
            provenance["resumed_record_sha256"]==first["published_sha256"],
            "第一版的确认与结果记录已变，请重新核对。")
    seed=resume(s,first["run_id"],browser_sha256=data.get("browser_sha256"))
    require(seed["plan_id"]==first["plan_id"] and not seed.get("pending_roles"),
            "首版条件需要人工复核。请先核对原始数据和方法。")
    choice=variant(request,data["edition"])
    new=s.preview(s.session_id,choice)
    _recheck(s,s.session_id,first["run_id"],request,files)
    require(not new.get("token") and all(new["digests"][k]==provenance["resumed_digests"][k] for k in CORE),
            "两版的数据、坐标或方法不同，请从原表新建任务。")
    require(new.get("requirement_check",{}).get("matched"),
            "第二版尚未满足要求，请核对有效画笔与成品规格。")
    if first["action"]=="native":
        require(not new.get("native_issue") and not dependency_issue(),
                new.get("native_issue") or "第二版暂不满足原生排版条件。")
    return choice,new,provenance


def request(app, key, data):
    """Prepare a read-only comparison or consume it once on an explicit second click."""
    s=app.studio
    pending=app.pending_edition
    app.pending_edition=None
    s.cancel()
    if key=="edition-cancel":
        require(data["session"]==s.session_id,"来源已发生变化。")
        return {"cancelled":True}
    try:
        choice,shown,provenance=_source(app,data)
        first=app.first_edition
        current=(deepcopy(first),shown["plan_id"],deepcopy(shown["digests"]))
        if key=="edition-preview":
            view_id=secrets.token_hex(16)
            app.pending_edition=(current,view_id,time.monotonic()+600)
            return dict(preview=shown,first=deepcopy(first),preview_id=view_id)
        require(key=="edition-confirm" and pending and pending[0]==current and
                time.monotonic()<pending[2] and data["preview_id"]==pending[1] and
                data["second_id"]==shown["plan_id"] and data["action"]==first["action"],
                "请重新查看第二版并单独确认。")
        fresh=s.offer(s.session_id,choice)
        require(fresh["plan_id"]==shown["plan_id"] and fresh["digests"]==shown["digests"],
                "待交付版已变化，请重新确认。")
        # A new token is consumed by Studio.confirm on this same request.
        approval=dict(token=fresh["token"],plan_id=fresh["plan_id"],action=data["action"])
        if s.browser_import:approval["browser_sha256"]=data["browser_sha256"]
        return approval,provenance
    except INVALID as exc:
        s.cancel()
        if isinstance(exc,ChoiceError):raise
        raise ChoiceError("第一版、原表或成品记录无法复核，请保留第一版并重新选择。") from exc


def validate_parent(app, folder):
    """Recheck the complete first version during both worker startup and publication."""
    pair=app.edition_parent
    if not pair or pair[0]!=folder:
        return None
    ref=pair[1]
    try:
        info,_,current,_=_verified(app.studio,ref["resumed_from"])
        require(current==ref and info["plan_id"]==ref["resumed_plan_id"],
                "第一版记录或原件已变化，第二版停止交付。")
    except INVALID as exc:
        raise ChoiceError("第一版或来源未通过再次核对，请保留原件，第二版不作交付。") from exc
    return ref
