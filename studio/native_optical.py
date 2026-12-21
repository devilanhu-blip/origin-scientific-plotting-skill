"""Verify source tokens, build linked Origin transmittance columns, and recheck readback."""
from __future__ import annotations

import json
import math
from decimal import Decimal, localcontext
from .selection import file_hash, persist, require

# The three appended columns always follow the existing columns. LabTalk log is base 10.
SLOTS = {"standards": ("D","E","F","B"), "prediction": ("AA","AB","AC","C"),
         "job": ("U","V","W","B")}
OFFSET = {"standards": 3, "prediction": 26, "job": 20}
CHOICE = {"input","reference","reason","confirmed","blank"}


def maximum(data):
    kind=data["optical"]["input"]
    require(kind in ("percent","fraction"), "Unsupported transmittance unit")
    return 100 if kind=="percent" else 1


def reading(data, raw):
    bound=maximum(data)
    require(type(raw) in (int,float) and 0<raw<=bound and math.isfinite(raw) and raw/bound>0,
            "Reading outside verified transmittance domain")
    return 0.0 if raw==bound else -math.log10(raw/bound)


def close(u,v):
    return (type(u) in (float,int) and type(v) in (float,int) and math.isfinite(u) and math.isfinite(v)
            and math.isclose(u,v,rel_tol=1e-12,abs_tol=1e-14) and ((u==0)==(v==0)))


def by_line(data):
    rows=data["optical"]["records"]
    results={v["source_row"]:v for v in rows}
    require(0<len(rows)==len(results)==data["row_count"]<=1000, "Optical row identity changed")
    return results


def validate(plan, out):
    """Compare a separate logarithm evaluation to all source rows, including excluded controls."""
    data=plan["data_analysis"]
    request=json.loads((out/"confirmation.json").read_text("utf8"))["request"]
    cfg=data["optical"]
    q=request.get("optical")
    bound=maximum(data)
    require(type(q) is dict and q.keys()==CHOICE and q["confirmed"] is True
            and q["blank"] in ("already_corrected","none") and q["reason"].strip() and q["reference"].strip()
            and all(cfg[k]==v for k,v in q.items()) and cfg['formula']=="A=-log10(T)" and cfg["unit"]=="1"
            and plan["chart_semantics"].get("optical")==cfg["input"]
            and data["transformations"][0]=="transmittance_to_absorbance"
            and data["transformations"].count("transmittance_to_absorbance")==1
            and ("job" in data or "calibration" in data) and data["y"]["unit"]=="1",
            "Transmittance choice, reference or method changed")
    axis=cfg["source_axis"]
    header=request["job"]["reading"]["absorbance"] if "job" in data else request["y"]
    col=data["headers"].index(header)
    require(header==axis["header"] and col+1==axis["column"] and
            (axis["unit"]=="%" if bound==100 else axis["unit"] in ("1","dimensionless","无量纲")),
            "Wrong input reading or unit")
    if "inverse" in data:
        require(data["inverse"]["blank"]==cfg["blank"], "A second blank treatment was requested")
    book=data.get("format")=="xlsx"
    if book:
        letter=data["column_letters"][col]
        require(axis["excel_column"]==letter and axis["header_cell"]==letter+str(data["header_row"]),
                "Optical column does not point to the original workbook")
    originals=by_line(data)
    plotted={r['source_row']:r for r in data["rows"]}
    require(len(plotted)==len(data["rows"]),"Duplicate optical source in chart")
    require(list(originals)==[s["source_row"] for s in data["source_rows"]],"Changed order of source records")
    with localcontext() as context:
        context.prec=70
        for s,r in zip(data["source_rows"],originals.values(),strict=True):
            line=s["source_row"]
            text=s["cells"][col]
            value=Decimal(text.strip())
            address=letter+str(line) if book else f"row[{line}].column[{col+1}]"
            require(value.is_finite() and 0<value<=bound and 0<float(value)/bound<=1
                    and r["raw_text"]==text and r["raw_value"]==float(value)
                    and r["fraction"]==float(value)/bound and r["column"]==col+1 and r["cell"]==address
                    and r["header"]==header and r["sheet"]==data.get("sheet"),
                    f"Transmittance input or source mapping changed at {address}")
            expected=float(-(value/Decimal(bound)).ln()/Decimal(10).ln())
            require(close(expected,r["absorbance"]) and close(expected,reading(data,float(value))),
                    f"Unverified logarithm at {address}")
            if "job" in data:
                row=plotted[line]
                require((row["group"],row["sample"],row["recipe_row"])==(r["group"],r["sample"],r["recipe_row"]),
                        "Different reading or recipe identity")
            else:
                require(r["included"]==s["included"]==(line in plotted) and r["role"]==s["role"]
                        and r["exclusion_reason"]==s["exclusion_reason"], "Optical inclusion changed")
                if "inverse" in data:
                    require(r["id"]==s["cells"][data["headers"].index(data["inverse"]["id_column"])],
                            "Different sample for optical response")
            if line in plotted:
                point=plotted[line]
                require(point["y"]==float(point["y_text"])==r["absorbance"]
                        and point["raw_y"]==r["raw_value"] and point["raw_y_text"]==text,
                        "Derived absorbance does not belong to the plotted observation")
    return originals


def labels(data):
    return ["Input %T" if maximum(data)==100 else "Input T","Transmitted fraction","Valid T (1 = yes)"]


def units(data):
    return ["%" if maximum(data)==100 else "1","1","1"]


def formulas(data, kind):
    """Only fixed references, literal 1 or 100 and fixed functions enter the formula editor."""
    raw,ratio,valid,response=SLOTS[kind]
    a,b,c=(f"col({k})" for k in (raw,ratio,valid))
    limit=maximum(data)
    gate=f"min({c})" if kind=="standards" else c
    result={
        valid:f"if(isna({a}),0,if({a}>0 && {a}<={limit},1,0))",
        ratio:f"if({c}==1,{a}/{limit},NANUM)",
        response:f"if({gate}==1,-log({b}),NANUM)",
    }
    if kind=="standards" and "inverse" in data:
        result["I"]="if(col(F)==1 && abs(col(D)-col(G))==0 && abs(col(A)-col(H))==0,1,0)"
    return result


def vectors(data, lines, overrides=None):
    records=by_line(data)
    raw=[(overrides or {}).get(line,records[line]["raw_value"]) for line in lines]
    frac=[v/maximum(data) for v in raw]
    return [raw,frac,[1]*len(lines)]


def validate_series(data, rows, columns, absorbance, overrides=None):
    expected=vectors(data,rows,overrides)
    require(len(columns)==3 and columns[0]==expected[0] and columns[2]==expected[2],
            "The optical sheet no longer matches the selected raw transmittance")
    # A calculated cell may be returned to 15 significant decimal places.
    # The source column above must still round-trip exactly. No derived cell
    # is used to decide membership of the original optical interval.
    for row,ratio,ref,value,y in zip(rows,columns[1],expected[1],columns[0],absorbance,strict=True):
        require(type(ratio) in (int,float) and 0<ratio<=1 and
                (ratio==float(format(ref,".15g")) or math.isclose(ratio,ref,rel_tol=3e-15,abs_tol=0)),
                f"Calculated optical fraction differs at source row {row}")
        require(close(y,reading(data,value)),f"Absorbance differs at source row {row}")


def standard_columns(d):
    lines=[v["source_row"] for v in d["rows"]]
    data,names,dimensions=vectors(d,lines),labels(d),units(d)
    if "inverse" in d:
        data.extend([data[0][:],[row["x"] for row in d["rows"]],[1]*len(lines)])
        names.extend(["Reviewed input T","Reviewed concentration","Inputs unchanged"])
        dimensions.extend([dimensions[0],d["x"]["unit"],"1"])
    return data,names,dimensions


def configure_standards(s, w, d):
    data,names,dimensions=standard_columns(d)
    w.cols=3+len(data)
    for j,(values,name,unit) in enumerate(zip(data,names,dimensions,strict=True),3):
        w.from_list(j,values,lname=name,units=unit,axis="N")
    w.activate()
    require(s.op.lt_exec("page.xlcolname=0;"), "Cannot lock the column notation")
    for key,formula in formulas(d,"standards").items():
        w.set_formula(ord(key)-65,formula)
    require(s.op.lt_exec("run -p au;doc -uw;"), "Cannot derive the standard responses")
    s.optical_data=d
    s.optical_edit=None
    return standards(s,w)


def standards(s,w):
    d=s.optical_data
    lines=[r["source_row"] for r in d["rows"]]
    changed=s.optical_edit
    expr=formulas(d,"standards")
    data,names,dimensions=standard_columns(d)
    require(w.rows==len(lines) and w.cols==3+len(data) and w.to_list(0)==[r["x"] for r in d["rows"]]
            and w.to_list(2)==lines and w.get_labels("U")[3:]==dimensions
            and w.get_labels("L")[3:]==names
            and all(w.obj[i].GetStrProp("formula")==expr.get(chr(65+i),"") for i in range(w.cols)),
            "Source, standard identity, headings, units or formula changed")
    values=[w.to_list(i) for i in (3,4,5)]
    response=w.to_list(1)
    overrides={lines[0]:changed["after"]} if changed else {}
    validate_series(d,lines,values,response,overrides)
    extra={}
    if "inverse" in d:
        reference=[w.to_list(j) for j in (6,7,8)]
        if changed:data[5][0]=0
        require(reference==data[3:],"Original optical inputs or change indicators differ")
        extra=dict(reviewed_raw=reference[0],reviewed_x=reference[1],unchanged=reference[2])
    return dict(**extra,source_rows=lines,raw=values[0],fraction=values[1],valid=values[2],absorbance=response,
                formulas=expr,columns=list(SLOTS["standards"]),input_edit=changed)


def to_raw(data, absorbance):
    if not math.isfinite(absorbance) or absorbance<0:return None
    raw=maximum(data)*math.pow(10.0,-absorbance)
    if raw>0 and raw/maximum(data)>0 and close(reading(data,raw),absorbance):
        return raw
    return None


def edit_standard(s,sheet,target):
    d=s.optical_data
    original=by_line(d)[d["rows"][0]["source_row"]]["raw_value"]
    prior=reading(d,original)
    others=[r["y"] for r in d["rows"][1:]]
    for trial in (target,prior+0.125,prior-0.125,0.125,0.25):
        if trial==prior or all(close(trial,y) for y in others):continue
        raw=to_raw(d,trial)
        if raw is None or raw==original:continue
        require(s.op.lt_exec(f"col(D)[1]={raw:.17g};run -p au;doc -uw;"),"Optical standard edit failed")
        actual=sheet.to_list(3)[0]
        require(close(actual,raw) and actual!=original, "Transmittance cell did not change")
        s.optical_edit=dict(cell="XYData!D1",source_row=d["rows"][0]["source_row"],before=original,after=actual)
        view=standards(s,sheet)
        require(close(view["absorbance"][0],trial),"Absorbance did not update from the raw standard")
        return view["absorbance"][0]
    require(False,"Cannot test an independent transmittance change in this scale")


def metadata(d):
    spec=d["optical"]
    raw="U" if "job" in d else "D"
    title=spec["source_axis"]["header"]
    return {
        "Optical source":"Original column = "+title,
        "Raw input":"XYData!"+raw+(" and Prediction!AA" if "inverse" in d else "")+" only. Do not type into calculated A cells.",
        "Optical formula":"A = -log10(T); T = raw"+(" / 100" if maximum(d)==100 else " fraction"),
        "Optical reference":"Selected reference = "+spec["reference"],
        "Optical basis":"Conversion = "+spec["reason"],
        "Optical blank":"No extra subtraction. "+spec["blank"],
        "Optical check":"Valid T = 1 for 0 < T <= 1. Recheck all conditions before using any edited result."
    }


def _links(d):
    job="job" in d
    rows={}
    for i,point in enumerate(d["rows"],1):
        rows[point["source_row"]]=("XYData",i,"job" if job else "standards")
    inv=d.get("inverse")
    if inv:
        for i,sample in enumerate(inv["unknowns"]+inv["qc"],1):
            rows[sample["source_row"]]=("Prediction",i,"prediction")
    links=[]
    for r in d["optical"]["records"]:
        n=r["source_row"]
        item=dict(source_row=n,raw_cell=None,ratio_cell=None,valid_cell=None,absorbance_cell=None)
        if n in rows:
            tab,number,kind=rows[n]
            for key,col in zip(("raw_cell","ratio_cell","valid_cell","absorbance_cell"),SLOTS[kind],strict=True):
                item[key]=f"{tab}!{col}{number}"
        links.append(item)
    return links


def reports(plan,view,checks,folder):
    d=plan["data_analysis"]
    optical=d["optical"]
    job="job" in d
    tabs={"XYData":formulas(d,"job" if job else "standards")}
    if "inverse" in d:
        tabs["Prediction"]=formulas(d,"prediction")
    links=_links(d)
    report=dict(schema="studio.optical/1",snapshot=True,data_kind=d["data_kind"],plan_id=plan["plan_id"],
                source_sha256=d["sha256"],sheet=d.get("sheet"),cell_range=d.get("cell_range"),
                range_sha256=d.get("range_sha256"),recipe_range_sha256=d.get("job",{}).get("recipe_range_sha256"),
                optical=optical,links=links,source_rows=[r["source_row"] for r in d["rows"]],
                worksheet=view["optical"],formulas=tabs,edits=checks,
                analysis="continuous_variation" if job else "inverse" if "inverse" in d else "calibration")
    if "prediction" in view:
        report["prediction"]={key:view["prediction"]["columns"][key] for key in ("J","AA","AB","AC","C")}
    persist(folder/"optical.json",report)
    def quote(txt):
        return json.dumps(txt,ensure_ascii=False) if txt is not None else "—"
    text=["光学换算核对 · "+d["data_kind"],"生成时快照。手工编辑工程后报告与导出图不会同步。",
          "原列　"+quote(optical["source_axis"]["header"]),
          "原表　"+(quote(d.get("sheet"))+" "+d["cell_range"] if d.get("sheet") else "CSV · 原行从 1 起"),
          "原表 SHA-256　"+d["sha256"],
          "参比　"+quote(optical["reference"]),"换算依据　"+quote(optical["reason"]),
          "T = "+("百分透光率数值 / 100" if maximum(d)==100 else "录入的比例透光率")+"，A = −log10(T)，A 无量纲。",
          "限定 0 < T ≤ 1。"+"本次不再扣空白，"+("已在上游统一处理。" if optical["blank"]=="already_corrected" else "方法无需额外扣数。"),
          "按下表中工程输入列的位置修改读数。T 与 A 由原生工作表公式计算，未参与分析的读数只作留存。",
          "原行\t原位置\t组别\t标识\t角色\t透光率原文\t比例 T\t吸光度 A\t工程输入\t工程 A"]
    for item,link in zip(optical["records"],links,strict=True):
        text.append("\t".join([str(item["source_row"]),item["cell"],quote(item.get("group")),
            quote(item.get("sample") or item.get("id")),quote(item.get("role")),quote(item["raw_text"]),
            format(item["fraction"],".17g"),format(item["absorbance"],".17g"),
            link["raw_cell"] or "—",link["absorbance_cell"] or "—"]))
    text.extend(["","编辑副本时只修改相应的透光率输入，不要覆盖比例 T、有效标记或吸光度公式。",
           "每次重算后检查所有有效标记均为 1。参比、分组、空白、样品或范围有变，应从原件重新生成。",
           "先换算 A，再按同组端点进行已确认的校正。" if job and d["job"]["baseline"]=="endpoints" else
           "只用换算后的 A，不作端点校正。" if job else
           "只用标准 A 拟合，修改后重算 FitLinear 并核实范围、质控和统计条件。"])
    with (folder/"optical.txt").open("x",encoding="utf8",newline="\n") as f:
        f.write("\n".join(text)+"\n")
    return {name:file_hash(folder/name) for name in ("optical.txt","optical.json")}
