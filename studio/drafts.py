"""Non-executable suggestions for an explicitly selected local source."""
from copy import deepcopy
import re

from .agent_entry import prepare
from . import width_advice, requirements
from .calibration import ROLE_ACK
from .choices import _number, column_kind, purpose_defaults, quantity_title
from .half_width import FIELDS as ERRORS
from .inverse import IDENTIFIERS
from .plan import appearance, check_connection, check_label, validate_options, validate_kind, valid_label
from .scientific_checks import QUANTITIES, STANDARD, key as field_key, norm
from .selection import ChoiceError, KEYS, request_for, require
from .source import SourceError, describe
from .style_presets import apply_style
from .structure_advice import structures
from .xlsx_loader import rectangle

VOLTAGE = re.compile(r"电压|电势|电位|voltage", re.I)
BINDINGS = {"expected_sha256","expected_range_sha256","cell_range","sheet"}
CALIBRATION_SIGNALS={"响应","响应信号","信号响应","响应值","峰面积","峰高","响应电压","电压响应","响应电流","电流响应","信号电压","信号电流",
                     "response","responsevalue","peakarea","peakheight","responsesignal",
                     "responsevoltage","voltageresponse","responsecurrent","currentresponse",
                     "signalvoltage","signalcurrent"}


def _evidence(col,kind,lines,reason,**extra):
    record=dict(kind=kind,header=col["header"],column=col["column"],
                source_rows=list(lines),reason=reason,**extra)
    if "excel_column" in col:
        record.update(header_cell=col["header_cell"],cell_refs=[f"{col['excel_column']}{n}" for n in lines])
    return record


def _facts(source,selected,given,included):
    for fact in source.get("selection_facts",[]):
        col=source["columns"][fact["column"]-1]
        role=fact["role"]
        if role in ("axis","overlap") and selected and col!=selected:
            continue
        if role=="overlap":
            if isinstance(given.get("x"),list) or given.get("job") or given.get("fit")=="arrhenius":
                continue
            ys=given.get("y")
            chosen=ys if isinstance(ys,list) else [ys] if ys else []
            points=[(n,i) for n,i in fact["points"] if (included is None or n in included)
                    and (not chosen or source["headers"][i-1] in chosen)]
            if len(points)<2:
                continue
            lines=[n for n,_ in points]
            text="、".join(f"第 {i} 列原行 {n}" for n,i in points)
            hint="仅所检样本。" if fact["truncated"] else ""
            scope="本次纳入行" if included is not None else "原表线索，不代表已纳入"
            yield _evidence(col,"overlap",lines,hint+scope+"。"+text+" 的候选坐标重合。",
                            points=[dict(source_row=n,column=i,header=source["headers"][i-1]) for n,i in points],
                            checked_rows=fact["checked_rows"],truncated=fact["truncated"])
            continue
        for item in fact["items"]:
            value=item["value"]
            lines=item["source_rows"]
            count=item["count"]
            if role=="axis" and included is not None:
                lines=[n for n in lines if n in included]
                if len(lines)<2:
                    continue
                count=len(lines)
            loc="、".join(str(n) for n in lines)
            if role=="axis":
                kind="repeat"
                scope="本次纳入行" if included is not None else "原表线索，不代表已纳入"
                message=f"{scope}。原行 {loc} 的数值均为 {value}，不自动平均。"
                if included is not None and item["count"]>len(item["source_rows"]):
                    message+="仅列已核对的部分原行。"
            elif role=="role":
                kind="standards"
                if given.get("role_column")==col["header"] and "standard_value" in given:
                    scope="与指定标准原文相同。" if value==given["standard_value"] else "与指定标准原文不同，按逐字规则排除，须核对。"
                else:
                    scope="请核对样品角色和纳入范围。"
                message=f"原文「{value}」有 {count} 条，原行 {loc}。"+scope
            elif role=="cycle":
                kind="cycle"
                message=f"圈值「{value}」见原行 {loc}。确认圈界，不能擅自跨圈连接。"
            else:
                kind="interleaved" if fact["interleaved"] else "sample"
                message=("样品交错。" if fact["interleaved"] else "")+f"「{value}」见原行 {loc}，请确认是否按样品分组。"
            if count>len(lines):
                message+=f"仅列前 {len(lines)} 个原行号。"
            if fact["truncated"]:
                message="仅所检样本。"+message
            yield _evidence(col,kind,lines,message,value=value,count=count,
                            checked_rows=fact["checked_rows"],truncated=fact["truncated"])


def _calibration_hint(source,given,result):
    """Use bounded role evidence, never an inferred coordinate or analysis binding."""
    explicit="inverse" in given
    if not explicit:
        if (given.get("fit") not in (None,"calibration") or
                any(k in given for k in ("replicates","partition","group_by","segments"))):
            return False
        names={field_key(quantity_title(c["quantity"])) for c in source.get("columns",[])}
        if not (names & (IDENTIFIERS-{"id","编号"}) and
                any(n.endswith(("浓度","concentration")) for n in names) and
                any(n.endswith(("吸光度","absorbance")) or n in CALIBRATION_SIGNALS for n in names)):
            return False
    for fact in source.get("selection_facts",[]):
        if fact["role"]!="role":
            continue
        col=source["columns"][fact["column"]-1]
        if given.get("role_column") and given["role_column"]!=col["header"]:
            continue
        standard=next((i for i in fact["items"] if STANDARD.fullmatch(field_key(i["value"]))
                       or field_key(i["value"]) in ("标液","标准样品","标准溶液","standardsample","standardsolution")),None)
        unknown=next((i for i in fact["items"] if re.fullmatch(
            r"未知(?:样|样品|液|样本)?|待测(?:样|样品|液)?|unknown(?:sample)?",field_key(i["value"]))),None)
        if not standard or not unknown:
            continue
        items=(standard,unknown)
        lines=sorted(i["source_rows"][0] for i in items)
        note="仅所检样本。" if fact["truncated"] else ""
        note+="、".join(f"原行 {i['source_rows'][0]}「{i['value']}」" for i in items)+"。"
        if explicit:
            note+="已请求反算。仅标准点参与拟合，未知样逐一核对样号、响应、范围和稀释倍数。"
        elif given.get("standards_only") or given.get("fit")=="calibration":
            note+="仅纳入角色原文匹配的标准点，未知样不参与拟合。"
        else:
            prompt="请选择仅画标准点、线性拟合或反算未知样。反算前请核对编号与范围。"
            note+=prompt
            result["decisions"].append(dict(field="fit",reason=prompt))
        result["evidence"].append(_evidence(col,"calibration_scope",lines,note,
                                             checked_rows=fact["checked_rows"],truncated=fact["truncated"]))
        return True
    # Even if a chosen role uses custom codes or lies beyond the scan limit,
    # an explicit inverse request never needs generic full-column XY guesses.
    return explicit


def _rank_scan(source,given,columns,ordered):
    """Only reorder existing X alternatives with evidence for both variation and constancy."""
    if "x" in given or "y" in given or given.get("fit") or given.get("standards_only"):
        return
    names={c["column"]:field_key(quantity_title(c["quantity"])) for c in columns}
    if not any(n.endswith(("吸光度","absorbance")) for n in names.values()):
        return
    waves=[i for i,n in names.items() if n.endswith(("波长","wavelength"))]
    if len(waves)!=1 or sum(n.endswith(("浓度","concentration")) for n in names.values())!=1:
        return
    count=source.get("row_count",0)
    constants={f["column"] for f in source.get("selection_facts",[])
               if f["role"]=="axis" and not f["truncated"] and f["checked_rows"]==count
               and names.get(f["column"],"").endswith(("浓度","concentration"))
               and any(item["count"]==count for item in f["items"])}
    if not constants:
        return
    wave=waves[0]
    preview=[(_number(row[wave-1]),line) for row,line in
             zip(source.get("preview",[]),source.get("preview_rows",[]))]
    observed={value:line for value,line in preview if value is not None}
    if len(observed)<2:
        return
    i=next(i for i,c in enumerate(ordered) if c["column"]==wave)
    first=next(i for i,c in enumerate(ordered) if c["column"] in constants)
    if first<i:
        candidate=ordered.pop(i)
        a,b=list(observed.values())[:2]
        candidate["reason"]=f"原行 {a} 和 {b} 的波长不同，浓度列恒定。请核对是否按波长作图。"
        ordered.insert(first,candidate)


def suggestions(source, given=None, *, included=None):
    """Return alternatives only. Column order, monotonicity and filenames are not intent."""
    given=given or {}
    result = dict(x=[], y=[], stages=[], excluded=[], choice={}, groups=[],evidence=[],decisions=[],structures=[],dual_widths=[])
    if not source:
        return result
    if isinstance(given.get("job"),dict):
        # This sheet supplies observations, not the composition axis.
        job=given["job"]
        fraction={"ligand":"配体","metal":"金属"}.get(job.get("fraction"),"所选组分")
        reading=job.get("reading",{})
        for col in source["columns"]:
            if col["header"]==reading.get("absorbance"):
                result["evidence"].append(_evidence(col,"derived",source.get("preview_rows",[])[:3],
                    f"所选原始吸光度列。横轴为{fraction}物质的量分数，须与配方表按组别和样号配对计算。"))
            if col["header"]==reading.get("wavelength"):
                result["evidence"].append(_evidence(col,"condition",source.get("preview_rows",[])[:3],
                    "波长为本次测量条件，请核对各组原始读数。"))
        return result
    if _calibration_hint(source,given,result):
        return result
    result["structures"]=structures(source,given)
    numeric = set(source.get("numeric_columns", []))
    candidates = []
    for col in source["columns"]:
        entry = dict(header=col["header"], column=col["column"])
        role=column_kind(col)
        if role in ("metadata","error","sample","role","cycle"):
            reason = "编号、备注、角色、阶段或误差等辅助列，不自动作坐标。"
        elif role=="stage" and col["segment_candidates"]:
            reason = "量名提示阶段，原表有连续且不重复的分段，须核对边界。"
            result["stages"].append(dict(**entry,reason=reason,segments=deepcopy(col["segment_candidates"])))
            for part in col["segment_candidates"]:
                start,end=part["start"],part["end"]
                result["evidence"].append(_evidence(col,"stage",[start,end],
                    f"原行 {start}–{end} 为「{part['label']}」，请核对分段边界。"))
        elif role=="stage":
            reason="阶段列不作默认坐标，未发现可直接采用的连续分段。"
        elif col["column"] not in numeric:
            reason = "含非数值或空值，不能将全列直接作为坐标。"
        elif col.get("unit_conflict") or col.get("unit_hints"):
            reason = "单位线索需要先核对。"
        else:
            candidates.append(col)
            continue
        result["excluded"].append(dict(**entry,reason=reason))
        result["evidence"].append(_evidence(col,"excluded",[],reason))
    drivers = [c for c in source["columns"] if column_kind(c)=="axis"]
    selected=next((c for c in candidates if c["header"]==given.get("x")),None)
    if "x" not in given and len(drivers)==1 and drivers[0] in candidates:
        selected=drivers[0]
    bound_y=given.get("y")
    if selected and (selected["header"] in (bound_y if isinstance(bound_y,list) else [bound_y])):
        selected=None
    if selected:
        if selected in drivers and len(drivers)==1:
            result["choice"]["x"] = selected["header"]
        reason="按已指定的 X 列核对。" if "x" in given else "量名提示可能的 X 列，仍需核对。"
        if given.get("fit")=="arrhenius":
            reason="请核对原始温度输入和单位。此分析横轴为绝对温度的倒数 1/T，纵轴为换算后速率比值的自然对数。"
        lines=[n for n in source.get("preview_rows",[])[:3] if included is None or n in included]
        result["evidence"].append(_evidence(selected,"axis",lines,
            reason))
    result["evidence"].extend(_facts(source,selected,given,included))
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
    _rank_scan(source,given,candidates,result["x"])
    if selected and len(result["y"])==1 and not bound_y:
        result["choice"]["y"] = result["y"][0]["header"]
    for key, cols in groups.items():
        if isinstance(bound_y,list):
            mapped={c["header"]:c for c in cols}
            if any(h not in mapped for h in bound_y):
                continue
            cols=[mapped[h] for h in bound_y]
        elif bound_y:
            continue
        if not 2 <= len(cols) <= 3:
            continue
        labels = list(given["labels"]) if isinstance(given.get("labels"),list) else [c["quantity"] for c in cols]
        diagnostics, seen = [], {}
        for i, label in enumerate(labels):
            check_label(label, f"labels[{i}]", seen, diagnostics)
        choice = dict(y=[c["header"] for c in cols])
        if not diagnostics:
            choice["labels"] = labels
        if selected:
            choice["x"] = selected["header"]
        names=[quantity_title(c["quantity"]) for c in cols]
        meanings={k for name in names for k,p in QUANTITIES.items() if re.search(p,norm(name))}
        if len(meanings)>1:
            continue
        if given.get("y_quantity"):
            choice["y_quantity"]=given["y_quantity"]
        elif key in ("V","mV","μV","nV","kV") and all(
                VOLTAGE.search(label) or re.search(r"通道|响应|探头|电极|channel|response|probe|electrode",label,re.I) for label in names):
            choice["y_quantity"] = "电压"
        result["groups"].append(dict(choice=choice,unit=cols[0]["unit"],
                                     reason="原列单位相同，请确认量名、图例和是否需要共同比较。"))
    result["dual_widths"]=width_advice.suggestions(source,given,result["groups"])
    if source.get("format")=="xlsx" and not source.get("cell_range"):
        result["decisions"]=[dict(field="sheet",reason="请选择可见工作表。"),
                             dict(field="cell_range",reason="请明确含表头的值区。")]
    elif not given.get("job"):
        for field,label in (("x","横坐标"),("y","需要比较的响应")):
            if not given.get(field):
                result["decisions"].append(dict(field=field,reason=f"请根据原表确认{label}。"))
        if (isinstance(given.get("y"),list) or result["groups"] and not given.get("y")) and not given.get("y_quantity"):
            result["decisions"].append(dict(field="y_quantity",reason="核对各列是否为同一物理量，并确认共同量名。"))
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
    if "partition" in choice and "groups" in choice["partition"]:
        count=len(choice["partition"]["groups"])
    if "phases" in choice and "values" in choice["phases"]:
        count=2*len(choice["phases"]["values"])
    if "replicates" in choice:
        count=1
    if not segments and ys is None and not {"job","group_values","x_quantity"}&choice.keys():
        if saved:
            count = saved["count"]
        elif "style_order" in choice:
            count = len(choice["style_order"])
    kind = choice.get("kind","scatter")
    style = appearance(preset,count,kind,bool(segments))
    if choice.get("fit") in ("calibration","arrhenius"):
        style["fit_line"] = dict(color="#D55E00",line="solid",line_width=1.5)
    if (set(choice).intersection(ERRORS) or "error_columns" in choice or
            choice.get("replicates",{}).get("mode") in ("mean_sd","mean_sem")):
        style["error_color"] = style["color"]
    apply_style(style,dict(kind=kind,series=count),choice,saved)
    return saved


def _draft(studio, request):
    source = studio.source
    require(source and type(request) is dict, "请先选择原表并提供草稿选项")
    request=deepcopy(request)
    purpose=None
    if "purpose" in request:
        purpose=request.pop("purpose")
        try:
            defaults=purpose_defaults(purpose)
        except ValueError as exc:
            raise ChoiceError(str(exc)) from exc
        if "style_ref" in request:
            defaults.pop("preset")
        request={**defaults,**request}
    if request.get("page")=="origin_default":
        request.pop("page")
    require(not set(request)-KEYS-BINDINGS and not set(request).intersection(ROLE_ACK),
            "草稿不能含未知字段、路径、授权或近似角色确认")
    require(request.get("expected_sha256",source["sha256"])==source["sha256"],"草稿来源摘要不一致")
    choice = deepcopy({k:v for k,v in request.items() if k not in BINDINGS})
    if source.get("simulated"):
        choice.setdefault("data_kind","SIMULATED")
    if "requirements" in choice:
        requirements.validate(choice["requirements"])
    partial=width_advice.normalize(choice)
    # Validate UI field types even if the workbook is still waiting for a region.
    request_for(dict(source,format="csv"),choice)
    checked=dict(choice)
    checked.pop("requirements",None)
    if partial:
        checked.pop("error_columns")
        # The draft's actual paired style is checked by _style. A plain-axis
        # validation pass cannot determine compatibility with a two-error preset.
        for name in ("style_order","style_ref","style_overrides"):
            checked.pop(name,None)
    problems = list(validate_options(checked))
    if problem := validate_kind(source,choice):
        problems.append(problem)
    check_connection(choice,problems)
    problems = [p for p in problems if p["code"] not in {"CONNECT_REQUIRED","REASON_REQUIRED","ARRHENIUS_REQUIRED","JOB_REQUIRED","PARTITION_REQUIRED","REPLICATE_REQUIRED","INVERSE_REQUIRED","PHASE_REQUIRED","OPTICAL_REQUIRED"}]
    if problems:
        for item in problems:
            if item["code"]=="PAGE_REQUIRES_PDF":
                item["reason"]="85 mm 单栏需要 PDF。请同时选 PDF，或改用默认页或宽屏再仅选 PNG。"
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
    tasks=[] if waiting else width_advice.tasks(source,choice)
    bound = dict(checked,expected_sha256=source["sha256"]) if waiting else request_for(source,checked)
    if "phases" in choice and "y" not in choice and "labels" in choice:
        values=choice["labels"]
        require(len(values)==2,"双列阶段需要两个样品名称")
        seen,invalid={},[]
        for i,value in enumerate(values):
            check_label(value,f"labels[{i}]",seen,invalid)
        if invalid:
            raise ChoiceError(invalid[0]["reason"],diagnostics=invalid)
        bound.pop("labels")
    if "y" not in choice and "y_quantity" in choice and not set(choice).intersection(
            ("job","group_by","group_values","standards_only","fit","segments")):
        quantity=choice["y_quantity"]
        require(valid_label(quantity) and not describe(quantity,0).get("header_units"),
                "共同量名与单位请分别填写。")
        # Preserve the user's quantity until the response columns have been selected.
        bound.pop("y_quantity")
    result = prepare(studio.path,bound,runs=studio.runs)
    if not result["source"] or result["source"]["sha256"]!=source["sha256"]:
        raise ChoiceError("原表已变化或无法读取",diagnostics=result["diagnostics"])
    included=None
    if result["plan"] and (choice.get("standards_only") or choice.get("fit") in ("calibration","arrhenius")):
        # Restrict only the bounded display examples to the actual compiler scope.
        evidence_lines=set(source.get("preview_rows",[]))
        for fact in source.get("selection_facts",[]):
            evidence_lines.update(n for n,_ in fact.get("points",[]))
            for item in fact.get("items",[]):
                evidence_lines.update(item["source_rows"])
        included={r["source_row"] for r in result["plan"]["data_analysis"]["rows"] if r["source_row"] in evidence_lines}
    seed = dict(draft=True,plan_id=None,choice=choice,missing=[],suggestions=suggestions(source,choice,included=included),diagnostics=[],
                delivery=dict(page=choice.get("page","origin_default"),formats=deepcopy(choice.get("formats",["png","pdf"]))))
    if purpose:
        seed["purpose"]=purpose
    if "requirements" in choice:
        seed["requirements"]=deepcopy(choice["requirements"])
        if result["plan"] and not partial:
            check=requirements.evaluate(result["plan"],choice["requirements"])
            seed["requirement_check"]=check
            unmet=requirements.diagnostics(check)
            seed["missing"].extend(d["location"] for d in unmet)
            seed["diagnostics"].extend(unmet)
        else:
            seed["requirement_check"]=dict(matched=False,actual=None,differences=[],
                                            pending_native=bool(choice["requirements"].get("opju")))
    if tasks:
        seed["error_tasks"]=tasks
        seed["missing"].extend(k for task in tasks for k in task["missing"])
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
        if problem.get("level")=="needs_review":
            seed["missing"].append(problem["field"])
        elif code in ("JOB_REQUIRED","PARTITION_REQUIRED","REPLICATE_REQUIRED","INVERSE_REQUIRED","PHASE_REQUIRED","OPTICAL_REQUIRED"):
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
    decisions=seed["suggestions"]["decisions"]
    known={item["field"] for item in decisions}
    if waiting:
        decisions[:]=[item for item in decisions if item["field"] in seed["missing"]]
    for field in seed["missing"]:
        if field not in known:
            diagnostic=next((d for d in seed["diagnostics"] if d["location"].startswith(field)),None)
            decisions.append(dict(field=field,reason=diagnostic["reason"] if diagnostic else "请按原表核对该项。"))
    return seed


def draft(studio,request):
    """Build a display-only seed. Never create an offer or import an execution backend."""
    studio.cancel()
    if isinstance(request,dict):
        studio.check_draft_intent(request)
    studio.proposal = None
    try:
        seed = _draft(studio,request)
    except SourceError as exc:
        raise ChoiceError(str(exc),diagnostics=[exc.diagnostic]) from exc
    studio.proposal = (studio.session_id,deepcopy(seed))
    studio.bind_requirements(seed)
    return seed
