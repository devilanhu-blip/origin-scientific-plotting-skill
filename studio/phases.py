"""Explicit two-sample, shared-X tracks split by an original phase column."""
from copy import deepcopy
import re

from .choices import column_kind
from .partitions import conflicting_connection,role_of
from .scientific_checks import conflict,identity,key,lookup,norm,opposite
from .scientific_scope import BATCH,DIRECTIONS
from .source import SourceError,issue,unit_key
from .traces import concatenate,row_for,unknown_group

TOP={"data_kind","sheet","cell_range","expected_range_sha256","expected_sha256",
     "preset","style_order","style_overrides","style_ref","page","formats",
     "x","y","x_unit","y_unit","labels","y_quantity","kind","connect","connect_reason","phases"}
FIELDS=("column","values","labels")
SIGNALS={
    "速率常数":r"速率常数|rate[ _-]*constant",
    "频率":r"频率|采样率|采集率|帧率|frequency|sampling[ _-]*rate",
    "电压":r"电压|电位|电势|voltage|potential",
    "电流":r"电流|current",
    "电阻":r"电阻|resistance",
    "温度":r"温度|temperature",
    "时间":r"时间|时刻|time",
    "波长":r"波长|wavelength",
    "吸光度":r"吸光度|absorbance",
    "透射率":r"透射率|透过率|透光率|transmittance",
}
LIMIT=re.compile(r"上限|下限|限值|上界|下界|上阈值|下阈值|upper[ _-]*(?:bound|limit)|lower[ _-]*(?:bound|limit)")


def _limit_side(text):
    name=norm(text)
    if re.search(r"上下(?:限|界|阈值)|upper (?:and|or) lower",name):
        return None
    upper=re.search(r"上限|上界|上阈值|upper[ _-]*(?:bound|limit)",name)
    lower=re.search(r"下限|下界|下阈值|lower[ _-]*(?:bound|limit)",name)
    return None if bool(upper)==bool(lower) else "upper" if upper else "lower"


def quantity_family(text):
    found=[name for name,rx in SIGNALS.items() if re.search(rx,norm(text))]
    return found[0] if len(found)==1 else None


def _valid(v):
    return type(v) is str and len(v)<=500 and not unknown_group(v)


BOUNDARY_WORDS=re.compile(
    r"(?:末点|尾点|终点|最后(?:一|1)个?点).{0,18}(?:首点|起点|第(?:一|1)个?点)|"
    r"跨阶段|阶段间|阶段之间|不同阶段|不同段|段间|段之间|跨段|分界处|段界处|(?:across|between) (?:both |different |the )?(?:phases?|stages?)|"
    r"last (?:point|sample).{0,32}first (?:point|sample)")


def _contradicts_tracks(reason):
    for clause in re.split(r"[,;。.!?\n]",norm(reason)):
        boundary=BOUNDARY_WORDS.search(clause)
        if not boundary and conflicting_connection(clause):
            return True
        if boundary and re.search(r"(?:不|不应|禁止|不要|不得|严禁)(?:把|将)[^,;。]{0,20}(?:连起|相连|连接|连线|连通|相接)",clause):
            continue
        if re.search(r"(?:不|严禁|禁止|不要|不得|不能|拒绝|避免|切勿)(?:在|将)?(?:跨|合并|合成|忽略|连接|连线|首尾|相连|连成|连起)|"
                     r"(?:不将|不把|禁止将|禁止把|不要将|不要把).{0,18}(?:末点|首点|最后|第一)|"
                     r"(?:do not|don't|never|without|no|avoid) (?:join|merge|connect|cross)",clause):
            continue
        if boundary and not re.search(r"断开|断线|分开|分段连接|(?<!without a )break between",clause):
            if re.search(r"连接|连起|相连|连线|连通|相接|\b(?:connect|join|link)\b",clause):
                return True
        if re.search(r"(?:忽略|无视|合并|不区分)(?:原始|各|所有)?(?:阶段|段|温程|行程)|"
                     r"(?:阶段|各段|跨段|跨程|升温|降温|回程|去程|温程).{0,18}(?:首尾相?连|连成一条|拼成|连续相连|合并为|合成一条|连接成一条)|"
                     r"(?:阶段间|段间|阶段之间|跨阶段|跨段)(?:也|仍然|仍|需要|必须|要|直接|继续|连续|进行)*(?:连接|连线|相连|连起)|"
                     r"(?:末点|尾点|终点).{0,15}(?:首点|起点).{0,6}(?:连起|连接|连线|相连)|"
                     r"(?:连接|连通).{0,12}(?:末点|尾点|终点).{0,14}(?:首点|起点)|"
                     r"(?:阶段|段间|阶段间|阶段之间|转向时)?(?:无需|不需要|不要|不得|不能|不要求|不必)(?:断开|断线|分段|分开)|"
                     r"(?:merge|join|connect across|combine|ignore) (?:all |the )?(?:phases?|stages?|sweeps?)",clause):
            return True
    return False


def options(q,check_label):
    if "phases" not in q:
        return
    spec=q["phases"]
    if type(spec) is not dict or set(spec)-set(FIELDS):
        yield issue("PHASE_FIELDS","phases","请分别给出阶段列、按采集顺序的阶段原文及逐轨图例。")
        return
    if set(q)-TOP or isinstance(q.get("x"),list) or q.get("kind","scatter") not in ("scatter","linesymbol"):
        yield issue("PHASE_SCOPE","phases","仅支持共用一个 X 的双列散点或点线，不与分组、拟合、分段或误差混用。")
    if q.get("connect") is True and _contradicts_tracks(q.get("connect_reason")):
        yield issue("PHASE_REASON","connect_reason","连线依据与各样品各阶段内的原序连接矛盾。")
    ys=q.get("y")
    if "y" in q and (not isinstance(ys,list) or len(ys)!=2 or not all(_valid(h) for h in ys)):
        yield issue("PHASE_SERIES","y","请按样品顺序选择两个不同的响应列。")
    for field in FIELDS:
        if field not in spec:
            yield issue("PHASE_REQUIRED","phases."+field,"请按原表核对阶段列、阶段顺序和各轨图例。")
    if "column" in spec:
        column=spec["column"]
        if not _valid(column) or column==q.get("x") or (isinstance(ys,list) and column in ys):
            yield issue("PHASE_COLUMN","phases.column","请指定与 X 和两列 Y 不同的阶段原列。")
    values=spec.get("values")
    if "values" in spec and (not isinstance(values,list) or len(values) not in (2,3) or
                             not all(_valid(v) for v in values) or len(set(values))!=len(values)):
        yield issue("PHASE_VALUES","phases.values","请按原表先后给出 2 或 3 个互不重复的完整阶段原文。")
        return
    if "labels" in spec:
        labels=spec["labels"]
        if not isinstance(labels,list) or len(labels) not in (4,6) or values and len(labels)!=2*len(values):
            yield issue("PHASE_LABELS","phases.labels","请按先样品、再阶段的顺序分别填写四条或六条图例。")
            return
        seen,issues={},[]
        for i,label in enumerate(labels):
            check_label(label,f"phases.labels[{i}]",seen,issues)
            if isinstance(label,str) and label!=label.strip():
                yield issue("PHASE_LABEL",f"phases.labels[{i}]","请去掉显示图例首尾的空白，阶段原文不需改写。")
        yield from issues


def _tokens(label):
    return re.split(r"[\s·•|/:、,;_–—-]+",norm(label))


def _says(text,value):
    """Keep 1 and 01 distinct. Don't treat A in an arbitrary word as a sample."""
    word=norm(value)
    if not word:
        return False
    if word.isdecimal():
        return word in _tokens(text)
    if word.isascii():
        return bool(re.search(r"(?<![a-z0-9])"+re.escape(word)+r"(?![a-z0-9])",norm(text)))
    return word in norm(text)


def _wrong_phase(text,expected,values):
    marked=re.search(r"(?:阶段|温程|行程|phase|stage)\s*(?:编号|号|id|no\.?)?\s*[:#_-]?\s*(\d+)(?![a-z0-9])",norm(text))
    if marked and expected.isdecimal() and marked[1]!=norm(expected):
        return True
    if any(_says(text,other) and not _says(text,expected) for other in values if other!=expected):
        return True
    for left,right in ((0,1),(2,3)):
        for own,opposite_role in ((left,right),(right,left)):
            if key(expected) in DIRECTIONS[own] and any(_says(text,word) for word in DIRECTIONS[opposite_role]):
                return True
    return False


def _labels(snapshot,q,col):
    spec=q["phases"]
    samples=q["labels"]
    values=spec["values"]
    for j,header in enumerate(q["y"]):
        axis=lookup(snapshot,header)
        sample=samples[j]
        opposite_name=samples[1-j]
        if axis:
            remainder=norm(axis["quantity"]).replace(norm(q.get("y_quantity")),"").strip(" -_")
            if remainder and _says(remainder,opposite_name) and not _says(remainder,sample):
                yield conflict(snapshot,axis,"PHASE_SAMPLE",f"labels[{j}]","样品名与原列相反",
                               sample,header,"请按所选 Y 的原列顺序核对两个样品名称。")
        for n,phase in enumerate(values):
            i=j*len(values)+n
            label=spec["labels"][i]
            wrong_sample=(_says(label,opposite_name) and not _says(label,sample))
            if axis:
                who=identity(axis["quantity"])
                rest=norm(label).replace(norm(phase)," ")
                wrong_sample|=opposite(who,identity(rest.strip(" ·•/-_")))
            if wrong_sample or _wrong_phase(label,phase,values):
                yield conflict(snapshot,axis if wrong_sample else col,"PHASE_LABEL",f"phases.labels[{i}]",
                               "图例与原列或阶段相反",label,f"{sample} · {phase}",
                               "请核对样品列和每阶段图例，也可使用不冲突的中性别名。")


def check(snapshot,q):
    spec=q["phases"]
    if not isinstance(spec,dict) or not all(f in spec for f in FIELDS):
        return
    if (not isinstance(spec["values"],list) or not isinstance(spec["labels"],list) or
            len(spec["values"]) not in (2,3) or len(spec["labels"])!=2*len(spec["values"])):
        yield issue("PHASE_FIELDS","phases","请完整核对两个样品的原始阶段和每轨图例。")
        return
    col=lookup(snapshot,spec["column"])
    if not col or role_of(col) in ("batch","sample") or key(col["quantity"]) in BATCH:
        yield issue("PHASE_COLUMN","phases.column","请选择原始阶段列，不能按样品名或批号代替阶段。")
        return
    index=col["column"]-1
    phases=[]
    for line,cells in snapshot.records:
        raw=cells[index]
        if not _valid(raw):
            yield conflict(snapshot,col,"PHASE_EMPTY","phases.column","缺少阶段原文",raw,"每一条观测都有明确阶段",
                           "请核实原表，不能删行或推断阶段。",[line])
            return
        if not phases or phases[-1]!=raw:
            if raw in phases or len(phases)==3:
                yield conflict(snapshot,col,"PHASE_REENTRY","phases.values","阶段不连续或超过三段",raw,
                               "2–3 个独立连续阶段","请核对重复进入同名阶段的实际身份，不能合并不相邻记录。",[line])
                return
            phases.append(raw)
    if phases!=spec["values"]:
        yield conflict(snapshot,col,"PHASE_ORDER","phases.values","阶段数量、顺序或原文不匹配",
                       "、".join(spec["values"]),"、".join(phases),"请按原表首现顺序逐字选择全部阶段。")
        return
    if isinstance(q.get("labels"),list) and isinstance(q.get("y"),list) and len(q["labels"])==len(q["y"])==2:
        family=quantity_family(q.get("y_quantity"))
        for header in q["y"]:
            axis=lookup(snapshot,header)
            if not axis:
                continue
            side=_limit_side(axis["quantity"])
            shared_side=_limit_side(q.get("y_quantity"))
            if side and shared_side and side!=shared_side:
                yield conflict(snapshot,axis,"PHASE_LIMIT","y_quantity","核对上下限方向",header,q["y_quantity"],
                               "原列与共同轴的限值方向相反。请核对原列，或在比较上下限时明确使用中性的限值量名。")
                return
            if column_kind(axis)=="error" or (LIMIT.search(norm(axis["quantity"])) and
                                                not LIMIT.search(norm(q.get("y_quantity")))):
                yield conflict(snapshot,axis,"PHASE_QUANTITY","y","选择响应列",header,"同一物理量的两个原始响应",
                               "请勿将误差、半宽或上下限当成样品实测值。若比较限值需明确共同量名。")
                return
            actual=quantity_family(axis["quantity"])
            unit=unit_key(q.get("y_unit") or axis.get("unit")) or ""
            measured=next((role for symbol,role in (("V","电压"),("A","电流"),("Ω","电阻"))
                           if re.fullmatch(r"[pnμmkM]?"+symbol,unit)),None)
            if (actual and family and actual!=family) or (measured and (actual or family) and measured!=(actual or family)):
                yield conflict(snapshot,axis,"PHASE_QUANTITY","y_quantity","响应量与共轴选择冲突",
                               header,q.get("y_quantity"),"请核对同量同单位的两个响应列。")
                return
            family=family or actual
        yield from _labels(snapshot,q,col)


def collect(snapshot,q,x,axes):
    spec=q["phases"]
    idx=snapshot.source["headers"].index(spec["column"])
    tracks={v:[] for v in spec["values"]}
    for line,values in snapshot.records:
        value=values[idx]
        if value not in tracks:
            raise SourceError("PHASE_ORDER","phases.values","当前原件的阶段已改变。")
        tracks[value].append((line,values))
    parts=[]
    for label,axis in zip(q["labels"],axes,strict=True):
        for phase,source in tracks.items():
            points=[row_for(n,cells,x,axis) for n,cells in source]
            lines=[n for n,_ in source]
            edges=[list(pair) for pair in zip(lines,lines[1:])] if q.get("kind")=="linesymbol" else []
            parts.append((x,axis,points,dict(key=dict(sample=label,phase=phase),edges=edges)))
    return concatenate(snapshot,dict(q,labels=spec["labels"]),parts)


def attach(data,chart,raw,traces,request,axes):
    spec=deepcopy(request["phases"])
    spec.update(samples=list(request["labels"]),axes=axes)
    data.update(source_rows=raw,phases=spec)
    data["y"]["unit_source"]=axes[0]["unit_source"]
    chart.update(trace_mode="phased",traces=traces,series=len(traces),order="source_within_trace",
                 y_columns=[axis["column"] for axis in axes],
                 legend=[dict(id=t["id"],label=t["label"],column=t["y"]["column"],header=t["y"]["header"])
                         for t in traces])
