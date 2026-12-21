"""Explicit user requirements. Never infer one from a gallery name or a preset."""
from copy import deepcopy
from .source import SourceError

ENUMS = {
    "structure": ("shared","grouped","paired","partitioned","phased"),
    "kind": ("scatter","line","linesymbol"),
    "errors": ("none","single","dual","stat"),
    "page": ("origin_default","85mm","16:9"),
    "origin": ("user","agent","gallery"),
    "next_edition": ("paper","talk"),
}
FLAGS = ("black","opju","connect")


def validate(spec, *, previous=False):
    prefix="requirements.previous" if previous else "requirements"
    if type(spec) is not dict or not spec:
        raise SourceError("REQUIREMENTS",prefix,"请明确列出本次目标，未指定要求时省略此项。")
    for name,value in spec.items():
        valid=False
        if name in ENUMS:
            valid=type(value) is str and value in ENUMS[name]
        elif name in FLAGS:
            valid=type(value) is bool
        elif name=="series":
            valid=type(value) is int and 1<=value<=6
        elif name=="formats":
            valid=(type(value) is list and 1<=len(value)<=2 and all(f in ("png","pdf") for f in value)
                   and len(set(value))==len(value))
        elif name=="previous" and not previous:
            validate(value,previous=True)
            valid=True
        if not valid:
            raise SourceError("REQUIREMENTS",prefix+"."+str(name),"要求只接受受支持的结构、点线、交付与来源选项。")
    if not previous and "previous" in spec and spec.get("origin")!="user":
        raise SourceError("REQUIREMENT_CHANGE","requirements.origin","更改已明确的目标须由使用者确认，不能由预填方案代选。")
    if not previous and set(spec)<={"origin","previous"} and not (
            spec.get("origin")=="user" and "previous" in spec):
        raise SourceError("REQUIREMENTS",prefix,"明确撤回全部要求时，请保留上一次要求并由使用者确认。")
    return deepcopy(spec)


LABELS={"structure":"分组结构","series":"系列数","kind":"图型","connect":"连接方式",
        "errors":"误差棒","black":"画笔颜色","page":"图页","formats":"文件格式"}


def evaluate(plan,requirements=None):
    """Assess effective selections only. A match cannot attest that a worker has run."""
    requested=plan.get("requirements") if requirements is None else requirements
    spec={} if requested is None else validate(requested)
    chart=plan["chart_semantics"]
    data=plan["data_analysis"]
    style=plan["appearance"]
    delivery=plan["delivery"]
    pens=[(slot.get("id","y1"),slot) for slot in style.get("series",[style])]
    if "fit_line" in style:
        pens.append(("fit_line",style["fit_line"]))
    colored=[name for name,pen in pens if any(pen[k].upper()!="#000000"
             for k in ("color","error_color","line_color","fill_color") if k in pen)]
    mode=chart.get("trace_mode","segments" if chart.get("segments") else "shared")
    errors=("dual" if "errors" in data else "stat" if "replicates" in data and "error" in data else
            "single" if "error" in data else "none")
    actual=dict(structure=mode,series=chart["series"],kind=chart["kind"],connect=chart["connect"],
                errors=errors,black=not colored,page=delivery["page"],formats=list(delivery["formats"]),
                colored_slots=colored,opju=False)
    differences=[]
    for field,label in LABELS.items():
        if field not in spec:
            continue
        expected=spec[field]
        if field=="formats":
            expected=[f for f in ("png","pdf") if f in expected]
        if expected==actual[field]:
            continue
        slots=[]
        reason=label+"与明确要求不同。请核实当前选择，或明确更改要求。"
        if field=="black":
            slots=colored if expected else [name for name,_ in pens]
            reason="仍有带色的实际画笔，请核对系列、误差棒和拟合线。" if expected else "当前全黑，请至少使用一支彩色画笔。"
        differences.append(dict(field=field,expected=expected,actual=actual[field],reason=reason,slots=slots))
    return dict(matched=not differences,actual=actual,differences=differences,pending_native=bool(spec.get("opju")))


def diagnostics(check):
    return [dict(code="REQUIREMENT_MISMATCH",location="requirements."+d["field"],
                 field="requirements."+d["field"],reason=d["reason"],difference=deepcopy(d))
            for d in check["differences"]]


def attach(plan,spec):
    """Only the explicit intent joins the complete plan identity. The four digests stay separate."""
    from .plan import digest
    plan["requirements"]=validate(spec)
    plan["plan_id"]=digest({k:v for k,v in plan.items() if k not in ("plan_id","digests")})
