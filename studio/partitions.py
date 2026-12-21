"""Explicit sample-by-condition/cycle keys for one measured X and one Y."""
import re
from copy import deepcopy

from .source import SourceError,issue
from .scientific_checks import GROUP_NAMES,CYCLE_NAMES,key,norm,conflict
from .traces import concatenate,row_for,unknown_group

COLUMNS=("sample","condition","cycle")
TOP={"data_kind","sheet","cell_range","expected_range_sha256","expected_sha256",
     "preset","style_order","style_overrides","style_ref","page","formats",
     "x","y","x_unit","y_unit","kind","connect","connect_reason","partition"}
ROLES={
    "sample":GROUP_NAMES|{"样品编号","样品代号","样品标识","样本编号","样本名称","试样编号","sampleid","samplecode","samplename","specimen"},
    "cycle":CYCLE_NAMES|{"循环序号","循环次数","圈次","循环数","扫描圈","循环圈号","回合","圈次编号","cyclenumber","cycleindex","cyclenum","cyc"},
    "condition":{"条件","条件编号","实验条件","处理条件","处理","工况","实验组别","测量条件","处理组","condition",
                 "conditionid","conditionname","treatment","treatmentid","level","水平"},
    "batch":{"批次","批号","批次号","批次编号","制备批号","试剂批号","batch","batchid","batchnumber","lot","lotid"},
}
NUMBERS=dict(zip("一二三四五六七八九","123456789",strict=True))
CYCLE_ID=re.compile(r"(?:第\s*)?([一二三四五六七八九\d]+)\s*(?:圈|循环|轮)|(?:cycle|循环|圈号?|(?<![a-z])c)\s*[#:_-]?\s*([一二三四五六七八九\d]+)")
CONDITION_ID=re.compile(r"(?:条件(?:编?号|代码|id)?|condition(?:\s*id)?)\s*[:#_-]?\s*(\d+)(?![a-z0-9])")
NO_BASIS=re.compile(r"(?:依据|理由|连线|连接)(?:尚未|未|不|有待|待)(?:知|确定|明确|确认|核实|填写|提供)|"
                    r"(?:未提供|没有|缺少|无)(?:连线|连接)?依据|^(?:待确认|未确定|待核实|不确定|未提供|不清楚|tbd|unknown|n/?a)$|"
                    r"(?:reason|basis) (?:unknown|undetermined|pending|not (?:known|confirmed|provided))")
BOUNDARY=re.compile(r"跨(?:不同|越|各个)?(?:样品|条件|组|段|圈|循环|批)|(?:不同|两个)(?:循环|样品|组|条件|段|圈)(?:之间|间)?|"
                    r"(?:组|样品|条件|圈|循环|段)(?:之间|间)|(?:between|across) (?:different )?(?:cycles?|samples?|groups?|conditions?)")
CROSS_LINK=re.compile(r"(?:(?:跨(?:不同|越|各个)?|不同)(?:样品|条件|组|圈|循环)|"
                      r"(?:所有|全部)(?:样品|条件|组|圈|循环)(?=首尾|合并|连成))[^,;。]{0,16}(?:首尾相接|连起|相连|连接|连线|连成|合并)"
                      r"|(?:merge|join|connect) (?:all |across |between |different )+(?:cycles?|groups?|samples?|conditions?)")
NO_CROSS=re.compile(r"不(?!同)|禁止|严禁|拒绝|避免|请勿|不能|不可|不得|不允许|断开|不跨|"
                    r"\b(?:do not|don't|never|no|without|avoid|forbid|cannot)\b")
DENY_LINE=re.compile(r"(?:禁止|严禁|不能|不应|不可|不允许|请勿|勿|不准|不要|不得|无需|未授权|不)(?:在[^,。;]{1,10}内)?"
                     r"(?:对[^,;。]{1,16})?(?:进行|绘制|采用|做)?(?:(?:组|循环|圈|样品|条件)内)?(?:连线|连接|相连|连点|连结|画线|折线)"
                     r"|(?:仅|只)(?:绘制|画|作|做|保留)?(?:原始)?散点"
                     r"|\b(?:do not|don't|never|no|without|avoid) (?:connect(?:ing)?|join(?:ing)?|lines?)(?:\b|$)")


def conflicting_connection(value):
    for clause in re.split(r"[,;。!?\n]",norm(value).replace("’","'")):
        compact=re.sub(r"(?<=[一-鿿])\s+(?=[一-鿿])","",clause.strip(" ."))
        if NO_BASIS.search(compact):
            return True
        if DENY_LINE.search(compact) and not BOUNDARY.search(compact) and not re.search(
                r"不同(?:探头|通道|电极|传感器)(?:之间|间)|跨(?:探头|通道|电极|传感器)",compact):
            return True
        if CROSS_LINK.search(compact) and not NO_CROSS.search(compact):
            return True
    return False


def role_of(col):
    from .binding_checks import cycle_column, sample_column
    if cycle_column(col["quantity"]):
        return "cycle"
    if sample_column(col):
        return "sample"
    name=key(col["quantity"])
    return next((k for k,v in ROLES.items() if name in v),None)


def _roles(spec):
    return [k for k in COLUMNS if k+"_column" in spec]


def _valid_text(v):
    return type(v) is str and len(v)<=500 and not unknown_group(v)


def _named_cycle(v):
    text=norm(v)
    m=CYCLE_ID.search(text)
    if m:
        text=m[1] or m[2]
    return NUMBERS.get(text,text)


def label_problem(group,groups):
    """Explicitly conflicting identities are not aliases. Never normalize actual grouping keys."""
    label=norm(group["label"])
    sample=norm(group["sample"])
    known={norm(g["sample"]) for g in groups}
    numeric=re.search(r"(?:样品|试样|样本|样号|sample|specimen)\s*(?:编号|号码?|id|no\.?)?\s*[:#_-]?\s*(\d+)(?![0-9a-z])",label)
    claimed=numeric[1] if numeric else label
    if claimed in known and claimed!=sample:
        return "sample"
    # A caption may contain condition text even if only two fields are bound.
    # Compare the raw terminal key, retaining the difference between 01 and 1.
    pieces=re.split(r"[\s·•|/:、,;_–—-]+",label)
    if len(pieces)>1 and pieces[0] in known:
        if pieces[0]!=sample:
            return "sample"
        last="cycle" if "cycle" in group else "condition"
        if last in group and pieces[-1]!=norm(group[last]) and any(
                norm(g["sample"])==sample and norm(g[last])==pieces[-1] for g in groups):
            return last
    if sample not in label:
        for other in groups:
            name=norm(other["sample"])
            if name==sample or name.isdecimal():
                continue
            if re.search(r"(?<![a-z0-9])"+re.escape(name)+r"(?![a-z0-9])",label):
                return "sample"
    cycle_label=label
    if re.fullmatch(r"c\d+",sample) and label.startswith(sample):
        cycle_label=label[len(sample):]
    if "cycle" in group and CYCLE_ID.search(cycle_label) and re.fullmatch("[0-9]+",_named_cycle(group["cycle"])):
        if _named_cycle(group["cycle"])!=_named_cycle(cycle_label):
            return "cycle"
    if "condition" in group:
        own=norm(group["condition"])
        # Read a bare number as a condition only inside a complete known key.
        named=CONDITION_ID.search(label)
        middle=named[1] if named else None
        if not named and len(pieces)==3 and pieces[0]==sample and "cycle" in group:
            if _named_cycle(pieces[2])==_named_cycle(group["cycle"]):
                middle=pieces[1]
        if middle is not None and middle!=own and any(
                norm(g["condition"])==middle and (named or
                (norm(g["sample"])==sample and g.get("cycle")==group.get("cycle"))) for g in groups):
            return "condition"
        if own not in label and any(norm(g["condition"])!=own and not norm(g["condition"]).isdecimal()
                                    and norm(g["condition"]) in label for g in groups):
            return "condition"


def options(q,check_label):
    if "partition" not in q:
        return
    spec=q["partition"]
    if type(spec) is not dict or set(spec)-{"groups",*(k+"_column" for k in COLUMNS)}:
        yield issue("PARTITION_FIELDS","partition","请使用明确的样品列、条件或循环列和组合列表。")
        return
    if set(q)-TOP or isinstance(q.get("x"),list) or isinstance(q.get("y"),list):
        yield issue("PARTITION_SCOPE","partition","长表组合仅支持一个 X 和一个 Y，不能混用分段、其他分组、误差或拟合。")
    if q.get("connect") is True and conflicting_connection(q.get("connect_reason")):
        yield issue("PARTITION_REASON","connect_reason","依据否定组内连接或尚未确认，请重新核对或选择散点。")
    roles=_roles(spec)
    if "sample" not in roles:
        yield issue("PARTITION_REQUIRED","partition.sample_column","请指定样品原列。")
    if not {"condition","cycle"}.intersection(roles):
        yield issue("PARTITION_REQUIRED","partition.condition_column","请指定条件列、循环列或两者。")
    columns=[spec[role+"_column"] for role in roles]
    if (any(not _valid_text(v) for v in columns) or len(set(columns))!=len(columns)
            or any(h in (q.get("x"),q.get("y")) for h in columns)):
        yield issue("PARTITION_COLUMNS","partition","分组列、X 和 Y 不能复用，列名必须明确。")
        return
    if "groups" not in spec:
        yield issue("PARTITION_REQUIRED","partition.groups","请按显示顺序指定所有组合和图例。")
        return
    groups=spec["groups"]
    if not isinstance(groups,list) or not 2<=len(groups)<=6:
        yield issue("PARTITION_COUNT","partition.groups","仅支持 2 至 6 个组合。")
        return
    if len(groups)>3 and q.get("kind")=="line":
        yield issue("PARTITION_LINE","kind","纯折线最多三组；更多组合请选散点或有依据的点线。")
    labels,problems,seen={},[],set()
    for i,group in enumerate(groups):
        location=f"partition.groups[{i}]"
        if (not isinstance(group,dict) or set(group)!={*roles,"label"}
                or any(not _valid_text(group[k]) for k in roles)):
            yield issue("PARTITION_KEY",location,"每个组合必须给出全部原始键值和一个图例，不能留空。")
            return
        identity=tuple(group[k] for k in roles)
        if identity in seen:
            yield issue("PARTITION_DUPLICATE",location,"组合原文重复，请核对每组的样品和条件。")
        seen.add(identity)
        check_label(group["label"],location+".label",labels,problems)
    yield from problems
    if not problems and "sample" in roles:
        for i,group in enumerate(groups):
            if field:=label_problem(group,groups):
                yield issue("PARTITION_LABEL",f"partition.groups[{i}].label",
                            f"图例「{group['label']}」与原始组合 {field}「{group[field]}」矛盾，请按同一组核对。")


def conditions(snapshot,q):
    """Verify explicitly named roles and extra source declarations inside each combination."""
    spec=q["partition"]
    titles=snapshot.source["headers"]
    bindings={}
    for role in _roles(spec):
        field=role+"_column"
        name=spec[field]
        if name not in titles:
            yield issue("PARTITION_COLUMN","partition."+field,f"原表中没有列「{name}」。")
            continue
        col=snapshot.source["columns"][titles.index(name)]
        actual=role_of(col)
        if actual and actual!=role and not (actual=="batch" and role=="condition"):
            yield conflict(snapshot,col,"PARTITION_ROLE","partition."+field,"分组",name,role,
                           "样品、条件和循环不能互相替代。")
        bindings[role]=col["column"]-1
    if "sample" not in bindings or len(bindings)<2:
        return
    for col in snapshot.source["columns"]:
        role=role_of(col)
        if not role or col["column"]-1 in bindings.values():
            continue
        seen={}
        for line,cells in snapshot.records:
            group=tuple(cells[i] for i in bindings.values())
            value=cells[col["column"]-1]
            first,previous=seen.setdefault(group,(line,value))
            if unknown_group(value) or previous!=value:
                yield conflict(snapshot,col,"PARTITION_MIXED","partition","分组",f"{previous} → {value}",
                               "同组样品、条件、批次和循环一致","请核实或补充分组列，不能把不同来源拼在同一条曲线上。",
                               [first,line] if first!=line else [line])
                break


def _keys(snapshot,spec):
    keys=_roles(spec)
    indexes=[snapshot.source["headers"].index(spec[k+"_column"]) for k in keys]
    for line,cells in snapshot.records:
        identity=tuple(cells[i] for i in indexes)
        for i,value in zip(indexes,identity,strict=True):
            if unknown_group(value):
                raise SourceError("PARTITION_EMPTY",f"row[{line}].column[{i+1}]","样品、条件或循环值为空或未明确。")
        yield line,cells,identity


def enumerate_groups(snapshot,sample_column,condition_column=None,cycle_column=None):
    spec={"sample_column":sample_column}
    if condition_column is not None:
        spec["condition_column"]=condition_column
    if cycle_column is not None:
        spec["cycle_column"]=cycle_column
    columns=list(spec.values())
    if len(columns)<2 or any(not _valid_text(c) for c in columns) or len(set(columns))!=len(columns):
        raise SourceError("PARTITION_COLUMNS","partition","请指定样品列和独立的条件或循环列。")
    for error in conditions(snapshot,{"partition":spec}):
        raise SourceError(error["code"],error["location"],error["reason"])
    samples={}
    for line,cells,identity in _keys(snapshot,spec):
        samples.setdefault(identity,[]).append(line)
        if len(samples)>6:
            raise SourceError("PARTITION_COUNT",f"row[{line}]","超过六个组合，请先核对长表的分组方式。")
    if len(samples)<2:
        raise SourceError("PARTITION_COUNT","partition.groups","需要至少两个实际组合。")
    return [dict(key=dict(zip(_roles(spec),values,strict=True)),source_rows=lines,n=len(lines))
            for values,lines in samples.items()]


def collect(snapshot,q,x,y):
    spec=q["partition"]
    keys=_roles(spec)
    groups={tuple(entry[k] for k in keys):[] for entry in spec["groups"]}
    column=snapshot.source["headers"].index(spec["sample_column"])+1
    for line,cells,identity in _keys(snapshot,spec):
        if identity not in groups:
            raise SourceError("PARTITION_MISSING",f"row[{line}].column[{column}]",
                              f"原文组合 {identity!r} 未被选中，请按原表完整列出所有组合。")
        groups[identity].append(row_for(line,cells,x,y))
    parts=[]
    for idx,(values,points) in enumerate(groups.items()):
        if not points:
            raise SourceError("PARTITION_UNUSED",f"partition.groups[{idx}]",f"原表没有组合 {values!r}。")
        lines=[row["source_row"] for row in points]
        connected=q.get("kind","scatter")!="scatter"
        edges=[[a,b] for a,b in zip(lines,lines[1:])] if connected else []
        parts.append((x,y,points,dict(key=dict(zip(keys,values,strict=True)),edges=edges)))
    return concatenate(snapshot,dict(q,labels=[g["label"] for g in spec["groups"]]),parts)


def attach(data,chart,raw,traces,request):
    spec=deepcopy(request["partition"])
    data.update(source_rows=raw,partition=spec)
    chart.update(trace_mode="partitioned",y_column=data["y"]["column"],traces=traces,
                 series=len(traces),order="source_within_trace",
                 legend=[dict(id=t["id"],label=t["label"],column=t["y"]["column"],
                              header=t["y"]["header"]) for t in traces])
