"""Explicit, same-unit, symmetric absolute Y half-widths from the input table."""
import math
import re
import unicodedata

from .source import SourceError, UNKNOWN_UNITS, issue, read_number, unit_key


FIELDS = ("error_column", "error_unit", "error_source", "error_definition")
KIND = "symmetric_absolute_y_half_width"
HALF_WIDTH = re.compile(r"半[宽寬]|half[\s_-]*width|[±]|\+/-")
UNRESOLVED = re.compile(
    r"待(?:填写|补充|确认|核实|定|明确)|未知(?!样|试样)|不详|未(?:说明|确定|确认|定义|提供|给出|给定|填写|标注)"
    r"|不明(?:确)?|不清楚|不知道|(?:没有|无)(?:来源|定义|依据)|(?:来源|定义|依据)(?:缺失|暂缺|未填)"
    r"|(?<![a-z])(?:unknown(?! samples?\b)|undefined|unspecified|unconfirmed|unavailable|not (?:known|specified|provided|"
    r"defined|supplied|available|given)|tbd|pending|n/a|none|null|no (?:source|definition))(?![a-z])"
)
DENIED_WIDTH = re.compile(
    r"(?:不是|并非|不采用|不用|不使用|不表示|不代表|非)(?:同单位的?|对称|绝对|y|的)*半[宽寬]"
    r"|不(?:画|显示|绘制)误差|不(?:是|为)对称|非绝对半宽"
    r"|\b(?:not|no|without|do not use) (?:(?:a|an|the|symmetric|absolute|y) )*half[ _-]*width"
    r"|\bno error bars?\b"
)
BOUND_HEADER = re.compile(r"上界|下界|上限|下限|(?:upper|lower)[ _-]+(?:bound|limit)")
INCOMPATIBLE = re.compile(
    r"标准(?:偏?差|误(?:差)?)|置信(?:区间|限|度)|相对(?:的|y|标准)*(?:误差|偏差|半宽|不确定度|标准差|百分比|量)|百分(?:数|比|率)(?:误差|半宽)?"
    r"|单(?:侧|向|边)|(?:仅|只)(?:画|绘制|显示|给出|取|包括|包含|计算|提供|保留|有|用|向)*[正负上下](?![正负上下])(?:方?向|侧|端|限|半宽)?"
    r"|(?<![正负上下])[正负上下](?:方?向|侧)半宽|(?:上下|正负|两侧|双侧)(?:误差棒?|半宽|宽度|幅度|端点)?(?:值)?(?:不同|不等|不一致|不相等|不相同)"
    r"|权重|加权|全宽|不对称|非对称|方差"
    r"|(?<![a-z])(?:one|single)[ _-]*(?:sided|direction)|(?<![a-z])(?:positive|negative|upper|lower)[ _-]+(?:y[ _-]+)?"
    r"(?:half[ _-]*width|error|side|only)|\bonly (?:show |plot |draw )?(?:positive|negative|upper|lower)\b"
    r"|(?<![a-z])(?:sd|se|sem|std|stdev|stddev|stderr|ci|rsd|rse|cv|variance|weights?|weighted|weighting"
    r"|standard[ _-]+(?:deviation|error)|confidence[ _-]+(?:interval|limit)|relative|percent(?:age)?[ _-]+error"
    r"|full[ _-]*width|asymmetric|non[ _-]*symmetric)(?![a-z])"
    r"|\d+(?:\.\d+)?\s*%|%\s*(?:of|读数|误差)"
)
NEGATION = re.compile(
    r"(?:不是|并非|不作|不用作|不作为|不按|不用于|不做|不进行|不使用|不采用|未使用|未采用|未用|非|禁止|无需|不|无)"
    r"(?:任何|统计|相对|满量程的?)?$|\b(?:not|no|without)(?: a| an| the| used as| full[- ]scale)?[ _-]+$"
)


def normalize(text):
    normalized = " ".join(unicodedata.normalize("NFKC", text).casefold().split())
    # Allow spaces around the Y symbol in Chinese, preserving English word boundaries.
    return re.sub(r"(?<=[\u3400-\u9fff]) (?=[\u3400-\u9fffy])|(?<=y) (?=[\u3400-\u9fff])", "", normalized)


def missing_description(value):
    if not isinstance(value, str) or len(value) > 500:
        return True
    text = normalize(value).strip(" .。:;，,!?")
    return (text in UNKNOWN_UNITS or text in {"无", "暂无", "true", "false", "yes", "no", "是", "否"}
            or bool(UNRESOLVED.search(text)) or not any(char.isalpha() for char in text))


def unsupported_description(text):
    text = normalize(text)
    direct = UNRESOLVED.search(text) or DENIED_WIDTH.search(text)
    if direct:
        return direct.group()
    # A pair of explicitly stated directions is compatible with symmetric bars.
    text = re.sub(r"\b(?:positive and negative|negative and positive|upper and lower|lower and upper)\b", "both", text)
    previous_end = 0
    negated = False
    for match in INCOMPATIBLE.finditer(text):
        prefix = match.string[previous_end:match.start()]
        continuation = prefix.strip() in {"、", "或", "和", "及", "/", "or", "and", ",", ", or", ", and"}
        negated = bool(NEGATION.search(prefix)) or (negated and continuation)
        if not negated:
            return match.group()
        previous_end = match.end()
    return None


def validate_error(request, column, y):
    if isinstance(request.get("y"), list):
        yield issue("ERROR_SERIES", "y", "逐点绝对半宽仅支持单个 Y 列。")
    if request.get("fit") == "calibration":
        yield issue("ERROR_FIT", "fit", "本版不支持同时请求标准曲线和半宽，不能把半宽作权重。")
    for key, label in (("error_source", "半宽来源"), ("error_definition", "半宽定义")):
        value = request.get(key)
        if missing_description(value):
            yield issue("ERROR_DESCRIPTION", key, f"请提供明确的{label}，最多 500 字。")
            continue
        conflict = unsupported_description(value)
        if conflict:
            yield issue("ERROR_MEANING", key, f"「{conflict}」不符合直接给定的对称绝对 Y 半宽。")
        elif key == "error_definition":
            text = normalize(value)
            if not HALF_WIDTH.search(text) or HALF_WIDTH.fullmatch(text.strip(" .。")):
                yield issue("ERROR_DEFINITION", key, "请明确说明这是与 Y 同单位的对称绝对半宽。")
    if column is None:
        header = request.get("error_column")
        if isinstance(header, str) and (unsupported_description(header) or BOUND_HEADER.search(normalize(header))):
            yield issue("ERROR_MEANING", "error_column", f"表头「{header}」与对称绝对半宽冲突。")
        return
    header = column["header"]
    location = f"error_column column[{column['column']}] {header}"
    if header == request.get("x") or header == request.get("y"):
        yield issue("ERROR_COLUMN_ALIAS", location, "半宽必须来自不同于 X、Y 的独立列。")
    conflict = unsupported_description(header)
    if conflict or BOUND_HEADER.search(normalize(header)):
        yield issue("ERROR_MEANING", location, f"表头「{header}」与对称绝对半宽冲突。")
    if y:
        unit, target = column["unit"], y["unit"]
        if unit_key(unit) != unit_key(target):
            yield issue("ERROR_UNIT", location, f"半宽单位 {unit} 与 Y 单位 {target} 不一致，不自动换算。")


def dual_options(request):
    if "error_columns" not in request:
        return
    fields = request["error_columns"]
    ys = request.get("y")
    if not isinstance(ys,list) or len(ys)!=2 or not isinstance(fields,list) or len(fields)!=2:
        yield issue("ERROR_PAIR_COUNT","error_columns","分别指定两个 Y 及其各自的半宽列与定义。")
        return
    if set(request).intersection((*FIELDS,"segments","fit","standards_only","group_by","group_values")) or isinstance(request.get("x"),list):
        yield issue("ERROR_PAIR_SCOPE","error_columns","双半宽仅支持同一 X、两个 Y，不可与旧半宽、拟合、筛选、分组或分段混用。")
    used = [request.get("x"),*ys]
    for i,item in enumerate(fields):
        where = f"error_columns[{i}]"
        if (not isinstance(item,dict) or set(item)-{"header","unit","source","definition"}
                or not {"header","source","definition"} <= set(item)
                or any(not isinstance(v,str) or not v.strip() or len(v)>500 for v in item.values())):
            yield issue("ERROR_PAIR_FIELDS",where,"每个半宽需要完整表头、来源、定义，单位可选。")
            continue
        if item["header"] in used:
            yield issue("ERROR_COLUMN_ALIAS",where,"两列半宽必须互不相同，且不可复用任一 X 或 Y 列。")
        used.append(item["header"])


def _limits(y,token,line,column):
    h = read_number(token,line,column)
    location = f"row[{line}].column[{column['column']}] {column['header']}"
    if h < 0:
        raise SourceError("ERROR_NEGATIVE", location, "半宽必须非负，请核对原表。")
    lower,upper = y-h,y+h
    if not math.isfinite(lower) or not math.isfinite(upper):
        raise SourceError("ERROR_BOUNDS", location, "Y−h 或 Y+h 超出有限双精度范围。")
    if h > 0 and not lower < y < upper:
        raise SourceError("ERROR_RESOLUTION", location,
                          "非零半宽在当前 Y 量级下至少一端因双精度舍入与 Y 重合。"
                          "请复核量级，或依据明确的相对基准另行计算并保留原始读数。")
    return h,lower,upper


def _metadata(column,source,definition,unit):
    result = dict(**column,kind=KIND,source=source.strip(),definition=definition.strip())
    if column["unit"]!=unit:
        result.update(input_unit=column["unit"],unit=unit)
    return result


def bind_dual(snapshot, request, columns, data, chart):
    lines = snapshot.source["record_lines"]
    chart.update(error_kind=KIND,error_columns=[c["column"] for c in columns])
    data["errors"] = []
    for i,(axis,column,item) in enumerate(zip(data["ys"],columns,request["error_columns"],strict=True)):
        data["errors"].append(_metadata(column,item["source"],item["definition"],axis["unit"]))
        data["error_bindings"].append(dict(
            id=f"e{i+1}",parent_id=f"y{i+1}",parent_plot=2*i+1,error_plot=2*i+2,
            y_column=axis["column"],error_column=column["column"],first=1,last=len(lines),
            start=lines[0],end=lines[-1],source_rows=list(lines)))
    for row,(line,cells) in zip(data["rows"],snapshot.records,strict=True):
        row.update(hs=[],hs_text=[],lowers=[],uppers=[])
        for y,column in zip(row["ys"],columns,strict=True):
            token = cells[column["column"]-1]
            h,lower,upper = _limits(y,token,line,column)
            for field,value in (("hs",h),("hs_text",token),("lowers",lower),("uppers",upper)):
                row[field].append(value)


def bind_error(snapshot, request, column, data, chart):
    """Bind each parent's inclusive worksheet range to the same physical CSV records."""
    rows = data["rows"]
    index = column["column"] - 1
    for row, (line, cells) in zip(rows, snapshot.records, strict=True):
        token = cells[index]
        h,lower,upper = _limits(row["y"],token,line,column)
        row.update(h=h, h_text=token, lower=lower, upper=upper)
    data["error"] = _metadata(column,request["error_source"],request["error_definition"],data["y"]["unit"])
    chart.update(error_column=column["column"], error_kind=KIND)
    parents = chart.get("segments") or [dict(id="y1", first=1, last=len(rows))]
    for i, parent in enumerate(parents):
        first, last = parent["first"], parent["last"]
        source_rows = [r["source_row"] for r in rows[first - 1:last]]
        data["error_bindings"].append(dict(
            id=f"e{i+1}", parent_id=parent["id"], parent_plot=2*i+1, error_plot=2*i+2,
            y_column=data["y"]["column"], error_column=column["column"], first=first, last=last,
            start=source_rows[0], end=source_rows[-1], source_rows=source_rows,
        ))
