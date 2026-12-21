"""Explicit conversion of measured transmittance to absorbance. No blank subtraction."""
from copy import deepcopy
from decimal import Decimal, DecimalException, localcontext
import math
import re

from .calibration import unresolved_role
from .scientific_checks import (CONDITIONS, REF, address, affirmative, key, lookup, norm,
                                physical_value)
from .scientific_scope import BATCH, REFERENCE, TEMP, WAVELENGTH, problem
from .source import SourceError, Snapshot, issue, read_number, unit_key

FIELDS=("input","reference","reason","confirmed","blank")
REPORTS=("optical.json","optical.txt")
TRANSFORM="transmittance_to_absorbance"
FORMULA="A=-log10(T)"
TRANS=re.compile(r"透光率|透过率|透射率|透过比|透射比|透光比|transmittance|^%?t%?$")
DERIVED=re.compile(r"吸光度|光密度|差值|校正后|已校正|基线校正|已换算|已转换|负对数|(?:^|[^a-z])(?:δ\s*a|a|od)(?:$|[^a-z])|absorbance|corrected|log(?:10)?\s*\(?t")
UNKNOWN=re.compile(r"^(?:是|否|已确认|确认|同一参比|同一基准|已核实|未知|待定|未说明|不详|无|无参比|无依据|"
                   r"yes|no|true|false|tbd|unknown|missing|none|confirmed|same|reference|n/?a)$")
BAD_TRANSFORM=re.compile(r"自然对数|正对数|以\s*(?:e|2)\s*为底|(?:\bln|log2|loge)\s*[(（]?\s*t|natural log|"
                         r"(?:吸光度|(?<![a-z])a)\s*=\s*[+]?\s*log(?:10)?\s*\(?\s*t|"
                         r"先.{0,10}(?:取对数|取负对数|log10).{0,15}(?:再|后)(?:将结果)?除以?\s*100|"
                         r"(?:不转换|不换算|无需转换|不转成|不转为|直接用透|直接使用透|直接拟合透)|"
                         r"先.{0,8}(?:校正端点|端点校正|扣基线|扣除基线|拟合).{0,15}(?:换算|取对数|转换)|"
                         r"先.{0,6}(?:扣(?:除)?空白|减去空白)|(?:待扣|需要扣|必须扣|再扣|二次扣)(?:除)?空白|"
                         r"(?:参比|空白|波长)(?:不明|待核|不一致|不同|未确认|尚未确认)|"
                         r"(?:already|previously) converted|subtract (?:the )?blank|different reference")
HETERO=re.compile(r"异方差|方差(?:不齐|不同|不相等|随.{0,12}变化)|非独立|不独立|未确认同方差|not independent|heteroscedastic")
SCALE_A=re.compile(r"吸光度|absorbance|(?<![a-z])a(?![a-z])")
EQUAL=re.compile(r"同方差|等方差|方差(?:相同|相等|恒定|一致)|homos[ck]edastic|constant variance|equal variance")
INDEPENDENT=re.compile(r"独立|independent")
NOT_READING=re.compile(r"上限|下限|限值|端点值|标准差|标准误|半宽|误差|不确定度|方差|置信区间|"
                       r"upper limit|lower limit|error|uncertainty|standard deviation|\b(?:sd|sem)\b")
NOTES={"备注","注释","说明","读数说明","测量说明","处理说明","转换状态","换算状态","数据状态",
       "note","notes","comment","comments","remark","remarks","conversionstatus"}
ALREADY_A=re.compile(r"(?:已经?|曾经)(?:从(?:百分)?透[光射过]率)?(?:换算|转(?:换|化)?)(?:成|为|至|到)?\s*(?:吸光度|a\b)|"
                     r"已经?(?:换算|转换)好的吸光度(?:值)?(?:再|重新)(?:次)?取(?:十进制)?(?:负)?对数|"
                     r"(?:已(?:经)?|(?:本|此)(?:列|行|表)(?:的?值)?)(?:为|是)\s*(?:吸光度|a\b)|"
                     r"(?:already|previously) (?:converted (?:from transmittance )?to |in )?absorbance")
WRONG_FORMULA=re.compile(r"(?:吸光度|(?<![a-z])a)\s*=\s*1\s*[-−]\s*(?:t\b|透[光射过]率)")
REF_UNKNOWN=re.compile(r"(?:尚?未(?:确认|核实|确定)|不确定|未知)参比|参比(?:液)?(?:尚?未(?:明确|确认|核实|确定)|不明|待核|未知)|"
                       r"(?:unknown|unconfirmed) reference|reference (?:is )?(?:unknown|unconfirmed)")
REF_MATERIAL=re.compile(r"(?:参比(?:液)?(?:是|为|采用|使用|[:=])\s*|(?:采用|使用|用|以)\s*)"
                        r"(乙醇|甲醇|空气|纯水|去离子水|蒸馏水|溶剂空白|试剂空白)(?:作(?:为)?参比|为参比)?")
SUBTRACT=re.compile(r"(?:需要|必须|应当|务必|再次|二次)(?:再次|再|先)?(?:扣减|扣除|扣|减去)空白")
NO_REPEAT_BLANK=re.compile(r"(?:不需要|无需|无须|禁止|不允许|不得|不要|不)(?:再次|再|先|重复|二次)扣(?:减|除)?空白")
SKIP_DIVISION=re.compile(r"(?:不(?:需要|用|必|应|可)?|无须|无需|禁止)(?:再次|再|先)?除以?\s*100|"
                         r"(?:do not|no need to) divide by 100")
SCALE_T=re.compile(r"透[光射过]率|透过比|transmittance|(?<![a-z])t(?![a-z])")
UNSUPPORTED=re.compile(r"不满足|不具有|非同方差|非等方差|没有.{0,8}(?:独立|同方差)|"
                       r"尚?未(?:确认|核实|确定|验证)|不(?:能)?确认|方差未知|(?:误差|方差)随.{0,10}(?:增|减|变)|"
                       r"unknown variance|not (?:confirmed|verified|homos[ck]edastic)|variance (?:is )?unknown")


def original(block):
    return {field:deepcopy(block[field]) for field in FIELDS}


def _known(text):
    return (isinstance(text,str) and len(text)<=500 and not unresolved_role(text)
            and not UNKNOWN.fullmatch(norm(text).strip(" 。.!")) and any(c.isalpha() for c in text))


def options(q):
    if "optical" not in q:
        return
    spec=q["optical"]
    if type(spec) is not dict or set(spec)-set(FIELDS):
        yield issue("OPTICAL_FIELDS","optical","只接受透光率类型、明确参比、依据、同基准确认和空白处理。")
        return
    if ((q.get("fit")!="calibration" and "job" not in q) or isinstance(q.get("y"),list) or q.get("kind","scatter")!="scatter" or
            "error_columns" in q or any(k.startswith("error_") for k in q if isinstance(k,str))):
        yield issue("OPTICAL_SCOPE","optical","透光率换算需要单响应线性校准或连续变化法双表。")
    for field in FIELDS:
        if field not in spec:
            yield issue("OPTICAL_REQUIRED","optical."+field,"请明确原始量、参比、处理依据、空白状态和同一基准确认。")
    if "input" in spec and spec["input"] not in ("percent","fraction"):
        yield issue("OPTICAL_INPUT","optical.input","请明确百分透光率 percent 或比例透光率 fraction。")
    if "blank" in spec and spec["blank"] not in ("none","already_corrected"):
        yield issue("OPTICAL_BLANK","optical.blank","仅支持无需额外扣空白或已在上游统一处理，本次不扣数。")
    if "confirmed" in spec and spec["confirmed"] is not True:
        yield issue("OPTICAL_CONFIRM","optical.confirmed","需要确认同一参比基准，所选列仍为 T，尚未转换为 A。")
    if "reference" in spec:
        from .continuous import unclear_reference
        reference=spec["reference"]
        if not _known(reference) or unclear_reference(reference):
            yield issue("OPTICAL_REFERENCE","optical.reference","请写明真实参比，不能仅声明已经确认。")
    if "reason" in spec and (not _known(spec["reason"]) or not re.search(
            r"光度|透光|透过|透射|负对数|测量|比色|方法|实验|换算|转换|transmittance|absorbance|log10|reference|optical|spectro",norm(spec["reason"]))):
        yield issue("OPTICAL_REASON","optical.reason","请说明本次测量和透光率换算的实际依据。")
    inv=q.get("inverse")
    if isinstance(inv,dict) and "blank" in inv and "blank" in spec and inv["blank"]!=spec["blank"]:
        yield issue("OPTICAL_BLANK","optical.blank","光学换算与反算中的空白处理必须相同，不能再次扣数。")


def _same_reference(a,b):
    if norm(a)==norm(b):
        return True
    first=physical_value(a,"reference",None)
    second=physical_value(b,"reference",None)
    return bool(first and first==second)


EXTRA_WAVELENGTH={"采样波长","采集波长","读数波长","samplingwavelength","acquisitionwavelength","readingwavelength"}


def _conditions(snapshot,q,*,extra_wavelength=False):
    from .continuous import unclear_reference
    spec=q["optical"]
    intended=spec["reference"]
    if extra_wavelength and not any(key(c["quantity"]) in EXTRA_WAVELENGTH
                                    for c in snapshot.source["columns"]):
        return
    text="。".join(norm(t) for t in (spec["reason"],q.get("fit_reason"),(q.get("job") or {}).get("reason"),
                                     (q.get("inverse") or {}).get("reason")))
    for m in affirmative(REF,text):
        claimed=m[0]
        if re.search(r"参比|reference|blank",text) and not _same_reference(claimed,intended):
            yield issue("OPTICAL_REFERENCE","optical.reference","方法中的参比与明确选择不一致。请核实实际参比。")
            break
    for col in snapshot.source["columns"]:
        name=key(col["quantity"])
        bound=(q.get("job") or {}).get("reading",{})
        header=col["header"]
        if extra_wavelength:
            if name not in EXTRA_WAVELENGTH:
                continue
            kind="wavelength"
        elif name in REFERENCE or header==bound.get("reference"):
            kind="reference"
        elif name in WAVELENGTH or header==bound.get("wavelength"):
            kind="wavelength"
        elif name in TEMP and header!=q.get("x"):
            kind="temperature"
        elif name in BATCH:
            kind="batch"
        else:
            continue
        expected=None
        if kind=="reference":
            expected=intended
        elif kind in ("wavelength","temperature"):
            values={physical_value(m[1],kind,m[2] if kind=="temperature" else "nm")
                    for m in affirmative(CONDITIONS[kind][1],text)}
            if len(values)>1:
                yield issue("OPTICAL_CONDITION","optical.reason","方法写有不同测量条件，请核实共同基准。")
                continue
            if values:
                expected=values.pop()
        first=None
        for line,cells in snapshot.records:
            value=cells[col["column"]-1]
            if kind=="reference":
                valid=not unclear_reference(value) and _same_reference(value,intended)
                check=value
            elif kind=="batch":
                valid=bool(value.strip()) and not unresolved_role(value)
                check=value
            else:
                check=physical_value(value,kind,col.get("unit"))
                valid=(check is not None and check>0 and (expected is None or check==expected))
            if first is None:
                first=check
                first_text=value
            if not valid or check!=first:
                yield problem(snapshot,col,"OPTICAL_CONDITION","optical.reference" if kind=="reference" else "optical.reason",
                              "测量条件不一致或未明确",value,str(expected if expected is not None else first_text),
                              "请按同一基准核实原表条件后再选择，不能混用不同参比。",[line],
                              effect="光学换算已停止。")
                break


def _contradiction(text,spec):
    """The same explicit contradictions matter in a method and in individual source notes."""
    if next(affirmative(ALREADY_A,text),None):
        return "原文说明已是吸光度，不能再次取负对数。"
    if next(affirmative(WRONG_FORMULA,text),None):
        return "吸光度须取比例透光率的十进制负对数。"
    if REF_UNKNOWN.search(text):
        return "参比尚未核实，请核实实际参比。"
    for m in affirmative(REF_MATERIAL,text):
        if "参比" in m[0] and not _same_reference(m[1],spec["reference"]):
            return "原文指定的参比与选择不符。"
    if next(affirmative(SUBTRACT,NO_REPEAT_BLANK.sub("",text)),None):
        return "本次不执行额外扣空白，请核实原始读数。"
    if spec["input"]=="percent" and SKIP_DIVISION.search(text):
        return "百分透光率须先除以 100。"


def _assumption(text):
    """Tie evidence to the measured scale, not an unrelated clause in the same sentence."""
    supported=False
    for sentence in re.split(r"[;。!?\n]",text):
        if not SCALE_A.search(sentence):
            continue
        if (re.search(r"(?:仅|只)(?:对|适用于)?(?:原始)?透[光射过]率|(?:仅|只)适用于(?:原始)?透[光射过]率",sentence)
                and EQUAL.search(sentence)):
            return False
        clauses=re.split(r"[,，]",sentence)
        if not SCALE_T.search(sentence):
            clauses=[sentence]
        for clause in clauses:
            if not SCALE_A.search(clause):
                continue
            if (UNSUPPORTED.search(clause) or next(affirmative(HETERO,clause),None)):
                return False
            if (INDEPENDENT.search(clause) and EQUAL.search(clause)
                    and not re.search(r"透[光射过]率.{0,6}(?:满足|具有|独立)",clause)):
                supported=True
    return True if supported else None


def _notes(snapshot,q):
    for col in snapshot.source["columns"]:
        if key(col["quantity"]) not in NOTES:
            continue
        for line,cells in snapshot.records:
            raw=cells[col["column"]-1]
            text=norm(raw)
            reason=_contradiction(text,q["optical"])
            if "inverse" in q and _assumption(text) is False:
                reason="与吸光度尺度上的独立同方差要求相抵触。"
            if reason:
                yield problem(snapshot,col,"OPTICAL_NOTE","optical.reason","原表说明与光学换算相抵触",
                              raw,"未换算的同基准透光率",reason,[line],effect="光学换算已停止。")
                break


BASELINE_T=re.compile(
    r"(?:透[光射过]率|透过比|透射比|(?<![a-z])t(?![a-z]))\s*(?:(?:减去|扣除)(?:两个|两)?端点基线|"
    r"(?:内插|插值)(?:后|再|后再)取(?:十进制)?(?:负)?对数)|"
    r"(?:透[光射过]率|透过比|透射比|(?<![a-z])t(?![a-z]))\s*(?:上|尺度|先|值){0,4}"
    r"(?:做|作|进行|扣除|扣减|求|计算|用|施加|线性|两|双|实测|的|端点|基线){0,9}(?:校正|扣除|扣基线)|"
    r"(?:校正|扣除|扣减)(?:两个|两|端点|的|原始|实测)*\s*(?:透[光射过]率|t\b)(?:基线)?|"
    r"(?:endpoint|baseline) correction (?:to|of|on) (?:the )?(?:raw )?(?:transmittance|t\b)")
SHARED_ENDPOINTS=re.compile(
    r"(?:共用|混用|共享)(?:[^,;。!?]{0,14})(?:端点|基线)|"
    r"(?:两组|各组|所有组)(?:采用|使用|用)(?:相同|同一)(?:对|套|组)?(?:实测)?(?:端点|基线)|"
    r"两组(?:的)?(?:端点|基线)(?:的吸光度|吸光度|的值)?(?:先|取|求)*平均|"
    r"(?:same|shared|common|pooled) (?:two |pair of )?(?:endpoints?|baseline) for (?:both|all) groups")
NEGATED=re.compile(r"(?:不|不要|不能|不允许|禁止|未|不应|不得|不可|避免|拒绝|无需|并非|未曾)"
                   r"(?:采用|使用|拿|在|原始|先|对|将|把|用|按|给|做|作|进行)*$|"
                   r"\b(?:not|never|no|without|avoid)(?: (?:first|use|using|the|apply|applying|perform))*$")


NO_ENDPOINTS=re.compile(
    r"(?:只|仅)(?:需|保留|画|绘制|输出|显示|看|给)*(?:原图|原始图|原始吸光度|原始a\b)|"
    r"(?:禁止|请勿|不得|不要|无需|无须|不允许|不应|不)(?:对(?:换算后(?:的)?)?(?:吸光度|a))?(?:再|做|作|用|进行|实施|应用|扣除|扣)*"
    r"(?:两|双)?端点(?:基线|校正|修正|法)(?!前|之前)|"
    r"\b(?:no|never|not|without)(?: apply| use| perform| any| the)* end[- ]?point correction\b|"
    r"\bendpoint correction is (?:not (?:allowed|required)|forbidden)\b")
REQUIRE_ENDPOINTS=re.compile(
    r"(?<![不未无])(?:必须|要求|务必|需要|应当|另需)(?:对|按|根据|再|每组|各组|分别|两个|实测|的|进行|做|作|扣除|扣|使用)*"
    r"端点(?:的?基线|(?:进行|做|作)?校正|法)|"
    r"\b(?:must|shall|need to) (?:apply |perform |use )?(?:the )?end[- ]?point correction\b|"
    r"\bend[- ]?point correction is (?:required|mandatory)\b")


def _baseline_conflict(text,baseline):
    """A prohibition on correcting T does not prohibit correcting A."""
    opposite=NO_ENDPOINTS if baseline=="endpoints" else REQUIRE_ENDPOINTS
    for part in re.split(r"[,;。!?\n]|\.\s+",text):
        for match in opposite.finditer(part):
            if NEGATED.search(part[:match.start()].rstrip()):
                continue
            if re.match(r"\s*(?:on |to |of |用于|应用于|作用于)?(?:the )?(?:raw |原始)?"
                        r"(?:透[光射过]率|transmittance|t\b)",part[match.end():]):
                continue
            return True
    return False


def _job_method(text,groups):
    """Veto an explicit correction on T or the use of a different group's endpoints."""
    for part in re.split(r"[,;。!?\n]|\.\s+",text):
        for pattern in (BASELINE_T,SHARED_ENDPOINTS):
            for match in pattern.finditer(part):
                if not NEGATED.search(part[:match.start()].rstrip()):
                    return True
        # Compare the stated recipient with the actual named supplier.
        for recipient in groups:
            for supplier in groups:
                if recipient==supplier:
                    continue
                a,b=(re.escape(norm(name).removesuffix("组")) for name in (recipient,supplier))
                if a and b and re.search(a+r"组(?:采用|使用|用|拿|取)"+b+r"组.{0,8}(?:端点|基线)",part):
                    return True
    return False


def _method(q):
    from .inverse import CORRECTED, NO_BLANK, UNRESOLVED_BLANK
    spec=q["optical"]
    inv=q.get("inverse") or {}
    fields={"optical.reason":norm(spec["reason"]),"fit_reason":norm(q.get("fit_reason")),
            "job.reason":norm((q.get("job") or {}).get("reason")),"inverse.reason":norm(inv.get("reason"))}
    text="。".join(fields.values())
    text=NO_REPEAT_BLANK.sub("",text)

    def location(matches):
        # Keep the existing combined decision. Locate its evidence independently
        # only after rejection, retaining the default for a cross-field conflict.
        return next((name for name,value in fields.items()
                     if value and matches(NO_REPEAT_BLANK.sub("",value))),"optical.reason")

    if q.get("job"):
        for field,value in (("job.reason",q["job"].get("reason")),("optical.reason",spec["reason"])):
            if _baseline_conflict(norm(value),q["job"].get("baseline")):
                yield issue("OPTICAL_BASELINE",field,"换算依据与所选端点校正方式相反。请核实是仅换算 A，还是再按组校正。")
            if _job_method(norm(value),q["job"]["groups"]):
                yield issue("OPTICAL_ORDER",field,"须先将原始透光率换算为吸光度，再用各组自己的两个实测端点校正。")
    if (UNRESOLVED_BLANK.search(NO_BLANK.sub("",text)) or
            (spec["blank"]=="none" and next(affirmative(CORRECTED,text),None)) or
            (spec["blank"]=="already_corrected" and NO_BLANK.search(text))):
        yield issue("OPTICAL_BLANK","optical.blank","空白处理与方法不符，请核对上游是否已统一处理。本次不再扣数。")
    conflict=_contradiction(text,spec)
    if conflict:
        field=location(lambda value:_contradiction(value,spec)==conflict)
        yield issue("OPTICAL_METHOD",field,conflict)
    elif next(affirmative(BAD_TRANSFORM,text),None):
        field=location(lambda value:next(affirmative(BAD_TRANSFORM,value),None))
        yield issue("OPTICAL_METHOD",field,"本次只支持按原始透光率先取十进制负对数，再做分析；请核实转换、参比和空白处理。")
    if spec["input"]=="fraction" and next(affirmative(re.compile(
            r"t\s*/\s*100|百分(?:数|比)?透|除以\s*100|percent(?:age)? transmittance"),
            re.sub(r"(?:不|无须|无需)(?:必|再)?(?:除以|除)\s*100","",text)),None):
        yield issue("OPTICAL_SCALE","optical.input","比例 T 不能再次除以 100，请复核列单位和公式。")
    if spec["input"]=="percent" and re.search(r"(?:不除以?\s*100|直接(?:以|将|对)?百分.{0,6}取(?:负)?对数|百分.{0,10}直接取对数|"
                                              r"原(?:表|始列).{0,5}(?:比例透|比例值)|已(?:统一)?除以\s*100)",text):
        yield issue("OPTICAL_SCALE","optical.input","百分数需要先除以 100，不能直接取对数。")
    if inv:
        support=_assumption(text)
        if support is False:
            field=location(lambda value:_assumption(value) is False)
            yield issue("OPTICAL_ASSUMPTIONS",field,"独立性或同方差与声明冲突。")
        elif support is None:
            yield issue("OPTICAL_REQUIRED","optical.reason","请说明转换后吸光度 A 尺度的独立性和同方差依据。")


def _column(snapshot,q):
    name=q.get("job",{}).get("reading",{}).get("absorbance") if "job" in q else q.get("y")
    return lookup(snapshot,name)


def check(snapshot,q):
    spec=q.get("optical")
    if not isinstance(spec,dict) or any(k not in spec for k in FIELDS) or not _known(spec.get("reason")) or not _known(spec.get("reference")):
        return
    axis=_column(snapshot,q)
    if not axis:
        return
    name=norm(axis["quantity"])
    if not TRANS.search(name) or DERIVED.search(name) or NOT_READING.search(name) or re.search(r"反射率|吸收率|reflectance|transmittance difference",name):
        yield problem(snapshot,axis,"OPTICAL_QUANTITY","optical.input","所选响应不是明确的未换算透光率",
                      axis["header"],"带单位的 T 或透光率原列","已取得的吸光度可按原有 A 路径核对，不能二次换算。")
        return
    expected="%" if spec["input"]=="percent" else "1"
    if (unit_key(axis.get("unit"))!=expected or axis.get("unit_conflict") or axis.get("unit_hints") or
            (expected=="1" and ("%" in name or "百分" in name))):
        yield problem(snapshot,axis,"OPTICAL_UNIT","optical.input","透光率量纲不一致",axis["header"],expected,
                      "请在原表明确百分数或比例。不能用手填单位覆盖或推断原单位。")
        return
    yield from _method(q)
    yield from _notes(snapshot,q)
    yield from _conditions(snapshot,q)


def _reading(snapshot,axis,n,text,percent):
    where=address(snapshot,axis,n)
    raw=read_number(text,n,axis)
    try:
        with localcontext() as ctx:
            ctx.prec=80
            exact=Decimal(text.strip())
            if not 0<exact<=(100 if percent else 1):
                raise SourceError("OPTICAL_DOMAIN",where,"透光率须大于 0，比例不得超过 1，百分数不得超过 100。")
            ratio=exact/100 if percent else exact
            fraction=raw/100 if percent else raw
            if not 0<fraction<=1:
                raise SourceError("OPTICAL_PRECISION",where,"双精度不能保留该透光率比例。")
            absorbance=Decimal(0) if ratio==1 else -ratio.log10()
            double=-math.log10(fraction)
            if (not math.isfinite(absorbance) or not math.isclose(absorbance,double,rel_tol=1e-12,abs_tol=1e-14)
                    or (ratio!=1 and (absorbance<=0 or double<=0))):
                raise SourceError("OPTICAL_PRECISION",where,"原文复算与双精度换算不一致，请核实读数精度。")
    except (DecimalException,ValueError,OverflowError) as exc:
        if isinstance(exc,SourceError):
            raise
        raise SourceError("OPTICAL_PRECISION",where,"无法确认换算精度。") from exc
    return raw,fraction,absorbance


def convert(snapshot,q,axis,*,precise=None):
    """Private calculation copy only. Preserve every raw record, including excluded ones."""
    spec=deepcopy(q["optical"])
    percent=spec["input"]=="percent"
    records=[]
    changed=[]
    i=axis["column"]-1
    for line,cells in snapshot.records:
        raw,fraction,exact=_reading(snapshot,axis,line,cells[i],percent)
        if precise is not None:
            precise[line]=exact
        a=float(exact)
        record=dict(source_row=line,column=i+1,sheet=snapshot.source.get("sheet"),header=axis["header"],
                    cell=(axis["excel_column"]+str(line) if "excel_column" in axis else address(snapshot,axis,line)),
                    raw_text=cells[i],raw_value=raw,fraction=fraction,absorbance=a)
        records.append(record)
        values=list(cells)
        values[i]=str(a)
        changed.append((line,values))
    spec.update(source_axis=deepcopy(axis),records=records,formula=FORMULA,unit="1")
    converted=Snapshot(snapshot.source,changed)
    derived={k:axis[k] for k in ("header","column","excel_column","header_cell") if k in axis}
    derived.update(quantity="吸光度",unit="1",quantity_source="derived",unit_source="derived")
    return converted,derived,spec


def restore(snapshot,q,block,rows,source_rows):
    raw=dict(snapshot.records)
    by_line={r["source_row"]:r for r in block["records"]}
    identity=(q.get("inverse") or {}).get("id_column")
    if not identity:
        fields=[col["header"] for col in snapshot.source["columns"] if key(col["quantity"]) in
                {"样号","样品编号","试样编号","样品id","试样号","sampleid","samplecode","sampleno"}]
        if len(fields)==1:
            identity=fields[0]
    idx=snapshot.source["headers"].index(identity) if identity else None
    for item in source_rows:
        line=item["source_row"]
        item["cells"]=raw[line]
        by_line[line].update(included=item["included"],role=item["role"],id=raw[line][idx] if idx is not None else None,
                             exclusion_reason=item["exclusion_reason"])
    for row in rows:
        original_row=by_line[row["source_row"]]
        row.update(raw_y=original_row["raw_value"],raw_y_text=original_row["raw_text"])


def attach(data,chart,block):
    data["optical"]=block
    data["transformations"].insert(0,TRANSFORM)
    chart["optical"]=block["input"]
