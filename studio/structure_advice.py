"""Bounded, non-executable structural evidence. Never infer a method or a line."""
from copy import deepcopy
import re

from .choices import MAX_CELLS,MAX_ROWS,_number,column_kind,quantity_title
from .partitions import role_of
from .phases import SIGNALS,quantity_family
from .scientific_checks import key,check_selection
from .scientific_scope import BATCH,STAGES
from .source import SourceError,read_number
from .traces import unknown_group

LOCKED={"fit","standards_only","inverse","job","partition","phases","group_by","group_values",
        "segments","replicates","error_column","error_columns","connect","connect_reason","kind"}
ID_ORDER="甲乙丙丁戊己庚辛壬癸"


def _response_name(column):
    title=quantity_title(column["quantity"])
    family=quantity_family(title)
    if not family:
        return None,None
    name=re.sub(SIGNALS[family],"",title,flags=re.I).strip(" _-:：·")
    return family,name or None


def _samples_first(pairs):
    # Explicit ordinal markers have a natural display order; never sort observations.
    if all(s in ID_ORDER and len(s)==1 for s,_ in pairs):
        return sorted(pairs,key=lambda pair:ID_ORDER.index(pair[0]))
    return pairs


def _valid(snapshot,choice):
    # Reuse structural/quantity checks. No plan, report, token, model or execution target.
    from .plan import validate_options,select_axis,select_y_axes
    diagnostics=list(validate_options(choice))
    if not diagnostics:
        x=select_axis(snapshot.source,choice,"x",diagnostics)
        select_y_axes(snapshot.source,choice,x,diagnostics)
    if not diagnostics:
        diagnostics=check_selection(snapshot,choice)
    return diagnostics[:1]


def _summary(snapshot):
    columns=snapshot.source["columns"]
    sample,phase,cycle,condition=[],[],[],[]
    for col in columns:
        role=role_of(col)
        if role=="sample":
            sample.append(col)
        elif role=="cycle":
            cycle.append(col)
        elif role=="condition":
            condition.append(col)
        elif column_kind(col)=="stage" or key(col["quantity"]) in STAGES:
            phase.append(col)
    if sample and (cycle or phase or condition):
        return "partitioned",sample,phase,cycle,condition
    if phase and not sample and not cycle and not condition:
        return "phased",[],phase,[],[]
    return None


def _card(mode,title,reason,checked,*,missing=(),truncated=False,choice=None,tracks=None):
    return dict(mode=mode,title=title,reason=reason,checked_rows=checked,truncated=truncated,
                choice=choice or {},tracks=tracks or [],missing=list(missing))


def _raw(source,axes,ys,labels):
    tracks=[dict(label=label,source_rows=list(source["record_lines"]),n=source["row_count"],
                 x_column=source["headers"].index(axes["x"])+1,y_column=y["column"])
            for label,y in zip(labels,ys,strict=True)]
    return _card("raw","保留原始点","只看原读数，不拆阶段或分组，不连线、不合并。",
                 source["row_count"],choice=axes,tracks=tracks)


def _partition(snapshot,sample,condition,cycle):
    from .partitions import enumerate_groups
    params={"sample_column":sample}
    if condition:
        params["condition_column"]=condition
    if cycle:
        params["cycle_column"]=cycle
    entries=enumerate_groups(snapshot,**params)
    if condition and not cycle:
        entries=[e for _,e in _samples_first([(e["key"]["sample"],e) for e in entries])]
    groups,tracks=[],[]
    for e in entries:
        k=e["key"]
        label=k["sample"]+k.get("condition","")
        if cycle:
            value=k["cycle"]
            label+="·"+value+("圈" if value.isdecimal() else "")
        groups.append(dict(**k,label=label))
        tracks.append(dict(key=k,label=label,source_rows=e["source_rows"]))
    return dict(**params,groups=groups),tracks


def _phased(snapshot,col,pairs):
    values=[]
    runs={}
    for n,cells in snapshot.records:
        token=cells[col["column"]-1]
        if unknown_group(token) or len(token)>160 or token!=token.strip():
            raise SourceError("PHASE_VALUE","phases.values",f"原行 {n} 阶段值待核，请逐字核实。")
        if not values or token!=values[-1]:
            if token in runs or len(values)==3:
                raise SourceError("PHASE_REENTRY","phases.values",f"原行 {n} 阶段重复进入或超过三段，请核实。")
            values.append(token)
            runs[token]=[]
        runs[token].append(n)
    if len(values)<2:
        raise SourceError("PHASE_COUNT","phases.values","未核到两个独立连续阶段，请先核实分段。")
    tracks=[dict(label=sample+stage,key=dict(sample=sample,phase=stage),source_rows=runs[stage],y_column=y["column"])
            for sample,y in pairs for stage in values]
    return dict(column=col["header"],values=values,labels=[g["label"] for g in tracks]),tracks


def structure_facts(snapshot):
    """Summarize the selected table only. Preserve uncertainty instead of extrapolating a prefix."""
    source=snapshot.source
    if not snapshot.records:
        return []
    summary=_summary(snapshot)
    if not summary:
        return []
    mode,sample,phase,cycle,condition=summary
    title="双样品按阶段分轨" if mode=="phased" else "按样品与循环或条件分组"
    columns=source["columns"]
    count=len(snapshot.records)
    limit=min(MAX_ROWS,MAX_CELLS//len(columns))
    def pending(reason,*missing):
        return _card(mode,title,reason,min(limit,count),missing=missing,truncated=count>limit)
    if count>limit:
        return [pending("记录超过建议核查范围，未按局部样本生成完整分组。请核对全表。","structure")]
    if any(column_kind(c)=="role" for c in columns):
        return []
    selectors=sample+phase+condition+cycle
    numeric=set(source["numeric_columns"])
    drivers=[c for c in columns if column_kind(c)=="axis" and c not in selectors and
             c["column"] in numeric and any(_number(row[c["column"]-1])!=_number(snapshot.records[0][1][c["column"]-1])
                                            for _,row in snapshot.records[1:])]
    ys=[c for c in columns if c not in selectors and column_kind(c)=="other" and key(c["quantity"]) not in BATCH
        and key(c["quantity"]) not in ("原记录行","原始记录行","源记录行","记录行","原行","sourcerow","source_row")
        and (c["column"] in numeric or quantity_family(c["quantity"]))]
    if len(drivers)!=1:
        return [pending("请核对变化的横轴列及其单位。","x")]
    x=drivers[0]
    expected=2 if mode=="phased" else 1
    if len(ys)!=expected or any(y["column"] not in numeric for y in ys):
        return [pending("请核实响应列数和缺失的原始读数；不以记录号、误差列或未检出值代替。","y")]
    for col in [x,*ys]:
        if not col.get("unit_key") or col.get("unit_conflict") or col.get("unit_hints"):
            return [pending(f"请核实「{col['header']}」的单位。","x_unit" if col==x else "y_unit")]
        for n,row in snapshot.records:
            try:
                read_number(row[col["column"]-1],n,col)
            except SourceError:
                return [pending(f"请核实原行 {n} 的「{col['header']}」读数。","x" if col==x else "y")]
    axes=dict(x=x["header"],y=ys[0]["header"])
    if mode=="phased":
        parsed=[_response_name(c) for c in ys]
        family=parsed[0][0]
        if not family or parsed[1][0]!=family or ys[0]["unit_key"]!=ys[1]["unit_key"]:
            return [pending("两列的共同量名或单位需要核实。","y_quantity","y_unit")]
        labels=[item[1] for item in parsed]
        if not all(labels) or len(set(labels))!=2:
            return [pending("样品名不唯一，请按原列明确两个样品。","labels")]
        pairs=_samples_first(list(zip(labels,ys)))
        labels=[name for name,_ in pairs]
        ys=[axis for _,axis in pairs]
        axes.update(y=[axis["header"] for axis in ys],labels=labels,y_quantity=family)
    else:
        labels=[ys[0]["quantity"]]
    bad=_valid(snapshot,axes)
    if bad:
        return [pending(bad[0]["reason"],"y")]
    raw=_raw(source,axes,ys,labels)
    if len(sample)>1 or len(condition+phase)>1 or len(cycle)>1:
        return [pending("存在多个分组依据，请指定实际样品、条件或循环列。","structure"),raw]
    try:
        if mode=="phased":
            spec,tracks=_phased(snapshot,phase[0],pairs)
            combined=dict(axes,phases=spec)
        else:
            spec,tracks=_partition(snapshot,sample[0]["header"],(phase+condition)[0]["header"] if phase or condition else None,
                                  cycle[0]["header"] if cycle else None)
            combined=dict(axes,partition=spec)
            for t in tracks:
                t["y_column"]=ys[0]["column"]
    except SourceError as exc:
        return [pending(exc.diagnostic["reason"],exc.diagnostic["location"]),raw]
    bad=_valid(snapshot,combined)
    if bad:
        return [pending(bad[0]["reason"],bad[0]["location"]),raw]
    for t in tracks:
        t["x_column"]=x["column"]
        t["n"]=len(t["source_rows"])
    detail=f"按「{x['header']}」及「{'、'.join(c['header'] for c in selectors)}」核对，共 {len(tracks)} 条轨迹。默认只看点。"
    return [_card(mode,title,detail,count,choice=combined,tracks=tracks),raw]


def structures(source,given):
    locked=set(given)&LOCKED
    if given.get("kind","scatter")=="scatter" and given.get("connect",False) is False:
        locked.difference_update(("kind","connect"))
    if locked:
        return []
    options=[]
    for candidate in source.get("structure_facts",[]):
        choice=candidate["choice"]
        if any(field in given and choice.get(field)!=given[field] for field in ("x","y","y_quantity","labels")):
            continue
        if "x_unit" in given or "y_unit" in given:
            continue
        item=deepcopy(candidate)
        item.update(sha256=source["sha256"],range_sha256=source.get("range_sha256"))
        if source.get("column_letters"):
            letters=source["column_letters"]
            for track in item["tracks"]:
                track["x_cells"]=[letters[track["x_column"]-1]+str(n) for n in track["source_rows"]]
                track["y_cells"]=[letters[track["y_column"]-1]+str(n) for n in track["source_rows"]]
        options.append(item)
    return options
