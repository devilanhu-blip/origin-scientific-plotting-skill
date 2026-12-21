"""Explicit standard selection and unweighted straight-line calibration."""
from decimal import Decimal, DecimalException, localcontext
from hashlib import sha256
import json
import math
import re
import unicodedata

from .source import SourceError, UNKNOWN_UNITS, issue, read_number

ROLE_ACK = ("acknowledge_similar_roles", "similar_roles_sha256")
FIELDS = ("fit_reason", "all_standards", "role_column", "standard_value", "standards_only", *ROLE_ACK)
MIN_STANDARDS = 3
UNRESOLVED_ROLES = {
    "待补充", "待填写", "待确认", "待定", "待核实", "待核对", "待分类", "待确定", "待明确",
    "未分类", "未填写", "未确认", "未确定", "未指定", "未提供", "未标明", "未标注", "未分配",
    "不确定", "不明确", "不明", "角色不明", "角色未知", "角色未定", "缺失", "缺省",
    "tbd", "pending", "unspecified", "unassigned", "unclassified", "notset", "notprovided",
    "n/a", "na", "none", "null", "nan",
}


def unresolved_role(value):
    """Normalize only for detecting placeholders. Actual sample matching is verbatim."""
    text = unicodedata.normalize("NFKC", value).casefold()
    key = "".join(c for c in text if not c.isspace() and unicodedata.category(c) != "Cf")
    return key in UNRESOLVED_ROLES or not key or bool(re.fullmatch(r"[?._/—–-]+", key))

# These expressions catch direct requests only. They do not decide whether
# an experimental method actually justifies a linear response.
NO_BASIS = re.compile(
    r"(?:未|没有|尚未|未能|无)(?:给出|提供|说明|填写)?(?:任何|明确的?)?(?:线性|直线|拟合|实验|方法|模型)*(?:依据|理由|根据)"
    r"|(?:no|missing) (?:fit |fitting )?(?:reason|basis|justification)(?: provided)?"
    r"|not (?:provided|specified|applicable)|n\.?a\.?|tbd|未确定|未经确认|未填写|暂无依据"
)
NO_FIT = re.compile(
    r"(?:禁止|请勿|勿|拒绝|取消|无需|不(?:要|应|允许|支持|适用|需要|进行|做|能|得|可)?)"
    r"(?:进行|采用|使用|做)?(?:线性|直线|任何)?(?:拟合|线性模型|线性回归|标准曲线)"
    r"|(?:只|仅)(?:作|做|画|绘制|保留|显示)?散点(?:图)?(?:$|即可|不拟合)"
    r"|\b(?:no|do not|don't|never|without|skip|forbid|disable|avoid) (?:a |any )?"
    r"(?:(?:linear|straight[- ]line|model) )?(?:fit|fitting|regression|calibration)\b"
    r"|\b(?:scatter(?: plot)? only|only (?:plot )?scatter(?: points)?|linear (?:fit|model) (?:is )?not supported)\b"
)
# These clauses exclude non-standard samples, while still allowing standards to be fitted.
EXCLUDED_SUBJECT = re.compile(
    r"(?:未知样|质控样?|空白样?|非标准样?)(?:均|都)?$|\b(?:unknowns?|qc|blanks?)(?: samples?)? $"
)
EXCLUDED_OBJECT = re.compile(
    r"^(?:未知样|质控|空白|非标准)|^ (?:of )?(?:the )?(?:unknowns?|qc|blanks?|non-standards?)\b"
)
UNSUPPORTED_METHOD = re.compile(
    r"加权|权重拟合|固定(?:零)?截距|截距(?:固定|为零|为0|设为|约束为|锁定)|零截距|无截距"
    r"|(?:通过|过)原点|外推|反算|逆预测|非线性拟合|(?:删除|剔除|排除)(?:异常点|标准点|离群点)"
    r"|\b(?:weighted|weighting|weights|wls|extrapolat(?:e|ed|ing|ion)|inverse (?:calibration|prediction)"
    r"|back[- ]?calculat(?:e|ion|ing)|(?:fixed|zero|no) (?:y[- ])?intercept"
    r"|(?:fix|force|constrain|set) (?:the )?(?:y[- ])?intercept(?: through (?:the )?(?:origin|zero))?"
    r"|intercept (?:is )?(?:fixed|set to|constrained|zero|0)|through (?:the )?(?:origin|zero)"
    r"|non[- ]?linear (?:fit|regression))\b"
)
PROHIBITION = re.compile(
    r"(?:禁止|请勿|勿|无需|无须|避免|无|非|不(?:要|应|允许|支持|需要|进行|做|能|得|可|使用|采用)?)"
    r"(?:进行|采用|使用|做|强制|任何|强行|向外)*$"
    r"|\b(?:no|not|never|without|avoid|forbid|don't|cannot|neither)"
    r"(?: (?:use|using|a|an|the|any|apply|allow|force|forcing|fit|fitting|to|perform))* $"
)


def requests_unsupported_method(phrase, *, inverse=False):
    # A prohibition applies to the action it modifies, not the rest of the
    # sentence. Preserve lists such as "禁止外推和反算" and "no weights or extrapolation".
    previous_end = 0
    prohibited = False
    for match in UNSUPPORTED_METHOD.finditer(phrase):
        prefix = phrase[previous_end:match.start()]
        continuation = prefix.strip() in {"和", "或", "及", "与", "、", "/", "and", "or", "nor",
                                          "and a", "or a", "and an", "or an"}
        suffix = phrase[match.end():]
        negated_after = re.match(r"^(?: is| are)? (?:not (?:allowed|permitted|required|used)|forbidden|prohibited)\b", suffix)
        prohibited = bool(PROHIBITION.search(prefix) or negated_after) or (prohibited and continuation)
        previous_end = match.end()
        # An explicit inverse-calibration request reverses only this one check.
        prediction = inverse and re.fullmatch(r"反算|逆预测|inverse (?:calibration|prediction)|back[- ]?calculat(?:e|ion|ing)",match[0])
        if bool(prediction)==bool(prohibited):
            return True
    return False


def preserve_standards(text):
    """Only normalize the prohibition itself; keep any subsequent instruction."""
    return re.sub(r"(?:禁止|不得|不应|不允许|不要|不能|严禁|不)(?:按|以|依据|根据)?"
                  r"(?:吸光度|响应值?|a)?(?:取值)?(?:范围|区间|大小|阈值)?(?:来)?"
                  r"(?:删除|剔除|排除|去掉|舍弃)(?:任何|部分)?标准(?:点|行|样)?",
                  "保留标准点",text)


def check_reason(value, *, inverse=False):
    if not isinstance(value, str) or len(value) > 500:
        return "请提供不超过 500 字的线性模型依据。"
    text = " ".join(unicodedata.normalize("NFKC", value).casefold().replace("’", "'").split())
    if inverse:
        text=preserve_standards(text)
        text=re.sub(r"(?:未|没有)(?:采用|使用|进行)?(?=加权|外推|固定截距|反算)","不",text)
        text=re.sub(r"(?:超出|超过|超|不在)(?:报告|校准|标准|指定)?(?:范围|区间|限)(?:外|时|部分|的样品|者)?(?:不|不作|不做|禁止|不得)(?:进行)?反算",
                    "限区间内反算",text)
        text=re.sub(r"(?:禁止|不得|严禁|不做|不允许|不要|不)(?:超出?|超过)(?:校准|标准|报告)?(?:范围|区间|限)(?:进行)?外推","禁止外推",text)
        text=re.sub(r"(?:禁止|不得|严禁|不做|不允许|不要|不)(?:进行)?(?:区间|范围|浓度)外推","禁止外推",text)
    text = text.strip(" 。.!?,;:！？")
    if text in UNKNOWN_UNITS or text in {"true", "false", "yes", "no", "是", "否", "无", "暂无", "待填写", "无依据"}:
        return "需要明确的线性模型依据，不能以占位词代替。"
    if not any(char.isalpha() for char in text):
        return "请用文字说明使用直线校准的依据。"
    for phrase in re.split(r"[,;。!?:\r\n]+", text):
        phrase = re.sub(r"(?<=[\u3400-\u9fff]) +(?=[\u3400-\u9fff])", "", phrase.strip())
        if NO_BASIS.fullmatch(phrase):
            return "未提供线性模型依据，请核对实验方法。"
        for match in NO_FIT.finditer(phrase):
            if EXCLUDED_SUBJECT.search(phrase[:match.start()]) or EXCLUDED_OBJECT.match(phrase[match.end():]):
                continue
            return "依据否定了拟合，请重新核对实验方法。"
        if requests_unsupported_method(phrase,inverse=inverse):
            return "依据与全部标准点参与的无权、自由截距直线校准冲突。"
    return None


def validate_calibration(request, source):
    """Do not infer roles or choose a model from a filename or a column name."""
    if "standards_only" in request:
        if request["standards_only"] is not True:
            yield issue("STANDARD_SCOPE", "standards_only", "仅筛标准时请明确选择 true，否则省略该字段。")
        if any(key in request for key in ("fit","fit_reason","all_standards","segments")) or any(
                key.startswith("error_") for key in request if isinstance(key,str)):
            yield issue("STANDARD_SCOPE","standards_only","仅筛标准需要角色列和值，不能同时拟合、声明全表标准、分段或使用半宽。")
        if isinstance(request.get("y"),list) or request.get("kind","scatter")!="scatter":
            yield issue("STANDARD_KIND","standards_only","仅筛标准点只支持单 Y 散点图。")
        yield from validate_roles(request,source)
        return
    if request.get("fit") != "calibration":
        for key in FIELDS:
            if key in request:
                yield issue("CALIBRATION_ONLY", key, "请显式选择 fit=calibration 后指定标准曲线参数。")
        return
    if isinstance(request.get("y"), list):
        yield issue("CALIBRATION_SERIES", "y", "标准曲线需要一个 X 和一个 Y。")
    if request.get("kind", "scatter") != "scatter":
        yield issue("CALIBRATION_KIND", "kind", "标准点使用散点图，拟合线只覆盖标准范围。")
    if "segments" in request:
        yield issue("CALIBRATION_SEGMENTS", "segments", "标准曲线不支持分段。")
    problem = check_reason(request.get("fit_reason"),inverse="inverse" in request)
    if problem:
        yield issue("FIT_REASON", "fit_reason", problem)
    if "all_standards" in request:
        if any(name in request for name in ROLE_ACK):
            yield issue("ROLE_ACK_UNUSED", ROLE_ACK[0], "全表标准没有近似角色可确认。")
        if request["all_standards"] is not True:
            yield issue("ALL_STANDARDS", "all_standards", "全表标准须明确指定 true，混表请使用角色列和值。")
        if "role_column" in request or "standard_value" in request:
            yield issue("STANDARD_SCOPE", "all_standards", "全表标准和角色筛选只能选择一种。")
        return
    yield from validate_roles(request,source)


def validate_roles(request,source):
    header = request.get("role_column")
    if not isinstance(header, str) or header not in source["headers"]:
        yield issue("ROLE_COLUMN", "role_column", "请指定完整的角色列表头。")
    elif header == request.get("x") or header == request.get("y"):
        yield issue("ROLE_COLUMN", "role_column", "角色列不能与 X 或 Y 绑定同一列。")
    value = request.get("standard_value")
    if not isinstance(value, str) or unresolved_role(value) or len(value) > 500:
        yield issue("STANDARD_VALUE", "standard_value", "请明确给出角色列中表示标准的原始文本。")


def role_key(value):
    """Only for warnings. Exact matching remains the sole inclusion rule."""
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(c for c in normalized if not c.isspace() and unicodedata.category(c) != "Cf")


def review_roles(snapshot, request, x, y, rows, excluded):
    target = request.get("standard_value")
    if target is None:
        return {}
    near = {}
    expected = role_key(target)
    for row in excluded:
        role = row["role"]
        if role_key(role) == expected:
            near.setdefault(role, []).append(row["source_row"])
    supplied = any(field in request for field in ROLE_ACK)
    if not near:
        if supplied:
            raise SourceError("ROLE_ACK_UNUSED", ROLE_ACK[0], "当前没有近似角色，请移除旧确认。")
        return {}
    similar = [dict(role=role, count=len(lines), source_rows=lines) for role, lines in near.items()]
    binding = {
        key: snapshot.source.get(key)
        for key in ("source_ref", "sha256", "sheet", "cell_range", "range_sha256")
    }
    if request.get("standards_only"):
        binding["standards_only"] = True
    if "optical" in request:
        binding["optical"]=request["optical"]
    binding.update(x=x, y=y, data_kind=request["data_kind"], reason=request.get("fit_reason","").strip(),
                   role_column=request["role_column"], standard_value=target,
                   standard_rows=[row["source_row"] for row in rows], similar_roles=similar)
    raw = json.dumps(binding, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf8")
    fingerprint = sha256(raw).hexdigest()
    if supplied:
        if request.get("acknowledge_similar_roles") is not True:
            raise SourceError("ROLE_ACK_REQUIRED", ROLE_ACK[0], "需要明确确认按角色原文保留排除。")
        if request.get("similar_roles_sha256") != fingerprint:
            raise SourceError("ROLE_ACK_STALE", ROLE_ACK[1], "确认摘要缺失或已失效，请重新核对当前原行及名单。")
    return dict(similar_roles=similar, similar_roles_sha256=fingerprint, acknowledge_similar_roles=supplied)


def select_standards(snapshot, request, x, y):
    """Preserve excluded cells as recorded. Only included XY pairs enter the fit."""
    header = request.get("role_column")
    index = snapshot.source["headers"].index(header) if header is not None else None
    expected = request.get("standard_value")
    all_rows, standards, excluded = [], [], []
    for line, cells in snapshot.records:
        role = "标准" if index is None else cells[index]
        if unresolved_role(role):
            raise SourceError("ROLE_MISSING", f"row[{line}].column[{index + 1}] {header}",
                              "角色为空或待确认，请核实该行是否参与校准。")
        selected = index is None or role == expected
        reason = None if selected else f"角色「{role}」与指定标准值「{expected}」不匹配。"
        all_rows.append(dict(source_row=line, cells=cells, role=role, included=selected, exclusion_reason=reason))
        if not selected:
            excluded.append(dict(source_row=line, role=role, reason=reason))
            continue
        x_text, y_text = cells[x["column"] - 1], cells[y["column"] - 1]
        standards.append(dict(source_row=line, x_text=x_text, y_text=y_text,
                              x=read_number(x_text, line, x), y=read_number(y_text, line, y)))
    return standards, all_rows, excluded


def filter_standards(snapshot, request, x, y):
    """Select by literal role, without regression, range or rank assumptions."""
    rows, source_rows, excluded = select_standards(snapshot, request, x, y)
    review = review_roles(snapshot, request, x, y, rows, excluded)
    if not rows and review.get("acknowledge_similar_roles") is not False:
        raise SourceError("NO_STANDARDS","standard_value","没有逐字匹配的标准点，请重新核对角色和值。")
    scope = dict(role_column=request["role_column"], standard_value=request["standard_value"],
                 n=len(rows), standard_rows=[r["source_row"] for r in rows], excluded_rows=excluded,
                 reason="仅纳入指定角色列中原文逐字匹配的标准点，不拟合。", **review)
    return rows, source_rows, scope


def check_standard_set(standards, request, x):
    if len(standards) < MIN_STANDARDS:
        location = "standard_value" if "role_column" in request else "all_standards"
        raise SourceError("INSUFFICIENT_STANDARDS", location,
                          f"仅选中 {len(standards)} 条标准，至少需要 {MIN_STANDARDS} 条。")
    if len({row["x"] for row in standards}) < 2:
        raise SourceError("RANK_DEFICIENT", f"x column[{x['column']}] {x['header']}",
                          "全部标准的 X 相同，不能确定斜率。")


def slope_unit(x, y):
    if x == "1":
        return y
    if y == "1" and re.fullmatch(r"[\wµμΩ]+/[\wµμΩ]+", x):
        numerator, denominator = x.split("/")
        return f"{denominator}/{numerator}"
    denominator = x if re.fullmatch(r"[\wµμΩ%°]+", x) else f"({x})"
    numerator = f"({y})" if "/" in y else y
    return f"{numerator}/{denominator}"


def represent(value):
    number = float(value)
    if not math.isfinite(number) or (number == 0 and value != 0):
        raise SourceError("FIT_NUMERIC", "fit", "拟合结果超出可表示的有限双精度范围。")
    return number


def coefficients(xs, ys):
    """Normal equations on exact scaled integers keep small spreads at large offsets."""
    x_scale = 10 ** max(0, -min(v.as_tuple().exponent for v in xs))
    y_scale = 10 ** max(0, -min(v.as_tuple().exponent for v in ys))
    x = [int(v * x_scale) for v in xs]
    y = [int(v * y_scale) for v in ys]
    n, sx, sy = len(x), sum(x), sum(y)
    xx = n * sum(v * v for v in x) - sx * sx
    yy = n * sum(v * v for v in y) - sy * sy
    xy = n * sum(a * b for a, b in zip(x, y, strict=True)) - sx * sy
    slope = Decimal(xy * x_scale) / (xx * y_scale)
    intercept = Decimal(sy * xx - xy * sx) / (n * xx * y_scale)
    r_squared = Decimal(xy * xy) / (xx * yy) if yy else None
    # Compute residuals exactly before division, including exact zeros on a perfect line.
    residuals = [Decimal((n * b - sy) * xx - xy * (n * a - sx)) / (n * xx * y_scale)
                 for a, b in zip(x, y, strict=True)]
    return slope, intercept, r_squared, residuals


def recheck(xs, ys, slope, intercept, r_squared, residuals):
    """Use centered covariance and residual sums independently of the integer formula."""
    n = len(xs)
    x_mean, y_mean = sum(xs) / n, sum(ys) / n
    dx = [v - x_mean for v in xs]
    dy = [v - y_mean for v in ys]
    beta = sum(a * b for a, b in zip(dx, dy, strict=True)) / sum(v * v for v in dx)
    alpha = y_mean - beta * x_mean
    errors = [b - beta * a for a, b in zip(dx, dy, strict=True)]
    total = sum(v * v for v in dy)
    score = 1 - sum(e * e for e in errors) / total if total else None
    scale = max(map(abs, ys))
    tolerance = Decimal("1e-32")
    delta = max(abs(a - b) for a, b in zip(errors, residuals, strict=True))
    if (abs(beta - slope) * (max(xs) - min(xs)) > tolerance * scale
            or abs(alpha - intercept) > tolerance * max(scale, abs(intercept))
            or (score is None) != (r_squared is None)
            or (score is not None and abs(score - r_squared) > tolerance)
            or delta > tolerance * scale):
        raise SourceError("FIT_RECHECK", "fit", "两种算法的复算结果不一致，已停止生成计划。")
    return dict(method="centered_covariance", relative_tolerance=str(tolerance), passed=True,
                slope=float(beta), intercept=float(alpha), r_squared=float(score) if score is not None else None,
                max_abs_residual_difference=str(delta))


def calibrate(snapshot, request, x, y):
    rows, source_rows, excluded = select_standards(snapshot, request, x, y)
    review = review_roles(snapshot, request, x, y, rows, excluded)
    scope = dict(
        reason=request["fit_reason"].strip(), all_standards=request.get("all_standards", False),
        role_column=request.get("role_column"), standard_value=request.get("standard_value"),
        standard_rows=[row["source_row"] for row in rows], excluded_rows=excluded, **review,
    )
    if review and not review["acknowledge_similar_roles"]:
        return rows, source_rows, scope
    check_standard_set(rows, request, x)
    # The source reader already checked decimal-to-double round trips.
    xs = [Decimal(str(row["x"])) for row in rows]
    ys = [Decimal(str(row["y"])) for row in rows]
    try:
        with localcontext() as context:
            context.prec = 80
            slope, intercept, score, residuals = coefficients(xs, ys)
            check = recheck(xs, ys, slope, intercept, score, residuals)
            fitted = [represent(v - e) for v, e in zip(ys, residuals, strict=True)]
            result = dict(
                **scope,
                n=len(rows), degrees_of_freedom=len(rows)-2, weights="none", fixed_intercept=False,
                method="ordinary_least_squares", slope=represent(slope), intercept=represent(intercept),
                slope_unit=slope_unit(x["unit"], y["unit"]), intercept_unit=y["unit"],
                r_squared=represent(score) if score is not None else None,
                r_squared_reason=None if score is not None else "标准响应 Y 为常量，总离差平方和为零，R² 未定义。",
                residuals=[represent(e) for e in residuals], fitted=fitted,
                x_range=[float(min(xs)), float(max(xs))], recheck=check,
            )
    except (DecimalException, OverflowError) as exc:
        raise SourceError("FIT_NUMERIC", "fit", "线性拟合超出计算范围，请核对单位和读数。") from exc
    return rows, source_rows, result
