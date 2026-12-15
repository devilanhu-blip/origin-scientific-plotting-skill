"""Explicit same-reaction first-order Arrhenius analysis, in SI units."""
from decimal import Decimal, DecimalException, localcontext
import math
import re
import unicodedata

from .calibration import FIELDS as CALIBRATION_FIELDS, check_reason, coefficients, recheck, represent, unresolved_role
from .half_width import FIELDS as ERROR_FIELDS
from .source import SourceError, issue, read_number, unit_key

TRANSFORM = "ln_k_over_1s_vs_1_over_T"
R = 8.31446261815324
FIELDS = ("same_reaction","reaction_order","transform","temperature_range_k","all_temperatures")
INCOMPATIBLE = (set(CALIBRATION_FIELDS)-{"fit_reason"}) | set(ERROR_FIELDS) | {
    "error_columns","segments","group_by","group_values","x_quantity","y_quantity","labels"
}
RATES = {"min⁻¹":"min","s⁻¹":"s"}
BAD_METHOD = re.compile(
    r"(?:1000|10\s*\^?\s*\{?3\}?)\s*(?:/|÷|乘以?)\s*[\[({]?\s*(?:t|温度|绝对温度)(?:\s*/\s*k)?[\])}]?"
    r"|(?<!natural )(?<![a-z])log\s*(?:10(?:\s*\(k\))?|\(|k\b)|lg\s*[\[(]?k|常用对数|十进(?:制)?对数"
    r"|(?:以\s*)?(?:10|十)\s*为底|base[\s‑–-]*10\s*(?:log|logarithm)|decimal logarithm|common log"
    r"|(?:二|零|三|多|非一|2|0|3)级(?:动力学|反应)?|(?:zero|second|third|non[- ]?first)[- ]order"
    r"|不同反应|多个反应|不是同一反应|不同的反应|different reactions?|multiple reactions?|not (?:a |the )?same reaction"
    r"|(?:剔除|去除|删除|移除|忽略|舍弃)(?:异常|离群|首|尾|重复|测|数据)?(?:点|值|记录|观测|读数|数据)"
    r"|删点|合并(?:重复|同温|相同温度)|(?:对|将|把)?(?:相同温度|同温|重复测量|复测)[^,。;]{0,16}?(?:取平均|求平均|求均值|平均后|合并后)"
    r"|(?:average|merge|combine) (?:the )?(?:replicates?|duplicates?|repeat(?:ed)? (?:values|measurements)|same.temperature)"
    r"|自动选|最高\s*r|最佳温区|(?:保留|取|选择|筛选)?\s*r\s*\^?2\s*(?:最高|最大|最优)"
    r"|drop (?:outliers|points)|remove (?:outliers|points)|highest r|best r|exclude outliers"
    r"|(?:不用|不采用|不要|不是|不取|非)(?:自然对数|一级|同一反应|arrhenius)|不符合(?:一级|阿伦尼乌斯|arrhenius)"
    r"|(?:不|未|难以)(?:满足|支持|适用)(?:一级|阿伦尼乌斯|arrhenius)|不属于同一反应"
    r"|not (?:a )?first[- ]order|not (?:use |using )?(?:natural log|ln\b)|(?:不同|混合)(?:的)?反应"
    r"|按(?:最高|最大)\s*r|按\s*r\s*2\s*(?:最高|最大)|择优选|筛选最佳|拟合优度最高"
)
NEGATED = re.compile(
    r"(?:禁止|请勿|勿|拒绝|避免|排除|无需|无|不(?:应|得|要|能|是|允许|需要)?)(?:再|使用|用|采用|进行|按|以|作|对|将|把)*\s*$"
    r"|\b(?:not|without|no|avoid|never|reject)(?: using| use| taking| the| a| an| apply)*\s*$"
)
FIT_INTERVAL = re.compile(
    r"(?P<limit>[仅只](?:限于?|在|适用(?:于|在)?|允许在)|规定在|限定(?:于|在)|"
    r"(?:方法|模型|拟合|回归)(?:限定|限制)(?:在|为|于|[:=])?|"
    r"(?:拟合|回归|分析|适用|有效)(?:的)?(?:温区|温度范围|区间|范围)(?:为|是|[:=])?|"
    r"(?:model|fit|method)\s+is\s+(?:only\s+valid|valid\s+only)(?:\s+(?:from|between|for))?|"
    r"(?:fit(?:ting)?|regression)\s+(?:range|interval|limited to|restricted to)(?:\s+is|\s*[:=])?)"
    r"\s*[\[(]?\s*(?P<low>[+-]?\d+(?:\.\d+)?)\s*(?P<first>K|开尔文|°\s*C|摄氏度)?\s*"
    r"(?:至|到|~|～|—|–|-|−|,|to|and)\s*(?P<high>[+-]?\d+(?:\.\d+)?)\s*[\])]?\s*"
    r"(?P<last>K(?![A-Za-z])|开尔文|°\s*C|摄氏度)",
    re.I,
)
ACQUISITION = re.compile(r"采集|记录|测量|实测|观测|采样|测温|采得|收集|原表|原始数据|数据覆盖|取样|仪器|设备|传感器|探头")
FIT_SUBJECT = re.compile(r"拟合|回归|分析方法|动力学|一级反应|模型|arrhenius|阿伦尼乌斯|fit|regression",re.I)


def fit_intervals(reason):
    """Explicit Celsius and kelvin fit limits are compared on an absolute scale."""
    text=unicodedata.normalize("NFKC",reason).replace("−","-")
    for match in FIT_INTERVAL.finditer(text):
        before=re.split(r"[,;。!?\n]",text[:match.start()])[-1]
        after=re.split(r"[,;。!?\n]",text[match.end():])[0]
        if re.search(r"(?:不|并非|不是|未|不能说|不再|并不|并非只|\bnot)\s*$",before,re.I):
            continue
        if not FIT_SUBJECT.search(match["limit"]):
            if ACQUISITION.search(after) or (ACQUISITION.search(before) and not FIT_SUBJECT.search(before)):
                continue
        minimum,maximum = Decimal(match["low"]),Decimal(match["high"])
        if (match["first"] or match["last"]).startswith(("°","摄")):
            minimum+=Decimal("273.15")
        if match["last"].startswith(("°","摄")):
            maximum+=Decimal("273.15")
        yield minimum,maximum


def check_interval(reason,low,high):
    for minimum,maximum in fit_intervals(reason):
        if Decimal(str(low))<minimum or Decimal(str(high))>maximum:
            raise SourceError("ARRHENIUS_INTERVAL","fit_reason",
                              f"所选温区超出依据中限定的 {minimum} 至 {maximum} K，请核对温区和拟合依据。")


def canonical(value):
    text = unicodedata.normalize("NFKC",value).strip().replace("−","-")
    for unit,token in RATES.items():
        if re.fullmatch(rf"(?:{token}\s*\^?\s*-\s*1|1\s*/\s*{token})",text):
            return unit
    return unit_key(value)


def method_issue(value):
    # Scope this synonym to kinetics. Calibration keeps its historical rules.
    normalized = re.sub(r"拒绝\s*(?=加权|固定截距|过原点|外推|反算)", "禁止", value) if isinstance(value,str) else value
    problem = check_reason(normalized)
    if problem:
        return "请提供与同一反应、一级动力学和无权自由截距直线相符的明确依据。"
    text = unicodedata.normalize("NFKC",value).casefold()
    last,denied = 0,False
    for match in BAD_METHOD.finditer(text):
        prefix=text[last:match.start()]
        continuation=prefix.strip() in ("及","和","、","或","与","and","or","nor")
        denied=bool(NEGATED.search(prefix)) or (denied and continuation)
        last=match.end()
        if not denied:
            return f"依据含冲突要求「{match.group()}」，仅支持同一一级反应、自然对数和绝对温度倒数。"
    return None


def positive(value):
    return type(value) in (int,float) and 0<value<=1.7976931348623157e308


def options(request):
    if request.get("fit")!="arrhenius":
        for key in FIELDS:
            if key in request:
                yield issue("ARRHENIUS_ONLY",key,"请先明确选择 Arrhenius 分析。")
        return
    for key in ("x_unit","y_unit"):
        if key in request and not isinstance(request[key],str):
            yield issue("UNIT_INVALID",key,"请明确原始列单位。")
    if (INCOMPATIBLE.intersection(request) or request.get("kind","scatter")!="scatter"
            or isinstance(request.get("x"),list) or isinstance(request.get("y"),list)):
        yield issue("ARRHENIUS_SCOPE","fit","仅支持单个温度列和速率常数列的散点，不混用校准、分段、分组或半宽。")
    for key,required,message in (
        ("same_reaction",True,"须明确所有行是同一反应。"),
        ("reaction_order","first","须明确为一级动力学。"),
        ("transform",TRANSFORM,"请明确使用 1/T 和 ln[k/(1 s⁻¹)]。"),
    ):
        if key not in request:
            yield issue("ARRHENIUS_REQUIRED",key,message)
        elif type(request[key]) is not type(required) or request[key]!=required:
            yield issue("ARRHENIUS_METHOD",key,message)
    if "fit_reason" not in request:
        yield issue("ARRHENIUS_REQUIRED","fit_reason","请给出选择该温区和 Arrhenius 模型的依据。")
    elif problem:=method_issue(request["fit_reason"]):
        yield issue("ARRHENIUS_REASON","fit_reason",problem)
    if "all_temperatures" in request:
        if request["all_temperatures"] is not True or "temperature_range_k" in request:
            yield issue("TEMPERATURE_SCOPE","all_temperatures","全表必须显式为 true，且与指定温区互斥。")
    elif "temperature_range_k" not in request:
        yield issue("ARRHENIUS_REQUIRED","temperature_range_k","请指定开尔文闭区间，或明确采用全部温度。")
    else:
        limits=request["temperature_range_k"]
        if (not isinstance(limits,list) or len(limits)!=2 or not all(positive(z) for z in limits)
                or limits[0]>=limits[1]):
            yield issue("TEMPERATURE_RANGE","temperature_range_k","温区必须是两个由低到高、有限且大于零的 K 数值。")


def validate_axes(temperature,rate):
    for axis,key,allowed in ((temperature,"x_unit",("°C","K")),(rate,"y_unit",RATES)):
        if not axis or "column" not in axis:
            continue
        unit = canonical(axis["unit"])
        location = f"{key} column[{axis['column']}] {axis['header']}"
        if unit not in allowed:
            yield issue("ARRHENIUS_UNIT",location,"温度限 °C 或 K，速率常数限 min⁻¹ 或 s⁻¹。")
            continue
        axis["unit_key"] = unit
        label = unicodedata.normalize("NFKC",axis["quantity"]).replace("−","-")
        if re.search(r"(?:1|1000)\s*/\s*(?:T|温度)|\b(?:log(?:10)?|ln|lg)\s*[\[(]?k|自然对数|倒数",label,re.I):
            yield issue("ARRHENIUS_INPUT",location,"请选原始温度和速率常数，不能重复变换。")
        tokens = re.findall(r"(?<![A-Za-z])(?:°C|K|(?:min|s)\s*\^?\s*-\s*1|1\s*/\s*(?:min|s))(?![A-Za-z0-9])",label)
        if any(canonical(t)!=unit for t in tokens):
            yield issue("ARRHENIUS_UNIT",location,"列名中的温度或速率单位与指定单位不符。")


TEMP_FIELD = re.compile(r"(?:绝对)?温度(?:单位|量纲)|温标|(?:temperature|temp|t)(?:units?|dimension|单位|量纲)")
RATE_FIELD = re.compile(
    r"(?:反应)?速率(?:常数)?(?:单位|量纲)|(?:rate(?:constant)?|k)(?:units?|dimensions?|单位|量纲)"
)
REACTION_FIELD = re.compile(
    r"反应(?:编号|标识符?|名称|代码|代号|编码|id|名)?|reaction(?:id|identifier|name|code|number|no)?"
)
ORDER_FIELD = re.compile(r"(?:反应|动力学|反应动力学)级数|reactionorder|kineticorder|orderofreaction")
FIRST_ORDER = re.compile(r"1(?:\.0+)?|(?:一|1)级(?:反应|动力学)?|(?:first|1st)(?:[-_]?order)?")


def declarations(source,temperature,rate):
    keys = {}
    for index,header in enumerate(source["headers"]):
        name = re.sub(r"[\s_-]","",unicodedata.normalize("NFKC",header)).casefold()
        if TEMP_FIELD.fullmatch(name):
            keys[index]=temperature["unit_key"]
        elif RATE_FIELD.fullmatch(name):
            keys[index]=rate["unit_key"]
        elif REACTION_FIELD.fullmatch(name):
            keys[index]="reaction"
        elif ORDER_FIELD.fullmatch(name):
            keys[index]="order"
    return keys


def observations(snapshot,temperature,rate):
    rows=[]
    fields=declarations(snapshot.source,temperature,rate)
    seen={}
    for line,cells in snapshot.records:
        for index,expected in fields.items():
            raw=cells[index]
            if expected=="reaction":
                valid=(not unresolved_role(raw) and raw.strip().casefold() not in {"unknown","未知"}
                       and raw==seen.setdefault(index,raw))
            elif expected=="order":
                order=re.sub(r"\s+","",unicodedata.normalize("NFKC",raw)).casefold()
                valid=bool(FIRST_ORDER.fullmatch(order))
            else:
                valid=canonical(raw.strip())==expected
            if not valid:
                header=snapshot.source["headers"][index]
                raise SourceError("INCONSISTENT_SOURCE",f"row[{line}].column[{index+1}] {header}",
                                  "全表的反应标识、一级动力学声明和原始单位必须明确且一致。")
        tt,rt = cells[temperature["column"]-1],cells[rate["column"]-1]
        t,k = read_number(tt,line,temperature),read_number(rt,line,rate)
        kelvin = Decimal(tt.strip()) + (Decimal("273.15") if temperature["unit_key"]=="°C" else 0)
        per_s = Decimal(rt.strip()) / (60 if rate["unit_key"]=="min⁻¹" else 1)
        if kelvin<=0:
            raise SourceError("ABSOLUTE_TEMPERATURE",f"row[{line}].column[{temperature['column']}]",
                              "绝对温度必须大于 0 K。")
        if per_s<=0:
            raise SourceError("RATE_NONPOSITIVE",f"row[{line}].column[{rate['column']}]","速率常数必须大于零。")
        tk,ks=represent(kelvin),represent(per_s)
        x,y=represent(1/kelvin),represent(per_s.ln())
        rows.append(dict(source_row=line,temperature_text=tt,rate_text=rt,temperature=t,rate=k,
                         temperature_k=tk,rate_s=ks,x=x,y=y,x_text=str(x),y_text=str(y)))
    return rows


def regress(rows):
    if len(rows)<3:
        raise SourceError("ARRHENIUS_COUNT","temperature_range_k","温区内至少需要三条有效观测。")
    xs=[Decimal(str(row["x"])) for row in rows]
    ys=[Decimal(str(row["y"])) for row in rows]
    if len(set(xs))<2 or len(set(xs))!=len({r["temperature"] for r in rows}):
        raise SourceError("ARRHENIUS_SPAN","x","温区须有至少两种可分辨温度，不能合并不同温度。")
    if len(set(ys))!=len({r["rate"] for r in rows}):
        raise SourceError("ARRHENIUS_PRECISION","y","速率常数经自然对数变换后无法区分。")
    slope,intercept,score,residuals=coefficients(xs,ys)
    check=recheck(xs,ys,slope,intercept,score,residuals)
    if abs(intercept)>1000:
        raise SourceError("ARRHENIUS_A","fit","指前因子超出可表达范围。")
    factor=represent(intercept.exp())
    if factor<=0 or not math.isfinite(factor):
        raise SourceError("ARRHENIUS_A","fit","指前因子不是有限正值。")
    return dict(method="ordinary_least_squares",weights="none",fixed_intercept=False,n=len(rows),
                degrees_of_freedom=len(rows)-2,slope=represent(slope),intercept=represent(intercept),
                slope_unit="K",intercept_unit="1",R=R,R_unit="J mol⁻¹ K⁻¹",
                Ea=represent(-slope*Decimal(str(R))),Ea_unit="J mol⁻¹",A=factor,A_unit="s⁻¹",
                r_squared=represent(score) if score is not None else None,
                r_squared_reason=None if score is not None else "速率常数恒定，变换后的总离差为零，R² 未定义。",
                residuals=[represent(v) for v in residuals],
                fitted=[represent(y-e) for y,e in zip(ys,residuals,strict=True)],
                x_range=[float(min(xs)),float(max(xs))],recheck=check)


def analyze(snapshot,request,temperature,rate):
    try:
        with localcontext() as ctx:
            ctx.prec=80
            all_values=observations(snapshot,temperature,rate)
            full=request.get("all_temperatures",False)
            values=[r["temperature_k"] for r in all_values]
            low,high=(min(values),max(values)) if full else map(float,request["temperature_range_k"])
            check_interval(request["fit_reason"],low,high)
            rows,source_rows,excluded=[],[],[]
            for row,(_,cells) in zip(all_values,snapshot.records,strict=True):
                included = low<=row["temperature_k"]<=high
                reason=None
                if included:
                    rows.append(row)
                else:
                    reason=f"{row['temperature_k']} K 不在指定闭区间 [{low}, {high}] K 内。"
                    excluded.append(dict(source_row=row["source_row"],reason=reason))
                source_rows.append(dict(**row,cells=cells,included=included,exclusion_reason=reason))
            fit=regress(rows)
    except SourceError:
        raise
    except (DecimalException,OverflowError,ValueError) as exc:
        raise SourceError("ARRHENIUS_NUMERIC","fit","换算或拟合超出支持范围，请复核量级。") from exc
    fit.update(reason=request["fit_reason"].strip(),same_reaction=True,reaction_order="first",
               transform=TRANSFORM,temperature=temperature,rate=rate,
               temperature_unit=temperature["unit_key"],rate_unit=rate["unit_key"],
               all_temperatures=full,temperature_range_k=[low,high],included_rows=[r["source_row"] for r in rows],
               excluded_rows=excluded)
    return rows,source_rows,fit
