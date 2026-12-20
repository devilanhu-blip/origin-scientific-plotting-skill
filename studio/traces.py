"""Trace order and source mapping for explicitly grouped observations."""
from .calibration import unresolved_role
from .half_width import FIELDS as ERROR_FIELDS
from .source import issue, SourceError, read_number, describe, unit_key


def grouped(request):
    return "group_by" in request or "group_values" in request


def paired(request):
    return isinstance(request.get("x"),list) or "x_quantity" in request


def unknown_group(value):
    return unresolved_role(value) or value.strip().casefold() in {
        "unknown","missing","未知","组别未知","组别不明","分组不明","未分组","待分组","未命名"
    }


def trace_options(request):
    if not grouped(request) and not paired(request):
        return
    if set(request).intersection(("fit","segments","standards_only","error_columns",*ERROR_FIELDS)):
        yield issue("TRACE_SCOPE","group_by" if grouped(request) else "x",
                    "样品分组或独立坐标对不能与筛选、拟合、分段或误差混用。")
    if paired(request):
        if grouped(request):
            yield issue("TRACE_SCOPE","group_by","独立 X/Y 配对不能同时按组筛选。")
        seen = set()
        for role in ("x","y"):
            if role not in request:
                continue
            headers = request[role]
            if (not isinstance(headers,list) or not 2<=len(headers)<=3
                    or not all(isinstance(h,str) and h.strip() for h in headers)):
                yield issue("PAIR_COUNT",role,"独立坐标需要各两个或三个完整的 X、Y 列名。")
                continue
            for i,h in enumerate(headers):
                if h in seen:
                    yield issue("PAIR_DUPLICATE",f"{role}[{i}]",f"独立坐标不能重复使用列「{h}」。")
                seen.add(h)
        if (isinstance(request.get("x"),list) and isinstance(request.get("y"),list)
                and len(request["x"])!=len(request["y"])):
            yield issue("PAIR_COUNT","y","独立 X 与 Y 必须按相同顺序一一对应。")
        return
    if isinstance(request.get("x"),list) or isinstance(request.get("y"),list) or "y_quantity" in request:
        yield issue("GROUP_AXES","group_by","样品分组需要一个 X 和一个 Y。")
    values = request.get("group_values")
    if "group_values" in request and (
            not isinstance(values,list) or not 2<=len(values)<=3
            or any(not isinstance(v,str) or len(v)>500 or unknown_group(v) for v in values)
            or len(set(values))!=len(values)):
        yield issue("GROUP_VALUES","group_values","请给出两个或三个不同且明确的原始组值。")


def grouped_axes(source,request,diagnostics,select_axis,check_label):
    x = select_axis(source,request,"x",diagnostics)
    y = select_axis(source,request,"y",diagnostics)
    header = request.get("group_by")
    if header is None and "group_by" not in request:
        diagnostics.append(issue("GROUP_REQUIRED","group_by","请指定完整样品列表头。"))
    elif not isinstance(header,str) or header not in source["headers"]:
        diagnostics.append(issue("GROUP_COLUMN","group_by","未找到指定的完整样品列表头。"))
    if x and y and len({x["column"],y["column"]})!=2:
        diagnostics.append(issue("SAME_COLUMN","y","X 和 Y 不能复用同一列。"))
    if header is not None and header in (request.get("x"),request.get("y")):
        diagnostics.append(issue("SAME_COLUMN","group_by","样品列不能重复绑定为坐标。"))
    values = request.get("group_values")
    if "group_values" not in request:
        diagnostics.append(issue("GROUP_REQUIRED","group_values","请指定全部原始组值与显示顺序。"))
    check_labels(request,values,diagnostics,check_label)
    return x,y


def check_labels(request,values,diagnostics,check_label):
    labels = request.get("labels")
    if "labels" not in request:
        diagnostics.append(issue("LABELS_REQUIRED","labels","请按样品顺序确认图例。"))
    elif (not isinstance(labels,list) or not 2<=len(labels)<=3
          or (isinstance(values,list) and len(labels)!=len(values))):
        diagnostics.append(issue("LABEL_COUNT","labels","请为每个样品提供一个图例。"))
    else:
        seen = {}
        for i,label in enumerate(labels):
            check_label(label,f"labels[{i}]",seen,diagnostics)


def row_for(line,cells,x,y):
    xt,yt = cells[x["column"]-1],cells[y["column"]-1]
    return dict(source_row=line,x_text=xt,y_text=yt,
                x=read_number(xt,line,x),y=read_number(yt,line,y))


def paired_axes(source,request,diagnostics,select_axis,check_label,valid_label):
    common, selected = {},{}
    for role in ("x","y"):
        spec = role+"_quantity"
        quantity = request.get(spec)
        if not valid_label(quantity):
            diagnostics.append(issue(role.upper()+"_QUANTITY_REQUIRED",spec,"请明确各样品的共同轴量名。"))
        elif describe(quantity,0).get("header_units"):
            diagnostics.append(issue("PAIR_QUANTITY",spec,"共同轴量名和单位请分开填写。"))
        axes = selected[role] = []
        if role not in request:
            diagnostics.append(issue("AXIS_REQUIRED",role,"请按样品顺序指定所有坐标列。"))
        elif isinstance(request[role],list):
            for header in request[role]:
                axis = select_axis(source,{**request,role:header},role,diagnostics)
                if not axis:
                    continue
                if axes and unit_key(axes[0]["unit"])!=unit_key(axis["unit"]):
                    diagnostics.append(issue("UNIT_MISMATCH",f"{role}_unit column[{axis['column']}] {header}",
                                             f"单位 {axis['unit']} 与 {axes[0]['unit']} 不同，不能共用坐标轴。"))
                axes.append(axis)
        if axes and valid_label(quantity):
            common[role]=dict(quantity=quantity.strip(),unit=axes[0]["unit"],
                              unit_source=axes[0]["unit_source"],quantity_source="request")
    check_labels(request,request.get("x",request.get("y")),diagnostics,check_label)
    return common.get("x"),common.get("y"),selected


def collect_paired(snapshot,request,selected):
    parts = []
    for x,y in zip(selected["x"],selected["y"],strict=True):
        points,blanks = [],[]
        gap = None
        for line,cells in snapshot.records:
            x_empty = cells[x["column"]-1]==""
            y_empty = cells[y["column"]-1]==""
            if x_empty and y_empty:
                blanks.append(line)
                if points and gap is None:
                    gap = line
                continue
            if x_empty or y_empty:
                absent = x if x_empty else y
                raise SourceError("PAIR_INCOMPLETE", f"row[{line}].column[{absent['column']}] {absent['header']}",
                                  "独立样品只能成对留空，不能只有一侧缺测。")
            if gap is not None and request.get("kind","scatter")!="scatter":
                raise SourceError("PAIR_GAP",f"row[{gap}].column[{x['column']}] {x['header']}",
                                  "该样品中间存在成对空白，不能跨缺口连线，请改用散点。")
            points.append(row_for(line,cells,x,y))
        parts.append((x,y,points,dict(blank_rows=blanks)))
    return concatenate(snapshot,request,parts)


def collect_grouped(snapshot,request,x,y):
    index = snapshot.source["headers"].index(request["group_by"])
    groups = {v:[] for v in request["group_values"]}
    for line,cells in snapshot.records:
        role = cells[index]
        if unknown_group(role) or role not in groups:
            raise SourceError("GROUP_UNASSIGNED",f"row[{line}].column[{index+1}] {request['group_by']}",
                              f"原行样品值「{role}」未明确分配。请核对原文与全部组值。")
        groups[role].append(row_for(line,cells,x,y))
    parts = [(x,y,values,dict(group_value=value)) for value,values in groups.items()]
    return concatenate(snapshot,request,parts)


def concatenate(snapshot,request,parts):
    raw = [dict(source_row=line,cells=list(cells)) for line,cells in snapshot.records]
    rows, traces = [],[]
    for i,(x,y,points,extra) in enumerate(parts):
        if not points:
            raise SourceError("EMPTY_TRACE",f"labels[{i}]","指定样品没有有效观测，请核对组值和列。")
        if (len(points)<2 and request.get("kind","scatter")!="scatter"
                and not (("partition" in request or "phases" in request) and request.get("kind")=="linesymbol")):
            raise SourceError("SHORT_TRACE",f"labels[{i}]","每组至少两条观测才可连线。")
        first = len(rows)+1
        identifier = f"y{i+1}"
        for point in points:
            point["trace_id"] = identifier
        rows.extend(points)
        traces.append(dict(id=identifier,label=request["labels"][i].strip(),first=first,last=len(rows),
                           source_rows=[r["source_row"] for r in points],x=x,y=y,**extra))
    return rows,raw,traces


def map_traces(request,data,chart,raw,traces):
    data["source_rows"] = raw
    if grouped(request):
        data.update(group_by=request["group_by"],group_values=list(request["group_values"]),
                    group_column=data["headers"].index(request["group_by"])+1)
        chart.update(trace_mode="grouped",y_column=data["y"]["column"])
    else:
        chart.update(trace_mode="paired",x_columns=[t["x"]["column"] for t in traces],
                     y_columns=[t["y"]["column"] for t in traces])
        lines = [r["source_row"] for r in data["rows"]]
        chart["row_range"] = [min(lines),max(lines)]
    chart.update(traces=traces,series=len(traces),order="source_within_trace",
                 legend=[dict(id=t["id"],label=t["label"],column=t["y"]["column"],header=t["y"]["header"])
                         for t in traces])
