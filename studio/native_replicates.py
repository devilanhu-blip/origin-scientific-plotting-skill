"""Verify independent units, count raw observations and link native summary columns."""
from __future__ import annotations
import json
import math
from statistics import mean,stdev
from .selection import require, file_hash, persist, snapshot_name, rows_digest
from .source import unit_key

MAP = "[StudioData]MeasurementMap"
MODES = {"mean_sd":"sample_sd","mean_sem":"mean_sem"}
LABELS = {"raw":"原始观测与计数","mean_sd":"均值与样本 SD","mean_sem":"均值与 SEM"}


def near(a,b,scale=0.0):
    return (type(a) in (int,float) and type(b) in (int,float) and math.isfinite(a) and math.isfinite(b)
            and math.isclose(a,b,rel_tol=1e-10,abs_tol=8*math.ulp(max(abs(b),abs(scale)))))


def calculate(values):
    center=mean(values)
    sd=stdev(values)
    return center,sd,sd/math.sqrt(len(values))


def formulas(spec):
    """Only the validated number of observation slots affects the range expression."""
    if spec["mode"]=="raw":
        return {}
    n=spec["max_n"]
    require(type(n) is int and 2<=n<=12,"Unsupported number of observation columns")
    fn="sum(G:"+chr(70+n)+")"
    sd,sem=(2,5) if spec["mode"]=="mean_sd" else (5,2)
    return {3:fn+"_n",4:"D-1",1:fn+"_mean",sd:fn+"_sd",sem:chr(65+sd)+"/sqrt(D)"}


def validate(plan,out,reader):
    """Reconstruct the partitions and raw-to-plot mapping from the input snapshot."""
    d=plan["data_analysis"]
    r=d["replicates"]
    chart=plan["chart_semantics"]
    mode=r["mode"]
    wide=r["layout"]=="wide"
    summary=mode!="raw"
    axes=r["axes"]
    receipt=json.loads((out/"confirmation.json").read_text("utf8"))
    choice=receipt["request"]
    quantity=choice.get("y_quantity")
    expected_name=quantity.strip() if quantity else axes[0]["quantity"]
    require(d["y"]["quantity"]==expected_name and
            d["y"]["quantity_source"]==("request" if quantity else "header") and
            choice["x"]==d["x"]["header"] and
            choice["y"]==([a["header"] for a in axes] if wide else axes[0]["header"]) and
            choice["replicates"]["mode"]==mode,
            "统计轴标题、原始列或统计量与本次选择不同")
    require(mode in LABELS and chart["replicate_mode"]==mode and chart["kind"]=="scatter"
            and not chart["connect"] and chart["series"]==1 and len(d["rows"])>=2
            and d["model"]=="none" and not set(d).intersection(("calibration","partition","errors","ys"))
            and bool("error" in d)==summary and r["layout"] in ("wide","long"),"Invalid replicate mode")
    require(2<=len(axes)<=3 if wide else len(axes)==1,"Unexpected replicate columns")
    require(file_hash(out/snapshot_name(d))==d["sha256"] and file_hash(out/"rows.csv")==rows_digest(plan),
            "Source snapshot or table changed")
    units=unit_key(d["y"]["unit"])
    observed={}
    raw=[]
    with reader(d,out) as (headers,rows):
        require(headers==d["headers"],"Measurement headers changed")
        xi=headers.index(d["x"]["header"])
        cols=[a["column"] for a in axes]
        require(len(set(cols+[xi+1]))==len(cols)+1 and d["x"]["column"]==xi+1==chart["x_column"]
                and chart["y_columns"]==cols and all(1<=a["column"]<=len(headers)
                and headers[a["column"]-1]==a["header"] and unit_key(a["unit"])==units for a in axes),
                "Columns or units changed")
        if not wide:
            li,ui=[headers.index(r[k]) for k in ("level_column","unit_column")]
            require(len({xi,li,ui,cols[0]-1})==4,"Repeated experimental role")
        names=r.get("labels") or [a["header"] for a in axes]
        for original in d["source_rows"]:
            n=rows.line_num+1
            cells=next(rows)
            require(n==original["source_row"] and cells==original["cells"] and len(cells)==len(headers),
                    f"Source observation changed at row {n}")
            if d.get("format")=="xlsx":
                require(original["cell_refs"]==[k+str(n) for k in d["column_letters"]],"Original cells changed")
            level="row:"+str(n) if wide else cells[li]
            require(level.strip() and cells[xi].strip(),"Missing level or coordinate")
            record=observed.setdefault(level,dict(x=float(cells[xi]),records=[],source=[],x_text=cells[xi]))
            require(record["x"]==float(cells[xi]) and math.isfinite(record["x"]),"Inconsistent X in one level")
            record["source"].append(n)
            for pos,col in enumerate(cols):
                token=cells[col-1]
                unit=names[pos] if wide else cells[ui]
                require(unit.strip() and token.strip() and math.isfinite(float(token)),"Incomplete observation")
                value=dict(source_row=n,column=col,y=float(token),y_text=token,unit_id=unit)
                if d.get("format")=="xlsx":
                    value["cell"]=d["column_letters"][col-1]+str(n)
                    value["x_cell"]=d["column_letters"][xi]+str(n)
                record["records"].append(value)
                raw.append((level,value,cells[xi]))
        require(next(rows,None) is None and len(d["source_rows"])==d["row_count"],"Unaccounted source rows")
    require(list(observed)==[v["level"] for v in r["levels"]] and
            r["max_n"]==max(len(v["records"]) for v in observed.values()),"Level coverage changed")
    for group in r["levels"]:
        ref=observed[group["level"]]
        n=len(ref["records"])
        require(group["observations"]==ref["records"] and group["source_rows"]==ref["source"]
                and group["n"]==n and group["df"]==n-1 and group["x"]==ref["x"]
                and group["x_text"]==ref["x_text"],"Group membership or replicate count changed")
        if summary:
            require(2<=n<=12 and len({v["unit_id"] for v in ref["records"]})==n,
                    "Summary requires independent observations")
            center,sd,sem=calculate([v["y"] for v in ref["records"]])
            require(near(group["mean"],center,sd) and near(group["sd"],sd) and near(group["sem"],sem),
                    "Independent mean or sample dispersion differs from the plan")
        else:
            require(all(group[k] is None for k in ("mean","sd","sem")),"Unrequested descriptive statistics")
    if summary:
        require(r.get("independent") is True and r["reason"].strip() and len(d["rows"])==len(observed),
                "Statistical basis is missing")
        require(chart["error_kind"]==d["error"]["kind"]==MODES[mode] and unit_key(d["error"]["unit"])==units
                and len(d["error_bindings"])==1,"Error definition differs from the plotted quantity")
        bound=d["error_bindings"][0]
        require(bound["kind"]==MODES[mode] and (bound["parent_plot"],bound["error_plot"])==(1,2)
                and (bound["first"],bound["last"])==(1,len(d["rows"]))
                and bound["source_rows"]==[level["source_rows"][0] for level in r["levels"]],
                "Summary association changed")
        for row,level in zip(d["rows"],r["levels"],strict=True):
            h=level["sd" if mode=="mean_sd" else "sem"]
            require(all(row[k]==level[k] for k in ("level","n","df","x","x_text","source_rows"))
                    and row["source_row"]==level["source_rows"][0] and row["h"]==h
                    and row["y"]==level["mean"] and float(row["y_text"])==row["y"] and float(row["h_text"])==h
                    and near(row["lower"],row["y"]-h,h) and near(row["upper"],row["y"]+h,h)
                    and (h==0 or row["lower"]<row["y"]<row["upper"]),"Invalid plotted summary")
    else:
        require(not d["error_bindings"] and len(raw)==len(d["rows"]),"Expected raw values only")
        for row,(level,value,x) in zip(d["rows"],raw,strict=True):
            require(row["level"]==level and all(row[k]==v for k,v in value.items()) and row["x_text"]==x
                    and row["x"]==float(x) and row["n"]==len(observed[level]["records"])
                    and row["source_rows"]==[value["source_row"]],"Raw plot differs from original observations")
    if d.get("format")=="xlsx":
        for row in d["rows"]:
            require(row["cell_refs"]==[k+str(row["source_row"]) for k in d["column_letters"]],
                    "Plotted source location changed")
    persist(out/"task.json",dict(schema_version="studio.xy/4",mode="replicates",data_kind=d["data_kind"],
        source_sha256=d["sha256"],chart=chart,plot_kind="scatter",fit={"model":"none"},summary=mode,
        level_count=len(observed),observations=len(raw),formulas={chr(65+i):v for i,v in formulas(r).items()}))
    persist(out/"validation.json",dict(passed=True,rows=len(d["rows"]),original_observations=len(raw),
        checks=["source cells","levels and identifiers","X and Y units","count","displayed values","chart slots"]))


def metadata(d):
    spec=d["replicates"]
    return {"Method":LABELS[spec["mode"]]+" / no fit",
            "Experimental design":"Basis — "+spec.get("reason","Counts only / independence not assumed"),
            "Y columns":("Excel " if d.get("format")=="xlsx" else "CSV ")+
                        ", ".join(a.get("header_cell") or str(a["column"]) for a in spec["axes"]),
            "Observation map":"See MeasurementMap. XYData columns G onward are the inputs." if
                 spec["mode"]!="raw" else "See MeasurementMap. XYData column B contains raw readings.",
            "Level count":"Levels = "+str(len(spec["levels"])),
            "Uncertainty":d.get("error",{}).get("definition","None")}


def layout(d):
    spec=d["replicates"]
    x,y=d["x"]["unit"],d["y"]["unit"]
    if spec["mode"]=="raw":
        return ["X","Observation","Count n","Level index","Input column","Source row"],[x,y,"1","1","1","1"]
    mode=spec["mode"]
    w=spec["max_n"]
    return (["X","Mean","Sample SD" if mode=="mean_sd" else "SEM","Count n","Degrees of freedom",
             "SEM" if mode=="mean_sd" else "Sample SD",*[f"Observation {j+1}" for j in range(w)],"First source row"],
            [x,y,y,"1","1",y,*([y]*w),"1"])


def matrix(d,change=None):
    spec=d["replicates"]
    levels=spec["levels"]
    numbers={item["level"]:i+1 for i,item in enumerate(levels)}
    rows=[]
    if spec["mode"]=="raw":
        for i,r in enumerate(d["rows"]):
            rows.append([r["x"],change if change is not None and i==0 else r["y"],
                         r["n"],numbers[r["level"]],r["column"],r["source_row"]])
    else:
        for i,group in enumerate(levels):
            obs=[m["y"] for m in group["observations"]]
            if change is not None and i==0:
                obs[0]=change
            center,sd,sem=calculate(obs)
            h,other=(sd,sem) if spec["mode"]=="mean_sd" else (sem,sd)
            rows.append([group["x"],center,h,len(obs),len(obs)-1,other,*obs,
                         *([None]*(spec["max_n"]-len(obs))),group["source_rows"][0]])
    return list(map(list,zip(*rows,strict=True)))


def links(d):
    spec=d["replicates"]
    raw=spec["mode"]=="raw"
    positions={(r["source_row"],r["column"]):i for i,r in enumerate(d["rows"],1)} if raw else {}
    table=[]
    for i,level in enumerate(spec["levels"],1):
        for j,v in enumerate(level["observations"]):
            line,col=v["source_row"],v["column"]
            code=d["column_letters"][col-1]+str(line) if "column_letters" in d else f"R{line}C{col}"
            xcol=d["x"]["column"]
            origin_x=d["column_letters"][xcol-1]+str(line) if "column_letters" in d else f"R{line}C{xcol}"
            dest="B"+str(positions[line,col]) if raw else chr(71+j)+str(i)
            table.append([i,json.dumps(level["level"],ensure_ascii=False),json.dumps(v["unit_id"],ensure_ascii=False),
                          line,col,origin_x,code,dest])
    return list(map(list,zip(*table,strict=True)))


MAP_NAMES=["Level index","Level ID","Unit ID","Source row","Source Y column","Input X cell","Input Y cell","XYData cell"]


def configure(s, sheet, d):
    """Create formulas from fixed functions and column letters, never from user text."""
    op=s.op
    spec=d["replicates"]
    s.stats_data=d
    s.stats_edit=None
    s.stats_map=links(d)
    s.stats_base=matrix(d)
    s.stats_expected=s.stats_base
    long_names,units=layout(d)
    sheet.cols=len(long_names)
    sheet.activate()
    require(op.lt_exec("page.xlcolname=1;"),"Cannot set worksheet notation for statistics")
    for i,(col,name,unit) in enumerate(zip(s.stats_base,long_names,units,strict=True)):
        values=[v if v is not None else float('nan') for v in col]
        sheet.from_list(i,values,lname=name,units=unit,axis="X" if not i else "Y" if i==1 else "N")
    if s.half_width:
        for i,kind in ((0,"X"),(1,"Y"),(2,"E")):
            require(sheet.obj.SetColDesignations(kind,0,i,i) is True,"Origin rejected summary column roles")
    for i,expr in formulas(spec).items():
        s.check("replicate-formula")
        sheet.set_formula(i,expr)
    require(op.lt_exec("run -p au;doc -uw;"),"统计公式更新失败")
    s.check("add-observation-map")
    mapped=sheet.get_book().add_sheet("MeasurementMap")
    s.sheets.append("MeasurementMap")
    for i,(col,label) in enumerate(zip(s.stats_map,MAP_NAMES,strict=True)):
        mapped.from_list(i,col,lname=label,axis="N")
    sheet.activate()
    inspect_sheet(s,sheet)


def inspect_sheet(s,sheet):
    d=s.stats_data
    expected=s.stats_expected
    names,units=layout(d)
    require(sheet.cols==len(expected) and sheet.rows==len(d["rows"]),"Replicate worksheet dimensions changed")
    require(sheet.get_labels("L")==names and sheet.get_labels("U")==units,"统计工作表列名或单位变化")
    expr=formulas(d["replicates"])
    out=[]
    for i,values in enumerate(expected):
        require(sheet.obj[i].GetStrProp("formula")==expr.get(i,""),f"统计公式或原列变化，列 {i+1}")
        col=sheet.to_list(i)
        require(len(col)<=len(values),"Unexpected worksheet cells")
        if len(col)<len(values):
            col=col+[None]*(len(values)-len(col))
        for j,(a,b) in enumerate(zip(col,values,strict=True)):
            if b is None:
                require(a is None or isinstance(a,float) and math.isnan(a),"Absent replicate was filled")
                col[j]=None
            elif i in expr:
                require(near(a,b,expected[2][j] if i==1 else 0.0),f"统计值不符，表行 {j+1} 列 {i+1}，请核对数值精度")
            else:
                require(a==b,f"Raw observation or count changed at row {j+1}, column {i+1}")
        out.append(col)
    mapped=s.op.find_sheet("w",MAP)
    require(mapped is not None and mapped.rows==len(s.stats_map[0]) and mapped.cols==len(MAP_NAMES)
            and mapped.get_labels("L")==MAP_NAMES,"原始观测映射范围变化")
    for i,val in enumerate(s.stats_map):
        require(mapped.to_list(i)==val and not mapped.obj[i].GetStrProp("formula"),"原始记录对应关系变化")
    kinds=[s.op.po.COLTYPE_X,s.op.po.COLTYPE_Y]+[s.op.po.COLTYPE_NONE]*(len(expected)-2)
    if s.half_width:
        kinds[2]=s.op.po.COLTYPE_ERROR
    require([sheet.obj[i].GetType() for i in range(sheet.cols)]==kinds,"统计列指定变化")
    return dict(columns=out, formulas={chr(65+i):v for i,v in expr.items()},names=names,units=units,
                mapping=dict(zip(MAP_NAMES,s.stats_map,strict=True)),input_edit=s.stats_edit)


def edit_input(s,sheet):
    """Change one raw cell. Both mean and error are read from Origin formulas after recalculation."""
    source=6 if s.half_width else 1
    before=s.stats_base[source][0]
    for delta in (1.0,-2.75,3.5):
        new=before+delta
        if math.isfinite(new) and new!=before:
            expected=matrix(s.stats_data,new)
            if expected[1][0]!=s.stats_base[1][0] and (not s.half_width or expected[2][0]!=s.stats_base[2][0]):
                break
    else:
        raise ValueError("当前数值量级无法可靠验证编辑，请先核对读数尺度")
    cell=chr(65+source)+"1"
    require(s.op.lt_exec(f"col({chr(65+source)})[1]={new:.17g};run -p au;doc -uw;"),"原始单元格修改失败")
    s.stats_edit=dict(cell=cell,before=before,after=new)
    s.stats_expected=expected
    actual=inspect_sheet(s,sheet)["columns"]
    return actual[1][0],actual[2][0] if s.half_width else None


def verified_values(o,d,edited):
    table=o["statistics"]
    change=table["input_edit"]
    require(bool(change)==edited,"Wrong edit state in replicate table")
    specs=d["replicates"]
    require(table["formulas"]=={chr(65+i):v for i,v in formulas(specs).items()},"Recorded formula mismatch")
    expected=matrix(d,change["after"] if change else None)
    cols=table["columns"]
    expr=formulas(specs)
    require(len(cols)==len(expected) and o["x"]==cols[0] and o["y"]==cols[1],"Plot and summary are not linked")
    for i,(actual,plan) in enumerate(zip(cols,expected,strict=True)):
        require(len(actual)==len(plan) and (all(near(a,b,expected[2][j] if i==1 else 0)
                for j,(a,b) in enumerate(zip(actual,plan,strict=True))) if i in expr else actual==plan),
                "Raw or computed observation differs from the independently reconstructed value")
    if expr:
        require(o["errors"][0]["h"]==cols[2],"Error plot is detached from the worksheet")
        materialized=[dict(row,y=y,h=h,lower=y-h,upper=y+h) for row,y,h in
                      zip(d["rows"],cols[1],cols[2],strict=True)]
        return dict(d,rows=materialized)
    return d


def reports(plan,observed,edit,folder):
    d=plan["data_analysis"];spec=d["replicates"]
    data=dict(plan_id=plan["plan_id"],source_sha256=d["sha256"],measurement_unit=d["y"]["unit"],
              coordinate_unit=d["x"]["unit"],replicates=spec,original_plot_rows=d["rows"],
              formulas=observed["statistics"]["formulas"],edit_probe=edit["statistics"]["input_edit"],
              meaning=LABELS[spec["mode"]],snapshot=True)
    persist(folder/"replicates.json",data)
    lines=["重复观测 · "+data["meaning"]+" · "+d["data_kind"],
           "生成时的快照。编辑副本后，重新核对 Origin 的公式列与图件。","",
           "X　"+d["x"]["quantity"]+" / "+d["x"]["unit"],"Y　"+d["y"]["quantity"]+" / "+d["y"]["unit"]]
    if spec["mode"]=="raw":
        lines.append("只列原值与 n，不假定独立性，不计算均值、SD 或 SEM。")
    else:
        lines.extend(["独立性依据　"+spec["reason"],"误差棒　"+d["error"]["definition"],
                      "样本 SD 用 n−1 作分母，SEM = SD / √n。未包含系统误差，不提供置信区间。"])
    for group in spec["levels"]:
        lines.extend(["",f"水平 {group['level']}　X = {group['x_text']}　n = {group['n']}"])
        if group.get("conditions"):
            lines.append("条件　"+json.dumps(group["conditions"],ensure_ascii=False))
        if spec["mode"]!="raw":
            lines.append(f"均值 {group['mean']:.12g}　样本 SD {group['sd']:.12g}　SEM {group['sem']:.12g}　自由度 {group['df']}")
        for value in group["observations"]:
            where=value.get("cell") or f"原行 {value['source_row']}，列 {value['column']}"
            lines.append(f"  {where}　{value['unit_id']}　{value['y_text']}")
    with (folder/"replicates.txt").open("x",encoding="utf8",newline="\n") as f:
        f.write("\n".join(lines)+"\n")
    return {name:file_hash(folder/name) for name in ("replicates.txt","replicates.json")}
