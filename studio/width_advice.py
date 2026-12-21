"""Read-only, evidence-bound half-width suggestions and incomplete draft fields."""
from copy import deepcopy
from .binding_checks import _pairs, _stem
from .choices import MAX_CELLS, MAX_ROWS, column_kind
from .half_width import FIELDS, _limits, missing_description, validate_error
from .scientific_checks import samples, lookup
from .source import Snapshot, SourceError, read_number

LOCKED = {"partition", "phases", "segments", "fit", "group_by", "group_values",
          "replicates", "job", "inverse", "standards_only", "optical", *FIELDS}


def _pair(index, y, h):
    return dict(index=index, parent=f"y{index+1}", y_header=y.get("header"), y_column=y.get("column"),
                y_excel=y.get("excel_column"), y_header_cell=y.get("header_cell"),
                header=h.get("header"), column=h.get("column"), excel_column=h.get("excel_column"),
                header_cell=h.get("header_cell"), unit=h.get("unit"))


def facts(snapshot):
    """Do not infer a value from a position, common unit, or the first few rows."""
    source=snapshot.source
    cols=source["columns"]
    records=snapshot.records
    if not records or len(records)>MAX_ROWS or len(records)*len(cols)>MAX_CELLS:
        return []
    hs=[c for c in cols if column_kind(c)=="error"]
    if len(hs)!=2 or any(column_kind(c) in ("role","sample","cycle","stage") for c in cols):
        return []
    drivers=[c for c in cols if column_kind(c)=="axis"]
    if len(drivers)!=1:
        return []
    x=drivers[0]
    ys=[c for c in cols if column_kind(c)=="other" and _stem(c["quantity"])]
    names=[_stem(c["quantity"]) for c in ys]
    hm={_stem(c["quantity"],True):c for c in hs}
    if len(names)!=2 or len(hm)!=2 or set(names)!=set(hm) or not all(names):
        return []
    if any(not c["unit_key"] or c.get("unit_conflict") or c.get("unit_hints") for c in [x,*ys,*hs]):
        return []
    if len({c["unit_key"] for c in ys+hs})!=1:
        return []
    result=[]
    for y,name in zip(ys,names):
        h=hm[name]
        if any(d["code"]!="ERROR_DESCRIPTION" for d in validate_error({},h,y)):
            return []
        rows=[]
        try:
            for n,cells in records:
                x_text=cells[x["column"]-1]
                text=cells[y["column"]-1]
                token=cells[h["column"]-1]
                measured=read_number(text,n,y)
                width,lower,upper=_limits(measured,token,n,h)
                rows.append(dict(source_row=n,x_text=x_text,x=read_number(x_text,n,x),
                                 y_text=text,h_text=token,y=measured,h=width,lower=lower,upper=upper))
        except SourceError:
            return []
        result.append(dict(x_header=x["header"],y_header=y["header"],header=h["header"],rows=rows))
    return result


def suggestions(source,given,groups):
    facts=source.get("width_facts")
    if not facts or LOCKED.intersection(given) or (given.get("requirements") or {}).get("errors","dual")!="dual":
        return []
    by_y={f["y_header"]:f for f in facts}
    cols={c["header"]:c for c in source["columns"]}
    for group in groups:
        choice=deepcopy(group["choice"])
        if not {"x","y","labels","y_quantity"}<=set(choice) or set(choice["y"])!=set(by_y):
            continue
        if choice["x"]!=facts[0]["x_header"]:
            continue
        x=cols[choice["x"]]
        pairs=[]
        for i,header in enumerate(choice["y"]):
            f=by_y[header]
            y,h=cols[header],cols[f["header"]]
            selected=given.get("error_columns",[{},{}])
            if not isinstance(selected,list) or len(selected)!=2 or not isinstance(selected[i],dict):
                return []
            if selected[i].get("header") and selected[i]["header"]!=h["header"]:
                return []
            pair=_pair(i,y,h)
            pair.update(x_column=x["column"],x_header=x["header"],x_excel=x.get("excel_column"),
                        x_header_cell=x.get("header_cell"))
            rows=deepcopy(f["rows"])
            for row in rows:
                n=row["source_row"]
                row["x_cell"]=f"{pair['x_excel']}{n}" if pair["x_excel"] else f"row[{n}].column[{x['column']}]"
                row["y_cell"]=f"{pair['y_excel']}{n}" if pair["y_excel"] else f"row[{n}].column[{y['column']}]"
                row["h_cell"]=f"{pair['excel_column']}{n}" if pair["excel_column"] else f"row[{n}].column[{h['column']}]"
            pairs.append(dict(pair,**rows[0],rows=rows))
        choice["error_columns"]=[dict(header=p["header"]) for p in pairs]
        bound=Snapshot(source,[])
        if list(_pairs(bound,choice)) or list(samples(bound,choice)):
            return []
        return [dict(choice,pairs=pairs,sha256=source["sha256"],range_sha256=source.get("range_sha256"))]
    return []


def normalize(choice):
    """Accept blank fields only in the draft parser. No source or definition is manufactured."""
    if "error_columns" not in choice:
        if (choice.get("requirements") or {}).get("errors")!="dual":
            return False
        if set(choice)&LOCKED or isinstance(choice.get("x"),list):
            return False
        if "y" in choice and (not isinstance(choice["y"],list) or len(choice["y"])!=2):
            return False
        choice["error_columns"]=[{},{}]
    fields=choice["error_columns"]
    if type(fields) is list and len(fields)==1:
        fields.append({})
    if (type(fields) is not list or len(fields)!=2 or set(choice)&LOCKED or isinstance(choice.get("x"),list)
            or ("y" in choice and (not isinstance(choice["y"],list) or len(choice["y"])!=2))):
        raise SourceError("ERROR_PAIR_SCOPE","error_columns","双半宽草稿需共用 X，并分别核对两个 Y 的半宽。")
    partial="y" not in choice
    for i,item in enumerate(fields):
        if (type(item) is not dict or set(item)-{"header","unit","source","definition"}
                or any(type(value) is not str or len(value)>500 for value in item.values())):
            raise SourceError("ERROR_PAIR_FIELDS",f"error_columns[{i}]","仅可提供半宽原列、单位、来源和定义。")
        for k in list(item):
            if not item[k].strip():
                del item[k]
        partial |= not item.get("header") or any(missing_description(item.get(k)) for k in ("source","definition"))
    return partial


def tasks(source,choice):
    """Validate known slots without dropping the other one or filling its gaps."""
    from .plan import select_axis
    result=[]
    if "error_columns" not in choice:
        return result
    ys=choice.get("y",[None,None])
    used=[choice.get("x"),*ys]
    bound=Snapshot(source,[])
    errors=[]
    for i,item in enumerate(choice["error_columns"]):
        prefix=f"error_columns[{i}]."
        header=item.get("header")
        y=lookup(bound,ys[i]) if ys[i] else None
        raw=lookup(bound,header) if header else None
        problem=[]
        missing=[]
        local=dict(x=choice.get("x"),y=ys[i],error_column=header,error_source=item.get("source"),
                   error_definition=item.get("definition"),error_unit=item.get("unit"))
        col=None
        if not header:
            missing.append(prefix+"header")
        elif header in used:
            raise SourceError("ERROR_COLUMN_ALIAS",prefix+"header","半宽列与已选列重复，请分别核对。")
        else:
            used.append(header)
            col=select_axis(source,local,"error",problem)
        if y and choice.get("y_unit"):
            y=dict(y,unit=choice["y_unit"])
        problem.extend(validate_error(local,col,y if y and y.get("unit") else None))
        for d in problem:
            attr=d["location"].split(" ",1)[0].removeprefix("error_")
            field=prefix+("header" if attr=="column" else attr)
            if d["code"] in ("ERROR_DESCRIPTION","UNIT_REQUIRED","UNIT_UNCONFIRMED"):
                missing.append(field)
            else:
                errors.append(dict(d,location=field,field=field))
        task=_pair(i,y or {},raw or {})
        task.update(y_header=ys[i],header=header,missing=missing,unit=item.get("unit") or task["unit"])
        result.append(task)
    if not errors and "y" in choice:
        errors.extend(_pairs(bound,choice))
        if not errors:
            errors.extend(samples(bound,choice))
    if errors:
        from .selection import ChoiceError
        raise ChoiceError(errors[0]["reason"],diagnostics=errors)
    return result
