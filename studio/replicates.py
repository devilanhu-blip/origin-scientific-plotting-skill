"""Explicit independent experimental units. No imputation, weighting or automatic pooling."""
from copy import deepcopy
from decimal import Decimal, DecimalException, InvalidOperation, localcontext
import math
import re

from .partitions import role_of
from .scientific_checks import CONDITIONS, affirmative, address, key, norm, physical_value
from .source import SourceError, issue, read_number, MISSING_VALUE, describe, unit_key
from .traces import unknown_group

TOP={"data_kind","x","y","x_unit","y_unit","labels","y_quantity","replicates","kind","connect",
     "sheet","cell_range","expected_sha256","expected_range_sha256",
     "preset","style_order","style_ref","style_overrides","formats","page"}
FIELDS=("layout","mode","level_column","unit_column","independent","reason")
TYPES={"mean_sd":"sample_sd","mean_sem":"mean_sem"}
TECHNICAL=re.compile(
    r"技术(?:性)?(?:重复|复测|平行)|重复进样|重复读数|重复读取|反复读数|仪器复测|多次(?:读数|进样|测量)"
    r"|同(?:一|份|一个|一份|一样|一样品|一批)?(?:样品|试样|溶液|样本|样液|制备物)(?:的|上|进行)?(?:重复|反复|多次|复测)"
    r"|technical (?:replicates?|repeats?|measurements?)|repeated (?:injections?|readings?)"
    r"|同(?:一|1)(?:瓶|管|份|个|支|一份)?(?:样品|试样|溶液|样本|样液|试液|试管|制备物|反应液)"
    r".{0,10}?(?:重复|复测|连续|反复|多次|分装|[二两三四五六七八九十2-9]次)"
    r"|(?:same|single) (?:sample|preparation|specimen|aliquot|solution|vial|tube)\b")
INCOMPATIBLE=re.compile(
    r"总体(?:方差|标准差)|加权|权重|插值|平滑|删点|剔除|补零|置信(?:区间|限)|仪器半宽"
    r"|\b(?:weighted|weights?|imputation|population (?:variance|sd|standard deviation)|confidence interval)\b")
DENIAL=re.compile(
    r"并非独立|非独立|不(?:是|能视为|算|具备|满足|属于)?独立|不能(?:认为|确认).*独立|未(?:确认|证实|核实).*独立"
    r"|独立(?:性)?(?:未|未知|不明|待|无法)|(?:无法|不能|未能)(?:判定|保证|证明|确定|核实|确认).*独立"
    r"|\b(?:not|non|no|without)[ -]+(?:an? )?independen"
    r"|(?:并非|不是|不能当作|不可当作|不能作为|无法视作|不能当成|尚未确认|不确定|没有)(?:相互|彼此|互相)?独立"
    r"|(?:是否)?独立(?:性)?(?:尚未|尚待|尚不|仍未|有待|存疑|无法确定)|是否独立.{0,12}(?:待核|不详|不确定)"
    r"|independence (?:is )?(?:uncertain|unverified|not|unknown|pending|unconfirmed)"
    r"|\b(?:no|without|not) (?:separate|separately|independently) (?:prepar|sampl)"
    r"|\bindependen\w*\b[^,;.!?]{0,45}\b(?:not|never) (?:yet )?(?:been )?(?:established|verified|confirmed|demonstrated|proven|assessed)\b")
SD=r"(?:样本)?标准差|(?<![a-z])sd(?![a-z])|(?:sample )?standard deviation"
SEM=r"(?:均值|平均值)?标准误(?:差)?|(?<![a-z])sem(?![a-z])|standard error(?: of the mean)?"
SEM_FORMULA=re.compile(rf"(?:{SD})\s*(?:/|÷|除以|divided by)\s*(?:√|根号|sqrt|(?:the )?square root of)\s*\(?\s*n\s*\)?")
OUTPUT=re.compile(r"(?:误差(?:棒|条)?|半宽|标示|标注|表示|报告|绘制|图示|展示|画出|显示|采用|使用|要求|指定|只用|仅用|取|±|[+]\s*/\s*-"
                  r"|\b(?:show|report|plot|display|draw|use|error bars?|represent|indicate)\b)")
EXCLUSION=re.compile(r"(?:没有|未|不|并未|无需|严禁)(?:进行|开展|包括|做|属于|作|采用|使用|考虑|基于|要|是)?$"
                     r"|\b(?:no|not|without|never|exclude|excluding|rather than|instead of)(?: an?| the| using| use)?$")
NOT_RAW=re.compile(r"平均值|均值|汇总|标准差|标准误|误差棒|半宽|上端点|下端点|置信区间|(?<![a-z])(?:mean|average|sem|sd|stddev)(?![a-z])")
DECLARATIONS={"重复类型","重复性质","重复方式","制备方式","取样方式","独立性","replicatetype","repeattype","independence"}
NOTES={"备注","说明","注释","附注","测量说明","实验备注","记录说明","note","notes","remark","remarks","comment","comments"}
QUANTITIES={
    "temperature":(CONDITIONS["temperature"][2]-{"t"})|{"设定温度","槽温","恒温槽温度",
                    "measurementtemperature","bathtemperature","reactiontemperature"},
    "wavelength":CONDITIONS["wavelength"][2]|{"入射波长","吸收波长","激发波长","发射波长","detectionwavelength"},
    "ph":CONDITIONS["ph"][2]|{"测量ph","测定ph","实验ph","缓冲液ph"},
}
LEVEL_ID={"水平","水平id","水平号","水平编号","水平标识","条件id","条件编号","level","levelid","levelnumber","conditionid"}
UNIT_ID={"重复单位id","重复单位编号","重复单位","重复编号","独立编号","独立单位编号","独立单位id","重复号",
         "重复id","实验单位id","replicateid","replicateunitid","replicatenumber","experimentalunitid","unitid"}


def _physical_kind(col):
    name=key(col["quantity"])
    if name=="t" and key(col.get("unit")) in ("k","°c","摄氏度","开尔文"):
        return "temperature"
    return next((k for k,names in QUANTITIES.items() if name in names),None)


def _fixed_value(reason,kind):
    """Only enforce a single explicit fixed condition, not a range or a measured axis."""
    tokens=set()
    for clause in re.split(r"[,;。!?\n]",norm(reason)):
        if not re.search(r"(?<!不)(?:固定|恒定)|\b(?:constant|fixed)\b",clause):
            continue
        for m in affirmative(CONDITIONS[kind][1],clause):
            tokens.add(physical_value(m[1],kind,m[2] if kind=="temperature" else "nm"))
    return tokens.pop() if len(tokens)==1 else None


def _equivalent_value(left,right):
    # Numeric equivalence is for physical conditions, never for sample or level IDs.
    try:
        a,b=Decimal(left.strip()),Decimal(right.strip())
        return a.is_finite() and b.is_finite() and a==b
    except InvalidOperation:
        return False


def _text(value):
    return type(value) is str and len(value)<=500 and not unknown_group(value)


def _asserted(pattern,text):
    for match in affirmative(pattern,text):
        before=text[:match.start()].rstrip()
        if pattern is INCOMPATIBLE and re.match(r"置信|confidence",match[0]) and re.search(
                r"(?:不|未|无需|不再|不得|禁止|拒绝)(?:作|作为|给出?|提供|报告|计算|估算|绘制|展示|求|使用|将\s*(?:sem|sd|标准误|标准差)\s*(?:当作|作为|视为))"
                r"\s*(?:\d+(?:\.\d+)?\s*%\s*(?:的)?)?$"
                r"|\b(?:no|not|without|never|do not)(?: (?:report|calculate|give|use|compute|provide|plot|a|the|as))*\s*(?:\d+(?:\.\d+)?\s*%)?$",before):
            continue
        if EXCLUSION.search(before):
            continue
        if re.search(r"\b(?:not|no|without) repeated (?:readings|injections) (?:of|from)(?: the)?$",before):
            continue
        yield match


def _opposite_error(text,mode):
    # An intermediate SD in the SEM formula does not select SD error bars.
    other=SEM if mode=="mean_sd" else SD
    for clause in re.split(r"[,;。!?\n]",text):
        clause=SEM_FORMULA.sub("均值标准误",clause)
        if OUTPUT.search(clause) and next(_asserted(re.compile(other),clause),None):
            return True
        if re.search(rf"(?:禁止(?:使用)?|不采用|不用|不得使用|不要使用|do not use |never use )\s*(?:{SD if mode=='mean_sd' else SEM})",clause):
            return True
    return False


def reason_error(value,mode):
    if not _text(value):
        return "请说明每个重复来自哪个独立取样或制备单位。"
    text=norm(value)
    if DENIAL.search(text) or next(_asserted(TECHNICAL,text),None):
        return "技术复测或未证实独立的观测不能用作独立重复，请另选原始点和计数。"
    if next(_asserted(INCOMPATIBLE,text),None):
        return "当前仅按原观测计算无权均值和样本 SD 或均值 SEM，不能代替其他统计方法。"
    if not re.search(r"独立|各自(?:配制|制备|取样)|分别(?:配制|制备|取样)|\bindependen(?:t|tly|ce)\b|separate(?:ly)? (?:prepar|sampl)",text):
        return "请明确说明独立实验单位和制备或取样依据。"
    if not re.search(r"制备|配制|取样|采样|样品|样本|试样|试件|单位|测定|实验|生物|反应|批次|培养|平行|"
                     r"\b(?:prepar\w*|sampl\w*|unit\w*|replicates?|specimens?|experiment\w*|trials?|cultures?|biological)\b",text):
        return "仅声明独立不足以核实重复，请补充实验单位的实际依据。"
    if _opposite_error(text,mode):
        return "说明要求的离散量与所选统计量不同。"
    return None


def options(request):
    if "replicates" not in request:
        return
    spec=request["replicates"]
    if type(spec) is not dict or set(spec)-set(FIELDS):
        yield issue("REPLICATE_FIELDS","replicates","重复测量只接受明确的布局、口径、编号及依据。")
        return
    if (set(request)-TOP or isinstance(request.get("x"),list) or request.get("kind","scatter")!="scatter"
            or request.get("connect",False) is not False):
        yield issue("REPLICATE_SCOPE","replicates","本次仅支持一个 X 的散点，不与拟合、分段、手填半宽或其他分组混用。")
    for field in ("mode","layout"):
        if field not in spec:
            yield issue("REPLICATE_REQUIRED","replicates."+field,"请明确指定原表布局或统计方式。")
    mode=spec.get("mode")
    layout=spec.get("layout")
    if "mode" in spec and mode not in ("raw","mean_sd","mean_sem"):
        yield issue("REPLICATE_MODE","replicates.mode","请选择原始点与计数、均值与样本 SD 或均值与 SEM。")
    elif mode=="raw":
        if "independent" in spec or "reason" in spec:
            yield issue("REPLICATE_RAW","replicates","仅看原始点和计数时，请移除汇总确认及依据。")
    elif mode is not None:
        for field in ("independent","reason"):
            if field not in spec:
                yield issue("REPLICATE_REQUIRED","replicates."+field,"统计汇总需要明确确认重复独立，并提供实验依据。")
        if "independent" in spec and spec["independent"] is not True:
            yield issue("REPLICATE_INDEPENDENCE","replicates.independent","未经明确独立性确认不能汇总。")
        if "reason" in spec and (problem:=reason_error(spec["reason"],mode)):
            yield issue("REPLICATE_REASON","replicates.reason",problem)
    ys=request.get("y")
    if layout=="wide":
        if {"unit_column","level_column"}&spec.keys():
            yield issue("REPLICATE_LAYOUT","replicates","宽表按原行划分水平，不能混入长表编号。")
        if "y" in request and (not isinstance(ys,list) or not 2<=len(ys)<=3
                or not all(_text(v) for v in ys) or len(set(ys))!=len(ys)):
            yield issue("REPLICATE_COLUMNS","y","宽表请按所需顺序指定 2 或 3 个不同的原始重复读数列。")
        if "labels" in request:
            labels=request["labels"]
            if (not isinstance(labels,list) or not isinstance(ys,list) or len(labels)!=len(ys)
                    or not all(_text(label) for label in labels) or len(set(labels))!=len(labels)):
                yield issue("REPLICATE_LABELS","labels","请为每个原始重复列提供不同且完整的标识。")
    elif layout=="long":
        if isinstance(ys,list) or "labels" in request:
            yield issue("REPLICATE_COLUMNS","y","长表按指定编号识别重复，仅选择一个 Y。")
        for field in ("level_column","unit_column"):
            if field not in spec:
                yield issue("REPLICATE_REQUIRED","replicates."+field,"请分别选择水平原文列和重复单位编号原文列。")
            elif not _text(spec[field]):
                yield issue("REPLICATE_ID","replicates."+field,"编号列必须明确。")
        if "unit_column" in spec and spec["unit_column"]==spec.get("level_column"):
            yield issue("REPLICATE_ALIAS","replicates","水平和独立单位须各自来自不同列。")
    elif "layout" in spec:
        yield issue("REPLICATE_LAYOUT","replicates.layout","请明确选择 wide 宽表或 long 长表。")


def axes(snapshot,request,diagnostics,select_axis,valid_label):
    source=snapshot.source
    spec=request["replicates"]
    x=select_axis(source,request,"x",diagnostics)
    selected=[]
    names=request.get("y")
    quantity=request.get("y_quantity")
    if (spec["layout"]=="wide" or "y_quantity" in request) and not valid_label(quantity):
        diagnostics.append(issue("Y_QUANTITY_REQUIRED","y_quantity","请注明重复测量的共同响应量名。"))
    elif quantity and describe(quantity,0).get("header_units"):
        diagnostics.append(issue("Y_QUANTITY_UNIT","y_quantity","请将量名与单位分开填写。"))
    for name in (names if isinstance(names,list) else [names]):
        axis=select_axis(source,dict(request,y=name),"y",diagnostics)
        if not axis:
            continue
        if name==request.get("x"):
            diagnostics.append(issue("REPLICATE_ALIAS","y","响应与 X 不能复用同一列。"))
        if selected and unit_key(axis["unit"])!=unit_key(selected[0]["unit"]):
            diagnostics.append(issue("UNIT_MISMATCH",f"y_unit column[{axis['column']}] {name}",
                                     "所有重复原始读数须有相同单位与量级。"))
        if NOT_RAW.search(norm(axis["quantity"])):
            diagnostics.append(issue("REPLICATE_INPUT",f"y column[{axis['column']}] {name}",
                                     "请提供逐份原始读数，不要把均值、统计量或半宽当作重复。"))
        if spec["mode"]!="raw" and next(_asserted(TECHNICAL,norm(name)),None):
            diagnostics.append(issue("REPLICATE_TECHNICAL",f"y column[{axis['column']}] {name}",
                                     "技术复测不能按独立重复汇总。"))
        selected.append(axis)
    if spec["layout"]=="long":
        for field in ("unit_column","level_column"):
            title=spec[field]
            if title not in source["headers"] or title in (request.get("x"),request.get("y")):
                diagnostics.append(issue("REPLICATE_ALIAS","replicates."+field,"请使用原表中与坐标不同的编号列。"))
                continue
            col=source["columns"][source["headers"].index(title)]
            if field=="unit_column" and _physical_kind(col):
                diagnostics.append(issue("REPLICATE_ROLE","replicates.unit_column",
                                         f"「{title}」是测量条件，不能作为重复单位编号。请核对原表中的独立单位 ID。"))
            elif key(col["quantity"]) in (LEVEL_ID if field=="unit_column" else UNIT_ID):
                diagnostics.append(issue("REPLICATE_ROLE","replicates."+field,
                                         f"表头「{title}」与所选角色矛盾。请分别选择水平和重复单位编号。"))
            if spec["mode"]!="raw" and field=="unit_column":
                if role_of(col) in ("cycle","batch","condition","sample") or next(_asserted(TECHNICAL,norm(title)),None):
                    diagnostics.append(issue("REPLICATE_ALIAS","replicates.unit_column",
                                             "不能将技术复测、样品组、条件、批次或循环编号当作独立单位。请核对独立制备单位。"))
    if diagnostics:
        return None,None,[]
    first=selected[0]
    y=dict(quantity=quantity.strip() if quantity else first["quantity"],unit=first["unit"],
           quantity_source="request" if quantity else "header",unit_source=first["unit_source"])
    return x,y,selected


def _float(number,location):
    value=float(number)
    if not math.isfinite(value) or (value==0 and number!=0) or value==MISSING_VALUE:
        raise SourceError("REPLICATE_PRECISION",location,"汇总量超出可表达范围，请复核原始量级。")
    return value


def _summarize(level,mode):
    n=level["n"]
    where=f"row[{level['source_rows'][0]}]"
    if not 2<=n<=12:
        raise SourceError("REPLICATE_N",where,f"水平「{level['level']}」有 {n} 个观测，汇总要求 2–12 个独立单位。")
    values=[Decimal(o["y_text"].strip()) for o in level["observations"]]
    with localcontext() as ctx:
        ctx.prec=80
        mean=sum(values)/n
        sd=(sum((v-mean)**2 for v in values)/(n-1)).sqrt()
        sem=sd/Decimal(n).sqrt()
        width=sd if mode=="mean_sd" else sem
        level.update(mean=_float(mean,where),sd=_float(sd,where),sem=_float(sem,where))
        h,lower,upper=(_float(v,where) for v in (width,mean-width,mean+width))
    if h>0 and not lower<level["mean"]<upper:
        raise SourceError("REPLICATE_PRECISION",where,"双精度下某端与均值无法区分，请复核原始量级。")
    return dict(level=level["level"],n=n,df=n-1,source_rows=list(level["source_rows"]),
                source_row=level["source_rows"][0],x=level["x"],x_text=level["x_text"],
                y=level["mean"],y_text=str(level["mean"]),h=h,h_text=str(h),
                lower=lower,lower_text=str(lower),upper=upper,upper_text=str(upper))


def calculate(snapshot,request,x,y,axes):
    source=snapshot.source
    spec=deepcopy(request["replicates"])
    long=spec["layout"]=="long"
    raw=spec["mode"]=="raw"
    labels=request.get("labels",[a["header"] for a in axes])
    if "labels" in request:
        spec["labels"]=list(labels)
    controls=[]
    if long:
        level_index=source["headers"].index(spec["level_column"])
        unit_index=source["headers"].index(spec["unit_column"])
    if not raw:
        measured={x["column"],*(axis["column"] for axis in axes)}
        for idx,col in enumerate(source["columns"]):
            quantity=key(col["quantity"])
            if quantity in DECLARATIONS or quantity in NOTES:
                for line,values in snapshot.records:
                    value=norm(values[idx])
                    if DENIAL.search(value) or next(_asserted(TECHNICAL,value),None):
                        raise SourceError("REPLICATE_TECHNICAL",address(snapshot,col,line),
                                          "表内声明不支持按独立单位汇总。请另选原始点和计数。")
            physical=_physical_kind(col) if idx+1 not in measured else None
            if physical or (long and idx not in (level_index,unit_index) and role_of(col)):
                expected=_fixed_value(spec["reason"],physical) if physical else None
                controls.append((idx,col,physical,expected))
    levels,seen,display={},set(),[]
    for line,cells in snapshot.records:
        token=cells[x["column"]-1]
        xv=read_number(token,line,x)
        name=cells[level_index] if long else f"row:{line}"
        if long and not _text(name):
            raise SourceError("REPLICATE_LEVEL",address(snapshot,source["columns"][level_index],line),"水平 ID 为空或未明确。")
        level=levels.setdefault(name,dict(level=name,n=0,df=0,x=xv,x_text=token,source_rows=[],
                                           observations=[],mean=None,sd=None,sem=None))
        if level["x"]!=xv:
            raise SourceError("REPLICATE_X",address(snapshot,x,line),
                              f"相同水平 ID「{name}」的 X 与原行 {level['source_rows'][0]} 不同。")
        for idx,col,physical,expected in controls:
            header=col["header"]
            value=cells[idx]
            if expected is not None and physical_value(value,physical,col.get("unit"))!=expected:
                raise SourceError("REPLICATE_CONDITION",address(snapshot,col,line),
                                  f"「{header}」读到「{value}」，与明确声明的固定条件不一致。请核实测量条件及依据。")
            if not long:
                continue
            prior=level.setdefault("conditions",{}).setdefault(header,value)
            if not _text(value) or (prior!=value and not (physical and _equivalent_value(prior,value))):
                raise SourceError("REPLICATE_MIXED",address(snapshot,source["columns"][idx],line)+" "+header,
                                  f"水平「{name}」的「{header}」与原行 {level['source_rows'][0] if level['source_rows'] else line} "
                                  f"不一致或未明确（{prior}、{value}）。请核实或分水平。")
        level["source_rows"].append(line)
        for i,axis in enumerate(axes):
            uid=cells[unit_index] if long else labels[i]
            if long:
                if not _text(uid) or (name,uid) in seen:
                    raise SourceError("REPLICATE_ID",address(snapshot,source["columns"][unit_index],line),
                                      f"水平「{name}」内独立单位 ID 缺失或重复。")
                seen.add((name,uid))
            text=cells[axis["column"]-1]
            value=read_number(text,line,axis)
            obs=dict(source_row=line,column=axis["column"],y=value,y_text=text,unit_id=uid)
            if "excel_column" in axis:
                obs["cell"]=axis["excel_column"]+str(line)
                obs["x_cell"]=x["excel_column"]+str(line)
            level["observations"].append(obs)
            level["n"]+=1
            level["df"]=level["n"]-1
            if raw:
                display.append(dict(**obs,x=xv,x_text=token,level=name,source_rows=[line]))
    entries=list(levels.values())
    if raw:
        for row in display:
            level=levels[row["level"]]
            row.update(n=level["n"],df=level["df"])
    else:
        try:
            display=[_summarize(level,spec["mode"]) for level in entries]
        except DecimalException as exc:
            raise SourceError("REPLICATE_NUMERIC","replicates","请核对汇总值和范围。") from exc
    source_rows=[dict(source_row=n,cells=list(cells)) for n,cells in snapshot.records]
    spec.update(axes=axes,levels=entries,max_n=max(e["n"] for e in entries))
    return spec,display,source_rows


def attach(data,chart,spec,raw):
    mode=spec["mode"]
    data.update(replicates=spec,source_rows=raw,transformations=["replicate_count"] if mode=="raw"
                else ["replicate_count","mean",TYPES[mode]])
    chart.update(replicate_mode=mode,y_columns=[a["column"] for a in spec["axes"]],series=1)
    if mode!="raw":
        kind=TYPES[mode]
        data["error"]=dict(kind=kind,quantity="样本标准差" if mode=="mean_sd" else "均值标准误",
                           unit=data["y"]["unit"],definition="样本 SD（分母 n−1）" if mode=="mean_sd" else "样本 SD / √n",
                           source="按当前水平的独立原始观测计算")
        lines=[r["source_row"] for r in data["rows"]]
        data["error_bindings"]=[dict(id="e1",parent_id="y1",parent_plot=1,error_plot=2,kind=kind,
                                     first=1,last=len(lines),source_rows=lines,start=lines[0],end=lines[-1])]
        chart["error_kind"]=kind


def original(spec):
    return {k:deepcopy(spec[k]) for k in FIELDS if k in spec}
