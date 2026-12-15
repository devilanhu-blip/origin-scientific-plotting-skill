"""Non-executable suggestions for an explicitly selected local source."""
from copy import deepcopy
import re

from .agent_entry import prepare
from .calibration import ROLE_ACK
from .half_width import FIELDS as ERRORS
from .plan import appearance, check_connection, check_label, validate_options, validate_kind
from .selection import ChoiceError, KEYS, request_for, require
from .source import SourceError
from .style_presets import apply_style
from .xlsx_loader import rectangle

OTHER = re.compile(
    r"编号|序号|批号|批次|行号|索引|样品名|姓名|备注|说明|注释|角色|分组|半宽|误差|标准差|不确定度|置信区间"
    r"|(?<![a-z])(?:id|index|no|number|code|batch|note[s]?|comment[s]?|role|group|"
    r"sd|sem|error|uncertainty|half[ _-]?width)(?![a-z])", re.I)
DRIVER = re.compile(r"时间|时刻|温度|浓度|波长|频率|^(?:x|t)$|\b(?:time|temperature|wavelength|frequency|concentration)\b", re.I)
VOLTAGE = re.compile(r"电压|电势|电位|voltage", re.I)
STAGE = re.compile(r"阶段|温程|行程|过程|进程|往返|扫向|方向|段别|分段|程别|stage|phase|direction|cycle",re.I)
ANNOTATION = re.compile(r"\([^()]*\)|（[^（）]*）|\[[^\[\]]*\]|［[^［］]*］")
BINDINGS = {"expected_sha256","expected_range_sha256","cell_range","sheet"}


def suggestions(source):
    """Return alternatives only. Column order, monotonicity and filenames are not intent."""
    result = dict(x=[], y=[], stages=[], excluded=[], choice={}, groups=[])
    if not source:
        return result
    numeric = set(source.get("numeric_columns", []))
    candidates = []
    for col in source["columns"]:
        entry = dict(header=col["header"], column=col["column"])
        quantity = col["quantity"].strip()
        q = ANNOTATION.sub("",quantity).strip() or quantity
        if OTHER.search(q) or re.fullmatch(r"(?:样品|样本|sample|序列|序列号|序)",q,re.I):
            reason = "编号、备注、角色、阶段或误差等辅助列，不自动作坐标。"
        elif STAGE.search(q) and col["segment_candidates"]:
            reason = "量名提示阶段，原表有连续且不重复的分段，须核对边界。"
            result["stages"].append(dict(**entry,reason=reason,segments=deepcopy(col["segment_candidates"])))
        elif col["column"] not in numeric:
            reason = "含非数值或空值，不能将全列直接作为坐标。"
        elif col.get("unit_conflict") or col.get("unit_hints"):
            reason = "单位线索需要先核对。"
        else:
            candidates.append(col)
            continue
        result["excluded"].append(dict(**entry,reason=reason))
    drivers = [c for c in candidates if DRIVER.search(ANNOTATION.sub("",c["quantity"]).strip())]
    selected = drivers[0] if len(drivers)==1 else None
    if selected:
        result["choice"]["x"] = selected["header"]
    groups = {}
    for col in candidates:
        name = col["header"]
        reason = "全列数值，" + ("表头标有 " + col["unit"] if col["unit"] else "仍须确认单位")
        entry = dict(header=name,column=col["column"],unit=col["unit"])
        result["x"].append(dict(**entry,reason=("量名提示可能是自变量，" if col in drivers else "")+reason))
        if col is not selected:
            result["y"].append(dict(**entry,reason=reason))
            if col.get("unit_key"):
                groups.setdefault(col["unit_key"],[]).append(col)
    driver_headers = {d["header"] for d in drivers}
    result["x"].sort(key=lambda c: c["header"] not in driver_headers)
    if selected and len(result["y"])==1:
        result["choice"]["y"] = result["y"][0]["header"]
    for key, cols in groups.items():
        if not 2 <= len(cols) <= 3:
            continue
        labels = [c["quantity"] for c in cols]
        diagnostics, seen = [], {}
        for i, label in enumerate(labels):
            check_label(label, f"labels[{i}]", seen, diagnostics)
        choice = dict(y=[c["header"] for c in cols])
        if not diagnostics:
            choice["labels"] = labels
        if selected:
            choice["x"] = selected["header"]
        if key in ("V","mV","μV","nV","kV") and all(
                VOLTAGE.search(label) or re.search(r"通道|响应|channel|response",label,re.I) for label in labels):
            choice["y_quantity"] = "电压"
        result["groups"].append(dict(choice=choice,unit=cols[0]["unit"],
                                     reason="原列单位相同，请确认量名、图例和是否需要共同比较。"))
    return result


def _style(studio, choice):
    """Validate a style reference even while an axis has not yet been chosen."""
    saved = studio.read_style(choice["style_ref"]) if "style_ref" in choice else None
    preset = choice.get("preset", saved["preset"] if saved else "clean")
    require(not saved or saved["preset"] == preset, "内置风格与预设版本冲突")
    segments, ys = choice.get("segments"), choice.get("y")
    count = len(segments) if segments else len(ys) if isinstance(ys,list) else 1
    if "group_values" in choice:
        count = len(choice["group_values"])
    if isinstance(choice.get("x"),list):
        count = len(choice["x"])
    if "job" in choice:
        count = 2
    if saved and not segments and ys is None and "job" not in choice:
        count = saved["count"]
    kind = choice.get("kind","scatter")
    style = appearance(preset,count,kind,bool(segments))
    if choice.get("fit") in ("calibration","arrhenius"):
        style["fit_line"] = dict(color="#D55E00",line="solid",line_width=1.5)
    if set(choice).intersection(ERRORS) or "error_columns" in choice:
        style["error_color"] = style["color"]
    apply_style(style,dict(kind=kind,series=count),choice,saved)
    return saved


def _draft(studio, request):
    source = studio.source
    require(source and type(request) is dict, "请先选择原表并提供草稿选项")
    require(not set(request)-KEYS-BINDINGS and not set(request).intersection(ROLE_ACK),
            "草稿不能含未知字段、路径、授权或近似角色确认")
    require(request.get("expected_sha256",source["sha256"])==source["sha256"],"草稿来源摘要不一致")
    choice = deepcopy({k:v for k,v in request.items() if k not in BINDINGS})
    if source.get("simulated"):
        choice.setdefault("data_kind","SIMULATED")
    # Validate UI field types even if the workbook is still waiting for a region.
    request_for(dict(source,format="csv"),choice)
    problems = list(validate_options(choice))
    if problem := validate_kind(source,choice):
        problems.append(problem)
    check_connection(choice,problems)
    problems = [p for p in problems if p["code"] not in {"CONNECT_REQUIRED","REASON_REQUIRED","ARRHENIUS_REQUIRED","JOB_REQUIRED"}]
    if problems:
        raise ChoiceError(problems[0]["reason"],diagnostics=problems)
    saved = _style(studio,choice)
    sheet, area = request.get("sheet"), request.get("cell_range")
    book = source.get("format")=="xlsx"
    if "sheet" in request or "cell_range" in request:
        require(book and not source.get("cell_range"),"工作表和区域只能为尚未选区的工作簿指定一次")
        if "sheet" in request:
            require(any(s["name"]==sheet and not s["hidden"] for s in source["sheets"]),"工作表不存在或不可见")
        if "cell_range" in request:
            require(isinstance(area,str) and area.strip(),"请提供矩形选区")
            rectangle(area,"cell_range",selection=True)
        if sheet and area:
            studio.select_range(studio.session_id,sheet,area)
            source = studio.source
    if "expected_range_sha256" in request:
        require(source.get("range_sha256") and source["range_sha256"]==request["expected_range_sha256"],
                "选区与草稿摘要不一致")
    waiting = book and not source.get("cell_range")
    bound = dict(choice,expected_sha256=source["sha256"]) if waiting else request_for(source,choice)
    result = prepare(studio.path,bound,runs=studio.runs)
    if not result["source"] or result["source"]["sha256"]!=source["sha256"]:
        raise ChoiceError("原表已变化或无法读取",diagnostics=result["diagnostics"])
    seed = dict(draft=True,plan_id=None,choice=choice,missing=[],suggestions=suggestions(source),diagnostics=[])
    if saved:
        seed.update(preset=saved["preset"],preset_name=saved["name"])
        seed["choice"]["preset"] = saved["preset"]
    if book:
        seed.update(sheet=source.get("sheet") or sheet,cell_range=source.get("cell_range") or area)
    if waiting:
        for field in ("sheet","cell_range"):
            if not seed[field]:
                seed["missing"].append(field)
    problems = list(result["diagnostics"])
    if waiting:
        check_connection(choice,problems)
        if choice.get("fit")=="calibration":
            require(not isinstance(choice.get("y"),list) and not set(choice).intersection(ERRORS)
                    and "segments" not in choice and choice.get("kind","scatter")=="scatter",
                    "标准曲线只能使用单 Y、无半宽且不分段的散点图")
    missing_codes = dict(CONNECT_REQUIRED="connect", REASON_REQUIRED="connect_reason", FIT_REASON="fit_reason",
                         ROLE_COLUMN="role_column",STANDARD_VALUE="standard_value",ERROR_COLUMN="error_column")
    for problem in problems:
        code, loc = problem["code"],problem["location"]
        field = loc.split(" ",1)[0]
        nested = re.search(r"(?:^| )(error_columns\[[01]\]\.(?:unit|header|source|definition))(?= |$)",loc)
        if "error_columns" in choice and nested:
            field = nested[1]
            if code=="ERROR_COLUMN":
                raise ChoiceError(f"{field} {problem['reason']}",diagnostics=problems)
        elif code=="UNIT_REQUIRED":
            # A worksheet cell address may precede the request field.
            field = re.search(r"(x_unit|y_unit|error_unit) column\[",loc)[1]
        if code=="JOB_REQUIRED":
            seed["missing"].append(loc)
        elif code=="JOB_SPECIES_REQUIRED":
            seed["missing"].append("job.species_basis")
        elif code in {"RANGE_REQUIRED","NATIVE_MIN_ROWS","R_SQUARED_UNDEFINED"}:
            pass
        elif code=="SIMILAR_ROLES":
            seed["missing"].append("acknowledge_similar_roles")
            problem={k:v for k,v in problem.items() if k not in ("pending_seed","similar_roles_sha256")}
        elif code in {"DATA_KIND_REQUIRED","AXIS_REQUIRED","UNIT_REQUIRED","X_QUANTITY_REQUIRED","Y_QUANTITY_REQUIRED",
                      "LABELS_REQUIRED","ERROR_DESCRIPTION","GROUP_REQUIRED","ARRHENIUS_REQUIRED"} and field not in choice:
            seed["missing"].append(field)
        elif code in missing_codes and missing_codes[code] not in choice:
            seed["missing"].append(missing_codes[code])
        else:
            raise ChoiceError(problem["reason"],diagnostics=problems)
        seed["diagnostics"].append(problem)
    seed["missing"] = list(dict.fromkeys(seed["missing"]))
    return seed


def draft(studio,request):
    """Build a display-only seed. Never create an offer or import an execution backend."""
    studio.cancel()
    studio.proposal = None
    try:
        seed = _draft(studio,request)
    except SourceError as exc:
        raise ChoiceError(str(exc),diagnostics=[exc.diagnostic]) from exc
    studio.proposal = (studio.session_id,deepcopy(seed))
    return seed
