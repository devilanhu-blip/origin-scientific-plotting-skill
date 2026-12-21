"""Explicit, range-bounded single-response inverse calibration. No blank correction or extrapolation."""
from copy import deepcopy
from fractions import Fraction
import math
import re
import sys

from .calibration import check_reason, preserve_standards, role_key, unresolved_role
from .scientific_checks import (CONDITIONS, ROLE_NAMES, STANDARD, address, affirmative, key,
                                norm, physical_value)
from .source import MISSING_VALUE, SourceError, issue, read_number, unit_key

MAX_ROWS=1000
MAX_UNKNOWNS=500
REQUIRED=("id_column","unknown_value","blank","x_range","min_abs_slope","independent","homoscedastic","reason")
FIELDS=(*REQUIRED,"blank_value","qc_value","qc_tolerance","dilution_column","dilution")
TOP={"data_kind","sheet","cell_range","expected_range_sha256","expected_sha256","x","y","x_unit","y_unit",
     "fit","fit_reason","role_column","standard_value","inverse","kind","connect","formats","page","preset",
     "style_ref","style_overrides","style_order","optical"}
LIMITATIONS=[
    "仅给出单次独立响应、同方差、无权自由截距直线的一阶条件标准不确定度，不是置信区间。",
    "标准 X 和稀释倍数视为给定，不含标液、稀释、空白等额外不确定度。",
    "报告仅对应本次已核对输入；后续修改工程需重新计算和核验。",
]
DENIED=re.compile(
    r"(?<!不是)(?<!非)(?<!不含)异方差|方差不(?:同|齐|等)|非同方差|不(?:是|满足|具备|相互|互相)?独立|非独立|"
    r"(?:独立性|同方差)(?:未知|不明|尚未|未确认|待核|不成立)|"
    r"(?:未|不能|无法)(?:核实|确认|保证|证明|确定|证实)(?:相互)?(?:独立|同方差|等方差)|"
    r"\b(?:not|non|no|without)[ -]+(?:independent|homoscedastic|inverse)|"
    r"do not (?:calculate|estimate|report|predict).{0,36}(?:unknown|concentration)|"
    r"\b(?:unequal variances?|heteros[ck]edastic\w*)\b")
MULTI=re.compile(r"技术复测|重复进样|多次测量|(?:未知样?|读数|响应).{0,6}(?:取平均|求均值)|"
                 r"(?:读数|响应|信号)(?:先|取)?平均|(?:多|两|[二三四五六七八九\d])次(?:测定|读数|重复|测量)(?:的)?(?:均值|平均)|"
                 r"同一样品.{0,20}(?:预先合并|取均值)|\b(?:replicate readings?|averaged responses?)\b")
UNSUPPORTED=re.compile(
    r"删点|剔除|(?:删除|舍弃|去掉|丢弃|省略).{0,8}(?:标准|异常|离群)|"
    r"正交回归|标准\s*x\s*(?:具有?|有|存在)显著(?:测量)?误差|"
    r"(?:未知样?|质控(?:样|点)?|空白(?:样|点)?)(?:均|也|都|一起)?(?:作为标准|参与拟合|加入拟合|纳入拟合)|"
    r"(?:treat|include|use|add) (?:the )?(?:unknowns?|qc|quality control|blanks?)\b[^.;]{0,40}(?:standards?|fit|regression|calibration)|"
    r"置信区间|二次扣|再次扣|待扣(?:除)?空白|\bconfidence intervals?\b")
CORRECTED=re.compile(
    r"(?:已|已经|预先|上游)(?:统一|完成|经|在上游|做过|做了|进行过)*(?:扣(?:除|去)?(?:了)?空白|空白(?:扣除|校正))"
    r"|扣(?:除|去)?空白后|扣(?:除|去)?空白已完成|blank[- ]corrected|blank[- ]subtracted|already corrected for (?:the )?blank")
NO_BLANK=re.compile(r"(?:无需|不需|无须|不必|不用|不做|方法不|不要求)(?:要|进行)?(?:扣(?:除|去)?空白|空白校正)|"
                    r"no blank (?:subtraction|correction) (?:needed|required)")
UNRESOLVED_BLANK=re.compile(
    r"空白(?:处理|扣除|校正)?(?:未知|未定|不明|待定|未明确|待确认|尚未扣|待扣)|"
    r"(?<![不无禁预])(?:需|须|需要|必须|要求|先|拟|应|待|再|尚未)(?:统一|进行)?(?:扣(?:除|去)?空白|减去空白|空白校正)"
    r"|\b(?:must|need to|requires?) (?:subtract\w* (?:the )?blank|blank (?:subtraction|correction))"
    r"|\bblank (?:has |is )?not (?:yet )?(?:been )?(?:corrected|subtracted)")
DILUTIONS={"稀释倍数","稀释倍率","稀释因子","稀释系数","dilutionfactor","dilution"}
IDENTIFIERS={"样号","样品编号","试样编号","试样号","样品号","样本号","样品id","样本id","sampleid","samplecode",
             "sampleno","samplenumber","样本编号","编号","id"}
SERIAL={"记录号","记录编号","记录序号","采集序号","采集流水号","序号","行号","流水号","序列号",
        "测量序号","record","recordid","recordnumber","serialno","serialnumber","rowid","rownumber","index"}
ROLE_HEADERS=ROLE_NAMES|{"行类型","行角色","身份角色","样品属性","rowtype","rowrole","sampleclass"}
MASS=r"(?:[fpnuμmk]?g|克|千克|毫克|微克|纳克)"
MOLES=r"(?:[fpnuμmk]?mol|摩尔|毫摩尔|微摩尔|纳摩尔)"
VOLUME=r"(?:[pnuμmcdk]?l|升|毫升|微升|[μmcd]?m3)"
FRACTION_UNITS={"1","%","‰","ppm","ppb","ppt","无量纲","dimensionless"}
RESPONSE_NAMES={"电压","电流","电位","响应电压","响应电流","响应强度","吸光度","荧光强度","采样时间",
                "压力","压强","温度","体积","体积读数","读数","测量值","信号","响应","吸收值","计数","记录值","光密度",
                "voltage","current","potential","absorbance","pressure","samplingtime","response","reading","volume"}
BATCH={"批次","批号","批次号","制备批次","分析批次","分析批号","检测批次","实验批号","样品批号","analysisbatch","runbatch","batchnumber","批次编号","批号编号","实验批次","测量批次","校准批次","batch","batchid","lot","lotid",
       "分析物","分析物名称","被测物","待测物","样品基质","样本基质","analyte","analytename","samplematrix",
       "条件","测量条件","实验条件","condition","conditionid","基质","matrix","仪器编号","instrumentid"}


def original(result):
    return {f:deepcopy(result[f]) for f in FIELDS if f in result}


def _number(v):
    return type(v) in (int,float) and abs(v)<=sys.float_info.max and math.isfinite(v) and v!=MISSING_VALUE


def _text(v):
    return type(v) is str and len(v)<=500 and not unresolved_role(v)


def _basis(spec,fit_reason):
    reason=spec["reason"]
    if not _text(reason) or check_reason(reason,inverse=True):
        return "请给出与标准曲线相符的反算方法依据。"
    evidence=norm(reason)
    if not re.search(r"测量|测定|读数|实验|响应|校准|单次|独立|同方差|等方差|模型|方法|方案|标准|"
                     r"\b(?:method|protocol|independen\w*|response\w*|measurement\w*|calibration|homoscedastic)\b",evidence):
        return "仅声明确认不足以反算，请给出测量和模型适用依据。"
    text=preserve_standards(norm(fit_reason)+"。"+evidence)
    # Scope the exception to the excluded interval itself. A separate request
    # to report a confidence interval must still be refused.
    text=re.sub(r"(?:(?:不|未|没有|无需|不再|禁止)(?:要求)?(?:作为|作|做|用|给出?|提供|计算|估算|报告|列出|绘制)?|"
                r"(?:不|未|不得|禁止)(?:将|把)\s*(?:一阶)?(?:条件)?(?:标准不确定度|u|其)\s*(?:当作|视为|作为))\s*"
                r"(?:扩展不确定度(?:或|及|和|与|、))?(?:\d+(?:\.\d+)?\s*%\s*(?:的)?)?置信区间|"
                r"\b(?:no|without|do not (?:report|give|calculate))\s+(?:a\s+)?(?:\d+(?:\.\d+)?\s*%\s*)?confidence intervals?\b",
                "",text)
    guarded=re.sub(r"(?:不|未|没有)(?:再|进行|报告|给出|给|计算|做|作|采用|使用)?(?=再次扣|二次扣|多次测量|重复进样|技术复测|置信区间|剔除|删点|删除|舍弃|去掉|正交回归)","不采用",text)
    if DENIED.search(text) or any(next(affirmative(pat,guarded),None) for pat in (UNSUPPORTED,MULTI)):
        return "依据与独立同方差、全部标准无权直线拟合或未知样单次测量条件冲突。"
    pending=NO_BLANK.sub("",text)
    if UNRESOLVED_BLANK.search(pending) or (spec.get("blank")=="already_corrected" and re.search(r"未扣(?:除|去)?空白",text)):
        return "空白处理未完成或不明确；请核实上游数据，本次不能代扣。"
    if spec.get("blank")=="none" and next(affirmative(CORRECTED,text),None):
        return "依据声明已经扣空白，请核实整表并明确使用已校正模式。"
    if spec.get("blank")=="already_corrected" and NO_BLANK.search(text):
        return "方法无需扣空白与上游已扣声明冲突。"


def options(request):
    if "inverse" not in request:
        return
    spec=request["inverse"]
    if type(spec) is not dict or set(spec)-set(FIELDS):
        yield issue("INVERSE_FIELDS","inverse","只接受受限线性反算字段对象。")
        return
    if set(request)-TOP or request.get("fit")!="calibration" or request.get("kind","scatter")!="scatter":
        yield issue("INVERSE_SCOPE","inverse","反算只适用于按角色逐字筛选的单条线性校准，不能混用其他模型或筛选。")
    need=list(REQUIRED)
    if "qc_value" in spec or "qc_tolerance" in spec:
        need.extend(["qc_value","qc_tolerance"])
    if "dilution" not in spec and "dilution_column" not in spec:
        need.append("dilution")
    if "dilution" in spec and "dilution_column" in spec:
        yield issue("INVERSE_DILUTION","inverse.dilution","统一倍数与逐未知样倍数列只能选择一种。")
    for field in need:
        if field not in spec:
            yield issue("INVERSE_REQUIRED","inverse."+field,"请明确反算条件，未稀释也须给出 1。")
    for field in ("independent","homoscedastic"):
        if field in spec and spec[field] is not True:
            yield issue("INVERSE_ASSUMPTION","inverse."+field,"需要明确确认独立、同方差的适用条件。")
    for field in ("id_column","unknown_value","blank_value","qc_value","dilution_column"):
        if field in spec and not _text(spec[field]):
            yield issue("INVERSE_ID","inverse."+field,"请按原文明确列名或角色。")
    if "blank" in spec and spec["blank"] not in ("none","already_corrected"):
        yield issue("INVERSE_BLANK","inverse.blank","只接受方法无需扣或已在上游统一扣空白，不能在这里扣数。")
    if "reason" in spec and (problem:=_basis(spec,request.get("fit_reason"))):
        yield issue("INVERSE_REASON","inverse.reason",problem)
    for f,minimum in (("min_abs_slope",0),("qc_tolerance",0),("dilution",1)):
        if f in spec and (not _number(spec[f]) or spec[f]<minimum or (f=="min_abs_slope" and spec[f]==0)):
            yield issue("INVERSE_LIMIT","inverse."+f,"斜率门槛须为正数，质控绝对容差非负，稀释倍数至少为 1。")
    if "x_range" in spec:
        interval=spec["x_range"]
        if not (type(interval) is list and len(interval)==2 and all(map(_number,interval)) and 0<=interval[0]<interval[1]):
            yield issue("INVERSE_RANGE","inverse.x_range","报告范围须为同 X 单位、非负且递增的两个有限端点。")


def _column(snapshot,name,field):
    if name not in snapshot.source["headers"]:
        raise SourceError("INVERSE_COLUMN","inverse."+field,"原表中找不到所选列，请按完整列名核对。")
    return snapshot.source["columns"][snapshot.source["headers"].index(name)]


def _declared_role(value):
    word=key(value)
    if STANDARD.fullmatch(word):
        return "standard"
    for name,pattern in (("blank",r"空白(?:样|液|样品|溶液)?|试剂空白|blank(?:sample)?"),
                         ("qc",r"质控(?:品|样|点|样品|液|标准)?|qc(?:sample)?|qualitycontrol"),
                         ("unknown",r"未知(?:样|样品|液|样本)?|待测(?:样|样品|液)?|unknown(?:sample)?")):
        if re.fullmatch(pattern+r"[0-9]*",word):
            return name


def _specified_family(name):
    if "浓度比" in name or "concentrationratio" in name:
        return None
    if "质量摩尔浓度" in name or "molality" in name:
        return "molality"
    if "质量浓度" in name or "massconcentration" in name:
        return "mass"
    if any(t in name for t in ("摩尔浓度","物质的量浓度","molarity","molarconcentration","amountconcentration")):
        return "molar"
    return None


def _concentration_axis(x):
    """Recognize the unit family without changing scale, text or readings."""
    name=key(x["quantity"])
    if name in RESPONSE_NAMES:
        return False
    unit=norm(unit_key(x["unit"])).replace("−","-").replace("^","")
    unit=re.sub(r"[\s·⋅*]","",unit)
    family=_specified_family(name)
    if unit in FRACTION_UNITS:
        return not family and bool(re.search(r"浓度|分数|含量|占比|百分比|浓度比|concentration|fraction|content",name))
    # A terminal negative power expresses division. Preserve the distinction
    # between a denominator volume and a mass (e.g. mg/L versus mg/kg).
    def ratio(numerator,denominator):
        return bool(re.fullmatch(numerator+rf"(?:/{denominator}|{denominator}-1)",unit))
    volume=ratio(VOLUME,VOLUME)
    mass=ratio(MASS,MASS)
    amount=ratio(MOLES,MOLES)
    molar=ratio(MOLES,VOLUME) or bool(re.fullmatch(MOLES+r"[μmcd]?m-3",unit))
    by_mass=ratio(MASS,VOLUME) or bool(re.fullmatch(MASS+r"[μmcd]?m-3",unit))
    molality=ratio(MOLES,MASS)
    if family=="molality":
        return molality
    if family=="mass":
        return by_mass
    if family=="molar":
        return molar
    if "质量分数" in name or "massfraction" in name:
        return mass
    if "体积分数" in name or "volumefraction" in name:
        return volume
    return by_mass or molar or molality or mass or volume or amount


def _axis_checks(snapshot,x,y,identity,factor):
    auxiliary=IDENTIFIERS|SERIAL|DILUTIONS|BATCH|ROLE_HEADERS
    physical={"时间","time","温度","测定温度","测量温度","温度条件","temperature","波长","测量波长",
              "检测波长","工作波长","wavelength","λ","ph","ph值"}
    for axis in (x,y):
        if key(axis["quantity"]) in auxiliary|physical:
            raise SourceError("INVERSE_ALIAS",address(snapshot,axis),"校准坐标不能用编号、角色、稀释倍数或测量条件代替。")
    if not _concentration_axis(x):
        if _specified_family(key(x["quantity"])) and norm(unit_key(x["unit"])) in FRACTION_UNITS-{"1"}:
            raise SourceError("INVERSE_UNIT_CLARIFY",address(snapshot,x),
                              "请核对百分数或 ppm 等的实际基准。若表示质量分数，请在表头明确量名；若为浓度，请核实分母和单位。")
        raise SourceError("INVERSE_UNIT",address(snapshot,x),
                          "未能核实浓度 X 的量名和单位。请核对浓度或分数的实际定义与量纲，其他物理量可另选普通校准。")
    name=key(identity["quantity"])
    if name in (DILUTIONS|BATCH|ROLE_HEADERS|physical|RESPONSE_NAMES) or identity.get("unit") not in (None,"","1"):
        raise SourceError("INVERSE_ID","inverse.id_column","请选真实样号，不能拿批号、物理量或倍数代替。")
    if name in SERIAL and any(key(c["quantity"]) in IDENTIFIERS-{"id","编号"} for c in snapshot.source["columns"]):
        raise SourceError("INVERSE_ID",address(snapshot,identity),"表中有明确的样号列，请勿使用记录流水号代替样号。")
    if factor and key(factor["quantity"]) in (IDENTIFIERS|SERIAL|BATCH|ROLE_HEADERS|physical|RESPONSE_NAMES):
        raise SourceError("INVERSE_DILUTION","inverse.dilution_column","请选逐未知样的实际稀释倍数，不能复用身份或条件。")
    for col in snapshot.source["columns"]:
        if (col==factor or key(col["quantity"]) in DILUTIONS) and (
                col.get("unit") not in (None,"","1","倍") or col.get("unit_conflict")):
            raise SourceError("INVERSE_DILUTION",address(snapshot,col),"实际稀释倍数必须无量纲，不能用百分数或带量纲的列代替。")


def _condition_checks(snapshot,request):
    spec=request["inverse"]
    reason=norm(request["fit_reason"])+"。"+norm(spec["reason"])
    for col in snapshot.source["columns"]:
        header=key(col["quantity"])
        if col["header"] in (request["x"],request["y"]):
            continue
        if header in {"备注","说明","方法说明","空白处理","空白状态","注释","note","notes","remark","remarks","blankstatus"}:
            for line,cells in snapshot.records:
                note=norm(cells[col["column"]-1])
                if (UNRESOLVED_BLANK.search(NO_BLANK.sub("",note)) or
                        (spec["blank"]=="none" and next(affirmative(CORRECTED,note),None)) or
                        (spec["blank"]=="already_corrected" and re.search(r"未扣(?:除|去)?空白",note))):
                    raise SourceError("INVERSE_BLANK",address(snapshot,col,line),
                                      "表内空白处理说明与所选方法冲突或尚未处理，请核实该行。")
                if next(affirmative(MULTI,note),None):
                    raise SourceError("INVERSE_SINGLE",address(snapshot,col,line),
                                      "表内注明多次测量或平均读数，不能视作单次独立响应。")
            continue
        kind=next((k for k,(_,_,names) in CONDITIONS.items() if header in names),None)
        if header=="t" and key(col.get("unit")) not in ("k","°c","开尔文","摄氏度"):
            kind=None
        if kind is None and header not in BATCH:
            continue
        expected=None
        if kind and kind!="reference":
            targets={physical_value(m[1],kind,m[2] if kind=="temperature" else "nm")
                     for m in affirmative(CONDITIONS[kind][1],reason)}
            if len(targets)>1:
                raise SourceError("INVERSE_CONDITION","inverse.reason","依据中有多组测量条件，不能视作同一校准。")
            if targets:
                expected=targets.pop()
        first=None
        for line,cells in snapshot.records:
            raw=cells[col["column"]-1]
            observed=physical_value(raw,kind,col.get("unit")) if kind else raw
            value=raw if observed is None else observed
            if first is None:
                first=value
            if not _text(raw) or value!=first or (expected is not None and value!=expected):
                raise SourceError("INVERSE_CONDITION",address(snapshot,col,line),
                                  f"「{col['header']}」的「{raw}」与本次校准条件不一致或未明确，请核同批次、同条件。")


def _dilution_claim(text):
    from .scientific_scope import sample_dilution_text
    text=sample_dilution_text(text)
    values=set()
    for match in affirmative(re.compile(r"(?:稀释(?:倍数|倍率|因子)?(?:为|是|=|:)?\s*|dilution factor\s*(?:of|=)?\s*)(\d+(?:\.\d+)?)\s*(?:倍|[x×])?"),text):
        values.add(Fraction(match[1]))
    for match in affirmative(re.compile(r"(\d+(?:\.\d+)?)\s*倍(?:的)?稀释"),text):
        values.add(Fraction(match[1]))
    if re.search(r"未(?:经)?稀释|不稀释|无稀释|undiluted",text):
        values.add(Fraction(1))
    return values


def read_table(snapshot,request,x,y):
    """Identify every row before the standard subset can be fitted."""
    if len(snapshot.records)>MAX_ROWS:
        raise SourceError("INVERSE_SIZE","source.row_count","反算最多接受 1000 行记录。")
    spec=request["inverse"]
    role=_column(snapshot,request["role_column"],"role_column")
    identity=_column(snapshot,spec["id_column"],"id_column")
    factor=_column(snapshot,spec["dilution_column"],"dilution_column") if "dilution_column" in spec else None
    bound=[c["column"] for c in (x,y,role,identity,factor) if c]
    if len(bound)!=len(set(bound)):
        raise SourceError("INVERSE_ALIAS","inverse.id_column","坐标、角色、样号与倍数不能复用同一列。")
    _axis_checks(snapshot,x,y,identity,factor)
    if spec["blank"]=="none" and re.search(r"已扣空白|空白校正后|扣空白后|blank[- ]corrected",norm(y["header"])):
        raise SourceError("INVERSE_BLANK","inverse.blank","响应列明确标为已扣空白，请核上游处理。")
    if spec["blank"]=="already_corrected" and re.search(r"未扣空白|待扣空白|未校正|uncorrected",norm(y["header"])):
        raise SourceError("INVERSE_BLANK","inverse.blank","响应列明确标为未校正，不能声明上游已扣空白。")
    labels={"standard":request["standard_value"],"unknown":spec["unknown_value"]}
    for name in ("blank","qc"):
        if name+"_value" in spec:
            labels[name]=spec[name+"_value"]
    by_role={v:k for k,v in labels.items()}
    if len(set(map(role_key,by_role)))!=len(labels):
        raise SourceError("INVERSE_ROLE","inverse","不同角色不能使用相同或近似文本。")
    for kind,value in labels.items():
        actual=_declared_role(value)
        if actual and actual!=kind:
            raise SourceError("INVERSE_ROLE","inverse",f"角色「{value}」与指定用途 {kind} 矛盾。")
    _condition_checks(snapshot,request)
    declared_dilutions=[c for c in snapshot.source["columns"] if key(c["quantity"]) in DILUTIONS]
    declared_roles=[c for c in snapshot.source["columns"] if c!=role and key(c["quantity"]) in ROLE_HEADERS]
    method_d=_dilution_claim(norm(request["fit_reason"])+"。"+norm(spec["reason"]))
    records={name:[] for name in ("standard","unknown","blank","qc")}
    seen={}
    for line,cells in snapshot.records:
        raw_role=cells[role["column"]-1]
        if raw_role not in by_role:
            raise SourceError("INVERSE_ROLE",address(snapshot,role,line),
                              f"角色「{raw_role}」未逐字匹配。请核实所有角色，包括空白、质控及近似名称。")
        kind=by_role[raw_role]
        for col in declared_roles:
            claim=cells[col["column"]-1]
            stated=_declared_role(claim)
            if stated and stated!=kind:
                raise SourceError("INVERSE_ROLE",address(snapshot,col,line),
                                  f"「{col['header']}」中的「{claim}」与所选角色「{raw_role}」冲突。")
        sid=cells[identity["column"]-1]
        if sid.strip():
            fingerprint=role_key(sid)
            if fingerprint in seen and ("unknown" in (kind,seen[fingerprint][0])):
                raise SourceError("INVERSE_DUPLICATE",address(snapshot,identity,line),
                                  f"未知样号与原行 {seen[fingerprint][1]} 重复或近似，不能合并或重复反算。")
            seen[fingerprint]=(kind,line)
        xt,yt=cells[x["column"]-1],cells[y["column"]-1]
        response=read_number(yt,line,y)
        item=dict(source_row=line,id=sid,raw_y=response,y=response)
        if kind=="unknown":
            if not _text(sid):
                raise SourceError("INVERSE_ID",address(snapshot,identity,line),"请为每个未知样提供唯一的原始样号。")
            if xt.strip():
                raise SourceError("INVERSE_KNOWN_X",address(snapshot,x,line),"未知样 X 必须留空，不可覆盖原表已有值。")
            factor_value=read_number(cells[factor["column"]-1],line,factor) if factor else spec["dilution"]
            if factor_value<1 or (method_d and method_d!={Fraction(str(factor_value))}):
                raise SourceError("INVERSE_DILUTION",address(snapshot,factor or identity,line),"稀释倍数小于 1 或与方法声明冲突。")
            for col in declared_dilutions:
                if read_number(cells[col["column"]-1],line,col)!=factor_value:
                    raise SourceError("INVERSE_DILUTION",address(snapshot,col,line),"所选倍数与原表明确稀释倍数不一致。")
            item["dilution"]=factor_value
        elif kind=="blank":
            if xt.strip() and read_number(xt,line,x)!=0:
                raise SourceError("INVERSE_BLANK",address(snapshot,x,line),"空白行 X 仅可为空或零。")
        else:
            item["x"]=read_number(xt,line,x)
        records[kind].append(item)
    for kind in labels:
        if not records[kind]:
            raise SourceError("INVERSE_ROLE",request["role_column"],f"没有逐字匹配的「{labels[kind]}」记录。")
    if len(records["unknown"])>MAX_UNKNOWNS:
        raise SourceError("INVERSE_SIZE","inverse.unknown_value","单次最多反算 500 个未知样。")
    if len(records["blank"])>1:
        raise SourceError("INVERSE_BLANK","inverse.blank_value","只允许留存一条空白记录，不合并多个空白。")
    if len({s["x"] for s in records["standard"]})<3:
        raise SourceError("INVERSE_RANK","standard_value","至少需要三个不同标准 X，不能只重复同一浓度。")
    return records


def _finite(value,location="inverse"):
    try:
        f=float(value)
    except (OverflowError,ValueError):
        f=math.inf
    if not math.isfinite(f) or f==MISSING_VALUE or (f==0 and value!=0):
        raise SourceError("INVERSE_NUMERIC",location,"反算量超出有限双精度表示范围，请核实单位和尺度。")
    return f


def _exact(value):
    return Fraction(str(value))


def optical_limits(data,*,raw_by_row=None):
    """Read-only classification of unknowns and controls, even if a control fails."""
    from .optical_range import OpticalRange, edited_inputs
    block,records=edited_inputs(data,raw_by_row)
    model=OpticalRange(block,records["standard"],data["inverse"]["x_range"])
    return {r["source_row"]:model.side(r["source_row"]) for group in ("unknown","qc") for r in records[group]}


def recheck_optical(data,*,raw_by_row=None):
    """Recompute from verified row text, never reuse a previously reported result."""
    from .optical_range import edited_inputs
    block,records=edited_inputs(data,raw_by_row)
    return calculate(dict(inverse=original(data["inverse"])),records,data,optics=block,edited=True)


def calculate(request,records,data,*,optics=None,edited=False):
    """Use rational input decimals for closed-boundary decisions without rounding displayed coefficients."""
    spec=deepcopy(request["inverse"])
    fit=data["calibration"]
    standards=records["standard"]
    n=len(standards)
    xs=[_exact(r["x"]) for r in standards]
    ys=[_exact(r["y"]) for r in standards]
    x_low,x_high=map(_exact,spec["x_range"])
    if not min(xs)<=x_low<x_high<=max(xs):
        raise SourceError("INVERSE_RANGE","inverse.x_range","报告闭区间须完全位于所选标准的 X 跨度内。")
    mean=sum(xs)/n
    sxx=sum((x-mean)**2 for x in xs)
    slope=sum((x-mean)*y for x,y in zip(xs,ys,strict=True))/sxx
    intercept=sum(ys)/n-slope*mean
    if not edited and (fit["slope"],fit["intercept"])!=(_finite(slope),_finite(intercept)):
        raise SourceError("INVERSE_RECHECK","fit","标准复算的斜率或截距不一致，请核对精度。")
    rss=sum((y-intercept-slope*x)**2 for x,y in zip(xs,ys,strict=True))
    variance=rss/(n-2)
    sy=math.sqrt(_finite(variance))
    endpoints=sorted(intercept+slope*x for x in (x_low,x_high))
    blank=records["blank"][0] if records["blank"] else None
    # The numerical resolution belongs to the calibration, not to the
    # possibly narrower interval the user selects for reporting.
    fitted_ends=(intercept+slope*min(xs),intercept+slope*max(xs))
    scale=max(abs(v) for v in (*ys,*fitted_ends,_exact(blank["y"]) if blank else 0))
    floor=64*sys.float_info.epsilon*_finite(scale)
    slope_floor=max(floor/_finite(max(xs)-min(xs)),2*sy/math.sqrt(_finite(sxx)))
    if abs(slope)<_exact(spec["min_abs_slope"]) or abs(_finite(slope))<=slope_floor:
        raise SourceError("INVERSE_SLOPE","inverse.min_abs_slope",
                          "绝对斜率低于方法下限，或未超过精度与残差筛查门槛。不能可靠反算。")
    if _finite(endpoints[0])>=_finite(endpoints[1]):
        raise SourceError("INVERSE_PRECISION","inverse.x_range","端点响应在当前量级无法区分。")
    status="estimated" if sy>floor else "not_estimable"
    model=None
    if optics is not None:
        from .optical_range import OpticalRange
        model=OpticalRange(optics,standards,spec["x_range"])
        if model.slope*slope<=0:
            raise SourceError("INVERSE_PRECISION","fit","透光率原文与拟合方向不一致，请核对标准点。")
    for row in records["qc"]:
        target=_exact(row["x"])
        line=row["source_row"]
        side=model.side(line) if model else None
        check=(_exact(row["y"])-intercept)/slope
        limit=_exact(spec["qc_tolerance"])
        if model:
            if side in ("below_range","above_range") or not x_low<=target<=x_high:
                outside=[]
                if not x_low<=target<=x_high:
                    outside.append("质控已知 X "+("低于下限" if target<x_low else "高于上限"))
                if side in ("below_range","above_range"):
                    outside.append("质控回算 X "+("低于下限" if side=="below_range" else "高于上限"))
                low,high=spec["x_range"]
                raise SourceError("INVERSE_QC",model.location[line],"，".join(outside)+
                                  f"。允许范围为 [{low}, {high}] {data['x']['unit']}，停止全部反算。")
            check=model.measured(line,side,check)
            left=model.compare(line,target-limit)
            right=model.compare(line,target+limit)
            if left==0 or right==0:
                check=target-limit if left==0 else target+limit
            elif (left>=0 and right<=0)!=(abs(check-target)<=limit):
                check=model.mean+(model.log[line][0]-model.y_mean)/model.slope
            if (left>=0 and right<=0)!=(abs(check-target)<=limit):
                raise SourceError("INVERSE_PRECISION",model.location[line],"质控处于精度边界，请复核原始读数。")
        error=abs(check-target)
        if not (x_low<=target<=x_high and x_low<=check<=x_high and error<=_exact(spec["qc_tolerance"])):
            unit=data["x"]["unit"]
            outside=[label+(" 低于下限" if value<x_low else " 高于上限")
                     for label,value in (("质控已知 X",target),("质控回算 X",check))
                     if not x_low<=value<=x_high]
            if outside:
                low,high=spec["x_range"]
                detail="，".join(outside)+f"。允许范围为 [{low}, {high}] {unit}。"
            else:
                limit=spec["qc_tolerance"]
                # The rational comparison can distinguish values that round to the same float.
                shown=str(float(error))
                amount=f"为 {shown}" if _exact(shown)>_exact(limit) else f"略大于 {limit}"
                detail=f"质控绝对偏差{amount} {unit}，允许上限为 {limit} {unit}。"
            raise SourceError("INVERSE_QC",model.location[line] if model else f"row[{row['source_row']}].column[{data['y']['column']}]",
                              "质控已知 X 或回算结果越界，或绝对偏差超过同单位容差，停止全部反算。"+detail)
        row.update(x_measured=_finite(check),abs_error=_finite(error),passed=True)
    for row in records["unknown"]:
        line=row["source_row"]
        side=model.side(line) if model else None
        if not model:
            measured=(_exact(row["y"])-intercept)/slope
            side="below_range" if measured<x_low else "above_range" if measured>x_high else "in_range"
        if side in ("below_range","above_range"):
            direction=side
            row.update(status=direction,x_measured=None,x_original=None,u_measured=None,u_original=None,
                       uncertainty_status="out_of_range",
                       diagnostic="测液 X "+("低于下限" if direction=="below_range" else "高于上限")+"，不提供外推值或不确定度。")
            continue
        if model:
            measured=model.measured(line,side,(_exact(row["y"])-intercept)/slope)
        factor=_exact(row["dilution"])
        row.update(status="in_range",x_measured=_finite(measured),x_original=_finite(factor*measured),
                   uncertainty_status=status,u_measured=None,u_original=None,diagnostic="")
        if status=="estimated":
            variance_x=variance/slope**2*(1+Fraction(1,n)+(measured-mean)**2/sxx)
            error=math.sqrt(_finite(variance_x))
            row.update(u_measured=error,u_original=_finite(row["dilution"]*error))
        else:
            row["diagnostic"]="残差为零或接近机器精度，当前数据无法估计标准不确定度。"
    return dict(**spec,standards=standards,unknowns=records["unknown"],qc=records["qc"],
                blank_y=blank["y"] if blank else None,blank_row=blank["source_row"] if blank else None,
                n=n,df=n-2,x_mean=_finite(mean),sxx=_finite(sxx),rss=_finite(rss),sy2=_finite(variance),sy=sy,
                x_min=spec["x_range"][0],x_max=spec["x_range"][1],y_range=list(map(_finite,endpoints)),
                slope_floor=slope_floor,residual_floor=floor,uncertainty_status=status,
                x_unit=data["x"]["unit"],y_unit=data["y"]["unit"],slope_unit=fit["slope_unit"],
                limitations=list(LIMITATIONS))
