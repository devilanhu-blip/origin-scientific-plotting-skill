"""Two-sheet continuous-variation analysis. No synthesis or inference of sample identities."""
from copy import deepcopy
from decimal import Decimal, localcontext
import math
import re
import unicodedata

from .calibration import unresolved_role
from . import optical
from .source import SourceError, issue, read_number
from .scientific_checks import check_selection
from .xlsx_loader import inspect_xlsx

READING = ("group","sample","absorbance")
CONDITIONS = ("wavelength","reference")
RECIPE = ("group","sample","metal_volume","ligand_volume","metal_concentration",
          "ligand_concentration","final_volume")
FIELDS = ("reading","recipe","recipe_sheet","recipe_range","groups","fraction","baseline")
OPTIONAL = ("reason","confirm_baseline","expected_recipe_sha256","species_basis")
TOP = {"data_kind","labels","job","kind","connect","preset","formats","page","style_ref","style_overrides","style_order",
       "sheet","cell_range","expected_sha256","expected_range_sha256","optical"}
TOL = Decimal("1e-9")
VOLUME = {"mL":Decimal("0.001")}
CONCENTRATION = {"mol/L":Decimal(1),"mmol/L":Decimal("0.001"),"mM":Decimal("0.001")}
NO_CORRECTION = re.compile(
    r"(?:禁止|拒绝|请勿|未获授权|未授权|无需|不能|不可|不得|不应|不许|不要|不允许|不同意|不支持|不授权|不)"
    r"(?:再|做|作|用|采用|使用|进行|计算|应用|实施|提供|允许)*(?:任何|该|此次)?"
    r"(?:(?:两|双|纯组分)?端点(?:基线|法)?|基线|线性基线|扣除基线|校正|修正|扣基线)"
    r"|(?:基线|端点|校正)(?:法|校正)?(?:未获授权|未经授权|未授权|不允许|不适用|不可用|被禁止)"
    r"|(?:只|仅)(?:需|需要|作|做|保留|显示|画|绘制|看)?(?:原始图|原图|原始吸光度|原始a)"
    r"|(?:波长|参比|空白)(?:条件)?(?:不一致|不同|不明|不详|未确认|不相同|缺失|未经核实)"
    r"|(?:没有|缺少|缺失|无)(?:可用的?|明确的?|有效的?)?(?:纯组分|纯金属|纯配体|两个)?(?:端点|参比|波长)"
    r"|(?:无依据|未提供依据|依据不明)"
    r"|\b(?:no|not|never|without|skip|forbid|disable|avoid|refuse)(?: (?:apply|use|perform|do|allow|authorize|any|the))* "
    r"(?:(?:end[- ]?point|baseline|linear) )*(?:correction|correct|subtract (?:the )?baseline|baseline subtraction)\b"
    r"|\b(?:correction|baseline|endpoints?) (?:is |are )?(?:not (?:authorized|allowed|available|supported)|forbidden|missing|unavailable)\b"
    r"|\b(?:wavelengths?|references?|blanks?) (?:are |is )?(?:differ|different|inconsistent|unknown|missing)\b"
    r"|\b(?:raw (?:absorbance|data|plot) only|only (?:use |plot )?raw)\b"
)
WRONG_METHOD = re.compile(
    r"不同(?:的)?(?:波长|参比|空白)|(?:共用|混用|共享)(?:同一|相同|的|两组|不同组|另一组|各组|两个|一套|一组)*(?:端点|基线)"
    r"|跨组(?:使用|共用|计算|混用)?(?:端点|基线|校正)|体积(?:比|分数)|按样号(?:作图|计算)"
    r"|\b(?:different (?:wavelengths?|references?|blanks?)|(?:share|shared|pooled|common) (?:the )?(?:endpoints?|baseline)"
    r"|same (?:endpoints?|baseline) for (?:all|both) groups|volume (?:ratio|fraction))\b"
)
PROHIBITION = re.compile(
    r"(?:不|不要|不应|不可|不能|不得|禁止|避免|拒绝|无需|未|并非|不是)(?:再|使用|用|采用|按|混用|将|以)*$"
    r"|\b(?:not|without|no|never|avoid|reject)(?: (?:use|using|the|a|an|share|apply))*\s*$"
)


def reason_issue(value,*,converted=False):
    if unknown(value) or not any(c.isalpha() for c in value):
        return True
    normalized=" ".join(unicodedata.normalize("NFKC",value).casefold().split())
    if normalized.strip(" 。.!?,;") in {"true","false","yes","no","是","否","同意","确认","已确认","无依据"}:
        return True
    for clause in re.split(r"[,;。!?\n]",normalized):
        clause=re.sub(r"(?<=[\u3400-\u9fff]) +| +(?=[\u3400-\u9fff])","",clause.strip())
        if NO_CORRECTION.search(clause):
            return True
        for match in WRONG_METHOD.finditer(clause):
            if converted and match[0].startswith(("共用","混用","共享")) and clause[:match.start()].endswith("不允许"):
                continue
            if not PROHIBITION.search(clause[:match.start()]):
                return True
    return False


METAL = r"(?:金属(?:离子)?|(?<![a-z])(?:metal|iron|fe)(?![a-z]))"
# An isolated element label can contradict a role. A character inside the
# name of a reagent (e.g. 钛铁试剂) is not an element declaration.
IRON_LABEL = re.compile(
    r"(?:^|[\s(\[【:、-])铁(?:离子)?(?=$|[\s(\[【)\]】:0-9+-]|储液|标准液|溶液|体积|浓度|加入|用量|移取)"
)
LIGAND = r"(?:配体|配位剂|(?<![a-z])ligand(?![a-z]))"
FINAL = re.compile(r"定容|终体积|最终体积|总容积|总体积|\b(?:final|total)\s+vol(?:ume)?\b|\bv\s*(?:final|tot(?:al)?)\b")
ADDITION = re.compile(r"加入量|加入体积|添加量|取用量|移取体积|加液量|滴加量|移液体积|储液用量|\b(?:added|aliquot|dispensed)\b")


def recipe_conflict(field,quantity):
    """Veto direct contradictions. A code, position or value never selects a role."""
    title=unicodedata.normalize("NFKC",quantity).casefold().replace("_"," ")
    metal=bool(re.search(METAL,title) or IRON_LABEL.search(title))
    ligand=bool(re.search(LIGAND,title))
    final=bool(FINAL.search(title))
    if field=="final_volume":
        return not final and (metal!=ligand or ADDITION.search(title))
    if final and field.endswith("_volume"):
        return True
    return metal!=ligand and ((metal and field.startswith("ligand_")) or (ligand and field.startswith("metal_")))


def direction_conflict(reason,fraction):
    """Only compare a named horizontal variable, never infer a fraction from prose."""
    text=" ".join(unicodedata.normalize("NFKC",reason).casefold().split())
    other=r"(?:"+METAL+r"|铁(?:离子)?)" if fraction=="ligand" else LIGAND
    quantity=other+r"\s*(?:的)?(?:物质的量|摩尔|物质的量的|物量)?分数"
    axis=r"(?:横轴|横坐标|x\s*轴)"
    english=other+r"\s+(?:mole|molar|amount)\s+fraction"
    expressions=(
        quantity+r"\s*(?:来|用)?(?:作|当|设|设定)?为?\s*"+axis,
        axis+r"\s*(?:明确)?(?:为|选用|选择|使用|用|取|采用|是|设为|表示|[:=])\s*"+quantity,
        english+r"\s+(?:as|on|for)\s+(?:the\s+)?(?:x(?:[- ]axis)?|horizontal axis)\b",
        r"\b(?:x[- ]axis|horizontal axis|x)\s*(?:is|uses|represents|=|:)\s*(?:the\s+)?"+english,
    )
    for pattern in expressions:
        for match in re.finditer(pattern,text):
            prefix=text[:match.start()].rstrip()
            if not (PROHIBITION.search(prefix) or re.search(r"(?:不以|不用|不按|并非|不是|not using|do not use the)$",prefix)):
                return True
    return False


def text(value):
    return isinstance(value,str) and bool(value.strip()) and len(value)<=500


def unknown(value):
    return (not text(value) or unresolved_role(value) or
            unicodedata.normalize("NFKC",value).strip().casefold() in
            {"unknown","missing","未知","未知组","组别未知","未分组","不详","无","无参比","未说明","未记录","暂无"})


REFERENCE_NAME = r"(?:参比(?:液|溶液|条件|样品)?|参照(?:液|条件)?|空白(?:液|溶液|条件)?)"
MISSING_REFERENCE = re.compile(
    r"(?:未知|不明|待确认|无|没有|缺少|未测|无可用|未设|未设置|未使用|未记录|未提供|未确认|未指定|未核实|未给出|不使用)"
    + REFERENCE_NAME + r"|(?:" + REFERENCE_NAME + r"(?:为|是|[:=])?)?"
    r"(?:未知|不详|不明|缺失|未测|不一致|不同|不确定|不清楚|无|没有|未(?:核实|核对|记录|说明|确认|提供|标注|确定|指定|填写|设置|知)"
    r"|待(?:核实|确认|定|补充|核对|填写)|tbd|n/?a|unknown|none|missing|pending|[?._/—–-]+)"
)
MISSING_EN = r"(?:unknown|missing|unconfirmed|unverified|unspecified|inconsistent|different|none|unavailable|tbd|n/?a|pending|not\s+(?:known|verified|confirmed|recorded|specified|provided|measured|available|set))"
REFERENCE_EN = r"(?:(?:reference|blank)(?:\s+(?:solution|condition|sample))?)"


def unclear_reference(value):
    """Recognize statements about the reference itself, not e.g. 'no metal'."""
    if unknown(value):
        return True
    text=" ".join(unicodedata.normalize("NFKC",value).casefold().split()).strip(" .。;!")
    return bool(MISSING_REFERENCE.fullmatch(text.replace(" ",""))
                or re.fullmatch(rf"(?:no|without|{MISSING_EN})\s+{REFERENCE_EN}",text)
                or re.fullmatch(rf"(?:{REFERENCE_EN}\s*(?:is|was|:|=)?\s*)?{MISSING_EN}",text))


def options(request,check_label):
    if "job" not in request:
        return
    job=request["job"]
    if not isinstance(job,dict):
        yield issue("JOB_FIELDS","job","需要读数与配方双表选择对象。")
        return
    if set(request)-TOP or request.get("kind","scatter")!="scatter" or request.get("connect",False) is not False:
        yield issue("JOB_SCOPE","job","连续变化法只画两组散点，不能带入其他分析、坐标、连线、半宽或分段。")
    for key in set(job)-set(FIELDS)-set(OPTIONAL):
        yield issue("JOB_UNKNOWN",f"job.{key}","未知的连续变化法选项。")
    if "species_basis" in job and unknown(job["species_basis"]):
        yield issue("JOB_SPECIES","job.species_basis","请提供明确的配料物种与原始列对应。")
    for key in FIELDS:
        if key not in job:
            yield issue("JOB_REQUIRED",f"job.{key}","请明确选择双表区域、两组、分数方向和基线。")
    for key in ("recipe_sheet","recipe_range"):
        if key in job and not text(job[key]):
            yield issue("JOB_RANGE","job."+key,"配方表和选区需要非空原文。")
    if "expected_recipe_sha256" in job and (not isinstance(job["expected_recipe_sha256"],str)
            or not re.fullmatch(r"[0-9a-f]{64}",job["expected_recipe_sha256"])):
        yield issue("JOB_RANGE","job.expected_recipe_sha256","配方选区摘要无效。")
    if "fraction" in job and job["fraction"] not in ("metal","ligand"):
        yield issue("JOB_FRACTION","job.fraction","请明确选择金属或配体物质的量分数。")
    if "baseline" in job and job["baseline"] not in ("none","endpoints"):
        yield issue("JOB_BASELINE","job.baseline","请选择原始吸光度或明确申请端点校正。")
    if "groups" in job:
        groups=job["groups"]
        if (not isinstance(groups,list) or len(groups)!=2 or any(unknown(v) for v in groups)
                or len(set(groups))!=2):
            yield issue("JOB_GROUPS","job.groups","请按显示顺序给出两个不同且明确的原始组值。")
    labels=request.get("labels")
    if "labels" not in request:
        yield issue("JOB_REQUIRED","labels","请为两组分别指定图例。")
    elif not isinstance(labels,list) or len(labels)!=2:
        yield issue("LABEL_COUNT","labels","两组需要两个图例。")
    else:
        problems,seen=[],{}
        for i,label in enumerate(labels):
            check_label(label,f"labels[{i}]",seen,problems)
        yield from problems

    correction=job.get("baseline")=="endpoints"
    if correction:
        for key in ("confirm_baseline","reason"):
            if key not in job:
                yield issue("JOB_REQUIRED","job."+key,"端点校正需要明确确认和方法依据。")
        if "confirm_baseline" in job and job["confirm_baseline"] is not True:
            yield issue("JOB_CONFIRM","job.confirm_baseline","端点校正须明确确认，不能静默切换原图。")
        if "reason" in job:
            reason=job["reason"]
            if reason_issue(reason,converted="optical" in request):
                yield issue("JOB_REASON","job.reason","请说明同一条件下采用两端点线性基线的实验依据。")
            elif direction_conflict(reason,job.get("fraction")):
                yield issue("JOB_DIRECTION","job.reason","依据指定的横轴分数与所选方向相反，请核对金属与配体。")
    elif "confirm_baseline" in job or "reason" in job:
        yield issue("JOB_CONFIRM","job.baseline","原图不附校正确认和依据，请明确选择一个模式。")

    for role,required in (("reading",READING),("recipe",RECIPE)):
        if role not in job:
            continue
        field="job."+role
        mapping=job[role]
        optional=CONDITIONS if role=="reading" else ()
        if not isinstance(mapping,dict) or set(mapping)-set(required)-set(optional):
            yield issue("JOB_FIELDS",field,"列映射必须是已登记的完整表头对象。")
            continue
        for key in (*required,*(optional if correction else ())):
            if key not in mapping:
                yield issue("JOB_REQUIRED",f"{field}.{key}","请指定对应的原始列。")
        if any(not text(h) for h in mapping.values()) or len(set(mapping.values()))!=len(mapping):
            yield issue("JOB_COLUMNS",field,"列名必须完整且不能重复绑定。")


def original_request(job):
    choice={k:deepcopy(job[k]) for k in (*FIELDS,"reason","confirm_baseline","species_basis") if k in job}
    choice["expected_recipe_sha256"]=job["recipe_range_sha256"]
    return choice


def _address(table,line,field):
    return f"{table['sheet']}!{table['axes'][field]['excel_column']}{line}"


def _bind(snapshot,mapping,role,*,transmission=False):
    source=snapshot.source
    result={k:deepcopy(source[k]) for k in ("sheet","cell_range","headers","header_row","column_letters",
                                          "range_sha256","sha256","record_lines")}
    result["columns"]=[{k:v for k,v in col.items() if k!="segment_candidates"} for col in source["columns"]]
    result["axes"]={}
    for field,name in mapping.items():
        if name not in source["headers"]:
            raise SourceError("JOB_COLUMN",f"job.{role}.{field}",f"{source['sheet']} 选区找不到原始列「{name}」。")
        col=result["columns"][source["headers"].index(name)]
        result["axes"][field]=col
        if field in ("group","sample","reference"):
            continue
        if role=="recipe" and recipe_conflict(field,col["quantity"]):
            raise SourceError("JOB_RECIPE_ROLE",f"{source['sheet']}!{col['header_cell']}",
                              f"原表头「{name}」与 {field} 的配料角色相反，请核对金属、配体和定容列。")
        supported=(VOLUME if field.endswith("_volume") else CONCENTRATION if field.endswith("_concentration")
                   else ("nm",) if field=="wavelength" else ("1","无量纲","dimensionless"))
        if field=="absorbance" and transmission:
            supported=(*supported,"%")
        if col["unit"] not in supported or col.get("unit_conflict") or col.get("unit_hints"):
            raise SourceError("JOB_UNIT",f"{source['sheet']}!{col['header_cell']}",
                              f"请核对「{name}」的单位，可用 {'、'.join(supported)}。")
    result["source_rows"]=[dict(source_row=n,cells=list(cells),
                                cell_refs=[f"{c}{n}" for c in result["column_letters"]])
                           for n,cells in snapshot.records]
    return result


def _token(table,row,key):
    return row["cells"][table["axes"][key]["column"]-1]


def _index(table,groups,problems):
    index={}
    for row in table["source_rows"]:
        key=tuple(_token(table,row,k) for k in ("group","sample"))
        group,sample=key
        line=row["source_row"]
        if unknown(group) or group not in groups:
            problems.append(issue("JOB_GROUP",_address(table,line,"group"),f"组值「{group}」缺失或不在指定两组中。"))
        if unknown(sample):
            problems.append(issue("JOB_SAMPLE",_address(table,line,"sample"),"缺少明确样号。"))
        if key in index:
            previous=_address(table,index[key]["source_row"],"sample")
            problems.append(issue("JOB_DUPLICATE",_address(table,line,"sample"),
                                  f"组别、样号 {key!r} 与 {previous} 重复。"))
        else:
            index[key]=row
    return index


def match(reading,recipe,groups):
    problems=[]
    a,b=(_index(t,groups,problems) for t in (reading,recipe))
    for side,table,index,other in (("READING",reading,a,b),("RECIPE",recipe,b,a)):
        for key,row in index.items():
            if key not in other:
                problems.append(issue("JOB_ORPHAN_"+side,_address(table,row["source_row"],"sample"),
                                      f"组别、样号 {key!r} 在另一张表中无逐字匹配记录。"))
        for group in groups:
            if not any(k[0]==group for k in index):
                problems.append(issue("JOB_EMPTY_GROUP",table["sheet"],f"未找到组「{group}」。"))
    return a,b,problems


def _number(table,row,key):
    raw=_token(table,row,key)
    try:
        read_number(raw,row["source_row"],table["axes"][key])
    except SourceError as exc:
        raise SourceError(exc.diagnostic["code"],_address(table,row["source_row"],key),str(exc)) from exc
    return Decimal(raw.strip())


def _finite(number,location):
    result=float(number)
    if not math.isfinite(result) or (number!=0 and result==0):
        raise SourceError("JOB_PRECISION",location,"配方或校正数值超出双精度表达范围。")
    return result


def _mixture(table,row,units,axis):
    values={k:_number(table,row,k) for k in RECIPE[2:]}
    line=row["source_row"]
    for name,value in values.items():
        if value<0 or (value==0 and name not in ("metal_volume","ligand_volume")):
            raise SourceError("JOB_RECIPE_VALUE",_address(table,line,name),"储液浓度、定容须为正，加入体积须非负。")
    where=_address(table,line,"final_volume")
    if values["metal_volume"]+values["ligand_volume"]>values["final_volume"]:
        raise SourceError("JOB_CAPACITY",where,"定容体积小于两种储液的体积之和。")
    mol={}
    for key in ("metal","ligand"):
        c,v=key+"_concentration",key+"_volume"
        mol[key]=values[c]*CONCENTRATION[units[c]]*values[v]*VOLUME[units[v]]
    total=mol["metal"]+mol["ligand"]
    if total<=0:
        raise SourceError("JOB_ZERO_TOTAL",where,"物质的量之和须为正。")
    x=mol[axis]/total
    if _finite(x,where)==1 and min(mol.values())>0:
        raise SourceError("JOB_PRECISION",where,"内点无法与纯端点区分，请核对量级。")
    return dict(**values,metal_mol=mol["metal"],ligand_mol=mol["ligand"],total_mol=total,x=x)


def _group_check(points,recipe):
    if len({float(p["x"]) for p in points})<3:
        raise SourceError("JOB_COMPOSITIONS",_address(recipe,points[0]["recipe_row"],"sample"),
                          "每组至少需要三种不同组成。")
    for key in ("metal_concentration","ligand_concentration","total_mol","final_volume"):
        smallest,largest=min(p[key] for p in points),max(p[key] for p in points)
        tolerance=TOL if key in ("total_mol","final_volume") else Decimal(0)
        if largest-smallest>tolerance*largest:
            column="final_volume" if key=="total_mol" else key
            lines=[_address(recipe,p["recipe_row"],column) for p in points if p[key] in (smallest,largest)]
            raise SourceError("JOB_CONSISTENCY",", ".join(lines),f"同组 {key} 不一致，请核对配方。")


def _conditions(reading,job):
    warnings=[]
    seen={"wavelength":set(),"reference":set()}
    invalid=set()
    for key in seen:
        if key not in reading["axes"]:
            invalid.add(key)
            continue
        for row in reading["source_rows"]:
            value=_token(reading,row,key)
            if key=="wavelength":
                if unknown(value):
                    value=None
                else:
                    value=_number(reading,row,key)
                    if value<=0:
                        value=None
            elif unclear_reference(value):
                value=None
            if value is None or (seen[key] and value not in seen[key]):
                if job["baseline"]=="endpoints":
                    raise SourceError("JOB_CONDITION",_address(reading,row["source_row"],key),
                                      "端点校正需要全表共同正波长和一致且明确的参比。")
                invalid.add(key)
            if value is not None:
                seen[key].add(value)
            row[key]=float(value) if isinstance(value,Decimal) else value
    if invalid:
        warnings.append("波长或参比未提供、不完整或不一致，仅保留原始 A，不进行校正。")
    def common(key):
        if key in invalid or len(seen[key])!=1:
            return None
        return next(iter(seen[key]))
    w=common("wavelength")
    return dict(wavelength_nm=float(w) if w else None,reference=common("reference")),warnings


def _endpoint(point):
    return dict(source_row=point["source_row"],recipe_row=point["recipe_row"],A=float(point["y"]),
                sample=point["sample"])


def _prepare_group(points,job,group,reading,recipe,*,converted=False):
    _group_check(points,recipe)
    ends=[[p for p in points if p["x"]==n] for n in (0,1)]
    enabled=job["baseline"]=="endpoints"
    if enabled and any(len(e)!=1 for e in ends):
        raise SourceError("JOB_ENDPOINT",_address(reading,points[0]["source_row"],"group"),
                          f"组「{group}」需要唯一的两个纯端点，X=0 有 {len(ends[0])} 个，X=1 有 {len(ends[1])} 个。")
    endpoints=dict(group=group,x0=_endpoint(ends[0][0]) if len(ends[0])==1 else None,
                   x1=_endpoint(ends[1][0]) if len(ends[1])==1 else None)
    for p in points:
        if enabled:
            p["baseline"]=(1-p["x"])*ends[0][0]["y"]+p["x"]*ends[1][0]["y"]
            p["corrected"]=p["y"]-p["baseline"]
        else:
            p["baseline"]=p["corrected"]=None
    detail=dict(group=group,n=len(points),total_mol=float(points[0]["total_mol"]),
                final_volume=float(points[0]["final_volume"]))
    for field in (("y","corrected") if enabled else ("y",)):
        # Conversion produces floating-point A. Compare exactly what is published;
        # tiny differences from the intermediate Decimal baseline are not extra digits.
        values=[float(p[field]) if converted else p[field] for p in points]
        maximum=max(values)
        detail[field+"_max_rows"]=[p["source_row"] for p,v in zip(points,values) if v==maximum]
    return detail,endpoints


def build(snapshot,request):
    return _build(snapshot,request,check_selection)


def _build(snapshot,request,checks,*,conversion=None):
    job=deepcopy(request["job"])
    source=snapshot.source
    if job["recipe_sheet"]==source["sheet"]:
        raise SourceError("JOB_SHEETS","job.recipe_sheet","读数和配方须分别选择同簿两张可见工作表。")
    other=inspect_xlsx(source["source_ref"],job["recipe_sheet"],job["recipe_range"])
    if source["sha256"]!=other.source["sha256"]:
        raise SourceError("JOB_CHANGED","source","两次读取之间工作簿已变化。")
    expected=job.pop("expected_recipe_sha256",other.source["range_sha256"])
    if expected!=other.source["range_sha256"]:
        raise SourceError("JOB_CHANGED","job.expected_recipe_sha256","配方选区与原摘要不符。")
    reading=_bind(snapshot,job["reading"],"reading",transmission="optical" in request)
    recipe=_bind(other,job["recipe"],"recipe")
    index,recipes,problems=match(reading,recipe,job["groups"])
    if problems:
        return None,None,problems
    problems=checks(snapshot,request,recipe=other)
    if problems:
        return None,None,problems
    units={key:col["unit"] for t in (reading,recipe) for key,col in t["axes"].items()
           if key not in ("group","sample","reference")}
    units.setdefault("wavelength",None)
    readings={}
    precise={}
    if "optical" in request:
        axis=dict(reading["axes"]["absorbance"],unit_source="header",role_source="request")
        # Do not reconstruct endpoints from a rounded display value. Keep all 80
        # decimal digits through baseline interpolation and subtraction.
        _,derived,block=optical.convert(snapshot,request,axis,precise=precise)
        readings={r["source_row"]:r for r in block["records"]}
        units["absorbance"]=derived["unit"]
        if conversion is not None:
            conversion.update(axis=derived,block=block)
    conditions,warnings=_conditions(reading,job)
    job.update(reading_source=reading,recipe_source=recipe,recipe_range_sha256=recipe["range_sha256"],
               units=units,unit_keys={k:("mmol/L" if v=="mM" else v) for k,v in units.items()},
               conditions=conditions,warnings=warnings,group_details=[],endpoints=[])
    rows,traces=[],[]
    with localcontext() as ctx:
        ctx.prec=80
        for i,group in enumerate(job["groups"]):
            points=[]
            identifier=f"y{i+1}"
            for key,r in index.items():
                if key[0]!=group:
                    continue
                p=recipes[key]
                values=_mixture(recipe,p,units,job["fraction"])
                original=readings.get(r["source_row"])
                if original is None:
                    value=_number(reading,r,"absorbance")
                    text=_token(reading,r,"absorbance")
                else:
                    text=str(original["absorbance"])
                    value=precise[r["source_row"]]
                    values.update(raw_y=original["raw_value"],raw_y_text=original["raw_text"])
                    endpoint="x0" if values["x"]==0 else "x1" if values["x"]==1 else None
                    original.update(group=group,sample=key[1],id=key[1],recipe_row=p["source_row"],
                                    endpoint=endpoint,included=True,role="observation",exclusion_reason=None)
                points.append(dict(**values,source_row=r["source_row"],recipe_row=p["source_row"],group=group,
                                   sample=key[1],trace_id=identifier,cell_refs=r["cell_refs"],
                                   recipe_cell_refs=p["cell_refs"],y=value,
                                   y_text=text,reference=r.get("reference"),
                                   wavelength=r.get("wavelength")))
            detail,ends=_prepare_group(points,job,group,reading,recipe,converted=bool(readings))
            job["group_details"].append(detail)
            job["endpoints"].append(ends)
            traces.append(dict(id=identifier,label=request["labels"][i].strip(),group_value=group,
                               first=len(rows)+1,last=len(rows)+len(points),
                               source_rows=[r["source_row"] for r in points],
                               recipe_rows=[r["recipe_row"] for r in points]))
            for p in points:
                for key,value in p.items():
                    if isinstance(value,Decimal):
                        p[key]=_finite(value,f"{recipe['sheet']}!{p['recipe_row']}")
                p["x_text"]=str(p["x"])
                rows.append(p)
    return (job,rows),traces,[]
