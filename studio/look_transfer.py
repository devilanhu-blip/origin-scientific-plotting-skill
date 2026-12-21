"""Transfer verified visible ink, never a source request or execution permission."""
from copy import deepcopy
from itertools import permutations
import re

from . import history
from .phases import quantity_family, _limit_side
from .scientific_checks import QUANTITIES, key, norm
from .scientific_scope import DIRECTIONS
from .selection import ChoiceError, compile_checked, file_hash, request_for, require, snapshot_name
from .choices import column_kind
from .source import unit_key, inspect_csv
from .xlsx_loader import inspect_xlsx
from .style_presets import capabilities, valid_order


def _method(plan):
    data=plan["data_analysis"]
    chart=plan["chart_semantics"]
    method=history._title(plan)[0]
    replicates=data.get("replicates",{})
    job=data.get("job",{})
    parts=data.get("partition",{})
    return (method,capabilities(chart,plan["appearance"]),chart.get("trace_mode"),
            data["model"],tuple(data["transformations"]),chart.get("error_kind"),
            job.get("fraction"),job.get("baseline"),
            replicates.get("layout"),replicates.get("mode"),
            tuple(k for k in ("sample_column","condition_column","cycle_column") if k in parts))


def _unit(axis):
    return unit_key(axis["unit"])


def _family(text):
    words=norm(text)
    detected={name for name,rx in QUANTITIES.items() if re.search(rx,words)}
    if not detected:
        name=quantity_family(text)
        if name:
            return name
    return next(iter(detected)) if len(detected)==1 else None


def _direction(label):
    return next((i for i,options in enumerate(DIRECTIONS) if key(label) in options),None)


def _slot(plan,i,pen,columns):
    data=plan["data_analysis"]
    chart=plan["chart_semantics"]
    x,y=data["x"],data["y"]
    logical_id="y"+str(i+1)
    group={}
    roles={}
    label=y["quantity"]
    if chart.get("legend"):
        label=chart["legend"][i]["label"]
    if chart.get("segments"):
        segment=chart["segments"][i]
        logical_id=segment["id"]
        names=[(col["header"],r["label"]) for col in columns if column_kind(col)=="stage"
               for r in col.get("segment_candidates",[])
               if r["start"]<=segment["start"]<=segment["end"]<=r["end"]]
        group={"phase":names[0][1] if len(names)==1 else segment["label"]}
        if len(names)==1:
            roles["phase"]=names[0][0]
    elif chart.get("traces"):
        track=chart["traces"][i]
        x,y=track.get("x",x),track.get("y",y)
        group=deepcopy(track.get("key",{}))
        if "group_value" in track:
            group["sample"]=track["group_value"]
        if "group_by" in data:
            roles["sample"]=data["group_by"]
        if "partition" in data:
            roles={k:data["partition"][k+"_column"] for k in group}
        if "phases" in data:
            roles.update(phase=data["phases"]["column"],sample=y["header"])
        if "job" in data:
            roles["sample"]=data["job"]["reading"]["group"]
    elif "ys" in data:
        y=data["ys"][i]
    if "calibration" in data or "standards" in data:
        subset=data.get("calibration") or data["standards"]
        group["role"]=subset.get("standard_value") or "全表标准"
        if subset.get("role_column"):
            roles["role"]=subset["role_column"]
    x_header=x.get("header",x["quantity"])
    y_header=y.get("header",y["quantity"])
    # Coordinates in the selected rectangle always refer to the original
    # variable, never to the plot position or the rendered worksheet.
    x_column,y_column=x.get("column"),y.get("column")
    if "arrhenius" in data:
        x_header=data["temperature"]["header"]
        y_header=data["rate"]["header"]
        x_column,y_column=data["temperature"]["column"],data["rate"]["column"]
    if "job" in data:
        spec=data["job"]
        x_header=spec["recipe"][spec["fraction"]+"_volume"]
        y_header=spec["reading"]["absorbance"]
        x_column=None
        y_column=spec["reading_source"]["axes"]["absorbance"]["column"]
    if "replicates" in data:
        axes=data["replicates"]["axes"]
        y_header="、".join(axis["header"] for axis in axes)
        y_column=axes[0]["column"] if len(axes)==1 else None
    letters=data.get("column_letters")
    if "errors" in data:
        error=data["errors"][i]["header"]
    else:
        error=data.get("error",{}).get("header","")
    terms={"sample":"样品","phase":"阶段","condition":"条件","cycle":"循环","role":"标准角色"}
    detail=[x_header+" → "+y_header]+[roles.get(k,terms.get(k,k))+" "+str(value) for k,value in group.items()]
    if error:
        detail.append("半宽 "+error)
    return dict(position=i+1,id=logical_id,label=label,x_header=x_header,y_header=y_header,
                x_column=x_column,y_column=y_column,
                x_excel=letters[x_column-1] if letters and x_column else None,
                y_excel=letters[y_column-1] if letters and y_column else None,
                x_unit=x["unit"],y_unit=y["unit"],x_quantity=x["quantity"],y_quantity=y["quantity"],
                key=group,role_columns=roles,error_header=error,description=" · ".join(detail),pen=deepcopy(pen))


def _slots(plan,columns=()):
    pens=history._visible_pens(plan)
    fit=pens.pop() if "fit_line" in plan["appearance"] else None
    return [_slot(plan,i,pen,columns) for i,pen in enumerate(pens)],fit


def _validate_methods(old,new):
    require(_method(old)==_method(new),"两版的图型、轨迹数量、方法结构、拟合或误差能力不同。请改选相容的历史任务。")
    a,b=old["data_analysis"],new["data_analysis"]
    for name in ("x","y","temperature","rate"):
        if name not in a:
            continue
        x,y=a[name],b[name]
        require(_unit(x)==_unit(y),"两版的横轴或响应单位不同，不自动换算或迁移。")
        left,right=_family(x["quantity"]),_family(y["quantity"])
        require(not left or not right or left==right,"两版物理量不同，即使单位相同也不能沿用画笔映射。")
    if "job" in a:
        require(a["job"]["unit_keys"]==b["job"]["unit_keys"],"双表原始量单位不同，请重新核对。")


def _can_pair(source,target):
    for axis in ("x","y"):
        if unit_key(source[axis+"_unit"])!=unit_key(target[axis+"_unit"]):
            return False
        old=source[axis+"_quantity"]
        new=target[axis+"_quantity"]
        a,b=_family(old),_family(new)
        if a and b and a!=b:
            return False
        if _limit_side(old)!=_limit_side(new):
            return False
    old,new=source["key"],target["key"]
    if set(old)!=set(new):
        return False
    for k in ("phase","condition","cycle","role"):
        if k not in old or old[k]==new[k]:
            continue
        if k=="phase" and _direction(old[k]) is not None and _direction(old[k])==_direction(new[k]):
            continue
        return False
    return True


def _identity(slot):
    """Source meaning takes priority over e.g. renumbered legend slots."""
    return (slot["x_header"],slot["y_header"],tuple(sorted(slot["key"].items())),
            tuple(sorted(slot["role_columns"].items())),slot["error_header"])


def _anchors(slot):
    """An axis alias or caption edit must not erase literal sample/phase evidence."""
    group=slot["key"]
    anchors=[("response",slot["y_header"],tuple(sorted(group.items())))]
    if "sample" in group:
        anchors.append(("track",tuple(sorted(group.items()))))
        if "phase" in group:
            # In a phased wide table, sample is an editable alias. The original
            # response column and literal phase still identify one plotted track.
            anchors.append(("phased",slot["y_header"],group["phase"]))
            # Keep the constraints that survive an already-recognized direction
            # synonym. Only literal names can prefill a mapping in _mapping().
            direction=_direction(group["phase"])
            if direction is not None:
                anchors.append(("response_direction",slot["y_header"],direction))
                anchors.append(("sample_direction",group["sample"],direction))
    return anchors


def _mapping(source,target):
    n=len(source)
    # Keep a strong constraint only where both tables have a unique counterpart.
    # A new or ambiguous ID can still be reviewed; no order is inferred from it.
    origins=[item for slot in source for item in _anchors(slot)]
    destinations=[item for slot in target for item in _anchors(slot)]
    unique={item for item in origins if origins.count(item)==destinations.count(item)==1}
    options=[]
    suggestions=[]
    for dst in target:
        row=[]
        for src in source:
            if not _can_pair(src,dst):
                continue
            if unique.intersection(_anchors(src))!=unique.intersection(_anchors(dst)):
                continue
            # If the physical sample/key still exists on both sides, do not
            # move another sample onto it by choosing the old list position.
            if _identity(src)!=_identity(dst) and (
                    any(_identity(s)==_identity(dst) for s in source) or
                    any(_identity(t)==_identity(src) for t in target)):
                continue
            if src["label"]!=dst["label"] and (
                    any(s["label"]==dst["label"] for s in source) or
                    any(t["label"]==src["label"] for t in target)):
                continue
            row.append(src["position"])
        options.append(row)
        exact=[i for i in row if _identity(source[i-1])==_identity(dst)
               and source[i-1]["label"]==dst["label"]]
        suggestions.append(exact[0] if len(exact)==1 else None)
    # A local edge is selectable only if it belongs to a complete assignment.
    orders=[order for order in permutations(range(1,n+1))
            if all(v in allowed for v,allowed in zip(order,options,strict=True))]
    require(orders,"没有与目标轨迹相容的完整对应。请核对原列、样品、阶段、角色和物理量。")
    allowed=[sorted({order[i] for order in orders}) for i in range(n)]
    return [a if a in row else None for a,row in zip(suggestions,allowed,strict=True)],allowed


def _target(studio,session,choice,known,browser_sha256):
    require(studio.source and studio.session_id==session,"当前数据表或选区已改变，请重新核对。")
    require(browser_sha256==(studio.source["sha256"] if studio.browser_import else None),"请重选并核对本次原始文件。")
    require(type(known) is list and len(known)==2 and all(history._digest(v) for v in known),
            "需要本次已核对的数据和图义摘要。")
    require(type(choice) is dict,"请先核对当前选图请求。")
    request=request_for(studio.source,choice)
    studio.check_requirements(request)
    plan=compile_checked(studio.path,request,runs=studio.runs)
    require([plan["digests"][k] for k in ("data_analysis","chart_semantics")]==known,
            "当前数据、样品顺序或分析已变，请重新核对目标。")
    return plan


def _verify(studio,runs,run_id,published_sha256,session,choice,known,browser_sha256,order,commit):
    studio.cancel()
    try:
        choice=deepcopy(choice)
        require(history._digest(published_sha256),"需要刚刚核验的历史记录摘要。")
        info,folder,_,old,checked=history._inspect(runs,run_id,False)
        require(info["published_sha256"]==published_sha256,"原记录已变化，请重新核验。")
        require(info["can_relink"] and not info.get("read_only"),"旧判定仅供查看，不能迁移画笔。")
        current=_target(studio,session,choice,known,browser_sha256)
        _validate_methods(old,current)
        columns=[]
        if "segments" in old["chart_semantics"]:
            data=old["data_analysis"]
            path=folder/snapshot_name(data)
            snapshot=(inspect_xlsx(path,data["sheet"],data["cell_range"]) if "sheet" in data else inspect_csv(path))
            require(snapshot.source["sha256"]==data["sha256"],"原版快照已变化。")
            columns=snapshot.source["columns"]
        source,source_fit=_slots(old,columns)
        target,target_fit=_slots(current,studio.source["columns"])
        mapping,allowed=_mapping(source,target)
        if commit:
            require(valid_order(order,len(source)) and all(i in row for i,row in zip(order,allowed,strict=True)),
                    "请逐项确认有效且不重复的旧画笔编号，必须覆盖全部当前轨迹。")
            proposal={k:v for k,v in choice.items() if k not in ("style_ref","style_order","style_overrides")}
            proposal["preset"]=current["appearance"]["preset"]
            changes={t["id"]:deepcopy(source[idx-1]["pen"]) for t,idx in zip(target,order,strict=True)}
            if source_fit:
                changes["fit_line"]=deepcopy(source_fit)
            proposal["style_overrides"]=changes
            final=_target(studio,session,proposal,known,browser_sha256)
            require(final["delivery"]==current["delivery"],"本次交付偏好发生变化。")
            require(history._visible_pens(final)==[source[idx-1]["pen"] for idx in order]+([source_fit] if source_fit else []),
                    "新画笔与所选有效属性不一致。")
            delta=history._pen_changes(current,final["appearance"])
            for change in delta:
                if change["slot"]=="series[1]":
                    change["slot"]="y1"
            result=dict(choice=proposal,order=list(order),changes=delta,
                        notice="已按对应关系带入点线。保留当前数据及交付偏好，请重新预览和确认。")
        else:
            result=dict(run_id=run_id,published_sha256=published_sha256,method=info["method"],
                        kind=info["kind"],source=source,target=target,mapping=mapping,allowed=allowed,
                        source_fit=source_fit,target_fit=target_fit,missing_style=info["missing_style"],
                        notice="只取该版有效点线。请核实每条原列和轨迹对应，未沿用旧授权。")
        history._check_again(folder,checked)
        require(studio.session_id==session and file_hash(studio.path)==current["data_analysis"]["sha256"],
                "画笔核对期间当前来源已改变。")
        return result
    except ChoiceError:
        raise
    except history.FAILURES as exc:
        raise ChoiceError("历史或当前来源不完整，请重新核对。") from exc


def propose(studio,runs,run_id,*,published_sha256,session,choice,known,browser_sha256=None):
    """Read a verified source and a freshly recompiled target. No position fallback."""
    return _verify(studio,runs,run_id,published_sha256,session,choice,known,browser_sha256,None,False)


def apply(studio,runs,run_id,*,published_sha256,session,choice,known,order,browser_sha256=None):
    """Return an ordinary target choice for preview, never a token or saved task."""
    return _verify(studio,runs,run_id,published_sha256,session,choice,known,browser_sha256,order,True)
