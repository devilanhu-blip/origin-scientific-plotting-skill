"""Read verified local publications in place and rebuild unprivileged selections."""
from copy import deepcopy
from datetime import datetime
import hashlib
import heapq
from pathlib import Path, PureWindowsPath
import re

from .agent_entry import prepare
from .artifacts import generated_names
from .calibration import ROLE_ACK, review_roles
from .plan import PRESETS, digest, _assemble
from .scientific_checks import _original_checks, _published_checks
from .review import _seed
from .selection import ChoiceError, Studio, require, rows_digest, snapshot_name
from .source import Snapshot, SourceError, inspect_csv
from .xlsx_loader import inspect_xlsx
from .style_presets import (FIELDS, apply_style, capabilities, checked_values, redirected, StyleLibrary)
from .versions import RUN, INVALID, _hash, _read, _check_index, _verify_native

GROUPS = ("data_analysis","chart_semantics","appearance","delivery")
BINDINGS = {"expected_sha256","sheet","cell_range","expected_range_sha256",*ROLE_ACK}
FAILURES = (*INVALID,AttributeError,RuntimeError,ArithmeticError)


def _digest(value):
    return type(value) is str and bool(re.fullmatch("[0-9a-f]{64}",value))


def _run(value):
    if type(value) is not str or not RUN.fullmatch(value):
        return False
    try:
        datetime.strptime(value.split("_",1)[1][:-9],"%Y%m%d_%H%M%S")
    except ValueError:
        return False
    return True


def _root(runs):
    base=Path(runs).absolute()
    require(not any(redirected(p) for p in (base,*base.parents)),"工作区路径被重定向")
    return base


def _folder(runs,run_id):
    require(_run(run_id),"无效任务编号")
    base=_root(runs)
    folder=base/run_id
    require(not redirected(folder) and folder.is_dir()
            and folder.resolve(strict=True).parent==base.resolve(strict=True),"历史任务目录无效")
    return folder


def _lexical(value):
    """No stat, resolve, network or file access for a path in serialized history."""
    require(type(value) is str and 0<len(value)<=32768 and "\x00" not in value,"记录中的位置格式无效")
    path=PureWindowsPath(value)
    require(path.root and not path.drive.startswith("\\") and ".." not in path.parts and path.name,
            "记录中的位置不是原有本机绝对路径")
    return path


def _unavailable(runs,ref):
    if ref is None:
        return False
    require(type(ref) is dict and set(ref)=={"id","version","sha256"} and _digest(ref["id"])
            and _digest(ref["sha256"]) and type(ref["version"]) is int
            and 1<=ref["version"]<=99_999_999,"固定预设的标识无效")
    try:
        StyleLibrary(runs).read(ref)
        return False
    except (SourceError,OSError):
        return True


def _reconstruct_look(plan,fresh,request):
    """Check a missing edition against the recorded effective pens, for viewing only."""
    original=plan["appearance"]
    chart=fresh["chart_semantics"]
    style=fresh["appearance"]
    style.pop("preset_sha256")
    slots=original.get("series",[original])
    require(len(slots)==chart["series"],"历史画笔数量不匹配")
    order=request.get("style_order",list(range(1,len(slots)+1)))
    require(isinstance(order,list) and all(type(n) is int for n in order)
            and sorted(order)==list(range(1,len(slots)+1)),"原画笔顺序无效")
    pens=[None]*len(slots)
    for slot,pos in zip(slots,order,strict=True):
        subset={k:slot[k] for k in FIELDS[chart["kind"]]}
        pens[pos-1]=checked_values(subset,chart["kind"],"slots",complete=True)
    edition=dict(slots=pens,ref=request["style_ref"],**capabilities(chart,style))
    if edition["has_fit"]:
        edition["fit_line"]=checked_values(original["fit_line"],"line","fit_line",complete=True,fit=True)
    apply_style(style,chart,request,edition)
    style["preset_sha256"]=digest(style)


def _verify_snapshot(folder,plan,request,missing):
    """Recompile the bound private copy. Only a verified user choice may be linked later."""
    data=plan["data_analysis"]
    source=folder/snapshot_name(data)
    options=deepcopy(request)
    intent=options.pop("requirements",None)
    require(("requirements" in request)==("requirements" in plan) and
            digest(intent)==digest(plan.get("requirements")),"历史明确要求与确认记录不一致")
    if missing:
        for field in ("style_ref","style_overrides","style_order"):
            options.pop(field,None)
        preset=plan["appearance"]["preset"]
        require(options.get("preset",preset)==preset,"预设基准不匹配")
        options["preset"]=preset
    has_ack=any(key in request for key in ROLE_ACK)
    if has_ack:
        for key in ROLE_ACK:
            options.pop(key,None)
    result=prepare(source,options,runs=folder.parent)
    review_only=[]
    optical="optical" in data and "inverse" in data
    changed=(optical and result["plan"] and
             digest(data["inverse"])!=digest(result["plan"]["data_analysis"].get("inverse")))
    if changed or (not result["plan"] and result["diagnostics"]
            and all(d.get("level") in ("conflict","needs_review")
                    or optical and d["code"] in ("INVERSE_QC","INVERSE_PRECISION")
                    for d in result["diagnostics"])):
        # Old calculations stay private. This fallback must reproduce the complete historical
        # identity and row table; no request flag or newly compiled plan leaves this verifier.
        review_only=result["diagnostics"] if not changed else [
            dict(code="INVERSE_BOUNDARY_CHANGED",location="inverse.x_range",level="conflict",
                 reason="按原始透光率重新核实后，旧反算结果或端点判定已变化。请用原表重新核对并另存。")]
        archived=(inspect_xlsx(source,options["sheet"],options["cell_range"])
                  if data.get("format")=="xlsx" else inspect_csv(source))
        require(archived.source["sha256"]==data["sha256"],"历史原件已变化")
        def original_proof():
            proof=_published_checks if optical else _original_checks
            _,body,issues=_assemble(archived,options,folder.parent,proof)
            return dict(plan=body,diagnostics=issues,source=archived.source)
        result=original_proof()
    if has_ack:
        # Validate the old scope against the old spelling, never granting it to a new session.
        issues=result["diagnostics"]
        require(len(issues)==1 and issues[0]["code"]=="SIMILAR_ROLES","角色集合已变化")
        warning=issues[0]
        pending=warning["pending_seed"]
        facts=dict(result["source"],source_ref=data["source_ref"])
        rows=[dict(source_row=n) for n in warning["standard_rows"]]
        review_roles(Snapshot(facts,[]),request,pending["x"],pending["y"],rows,warning["excluded_rows"])
        options.update(acknowledge_similar_roles=True,similar_roles_sha256=warning["similar_roles_sha256"])
        result=original_proof() if review_only else prepare(source,options,runs=folder.parent)
    fresh=result["plan"]
    require(fresh is not None,"当前规则无法核对已保存的选择")
    rebuilt=fresh["data_analysis"]
    # Only reconcile stored metadata after all I/O, including both selected regions.
    rebuilt.update(name=data["name"],source_ref=data["source_ref"])
    if has_ack:
        scope=rebuilt.get("calibration") or rebuilt["standards"]
        scope["similar_roles_sha256"]=request["similar_roles_sha256"]
    if missing:
        _reconstruct_look(plan,fresh,request)
    if intent is not None:
        from .requirements import evaluate, validate
        fresh["requirements"]=validate(intent)
        require(evaluate(fresh)["matched"],"历史计划与明确要求不一致")
    body={k:v for k,v in fresh.items() if k not in ("digests","plan_id")}
    require(digest(body)==plan["plan_id"] and
            digest(body)==digest({k:v for k,v in plan.items() if k not in ("digests","plan_id")})
            and plan["digests"]=={k:digest(fresh[k]) for k in GROUPS},"历史计算、图义或版式不符")
    return rows_digest(fresh),review_only


def _check_record(folder,marker,hashes,receipt,plan):
    action=marker["action"]
    data=plan["data_analysis"]
    require(receipt["schema"]=="origin-studio/confirmation-1" and receipt["run"]==folder.name
            and _lexical(receipt["target"]).name==folder.name
            and _lexical(data["source_ref"]).name==data["name"]
            and folder.name.startswith(data["data_kind"]+"_")
            and receipt["action"]==action and receipt["native_authorized"] is (action=="native")
            and receipt["source_mode"] in ("browser","path")
            and receipt["browser_sha256"]==(data["sha256"] if receipt["source_mode"]=="browser" else None)
            and receipt["plan_id"]==plan["plan_id"]==marker["plan_id"]
            and receipt["selected"]==plan["delivery"]["files"]
            and receipt["plan_sha256"]==hashes["plan.json"],"已保存的选择与结果不符")
    request=receipt["request"]
    snap=snapshot_name(data)
    require(type(request) is dict and request["expected_sha256"]==receipt["source_sha256"]
            ==data["sha256"]==hashes[snap]==_hash(folder/snap)
            and request.get("expected_range_sha256")==data.get("range_sha256"),
            "输入快照或选区摘要不符")
    if "job" in data:
        require(request["job"]["expected_recipe_sha256"]==data["job"]["recipe_range_sha256"],
                "未锁定配方选区")
    ref=request.get("style_ref")
    require(ref==plan["appearance"].get("style_ref"),"预设版本不符")
    missing=_unavailable(folder.parent,ref)
    rows,review_only=_verify_snapshot(folder,plan,request,missing)
    require(rows==receipt["rows_sha256"]==hashes["rows.csv"]==_hash(folder/"rows.csv"),
            "行表与来源或选择不符")
    evidence=_read(folder/"evidence.json",hashes["evidence.json"])
    require(evidence["plan_id"]==plan["plan_id"] and
            marker["native_execution"]==evidence["native_execution"]==
            ("FINISHED" if action=="native" else "NOT_EXECUTED"),"交付回执不符")
    expected={snap,"plan.json","rows.csv","evidence.json","confirmation.json"}
    if action=="native":
        _verify_native(folder,plan,evidence,hashes,expected)
    else:
        require(evidence["status"]=="OFFLINE_ONLY","离线回执不符")
    require(set(hashes)==expected,"交付项目不完整或含未知项目")
    return missing,evidence,review_only


def _title(plan):
    data=plan["data_analysis"]
    chart=plan["chart_semantics"]
    if "optical" in data:
        mode="百分透光率" if data["optical"]["input"]=="percent" else "比例透光率"
        if "job" in data:
            direction="配体分数" if data["job"]["fraction"]=="ligand" else "金属分数"
            operation="换算与校正" if data["job"]["baseline"]=="endpoints" else "仅换算 A"
            return "job",mode+" · 连续变化法 · "+direction+" · "+operation
        if "inverse" in data:
            return "inverse",mode+"转吸光度 · 线性校准反算"
        return "calibration",mode+"转吸光度 · 线性校准"
    if "job" in data:
        job=data["job"]
        direction="配体分数" if job["fraction"]=="ligand" else "金属分数"
        corrected=job["baseline"]=="endpoints"
        return "job",direction+(" · 原始与校正双图" if corrected else " · 仅原始图")
    if "arrhenius" in data:
        return "arrhenius","一级反应 · Arrhenius 拟合"
    if "replicates" in data:
        mode=data["replicates"]["mode"]
        return "replicates",{"raw":"原始观测与计数","mean_sd":"独立重复 · 均值与样本 SD",
                             "mean_sem":"独立重复 · 均值与 SEM"}[mode]
    if "inverse" in data:
        return "inverse","标准曲线 · 线性校准反算"
    if "calibration" in data:
        return "calibration","标准曲线 · 线性拟合"
    if "standards" in data:
        return "standards_only","仅标准点 · 不拟合"
    if chart.get("segments"):
        return "segments","分段绘图"
    if chart.get("traces"):
        if chart["trace_mode"]=="phased":
            return "phased","双样品 · 按阶段分轨"
        if chart["trace_mode"]=="partitioned":
            return "partitioned","样品分圈" if "cycle_column" in data["partition"] else "样品与条件分组"
        return chart["trace_mode"],"交错分组" if chart["trace_mode"]=="grouped" else "独立坐标"
    if data.get("errors") or data.get("error"):
        return "half_width","逐点绝对半宽"
    return "ordinary","共享横轴" if chart["series"]>1 else "原始读数"


def _pens(plan):
    chart,style=plan["chart_semantics"],plan["appearance"]
    kind=chart["kind"]
    desc=[]
    for i,pen in enumerate(style.get("series",[style]),1):
        parts=[]
        if kind!="line":
            parts.append({"solid":"实心","open":"空心"}[pen["fill"]]+
                         {"square":"方形","triangle":"三角","circle":"圆点"}[pen["symbol"]])
        if kind!="scatter":
            parts.append({"solid":"实线","dash":"虚线","dot":"点线"}[pen["line"]])
        desc.append(f"第{i}"+("段" if chart.get("segments") else "组")+"".join(parts))
    return "、".join(desc)


def _visible_pens(plan):
    """Only the visible attributes are safe to use in a public summary."""
    chart=plan["chart_semantics"]
    style=plan["appearance"]
    kind=chart["kind"]
    count=chart["series"]
    actual=style.get("series",[style])
    limit=6 if chart.get("trace_mode") in ("partitioned","phased") else 3
    require(type(count) is int and 1<=count<=limit and type(actual) is list and len(actual)==count,
            "系列画笔数量不匹配")
    pens=[checked_values({k:slot[k] for k in FIELDS[kind]},kind,"pens",complete=True)
          for slot in actual]
    if "fit_line" in style:
        pens.append(checked_values(style["fit_line"],"line","fit_line",complete=True,fit=True))
    return pens


def _verified_parent_relocation(previous,parent,marker,receipt,prior,plan,index):
    """Check a data-only claim using just the direct parent's local publication."""
    current=plan["data_analysis"]
    if not _data_relocated(prior["data_analysis"],current,plan["digests"]["data_analysis"]):
        return False
    hashes=marker["sha256"]
    require(marker["action"] in ("plan","native") and all(_digest(h) for h in hashes.values()),
            "父版记录不完整")
    require(prior["digests"]["data_analysis"]==digest(prior["data_analysis"])
            and plan["digests"]["data_analysis"]==digest(current),"来源与数据摘要不符")
    # No inspect_run or description here: parent paths from older generations
    # cannot extend this check beyond the current result root.
    _,evidence,read_only=_check_record(previous,marker,hashes,receipt,prior)
    checked={**hashes,**index,"published.json":parent["published_sha256"]}
    if marker["action"]=="native":
        checked.update(evidence["generated_sha256"])
    _check_again(previous,checked)
    return not read_only


def _parent_pens(folder,parent,plan,pens):
    """Check one local parent directly. Never walk its ancestry or open its source."""
    previous=_folder(folder.parent,parent["run"])
    marker=_read(previous/"published.json",parent["published_sha256"])
    require(marker["schema"]=="studio.published/1" and marker["status"]=="done"
            and marker["plan_id"]==parent["plan_id"],"父版记录不一致")
    index=_check_index(previous,marker)
    hashes=marker["sha256"]
    require(_digest(hashes["plan.json"]) and _digest(hashes["confirmation.json"]),"父版摘要不完整")
    receipt=_read(previous/"confirmation.json",hashes["confirmation.json"])
    require(receipt["run"]==previous.name==parent["run"] and receipt["plan_id"]==parent["plan_id"]
            and receipt["plan_sha256"]==hashes["plan.json"],"父版确认不一致")
    prior=_read(previous/"plan.json",hashes["plan.json"])
    require(prior["plan_id"]==parent["plan_id"]
            and digest({k:v for k,v in prior.items() if k not in ("digests","plan_id")})==prior["plan_id"]
            and prior["digests"]["appearance"]==digest(prior["appearance"])
            and prior["digests"]["chart_semantics"]==digest(prior["chart_semantics"]),"父版画笔或图义不符")
    earlier=_visible_pens(prior)
    chart=plan["chart_semantics"]
    prefix="s" if chart.get("segments") else "y"
    count=min(chart["series"],prior["chart_semantics"]["series"])
    pairs=[(prefix+str(i+1),earlier[i],pens[i]) for i in range(count)]
    if "fit_line" in prior["appearance"] and "fit_line" in plan["appearance"]:
        pairs.append(("fit_line",earlier[-1],pens[-1]))
    changes=[dict(slot=slot,field=key,before=a[key],after=b[key])
             for slot,a,b in pairs for key in sorted(a.keys() & b.keys()) if a[key]!=b[key]]
    try:
        relocated=_verified_parent_relocation(previous,parent,marker,receipt,prior,plan,index)
    except FAILURES:
        # Historical pens have their own proof. Never infer equality of
        # measurements from it when the separate data check is incomplete.
        relocated=False
    require(_folder(folder.parent,parent["run"])==previous
            and _hash(previous/"published.json")==parent["published_sha256"]
            and _hash(previous/"confirmation.json")==hashes["confirmation.json"]
            and _hash(previous/"plan.json")==hashes["plan.json"],"父版在核验中发生变化")
    return changes,relocated


def description(plan,marker,run_id,*,folder=None):
    """Summarize only controlled visual and method values, never operator-supplied names."""
    parent=marker.get("parent")
    changed=[]
    if parent is not None:
        require(type(parent) is dict and _run(parent["run"]) and parent["run"]!=run_id
                and _digest(parent["plan_id"]) and _digest(parent["published_sha256"])
                and type(parent["changed"]) is list and all(k in GROUPS for k in parent["changed"]),
                "父版关系记录无效")
        changed=parent["changed"]
    method,title=_title(plan)
    summary=_pens(plan)
    data=plan["data_analysis"]
    if "replicates" not in data and (data.get("error") or data.get("errors")):
        summary+=" · 含半宽"
    pens=_visible_pens(plan)
    changed_pens=[]
    relocated=False
    if parent is not None and folder is not None:
        try:
            changed_pens,relocated=_parent_pens(folder,parent,plan,pens)
        except FAILURES:
            # A missing, moved or damaged parent cannot invalidate this verified run.
            pass
    return dict(method=method,title=title,summary=summary,changed=changed,
                pens=pens,changed_pens=changed_pens,data_relocated=relocated)


def _published_files(hashes):
    names=[]
    for name in hashes:
        if name in ("confirmation.json","input_snapshot.csv","input_snapshot.xlsx"):
            continue
        purpose=("delivery" if name.startswith("delivery/") else
                 "review" if name.endswith((".png",".pdf")) else "record")
        names.append(dict(path=name,sha256=hashes[name],purpose=purpose))
    return sorted(names,key=lambda f:(f["path"].split("/")[-1] not in ("graph.png","corrected.png"),
                                      "corrected" in f["path"],f["path"]))


def _delivery_summary(row,folder,hashes,delivery,details):
    """Only expose the files of this one checked publication, never their absolute paths."""
    from .visual_review import status
    row["local_review"]=status(folder.parent,row)
    files=_published_files(hashes)
    delivered=[]
    checks=[]
    if row["action"]=="native" and not row.get("read_only"):
        selected={f["path"]:f for f in files if f["purpose"]=="delivery"}
        delivered=[selected["delivery/"+name] for name in delivery["files"]]
        checks=[f for f in files if f["purpose"]=="review"]
    row["delivery_names"]=[f["path"].split("/")[-1] for f in delivered]
    row["review_names"]=[f["path"] for f in checks]
    if details:
        if row.get("read_only"):
            files=[f for f in files if f["purpose"]!="delivery"]
        row.update(files=files,delivery_files=deepcopy(delivered),review_files=deepcopy(checks))


def _pen_changes(plan,style):
    prior=plan["appearance"]
    fields=FIELDS[plan["chart_semantics"]["kind"]]
    pairs=[(f"series[{i+1}]",a,b,fields) for i,(a,b) in enumerate(
        zip(prior.get("series",[prior]),style.get("series",[style]),strict=True))]
    if "fit_line" in prior:
        pairs.append(("fit_line",prior["fit_line"],style["fit_line"],FIELDS["line"]))
    return [dict(slot=a.get("id",slot),field=key,before=a[key],after=b[key])
            for slot,a,b,keys in pairs for key in sorted(keys) if a[key]!=b[key]]


def _check_again(folder,checked):
    require(_folder(folder.parent,folder.name)==folder,"结果根已改变")
    if "result.html" not in checked:
        _check_index(folder,{})
    delivered={n.split("/",1)[1] for n in checked if n.startswith("delivery/")}
    if delivered:
        target=folder/"delivery"
        require(not redirected(target) and {p.name for p in target.iterdir()}==delivered,"交付目录已变化")
    for name,h in checked.items():
        require(_hash(folder/name)==h,"核验期间文件发生变化")


def _inspect(runs,run_id,details):
    folder=_folder(runs,run_id)
    checksum=_hash(folder/"published.json")
    marker=_read(folder/"published.json",checksum)
    index=_check_index(folder,marker)
    require(marker["schema"]=="studio.published/1" and marker["status"]=="done"
            and marker["action"] in ("plan","native") and _digest(marker["plan_id"]),
            "只有成功发布的本机记录可取回")
    hashes=marker["sha256"]
    require(type(hashes) is dict and all(_digest(h) for h in hashes.values()),"发布清单摘要无效")
    receipt=_read(folder/"confirmation.json",hashes["confirmation.json"])
    plan=_read(folder/"plan.json",hashes["plan.json"])
    confirmed=datetime.fromisoformat(receipt["confirmed"]).isoformat()
    missing,evidence,review_only=_check_record(folder,marker,hashes,receipt,plan)
    checked={**hashes,**index,"published.json":checksum}
    if marker["action"]=="native":
        checked.update(evidence["generated_sha256"])
    chart,delivery,data=plan["chart_semantics"],plan["delivery"],plan["data_analysis"]
    result=dict(run_id=run_id,status="verified",can_view=True,can_relink=True,
                issue="原预设缺失或不可用，重选后需核对固定版本或明确选择内置替代。" if missing else "",
                action=marker["action"],plan_id=plan["plan_id"],published_sha256=checksum,
                studio_version=marker.get("studio_version"),confirmed=confirmed,kind=chart["kind"],
                preset=plan["appearance"]["preset"],**description(plan,marker,run_id,folder=folder),
                page=delivery["page"],formats=delivery["formats"],pages=2 if "corrected.pdf" in generated_names(plan) else 1,
                series=chart["series"],has_index=bool(index),missing_style=missing)
    if review_only:
        result.update(read_only=True,can_relink=False,
                      issue="旧版判定仅供查阅。当前科学核对未通过，请从原表重新选择，不可续用。")
        if details:
            result["diagnostics"]=review_only
    if details:
        if "requirements" in plan:
            from .requirements import evaluate
            result["requirements"]=deepcopy(plan["requirements"])
            result["requirement_check"]=evaluate(plan)
            if marker["action"]=="native":
                result["requirement_check"]["pending_native"]=False
                result["requirement_check"]["actual"]["opju"]=True
        result.update(source_name=data["name"],sheet=data.get("sheet"),cell_range=data.get("cell_range"),
                      labels=[item["label"] for item in chart.get("legend",[])],
                      recipe_sheet=data.get("job",{}).get("recipe_sheet"),recipe_range=data.get("job",{}).get("recipe_range"),
                    style_ref=plan["appearance"].get("style_ref"))
    _delivery_summary(result,folder,hashes,delivery,details)
    _check_again(folder,checked)
    if result["action"]=="native" and not review_only:
        from .visual_review import status
        latest=status(folder.parent,result)
        if result["local_review"]!=latest:
            result["local_review"]=dict(state="invalid",complete=False,issue="目检记录在核对时发生变化，请刷新。")
    return result,folder,receipt,plan,checked


def inspect_run(runs,run_id,*,details=False):
    """View independent of the old source path. Invalid items cannot issue file links."""
    try:
        return _inspect(runs,run_id,details is True)[0]
    except FAILURES:
        return dict(run_id=run_id if _run(run_id) else "",status="invalid",can_view=False,
                    can_relink=False,issue="缺少有效成功记录、文件已变化或当前规则无法核对。",
                    title="无法核对的任务",summary="请保留原目录，核对原件和发布记录。")


def related_editions(runs,run_id,expected):
    from .related_editions import related_editions as lookup
    return lookup(runs,run_id,expected)


def verify_related(runs,run_id,expected,other_run,other_expected):
    from .related_editions import verify_related as verify
    return verify(runs,run_id,expected,other_run,other_expected)


def browse(runs,*,limit=7,offset=0):
    """Page opaque receipt fingerprints only. Every detail still requires _inspect."""
    require(type(limit) is int and 1<=limit<=20 and type(offset) is int and 0<=offset<=1_000_000,
            "请按每页 1–20 条查询历史记录。")
    base=_root(runs)
    if not base.exists():
        return []
    try:
        ids=(p.name for p in base.iterdir() if _run(p.name))
        selected=heapq.nlargest(offset+limit,ids,key=lambda n:n.split("_",1)[1])[offset:]
    except OSError as exc:
        raise ChoiceError("无法列出所选工作区") from exc
    entries=[]
    for identifier in selected:
        row=dict(run_id=identifier,can_view=False,can_relink=False)
        try:
            folder=_folder(base,identifier)
            marker=folder/"published.json"
            require(not redirected(marker) and marker.is_file(),"未找到完成记录。")
            with marker.open("rb") as stream:
                raw=stream.read(65537)
            require(0<len(raw)<=65536 and not redirected(marker) and _folder(base,identifier)==folder,
                    "完成记录大小或位置异常。")
            row.update(status="pending",pending=True,published_sha256=hashlib.sha256(raw).hexdigest(),
                       title="待核对的历史记录",summary="核验成功后可查看详情。")
        except FAILURES:
            row.update(status="invalid",pending=False,published_sha256=None,title="无法核对的任务",
                       summary="请核对任务目录和完成记录。")
        entries.append(row)
    return entries


def recent(runs,*,limit=20,offset=0):
    require(type(limit) is int and limit>0 and type(offset) is int and offset>=0,"分页范围无效")
    base=_root(runs)
    if not base.exists():
        return []
    try:
        ids=[p.name for p in base.iterdir() if _run(p.name)]
    except OSError as exc:
        raise ChoiceError("无法列出所选工作区") from exc
    # A run name contains the local creation date/time before its random suffix.
    # Invalid entries keep their place. Never read another page's source snapshots.
    ids.sort(key=lambda run:run.split("_",1)[1],reverse=True)
    return [inspect_run(base,identifier) for identifier in ids[offset:offset+limit]]


def _data_relocated(data,source,data_sha256):
    """Compare every stored field using the same canonical digest as the compiler."""
    if not _digest(data_sha256):
        return False
    location={k:source[k] for k in ("name","source_ref")}
    return (any(data[k]!=v for k,v in location.items())
            and digest({**data,**location})==data_sha256)


def _location_only(data,source,data_sha256,changed):
    return changed==["data_analysis"] and _data_relocated(data,source,data_sha256)


def relink(studio,runs,run_id,*,browser_sha256=None,replacement_preset=None,expected_published_sha256=None):
    """Re-evaluate a user-reselected original. Every successful return still needs a new offer."""
    studio.cancel()
    studio.proposal=None
    studio._look=None
    try:
        require(studio.source and studio.path,"请先重新选择原始表格")
        session=studio.session_id
        original=studio.path
        old,folder,receipt,plan,checked=_inspect(runs,run_id,False)
        require(old["can_relink"],old["issue"])
        if expected_published_sha256 is not None:
            require(old["published_sha256"]==expected_published_sha256,"所选历史记录已变化，请重新查看")
        data=plan["data_analysis"]
        require(browser_sha256==(data["sha256"] if studio.browser_import else None),"浏览器原件已变化，请重新选择")
        require(studio.source["sha256"]==data["sha256"]==_hash(original),"重选原件内容不同，请重新核对方法与数据")
        if studio.source.get("sheet"):
            require(all(studio.source.get(k)==data.get(k) for k in ("sheet","cell_range","range_sha256")),
                    "当前选区与原版不同，请重选原表及原区")
        candidate=Studio(runs=studio.runs)
        candidate.load(original,browser_import=studio.browser_import)
        if data.get("sheet"):
            candidate.select_range(candidate.session_id,data["sheet"],data["cell_range"])
        require(candidate.source["sha256"]==data["sha256"] and
                candidate.source.get("range_sha256")==data.get("range_sha256"),"当前来源或区域不匹配")
        request=receipt["request"]
        choice={k:deepcopy(v) for k,v in request.items() if k not in BINDINGS}
        ref=choice.get("style_ref")
        if replacement_preset is not None:
            require(ref and isinstance(replacement_preset,str) and replacement_preset in PRESETS,
                    "只有原版绑定了实验室预设时才可选择内置替代")
            choice.pop("style_ref")
            choice["preset"]=replacement_preset
        elif ref:
            require(not _unavailable(studio.runs,ref),"当前工作区缺少固定预设，请明确选择内置替代后重新核对")
        seed=_seed(candidate,choice)
        now=candidate.preview(candidate.session_id,choice) if not seed.get("pending_roles") else None
        if now:
            require(now["plan_id"]==seed["plan_id"],"原件或预设在核对中发生变化")
            changed=[k for k in GROUPS if now["digests"][k]!=plan["digests"][k]]
        else:
            changed=["data_analysis"]
            if seed["style"]!=plan["appearance"]:
                changed.append("appearance")
        data_sha256=now["digests"]["data_analysis"] if now else None
        relocated=_data_relocated(data,candidate.source,data_sha256)
        rebinding=dict(source_changed=str(original.resolve())!=data["source_ref"],
                       data_sha256=data_sha256,
                       data_relocated=relocated,location_only=relocated and changed==["data_analysis"],
                       location_changed=str(folder.resolve())!=receipt["target"],
                       mode_changed=studio.browser_import!=(receipt["source_mode"]=="browser"),
                       style_replaced=replacement_preset is not None,changed=changed,
                       pen_changes=_pen_changes(plan,seed["style"]),
                       notice="已按重选原件核对。请重新确认，旧版执行许可及手工编辑不会沿用。")
        if replacement_preset is not None:
            rebinding["notice"]+="已选择内置替代，请复核每条系列的画笔差异。"
        seed.update(resumed_from=run_id,resumed_record_sha256=old["published_sha256"],
                    resumed_plan_id=plan["plan_id"],resumed_digests=deepcopy(plan["digests"]),rebinding=rebinding)
        proposal=deepcopy(seed)
        _check_again(folder,checked)
        if ref and replacement_preset is None:
            studio.read_style(ref)
        require(session==studio.session_id and original==studio.path and _hash(original)==data["sha256"],
                "重选后文件或会话发生变化")
        studio.source=candidate.source
        studio.session_id=candidate.session_id
        studio.proposal=(studio.session_id,proposal)
        studio.bind_requirements(proposal)
        studio._confirmed=None
        return seed
    except FAILURES as exc:
        studio.cancel()
        studio.proposal=None
        if isinstance(exc,ChoiceError):
            raise
        raise ChoiceError("未能核实该版，请重新选择原件并检查交付记录") from exc
