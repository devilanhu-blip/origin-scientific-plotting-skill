"""Pure consistency checks over declared choices and immutable source snapshots.

These checks veto positive contradictions. They neither assign an unknown column
nor estimate new observations. Raw strings are retained in diagnostics.
"""
from decimal import Decimal, InvalidOperation
import re
import unicodedata

from .arrhenius import fit_intervals
from .source import issue


def norm(value):
    if not isinstance(value,str):
        return ""
    return " ".join(unicodedata.normalize("NFKC",value).casefold().split())


def key(value):
    return re.sub(r"[\s_‐‑-]+","",norm(value))


def lookup(snapshot,header):
    if header in snapshot.source["headers"]:
        return snapshot.source["columns"][snapshot.source["headers"].index(header)]


def address(snapshot,col,line=None):
    if not col:
        return snapshot.source.get("sheet") or "source"
    if "excel_column" in col:
        cell = col["excel_column"]+str(line) if line is not None else col["header_cell"]
        return f"{snapshot.source['sheet']}!{cell}"
    return f"row[{line if line is not None else 1}].column[{col['column']}]"


def conflict(snapshot,col,code,field,operation,observed,expected,recovery,lines=()):
    lines=list(lines)
    cells=[address(snapshot,col,n) for n in lines] or [address(snapshot,col)]
    label=col["header"] if col else field
    detail=issue(code,cells[0],f"{operation}与「{label}」不符。读到「{observed}」，需要「{expected}」。{recovery}")
    detail.update(field=field,header=label,operation=operation,observed=observed,expected=expected,
                  recovery=recovery,source_rows=lines,cells=cells)
    return detail


def rows_for(snapshot,col,rows=None):
    i=col["column"]-1
    return [(n,v[i]) for n,v in (snapshot.records if rows is None else rows)]


def affirmative(pattern,text):
    """Ignore exclusions scoped to the phrase being checked."""
    text=norm(text)
    negated=False
    last=0
    for match in pattern.finditer(text):
        before=text[:match.start()].rstrip()
        after=text[match.end():].lstrip()
        joined=negated and text[last:match.start()].strip() in ("、","或","与","及","和","and","or","nor")
        last=match.end()
        negated=False
        if re.search(r"(?:不是|并非|不作|不用|非|不取|不采用|不使用|不含|排除|不涉及|无需|禁止|勿用|拒绝|不按|无关|"
                     r"未使用|未用|未取|未采用|不适用|不适用于|不等于|无须|非指|不代表|"
                     r"\bnot|\bno|\bwithout|\bexclude|\bavoid)(?:按|使用|采用|给定的?| an?| the| use| using)?$",before) or joined:
            negated=True
            continue
        if re.match(r"(?:已排除|不适用|不使用|不采用|未采用|is not used)",after):
            continue
        yield match


ROLE_NAMES={"角色","样品角色","样品类型","样本类型","样品类别","样本角色","样本类别","试样类型","标准角色","用途","类别","类型","试样角色","样品分类","role","samplerole","sampletype","type"}
NONSTANDARD=re.compile(r"(?:非标准(?:样[品本]?|液|点)?|未知(?:样[品本]?|液)?|待测(?:样[品本]?|液)?|质控(?:样[品本]?|液|点)?|"
                       r"空白(?:液|样品?)?|对照(?:组|样)?|干扰(?:样|液)?|qc(?:sample)?|qualitycontrol(?:sample)?|"
                       r"unknown(?:sample)?|nonstandard(?:sample)?|blank|control)(?:[0-9]+)?")


STANDARD=re.compile(r"(?:标准(?:液|样[品本]?|点)?|标样|标准溶液|校准液|std|standard|calibrator)[0-9]*")
NOT_ROLE=re.compile(r"备注|批号|批次|说明|编号|样号|识别号|标识符|备忘|note|comment|batch|^id$|sampleid")


def role_evidence(col,records):
    name=key(col["quantity"])
    if name in ROLE_NAMES:
        return True
    if NOT_ROLE.search(name) or col.get("unit"):
        return False
    if re.search(r"角色|身份|样品属性|标样类别|标准[/、]质控|分类|用途|sampleclass",name):
        return True
    # A standalone QC-like token in auxiliary text is not a role declaration.
    values={key(raw) for _,raw in records if raw.strip()}
    return (any(STANDARD.fullmatch(v) for v in values) and any(NONSTANDARD.fullmatch(v) for v in values)
            and all(STANDARD.fullmatch(v) or NONSTANDARD.fullmatch(v) for v in values))


def standards(snapshot,q):
    explicit=q.get("role_column")
    selected=lookup(snapshot,explicit)
    if selected:
        rows=[(n,r) for n,r in snapshot.records if r[selected["column"]-1]==q.get("standard_value")]
    else:
        rows=snapshot.records if q.get("all_standards") is True else []
    for col in snapshot.source["columns"]:
        entries=rows_for(snapshot,col,rows)
        if col!=selected and not role_evidence(col,entries):
            continue
        conflicts=[(n,v) for n,v in entries if NONSTANDARD.fullmatch(key(v))]
        if conflicts:
            field="standard_value" if selected else "all_standards"
            d=conflict(snapshot,col,"STANDARD_ROLE_CONFLICT",field,"选取标准点",
                       "、".join(dict.fromkeys(v for _,v in conflicts)),"仅标准样",
                       "请按原表角色选择真正的标准值，或更正原始角色后重新核对。",[n for n,_ in conflicts])
            d["included_rows"]=[n for n,_ in rows]
            d["conflicting_roles"]=[dict(source_row=n,role=v) for n,v in conflicts]
            yield d
    if q.get("fit")=="calibration" and rows:
        yield from conditions(snapshot,q.get("fit_reason"),rows,"线性校准",("wavelength","reference","ph"))


NUMBER=r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)"
WAVE=re.compile(rf"(?<![\d.])({NUMBER})\s*(?:nm\b|nm(?=[一-鿿])|纳米)")
TEMP=re.compile(rf"(?<![\d.])({NUMBER})\s*(°\s*c|摄氏度|k(?![a-z])|开尔文)")
PH=re.compile(rf"ph\s*(?:值|恒定)?\s*(?:=|为|:|固定在|保持在|恒定在|约为)?\s*({NUMBER})(?![\d.])")
REF=re.compile(r"试剂空白|溶剂空白|空白(?:液|组|溶液)\s*[-#]?\s*[a-z0-9]+|纯水|去离子水|蒸馏水|水空白|"
               r"reagent blank|solvent blank|deionized water|distilled water|pure water|blank\s*#\s*[a-z0-9]+")
REF_EQ={"reagentblank":"试剂空白","solventblank":"溶剂空白","deionizedwater":"去离子水","distilledwater":"蒸馏水",
        "purewater":"纯水"}
CONDITIONS={
    "wavelength":("波长",WAVE,{"测量波长","检测波长","测定波长","波长","工作波长","λ","wavelength","measurementwavelength","检测波长λ","wavelengthλ"}),
    "temperature":("温度",TEMP,{"温度","测量温度","测定温度","反应温度","实验温度","温度条件","temperature","temp","t"}),
    "ph":("pH",PH,{"ph","ph值","酸碱度","溶液ph","反应ph","体系ph"}),
    "reference":("参比",REF,{"参比","参比液","参比条件","参比溶液","reference","referenceblank","blank"}),
}


def physical_value(raw,kind,unit):
    if kind=="reference":
        m=REF.search(norm(raw))
        if not m:
            return None
        ref=key(m.group())
        return REF_EQ.get(ref,ref)
    try:
        value=Decimal(norm(raw))
    except InvalidOperation:
        return None
    if not value.is_finite():
        return None
    if kind=="temperature":
        if key(unit) in ("°c","degc","摄氏度"):
            return value+Decimal("273.15")
        if key(unit) not in ("k","开尔文"):
            return None
    if kind=="wavelength" and key(unit) not in ("nm","纳米",""):
        return None
    return value


def conditions(snapshot,reason,rows,operation,fields,bindings=None):
    for kind in fields:
        label,pattern,names=CONDITIONS[kind]
        matches=list(affirmative(pattern,reason))
        if kind=="reference" and not re.search(r"参比|空白|reference|blank",norm(reason)):
            continue
        targets={physical_value(m[1] if kind!="reference" else m[0],kind,m[2] if kind=="temperature" else "nm")
                 for m in matches}
        selected=lookup(snapshot,(bindings or {}).get(kind))
        if kind=="reference" and selected and key(selected["quantity"]) in NOT_REFERENCE:
            selected=None
        columns=[c for c in snapshot.source["columns"] if c==selected or key(c["quantity"]) in names]
        field="job.reason" if bindings else "fit_reason"
        if not targets and kind=="wavelength" and not bindings:
            # A single calibration uses comparable responses from its selected standards.
            for col in columns:
                values=rows_for(snapshot,col,rows)
                if len({physical_value(raw,kind,col.get("unit")) for _,raw in values})>1:
                    yield conflict(snapshot,col,"CONDITION_MISMATCH",field,operation,
                                   "、".join(dict.fromkeys(v for _,v in values))[:220],"同一测量波长",
                                   "请按测量条件分别核对标准，不能跨波长共拟合。",[n for n,_ in values])
            continue
        if len(targets)!=1:
            continue
        expected=next(iter(targets))
        shown=" ".join(unicodedata.normalize("NFKC",reason).split())
        token=shown[slice(*matches[0].span())] if len(shown)==len(norm(reason)) else matches[0][0]
        if not columns:
            if kind in ("ph","wavelength","temperature"):
                yield conflict(snapshot,None,"CONDITION_MISSING",field,operation,"缺少"+label+"列",token,
                               "请提供相应条件列或核实并更正方法适用范围。")
            continue
        for col in columns:
            mismatches=[]
            for line,raw in rows_for(snapshot,col,rows):
                value=physical_value(raw,kind,col.get("unit"))
                if value!=expected:
                    mismatches.append((line,raw))
            if mismatches:
                yield conflict(snapshot,col,"CONDITION_MISMATCH",field,operation,
                               "、".join(dict.fromkeys(v for _,v in mismatches))[:220],token,
                               "请逐行核对"+label+"与方法条件，不能自动改写原始读数。",
                               [n for n,_ in mismatches])


SCALE=re.compile(r"(?:\d+(?:\.\d+)?(?:\s*\^?\s*[+−-]?\d+)?\s*[x×*·]?\s*(?:k(?![a-z])|速率常数)"
                 r"|(?:速率常数|(?<![a-z])k)\s*(?:[x×*·/]\s*(?:10|\d{2,})|[（(]\s*[x×*·/]\s*\d+)"
                 r"|(?:[x×*]\s*10\s*\^?\s*[+−-]?\d+)|(?:放大|缩小|倍率|倍数)\s*\d+)")
REACTION={"反应体系","反应种类","反应类型","反应标记","反应组别","reactionsystem","reactiontype","reactionseries"}


def temperature_limits(snapshot,q):
    temperature=lookup(snapshot,q.get("x"))
    if not temperature or not isinstance(q.get("fit_reason"),str):
        return
    limits=list(fit_intervals(q["fit_reason"]))
    if not limits:
        return
    unit=q.get("x_unit") or temperature["unit"]
    readings=[(n,physical_value(v,"temperature",unit)) for n,v in rows_for(snapshot,temperature)]
    if not readings or any(v is None for n,v in readings):
        return
    selected=q.get("temperature_range_k")
    if q.get("all_temperatures") is True:
        low=min(v for n,v in readings)
        high=max(v for n,v in readings)
    elif isinstance(selected,list) and len(selected)==2 and all(type(v) in (int,float) for v in selected):
        low,high=map(lambda v:Decimal(str(v)),selected)
        if not low.is_finite() or not high.is_finite():
            return
    else:
        return
    for minimum,maximum in limits:
        if low<minimum or high>maximum:
            outside=[n for n,v in readings if low<=v<=high and not minimum<=v<=maximum]
            yield conflict(snapshot,temperature,"ARRHENIUS_INTERVAL","fit_reason","Arrhenius 拟合温区",
                           f"{low} 至 {high} K",f"{minimum} 至 {maximum} K",
                           "请按方法复核温区边界。摄氏温度已先加 273.15，不自动改选范围。",outside)


def kinetic(snapshot,q):
    col=lookup(snapshot,q.get("y"))
    if col and SCALE.search(norm(col["header"])):
        yield conflict(snapshot,col,"RATE_SCALE","y","速率对数变换",col["header"],"未缩放的原始 k",
                       "请按方法将倍率还原到原始速率常数并另存，或选择已核实的 k 列。")
    for col in snapshot.source["columns"]:
        if key(col["quantity"]) in REACTION:
            records=rows_for(snapshot,col)
            if not records:
                continue
            first=records[0][1]
            bad=[(n,v) for n,v in records if not v.strip() or v!=first]
            if bad:
                yield conflict(snapshot,col,"REACTION_CONFLICT","same_reaction","Arrhenius 分析",
                               "、".join(dict.fromkeys(v for _,v in bad)),first,
                               "请按同一反应分别整理全表后再计算。",[n for n,_ in bad])
    yield from conditions(snapshot,q.get("fit_reason"),snapshot.records,"Arrhenius 分析",("ph",))
    yield from temperature_limits(snapshot,q)


WRONG_WIDTH=re.compile(
    r"(?<![a-z])x\s*(?:(?:轴|方向|向)(?:的|对称|绝对)*(?:误差|半宽|不确定度)?|误差|半宽|[- ]?(?:axis|direction|errors?|half[- ]?width))"
    r"|横(?:轴|向|坐标)(?:的|对称|绝对)*(?:方向|误差|半宽|不确定度)|水平方向|水平误差|horizontal (?:error|half)"
    r"|(?:上|下)(?:端(?:点|坐标|读数|数值|值)|界值|边界值|界限值|限值)|(?:upper|lower|high|low)[ _-]*(?:end[ _-]?point|value|coordinate)"
    r"|百分之\s*[一二三四五六七八九十百零两\d.]+|满量程(?:的)?(?:百分比|百分数)|未经换算|尚未换算|未换算|%\s*f\.?s\.?")


def widths(snapshot,q):
    entries=q.get("error_columns")
    if isinstance(entries,list):
        items=[(f"error_columns[{i}]",e) for i,e in enumerate(entries) if isinstance(e,dict)]
    elif "error_column" in q:
        items=[("error",dict(header=q["error_column"],source=q.get("error_source"),definition=q.get("error_definition")))]
    else:
        return
    for prefix,item in items:
        col=lookup(snapshot,item.get("header"))
        for name in ("header","source","definition"):
            value=item.get(name)
            if next(affirmative(WRONG_WIDTH,value),None):
                field=("error_"+("column" if name=="header" else name)) if prefix=="error" else prefix+"."+name
                yield conflict(snapshot,col,"ERROR_INTERPRETATION",field,"绘制竖向误差棒",value,"与 Y 同单位的逐点对称绝对半宽",
                               "请明确误差方向、原始量类型，改选独立 Y 半宽列或明确取消误差棒。")
                break


QUANTITIES={
    "质量分数":r"质量分数|质量百分|mass fraction|weight percent|wt\s*%",
    "体积分数":r"体积分数|体积百分|volume fraction|vol\s*%",
    "摩尔分数":r"摩尔分数|物质的量分数|mole fraction",
    "透光率":r"透光率|透射率|透过率|transmittance",
    "吸光度":r"吸光度|absorbance",
    "反射率":r"反射率|reflectance",
    "转化率":r"转化率|conversion",
    "产率":r"产率|收率|yield",
    "湿度":r"相对湿度|humidity",
    "含水率":r"含水率|水分含量|moisture content",
    "吸收率":r"吸收率|absorptance",
}


def identity(value):
    text=norm(value)
    # The labels A/B and 甲/乙 can be aliases; compare only within a shared naming system.
    names=set(re.findall(r"(?:样品|样本|试样|样|通道|电极|探头|组别|溶液|组)\s*([甲乙丙丁])",text))
    names.update(re.findall(r"(?:^|[\s_(（、-])([甲乙丙丁])(?=$|[\s_\[(（、-]|样|路|组|通道|电极|探头|响应|读数|电压|电流|时刻|时间|半宽|误差|信号|仪器|浓度|温度|测量|传感器)",text))
    names.update(re.findall(r"(?:[xyht]|响应|读数|电压|电流|时刻|时间|半宽|误差|信号)\s*[_-]?\s*([甲乙丙丁])(?=$|[\s_([])",text))
    if len(names)==1:
        return "cn",next(iter(names))
    codes=set(re.findall(r"(?:sample|sensor|channel|probe|specimen|electrode|样品|电极|探头|通道|试样|样本|样号|组别|溶液|组)\s*[-_:#]?\s*([a-z]\d*|\d+)(?![a-z0-9])",text))
    codes.update(re.findall(r"^(?:x|y|h|time|response|signal|voltage|width|half[- ]?width|时间|响应|半宽|电压|电流)[ _-]+([a-z]\d*|\d+)(?=$|[\s_([])",text))
    codes.update(re.findall(r"(?:响应|半宽|电压|电流|时间|时刻)([a-z]\d*)(?=$|[\s_([])",text))
    codes.update(re.findall(r"^[xyht]([a-z])(?=$|[\s_([])",text))
    codes.update(re.findall(r"^([a-z]|\d+)(?=$|[ _-]*(?:time|response|voltage|signal|half[- ]?width|width|响应|半宽|时间|时刻|电压|电流|路|电极|通道|探头))",text))
    if len(codes)==1:
        code=next(iter(codes))
        return ("number" if code.isdigit() else "letter"),code
    return None


def opposite(a,b):
    return bool(a and b and a[0]==b[0] and a[1]!=b[1])


def samples(snapshot,q):
    ys=q.get("y")
    cols=ys if isinstance(ys,list) else [ys]
    errors=q.get("error_columns")
    x=q.get("x")
    labels=q.get("labels")
    groups=q.get("group_values")
    if isinstance(groups,list):
        cols=groups
    known={identity(lookup(snapshot,v)["quantity"] if lookup(snapshot,v) else v) for v in cols}
    for i,name in enumerate(cols):
        col=lookup(snapshot,name if not isinstance(groups,list) else q.get("group_by"))
        if not col:
            continue
        parent=identity(name if isinstance(groups,list) else col["quantity"])
        if isinstance(x,list) and i<len(x):
            xc=lookup(snapshot,x[i])
            if xc and opposite(parent,identity(xc["quantity"])):
                yield conflict(snapshot,col,"SAMPLE_AXES",f"y[{i}]","样品坐标配对",name,x[i],
                               "请按样品整体调整 X、Y 和图例，不按行数猜测对应关系。")
        if (isinstance(labels,list) and i<len(labels) and identity(labels[i]) in known
                and opposite(parent,identity(labels[i]))):
            yield conflict(snapshot,col,"SAMPLE_LABEL",f"labels[{i}]","样品图例",labels[i],name,
                           "请把样品、图例和误差作为一组核对，或填写不冲突的自定义别名。")
        if isinstance(errors,list) and i<len(errors) and isinstance(errors[i],dict):
            e=errors[i]
            prefix=f"error_columns[{i}]"
        elif "error_column" in q:
            e=dict(header=q["error_column"],source=q.get("error_source"),definition=q.get("error_definition"))
            prefix="error"
        else:
            continue
        ec=lookup(snapshot,e.get("header"))
        for field in ("header","source","definition"):
            if not ec and (field=="header" or prefix=="error"):
                continue
            value=e.get(field)
            if opposite(parent,identity(ec["quantity"] if field=="header" else value)):
                where=("error_column" if field=="header" else "error_"+field) if prefix=="error" else prefix+"."+field
                d=conflict(snapshot,ec or col,"SAMPLE_WIDTH",where,"样品半宽配对",value,name,
                           "请核对该样品对应的半宽列、来源和定义，不能交换误差父列。")
                d.update(parent_header=name,error_header=ec["header"] if ec else None,field=where)
                yield d
                break
    for role in ("x","y"):
        if not isinstance(q.get(role),list):
            continue
        found=[]
        for name in q[role]:
            col=lookup(snapshot,name)
            if col:
                kinds=[k for k,p in QUANTITIES.items() if re.search(p,norm(col["quantity"]))]
                if len(kinds)==1:
                    found.append((col,kinds[0]))
        claimed=norm(q.get(role+"_quantity"))
        names=[k for k,p in QUANTITIES.items() if re.search(p,claimed)]
        expected=names[0] if len(names)==1 else found[0][1] if found else None
        for col,actual in found:
            if expected!=actual:
                yield conflict(snapshot,col,"QUANTITY_CONFLICT",role+"_quantity","共轴绘图",actual,expected,
                               "不同物理量不能只按相同单位共轴。请改选同量列或分图。")


GROUP_NAMES={"组","样品","样品组","分组","组别","样本","试样","样品名称","样品名","sample","group","samplegroup"}
CYCLE_NAMES={"循环","圈","圈号","循环号","循环编号","第几圈","cycle","cycleid","cycleno","cyclenumber"}


def connections(snapshot,q):
    if q.get("kind") not in ("line","linesymbol") or q.get("connect") is not True:
        return
    group=lookup(snapshot,q.get("group_by"))
    for col in snapshot.source["columns"]:
        role=key(col["quantity"])
        if role in GROUP_NAMES and not group and not isinstance(q.get("y"),list):
            by_row=rows_for(snapshot,col)
            values=[v for _,v in by_row if v.strip()]
            runs=[s for i,s in enumerate(values) if not i or s!=values[i-1]]
            if len(set(values))>=2 and len(set(runs))<len(runs):
                yield conflict(snapshot,col,"INTERLEAVED_SAMPLES","group_by","连续连线","、".join(dict.fromkeys(values))[:140],
                               "同一样品内的相邻观测","请明确按样品分组，或仅画原始散点。",[n for n,_ in by_row])
        if role not in CYCLE_NAMES:
            continue
        tracks={}
        for line,cells in snapshot.records:
            sample=cells[group["column"]-1] if group else None
            tracks.setdefault(sample,[]).append((line,cells[col["column"]-1]))
        for label,records in tracks.items():
            if len(set(v for _,v in records))<2:
                continue
            boundaries=[(a,b) for a,b in zip(records,records[1:]) if a[1]!=b[1]]
            if not group:
                ends={s.get("end") for s in q.get("segments",[]) if isinstance(s,dict) and isinstance(s.get("end"),int)} if isinstance(q.get("segments"),list) else set()
                boundaries=[(a,b) for a,b in boundaries if a[0] not in ends]
            if boundaries:
                a,b=boundaries[0]
                yield conflict(snapshot,col,"CYCLE_BREAK","connect_reason","按样品连线",
                               f"{label or ''} {a[1]} → {b[1]}","独立循环间断开",
                               "请分圈作图或选择散点。不会按时间回退推断圈界。",[a[0],b[0]])


SPECIES=re.compile(r"(?<![a-z])(?:cu|zn|co|mn|ni|al|cr|cd|pb|hg|ag|au|pt|pd|sn|edta|dtpa)(?![a-z])"
                   r"|(?:亚铁|二价铁|铁二价|ferrous|(?:铁|(?<![a-z])(?:fe|iron))\s*"
                   r"(?:\(\s*(?:ii|2\s*\+?)\s*\)|2\s*\+|\+\s*2|\+\+))"
                   r"|乙二胺四乙酸|邻[菲苯]罗啉|菲啰啉|硫氰酸(?:根|钾|铵|盐)|铜离子|锌离子|铜盐|铜溶液|铜储液|硫酸铜|铜浓度|铜体积|铜体系|copper|zinc")
NOT_REFERENCE={"批次","批次号","批次编号","批号","批次代码","批次名称","样号","编号","组别","日期","温度","波长",
               "batch","batchid","batchnumber","batchno","lot","lotid","sample","sampleid","id","group"}


IRON=r"(?:fe(?:3\+|\(iii\))?|三价铁|铁离子|铁(?!试剂))"
TIRON=r"(?:钛铁试剂|tiron)"
LINK=r"\s*(?:列|组|溶液|储液)?\s*(?:为|是|指|代表|表示|对应|即|使用|选用|指定为|=|:|→|->|\bis\b|\bas\b|stands for|maps to)\s*"


def aliases(cols,role):
    names=set()
    for field,col in cols.items():
        if field.startswith(role+"_"):
            name=norm(col["quantity"])
            names.add(name)
            code=re.sub(r"(?:溶液|储液|原液|stock|体积|浓度|volume|concentration|[\s_-])","",name)
            if code:
                names.add(code)
    names.update(("金属","金属列","metal") if role=="metal" else ("配体","配体列","ligand"))
    return "(?<![a-z0-9])(?:"+"|".join(re.escape(name) for name in sorted(names,key=len,reverse=True))+")(?![a-z0-9])"


def species_mapping(columns,job):
    metal,ligand=aliases(columns,"metal"),aliases(columns,"ligand")
    def linked(label,target,text):
        return bool(re.search(label+LINK+target+"(?![a-z])",text)
                    or re.search(r"(?<![a-z])"+target+LINK+label,text))
    evidence=norm(job.get("species_basis"))+"。"+norm(job.get("reason"))
    if linked(metal,TIRON,evidence) or linked(ligand,IRON,evidence):
        return "conflict"
    if linked(metal,IRON,evidence) and linked(ligand,TIRON,evidence):
        return "bound"
    named=any(re.search(r"(?<![a-z])(?:fe|iron|tiron)(?![a-z])|钛铁试剂|铁离子|铁(?:体积|浓度|储液|溶液)",
                        norm(col["quantity"])) for col in columns.values())
    return "named" if named else "unresolved"


def job_checks(snapshot,job,recipe):
    reason=job.get("reason")
    mapping=job.get("recipe")
    if recipe and isinstance(mapping,dict):
        columns={}
        incompatible=False
        for field in ("metal_volume","metal_concentration","ligand_volume","ligand_concentration"):
            col=lookup(recipe,mapping.get(field))
            if col:
                columns[field]=col
            if col and next(affirmative(SPECIES,col["quantity"]),None):
                incompatible=True
                yield conflict(recipe,col,"JOB_SPECIES","job.recipe."+field,"Fe³⁺–钛铁试剂专项",
                               col["header"],"本专项核实的 Fe³⁺ 与钛铁试剂",
                               "请核对物种并改选相应列，其他反应体系请走专案。")
        if len(columns)==4 and not incompatible:
            state=species_mapping(columns,job)
            if state in ("unresolved","conflict"):
                problem=conflict(recipe,columns["metal_volume"],
                                 "JOB_SPECIES_REQUIRED" if state=="unresolved" else "JOB_SPECIES",
                                 "job.species_basis","Fe³⁺–钛铁试剂专项",
                                 "、".join(c["header"] for c in columns.values()),"金属与配体的实际对应",
                                 "请核对原始材料并明确说明各列实际物种，不能只填“已确认”。")
                problem["cells"]=[address(recipe,c) for c in columns.values()]
                yield problem
    for field in ("reason","species_basis"):
        if next(affirmative(SPECIES,job.get(field)),None):
            yield conflict(snapshot,None,"JOB_SPECIES","job."+field,"Fe³⁺–钛铁试剂专项",
                           job[field],"本专项核实的 Fe³⁺ 与钛铁试剂","请核对物种或改走相应专案。")
    if job.get("baseline")!="endpoints":
        return
    reading=job.get("reading")
    if not isinstance(reading,dict):
        return
    ref=lookup(snapshot,reading.get("reference"))
    if ref and key(ref["quantity"]) in NOT_REFERENCE:
        yield conflict(snapshot,ref,"REFERENCE_COLUMN","job.reading.reference","端点校正",
                       ref["header"],"实际的参比条件列","请选择真实参比列，不得按批次或样号代替。")
    yield from conditions(snapshot,reason,snapshot.records,"端点校正",("wavelength","reference","temperature"),reading)


def check_selection(snapshot,request,recipe=None):
    """Return additional scientific contradictions; structural validation still belongs to prepare()."""
    from .binding_checks import current_checks
    current=list(current_checks(snapshot,request))
    return current or _published_checks(snapshot,request,recipe)


def _published_checks(snapshot,request,recipe=None):
    """P18 rules for proving a sealed historical result, never for issuing permission."""
    from .scientific_scope import scope_checks
    if "phases" in request:
        from .phases import check
        problems=list(check(snapshot,request))
        if problems:
            return problems
    existing=_original_checks(snapshot,request,recipe)
    if existing and not all(d["code"]=="PARTITION_MIXED" for d in existing):
        return existing
    extra=list(scope_checks(snapshot,request,recipe))
    if existing:
        for old in existing:
            for item in extra:
                if item.get("header")==old.get("header") and item["code"]=="TRACE_CONDITION":
                    old.update(item,code=old["code"])
        return existing
    return extra


def _original_checks(snapshot,request,recipe=None):
    """P15 checks also used to verify the identity of a read-only archive."""
    if isinstance(request.get("partition"),dict):
        from .partitions import conditions
        return list(conditions(snapshot,request))
    if isinstance(request.get("job"),dict):
        return list(job_checks(snapshot,request["job"],recipe))
    result=[]
    if request.get("standards_only") or request.get("fit")=="calibration":
        result.extend(standards(snapshot,request))
    if request.get("fit")=="arrhenius":
        result.extend(kinetic(snapshot,request))
    result.extend(widths(snapshot,request))
    result.extend(samples(snapshot,request))
    if "phases" not in request:
        result.extend(connections(snapshot,request))
    return result
