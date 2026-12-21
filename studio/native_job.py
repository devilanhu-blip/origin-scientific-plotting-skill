"""Two-table continuous variation. Independent input reconciliation and editable Origin pages."""
from __future__ import annotations

import csv
import json
import math
import shutil
from decimal import Decimal, localcontext

from . import native_optical, page_layout
from .selection import require, file_hash, persist
from .scientific_checks import check_selection
from .xlsx_loader import inspect_xlsx

XY = "[StudioData]XYData"
RAW = "StudioGraph"
DELTA = "Corrected"
AMOUNTS = {"mol/L":Decimal(1), "mmol/L":Decimal(".001"), "mM":Decimal(".001")}
COLUMNS = ("metal_volume","ligand_volume","metal_concentration","ligand_concentration","final_volume")
TABLE = ["source_row","x","y","trace_id","recipe_row","group","sample","metal_mol","ligand_mol",
         "total_mol","baseline","corrected"]


def near(a,b,rtol=1e-12,atol=1e-12):
    return (type(a) in (int,float) and math.isfinite(a) and math.isfinite(b)
            and math.isclose(a,b,rel_tol=rtol,abs_tol=atol))


def corrected(data):
    return data["job"]["baseline"] == "endpoints"


def source_map(original, meta, columns, digest):
    snapshot=inspect_xlsx(original,meta["sheet"],meta["cell_range"])
    require(snapshot.source["range_sha256"]==meta["range_sha256"]==digest
            and snapshot.source["headers"]==meta["headers"] and
            snapshot.source["column_letters"]==meta["column_letters"],"Source range or sheet has changed")
    indices={k:meta["headers"].index(v) for k,v in columns.items() if v is not None}
    require(len(set(indices.values()))==len(indices), "Reused source field")
    values={}
    for (line,cells),record in zip(snapshot.records,meta["source_rows"],strict=True):
        addresses=[letter+str(line) for letter in meta["column_letters"]]
        require(line==record["source_row"] and cells==record["cells"] and record["cell_refs"]==addresses,
                "Workbook text or cell references differ")
        parts={k:cells[j] for k,j in indices.items()}
        key=parts["group"],parts["sample"]
        require(key not in values and all(v.strip() for v in key), "Non-unique sample identity")
        values[key]=line,addresses,parts
    return values,snapshot


def validate(plan,out):
    """Match every key a second time, independently of the planner's ordering."""
    d=plan["data_analysis"]
    model=d["job"]
    chart=plan["chart_semantics"]
    require(d["format"]=="xlsx" and d["model"]=="none" and not d.get("error_bindings")
            and chart["kind"]=="scatter" and not chart["connect"] and chart["series"]==2
            and chart["trace_mode"]=="job" and len(chart["traces"])==2
            and model["fraction"] in ("ligand","metal") and model["baseline"] in ("none","endpoints")
            and not set(d).intersection({"arrhenius","calibration","standards","ys","error","errors"}),
            "Unexpected continuous-variation model")
    source=out/"input_snapshot.xlsx"
    require(file_hash(source)==d["sha256"],"Workbook snapshot changed")
    meta=model["reading_source"]
    other=model["recipe_source"]
    require((meta["sheet"],meta["cell_range"])==(d["sheet"],d["cell_range"]) and
            (other["sheet"],other["cell_range"])==(model["recipe_sheet"],model["recipe_range"])
            and d["sheet"]!=other["sheet"],"Expected two distinct worksheet choices")
    readings,observations=source_map(source,meta,model["reading"],d["range_sha256"])
    recipes,stocks=source_map(source,other,model["recipe"],model["recipe_range_sha256"])
    optical=native_optical.validate(plan,out) if "optical" in d else None
    request=json.loads((out/"confirmation.json").read_text("utf8"))["request"] if optical else {"job":model}
    conflicts=check_selection(observations,request,recipe=stocks)
    if conflicts:
        require(False, "Experiment and source disagree: "+conflicts[0]["reason"])
    require(set(readings)==set(recipes) and len(readings)==len(d["rows"]), "Unmatched sample identities")
    groups=model["groups"]
    require(len(groups)==2 and len(set(groups))==2 and set(groups)=={k[0] for k in readings},
            "Incorrect sample groups")
    keys=[k for g in groups for k in readings if k[0]==g]
    units=model["units"]
    require(units["absorbance"] in ("1","无量纲","dimensionless") and all(units[k]=="mL" for k in
            ("metal_volume","ligand_volume","final_volume")) and all(
                units[k] in AMOUNTS for k in ("metal_concentration","ligand_concentration")),
            "Unverified physical units")
    if corrected(d):
        require(model["confirm_baseline"] is True and model["reason"].strip() and
                units["wavelength"]=="nm" and model["conditions"]["wavelength_nm"]>0
                and model["conditions"]["reference"].strip(), "No verified endpoint correction method")
    calculations=[]
    totals={}
    with localcontext() as ctx:
        ctx.prec=60
        for key,row in zip(keys,d["rows"],strict=True):
            record,cells,r=readings[key]
            recipe,other_cells,v=recipes[key]
            require((row["group"],row["sample"])==key and row["source_row"]==record and
                    row["recipe_row"]==recipe and row["cell_refs"]==cells and row["recipe_cell_refs"]==other_cells
                    and (row["raw_y_text"]==r["absorbance"] and row["y"]==optical[record]["absorbance"]
                         if optical else row["y_text"]==r["absorbance"] and row["y"]==float(r["absorbance"])),
                    "Reading, recipe, raw absorbance or source row mismatch")
            require(all(row[k]==float(v[k]) for k in COLUMNS),"Recipe numbers differ")
            vm,vl,cm,cl,vf=(Decimal(v[k]) for k in COLUMNS)
            require(cm>0 and cl>0 and vf>0 and min(vm,vl)>=0 and vm+vl<=vf, "Invalid mixture or dilution")
            nm=cm*AMOUNTS[units["metal_concentration"]]*vm/1000
            nl=cl*AMOUNTS[units["ligand_concentration"]]*vl/1000
            total=nm+nl
            require(total>0, "No solute in mixture")
            constants=(total,vf,cm,cl)
            base=totals.setdefault(key[0],constants)
            require(all(math.isclose(a,b,rel_tol=1e-9,abs_tol=0) for a,b in zip(constants,base,strict=True)),
                    "Composition series is not at constant amount and final volume")
            x=(nl if model["fraction"]=="ligand" else nm)/total
            require(near(row["x"],x) and float(row["x_text"])==row["x"] and
                    all(near(row[k],val,atol=0) for k,val in zip(("metal_mol","ligand_mol","total_mol"),
                                                                (nm,nl,total),strict=True)),
                    "Invalid mole fraction direction or amount")
            if corrected(d):
                require(float(r["wavelength"])==row["wavelength"]==model["conditions"]["wavelength_nm"]
                        and r["reference"]==row["reference"]==model["conditions"]["reference"],
                        "Unverified wavelength or reference")
            absorbance=Decimal(r["absorbance"])
            if optical:
                absorbance=-(absorbance/native_optical.maximum(d)).log10()
                endpoint="x0" if x==0 else "x1" if x==1 else None
                require(optical[record]["endpoint"]==endpoint and optical[record]["included"] is True,
                        "Incorrect endpoint identity for this optical reading")
            calculations.append((x,absorbance))
        first=1
        for i,(trace,legend,pen,g) in enumerate(zip(chart["traces"],chart["legend"],plan["appearance"]["series"],
                                                  groups,strict=True),1):
            members=[k for k in keys if k[0]==g]
            end=first+len(members)-1
            points=calculations[first-1:end]
            require(trace["group_value"]==g and trace["first"]==first and trace["last"]==end
                    and trace["label"]==legend["label"] and trace["id"]==legend["id"]==pen["id"]==f"y{i}"
                    and trace["source_rows"]==[readings[k][0] for k in members]
                    and trace["recipe_rows"]==[recipes[k][0] for k in members]
                    and len({x for x,y in points})>=3,"Inconsistent group, range or visual label")
            if corrected(d):
                start_values=[y for x,y in points if x==0]
                end_values=[y for x,y in points if x==1]
                require(len(start_values)==len(end_values)==1, "Expected an unambiguous pair of pure endpoints")
                a,b=start_values[0],end_values[0]
            for row,(x,y) in zip(d["rows"][first-1:end],points,strict=True):
                require(row["trace_id"]==trace["id"],"Observation assigned to another group")
                if corrected(d):
                    baseline=a+(b-a)*x
                    require(near(row["baseline"],baseline) and near(row["corrected"],y-baseline),
                            "Correction does not use this group's two endpoints")
                else:
                    require(row["baseline"] is None and row["corrected"] is None, "Unexpected correction")
            first=end+1
    with (out/"rows.csv").open("r",encoding="utf-8-sig",newline="") as stream:
        rows=csv.reader(stream,strict=True)
        require(next(rows)==TABLE,"Different continuous-variation table fields")
        for actual,row in zip(rows,d["rows"],strict=True):
            require(actual[:7]==[str(row["source_row"]),row["x_text"],row["y_text"],row["trace_id"],
                                 str(row["recipe_row"]),row["group"],row["sample"]] and
                    all((v=="" if row[k] is None else float(v)==row[k])
                        for k,v in zip(TABLE[7:],actual[7:],strict=True)), "Canonical table changed")
    require(file_hash(source)==d["sha256"], "Workbook changed while validating")
    persist(out/"task.json",dict(schema_version="studio.job/1",mode="continuous_variation",data_kind=d["data_kind"],
            source_sha256=d["sha256"],readings=d["range_sha256"],recipes=model["recipe_range_sha256"],
            fraction=model["fraction"],basis=model["baseline"],chart=chart,fit={"model":"none"},
            pages=[RAW,DELTA] if corrected(d) else [RAW],delivery=plan["delivery"],
            **({"optical":d["optical"]} if optical else {})))
    persist(out/"validation.json",dict(passed=True,rows=len(keys),columns=TABLE,
            known_keys=[list(key) for key in keys],moles={k:float(v[0]) for k,v in totals.items()}))


def endpoints(data):
    items = {}
    for i,r in enumerate(data["rows"],1):
        if r["x"] in (0,1):
            key=(r["group"],int(r["x"]))
            require(key not in items, "Ambiguous baseline anchor")
            items[key]=i
    return items


def formulas(data):
    job=data["job"]
    opt=native_optical.formulas(data,"job") if "optical" in data else {}
    expressions={**{ord(k)-65:v for k,v in opt.items()},6:"col(I)*col(K)",7:"col(J)*col(L)",18:"col(G)+col(H)",19:"col(S)/col(M)",
                 0:("col(H)" if job["fraction"]=="ligand" else "col(G)")+"/col(S)"}
    if corrected(data):
        ia=endpoints(data)
        g0,g1=job["groups"]
        def anchor(x):
            return f"((2-col(E))*col(B)[{ia[g0,x]}]+(col(E)-1)*col(B)[{ia[g1,x]}])"
        expressions[2]="(1-col(A))*"+anchor(0)+"+col(A)*"+anchor(1)
        expressions[3]="col(B)-col(C)"
    else:
        expressions.update({2:"col(G)/col(S)",3:"col(H)/col(S)"})
    return expressions


def names(data):
    axes = ("Endpoint baseline A0","Corrected absorbance") if corrected(data) else ("Metal fraction","Ligand fraction")
    return [data["x"]["quantity"],"Absorbance A",*axes,"Series","Reading row","Fe amount","Ligand amount",
            "Fe stock","Ligand stock","Fe volume","Ligand volume","Final volume","Recipe row","Group key",
            "Sample key","Measurement","Reference","Total amount","Final total"]+(
            native_optical.labels(data) if "optical" in data else [])


UNITS = ["1","1","1","1","","","μmol","μmol","mmol/L","mmol/L","mL","mL","mL","","","","","","μmol","mmol/L"]


def units(data):
    return UNITS+(native_optical.units(data) if "optical" in data else [])


def literal(text):
    # Preserve e.g. 01 and 1 as distinct keys even when Origin accepts only mixed text/numeric format.
    return json.dumps(text,ensure_ascii=False) if text is not None else "(unspecified)"


def columns(data,changes=None):
    job=data["job"]
    groups=job["groups"]
    changes=changes or {}
    result=[]
    for index,row in enumerate(data["rows"]):
        y=changes.get((index,1),row["y"])
        if "optical" in data:
            raw=changes.get((index,20),row["raw_y"])
            y=native_optical.reading(data,raw)
        cm,cl=[row[k]*(1000 if job["units"][k]=="mol/L" else 1) for k in
               ("metal_concentration","ligand_concentration")]
        vm,vl=changes.get((index,10),row["metal_volume"]),changes.get((index,11),row["ligand_volume"])
        nm,nl=cm*vm,cl*vl
        x=(nl if job["fraction"]=="ligand" else nm)/(nm+nl)
        result.append([x,y,nm/(nm+nl),nl/(nm+nl),groups.index(row["group"])+1,row["source_row"],nm,nl,cm,cl,
                       vm,vl,row["final_volume"],row["recipe_row"],literal(row["group"]),literal(row["sample"]),
                       literal(str(row["wavelength"])+" nm" if row["wavelength"] is not None else None),
                       literal(row["reference"]),nm+nl,(nm+nl)/row["final_volume"]])
        if "optical" in data:
            result[-1].extend([raw,raw/native_optical.maximum(data),1])
    if corrected(data):
        ia=endpoints(data)
        for row,v in zip(data["rows"],result,strict=True):
            x=v[0]
            a,b=(result[ia[row["group"],j]-1][1] for j in (0,1))
            v[2]=(1-x)*a+x*b
            v[3]=v[1]-v[2]
    return [list(v) for v in zip(*result,strict=True)]


def inspect_sheet(sheet,expected,expr,data=None):
    require(sheet is not None and sheet.rows==len(expected[0]) and sheet.cols==len(expected),
            "Changed sample worksheet dimensions")
    values=[]
    for i,col in enumerate(expected):
        actual=sheet.to_list(i)
        require(sheet.obj[i].GetStrProp("formula")==expr.get(i,""), f"Worksheet formula {i+1} changed")
        if i in expr:
            require(len(actual)==len(col) and all(near(a,b) for a,b in zip(actual,col,strict=True)),
                    f"Derived column {i+1} differs from the verified composition")
        else:
            require(actual==col, f"Sample inputs changed in column {i+1}")
        values.append(actual)
    expected_units=units(data or {})
    require(sheet.get_labels("U")[:len(expected_units)]==expected_units,"Mixture units differ")
    if data and "optical" in data:
        require(sheet.get_labels("L")[20:]==native_optical.labels(data)
                and all(native_optical.close(a,b) for a,b in zip(values[1],expected[1],strict=True))
                and all(a==b or math.isclose(a,b,rel_tol=3e-15,abs_tol=0)
                        for a,b in zip(values[21],expected[21],strict=True)), "Converted optical columns differ")
    return values


def checked_session(folder,plan):
    from .guard import GuardedSession
    data=plan["data_analysis"]

    class JobSession(GuardedSession):
        protected=False
        notes=None
        edits=None
        expected=columns(data)
        expr=formulas(data)
        arrhenius=False
        linear_fit=False
        half_width=False
        column_width=plan["delivery"]["page"]=="85mm"
        wide_page=plan["delivery"]["page"]=="16:9"

        def _adopt(self,path):
            if getattr(self,"restore_values",False):
                self.expected=columns(data)
                self.edits=None
                self.restore_values=False
            super()._adopt(path)

        def _contents(self):
            super()._contents()
            if self.protected:
                sheet=self.op.find_sheet("w",XY)
                inspect_sheet(sheet,self.expected,self.expr,data)
            if self.notes is not None:
                notes=self.op.find_sheet("w","[StudioData]Provenance")
                require(notes is not None and notes.cols==2 and notes.rows==len(self.notes) and
                        notes.to_list(0)==list(self.notes) and notes.to_list(1)==list(self.notes.values())
                        and all(not notes.obj[i].GetStrProp("formula") for i in range(2)),
                        "Unverified recipe provenance")
    return JobSession(folder,enabled=True)


def page_names(data):
    return [RAW,DELTA] if corrected(data) else [RAW]


def page_plan(plan,name):
    d=plan["data_analysis"]
    require(name in page_names(d),"Unselected graph page")
    return dict(plan,data_analysis=dict(d,job_plot=name,
                y=dict(quantity="校正吸光度 ΔA" if name==DELTA else "吸光度 A",unit="1",job_axis=True),
                x=dict(d["x"],job_axis=True)))


def title(data):
    wave=data["job"]["conditions"]["wavelength_nm"]
    what="校正吸光度" if data["job_plot"]==DELTA else ("换算吸光度" if "optical" in data else "原始吸光度")
    label=str(wave).removesuffix(".0") if wave else ""
    scope=f" · {label} nm" if label and len(label)<=9 else ""
    kind={"SIMULATED":"（模拟数据）","PROCESSED":"（已处理数据）"}.get(data["data_kind"],"")
    return what+scope+kind


def setup(s,plan):
    d=plan["data_analysis"]
    job=d["job"]
    sheet=s.workbook()
    sheet.cols=len(s.expected)
    cols=names(d)
    for j,(values,label,unit) in enumerate(zip(s.expected,cols,units(d),strict=True)):
        role="X" if j==0 else "Y" if j==1 or (j==3 and corrected(d)) else "N"
        sheet.from_list(j,values,lname=label,units=unit,axis=role)
    sheet.activate()
    require(s.op.lt_exec("page.xlcolname=0;"), "Cannot lock the worksheet column notation")
    for j,formula in s.expr.items():
        s.check("set-composition-formula")
        sheet.set_formula(j,formula)
    require(s.op.lt_exec("run -p au;doc -uw;"),"Calculation did not finish")
    inspect_sheet(sheet,s.expected,s.expr,d)
    s.protected=True
    s.check("paired-inputs")
    meta=s.provenance()
    meta.cols=2
    notes={"Data kind":d["data_kind"],"Workbook SHA-256":d["sha256"],"Plan":plan["plan_id"],
           "Readings":d["sheet"]+" / "+d["cell_range"],"Reading digest":d["range_sha256"],
           "Recipe":job["recipe_sheet"]+" / "+job["recipe_range"],"Recipe digest":job["recipe_range_sha256"],
           "Direction":job["fraction"]+" / amount fraction, axis A",
           "Inputs":"B raw absorbance, I/J stocks in mmol/L, K/L and M in mL",
           "Keys":"O/P = group and sample, quoted text, F/N = physical rows",
           "Amounts":"G/H in micromoles, S total, T total in mmol/L",
           "Baseline":("C is group endpoint baseline, D is B-C" if corrected(d) else
                       "No correction. C and D are metal and ligand fractions."),
           "Method":literal(job.get("reason")) if corrected(d) else "Raw observations only",
           "Measurement":"Single wavelength "+str(job["conditions"]["wavelength_nm"])+" nm"
                         if job["conditions"]["wavelength_nm"] else "Wavelength not verified",
           "Reference":literal(job["conditions"]["reference"]),
           "Caution":"No inference of stoichiometry or binding constants. Re-run if assignments change."}
    if "optical" in d:
        notes["Inputs"]="U transmittance, V transmitted fraction, W domain validity, B derived A"
        notes.update(native_optical.metadata(d))
    for i,t in enumerate(plan["chart_semantics"]["traces"],1):
        g=t["group_value"]
        notes[f"Sample set {i}"]=literal(g)+" / "+t["label"]+f" / XYData rows {t['first']} to {t['last']}"
        if corrected(d):
            refs=endpoints(d)
            notes[f"Anchors {i}"]=f"X=0 at B{refs[g,0]}, X=1 at B{refs[g,1]}"
    meta.from_list(0,list(notes),lname="Item")
    meta.from_list(1,list(notes.values()),lname="Value")
    s.notes=notes
    s.check("paired-provenance")
    for name in page_names(d):
        second=name==DELTA
        bounds=[(3 if second else 1,t["first"],t["last"]) for t in plan["chart_semantics"]["traces"]]
        graph=s.plot_xy(sheet,"scatter",bounds,corrected=second)
        format_page(s,plan,name,graph)
        del graph


def format_page(s,plan,name,graph):
    from .native import style_graph
    graph.activate()
    layer=graph[0]
    layer.rescale()
    layer.axis("x").set_limits(-0.05,1.05,.25 if s.column_width else .2)
    values=s.expected[3 if name==DELTA else 1]
    axis=layer.axis("y")
    lo,hi,_=axis.limits
    pad=max(max(values)-min(values),hi-lo)*.055
    if min(values)-lo<pad or hi-max(values)<pad:
        axis.set_limits(min(lo,min(values)-pad),max(hi,max(values)+pad))
    style_graph(s,page_plan(plan,name),graph)


def observe(s,plan,*,edited_title=False):
    """Read and check both graph references, not just the intended input cells."""
    from .native import read_plot,SHAPES,FILLS,legend_text
    d=plan["data_analysis"]
    chart=plan["chart_semantics"]
    s.check("inspect-continuous-variation")
    sheet=s.op.find_sheet("w",XY)
    values=inspect_sheet(sheet,s.expected,s.expr,d)
    labels=sheet.get_labels("L")[:len(s.expected)]
    require(labels==names(d),"Worksheet column identity changed")
    result=dict(columns=values,formulas=[s.expr.get(i,"") for i in range(len(values))],
                labels=labels, units=units(d),source_rows=values[5],recipe_rows=values[13],pages={})
    if "optical" in d:
        result["optical"]=dict(source_rows=values[5],raw=values[20],fraction=values[21],valid=values[22],
                               absorbance=values[1],columns=list(native_optical.SLOTS["job"]),
                               formulas=native_optical.formulas(d,"job"))
    for name in page_names(d):
        page=s.op.find_graph(name)
        page.activate()
        layer=page[0]
        column=3 if name==DELTA else 1
        plots=list(layer.plot_list())
        require(len(plots)==2 and all(p.obj.GetShow() for p in plots),"Missing or hidden sample")
        observed=[read_plot(s.op,layer,p,i,column,graph_name=name) for i,p in enumerate(plots,1)]
        axes=[layer.axis(k).title for k in ("x","y")]
        specs=page_plan(plan,name)["data_analysis"]
        expected=[specs["x"]["quantity"],specs["y"]["quantity"]]
        if edited_title and name==RAW:
            expected[0]="Studio edit check"
        legend=layer.label("Legend")
        require(legend is not None and legend.get_float("show")==1, "Sample legend hidden")
        actual_legend=legend.text.replace("\r\n","\n")
        page_title=layer.label("OA_Title").text
        require(axes==expected and actual_legend==legend_text(chart["legend"]) and page_title==title(specs),
                "Sample label, measurement condition or axes changed")
        xlimits,ylimits=[list(layer.axis(k).limits) for k in ("x","y")]
        require(xlimits[0]<min(values[0]) and xlimits[1]>max(values[0]) and
                ylimits[0]<=min(values[column]) and ylimits[1]>=max(values[column]),
                "A graph axis excludes part of a sample")
        for item,t,style in zip(observed,chart["traces"],plan["appearance"]["series"],strict=True):
            start,end=t["first"],t["last"]
            require(item["plot_type"]==201 and item["range"]==[start,end] and
                    item["sources"]==[XY+"!A",XY+"!"+chr(65+column)] and item["y"]==values[column][start-1:end]
                    and item["point_color"]==style["color"] and item["shape"]==SHAPES[style["symbol"]]
                    and item["fill"]==FILLS[style["fill"]] and item["point_size"]==style["symbol_size"],
                    "Incorrect sample, worksheet range or visual style")
            for n,x,y in item["plot_trace"]:
                require(start<=n<=end and x==values[0][n-1] and y==values[column][n-1],
                        "Unlinked observation or wrong plotted data")
        obj=dict(graph=name,axes=axes,title=page_title,legend=actual_legend,
                 plots=observed,x_limits=xlimits,y_limits=ylimits)
        if s.column_width or s.wide_page:
            obj["page_fonts"]={k:layer.label(k).get_float("fsize") for k in ("XB","YL","Legend","OA_Title")}
            sizes=[18,18,16,22] if s.wide_page else [25,25,24,28]
            require(list(obj["page_fonts"].values())==sizes,"Wrong graph font settings")
        obj["page_geometry"]=page_layout.geometry(s.op, wide=s.wide_page)
        result["pages"][name]=obj
    return result


def export_pages(s,plan,out,values,generated):
    frames = {}
    for name in page_names(plan["data_analysis"]):
        second=name==DELTA
        stem="corrected" if second else "graph"
        pdf_name=(("corrected-" if second else "")+page_layout.ORIGIN_PDF if s.column_width else stem+".pdf")
        for file_name in (stem+".png",pdf_name):
            s.check("export-"+file_name)
            page=s.op.find_graph(name)
            page.activate()
            path=out/file_name
            require(not path.exists() and page_layout.export_figure(s,page,path)
                    and path.is_file() and path.stat().st_size>0,"Missing or empty graph export")
            generated[file_name]=file_hash(path)
            del page
        frames[pdf_name] = page_layout.verify_original(
            out/pdf_name, generated[pdf_name], values["pages"][name]["page_geometry"])
        if s.column_width:
            generated.update(page_layout.finish(out,generated[pdf_name],corrected=second))
        elif s.wide_page:
            generated.update(page_layout.finish_wide(out,generated,values["pages"][name]["page_geometry"],
                                                     corrected=second))
    if corrected(plan["data_analysis"]):
        require(generated["graph.png"]!=generated["corrected.png"] and
                generated["graph.pdf"]!=generated["corrected.pdf"], "Two pages yielded indistinguishable exports")
    return frames


def change_set(s,plan,out,copy,prior,probe,changes,command,*,axis=False):
    """Change only documented numeric cells in a disposable, already identified OPJU."""
    s.check("edit-"+probe)
    data=plan["data_analysis"]
    sheet=s.op.find_sheet("w",XY)
    sheet.activate()
    require(s.op.lt_exec(command+"run -p au;doc -uw;"),"Cannot recalculate the verification copy")
    s.expected=columns(data,changes)
    s.check("verify-"+probe)
    for name in page_names(data):
        graph=s.op.find_graph(name)
        format_page(s,plan,name,graph)
        if axis and name==RAW:
            graph[0].axis("x").title="Studio edit check"
        del graph
    del sheet
    target=s.save(out/(probe+".opju"))
    s.reopen(target)
    changed=observe(s,plan,edited_title=axis)
    persist(out/(probe+".json"),changed)
    # Second group membership, source values and calculated cells must stay intact.
    offset=plan["chart_semantics"]["traces"][1]["first"]-1
    require(all(x[offset:]==y[offset:] for x,y in zip(prior["columns"],changed["columns"],strict=True)),
            "The edit affected the other sample set")
    for name in page_names(data):
        require(prior["pages"][name]["plots"][1]==changed["pages"][name]["plots"][1],
                "A second sample plot changed")
    s.restore_values=True
    s.reopen(copy)
    restored=observe(s,plan)
    require(restored==prior,"A graph or table did not return to the original state")
    return changed,dict(edited_sha256=file_hash(target),source_changes=[
        dict(cell=chr(65+col)+str(i+1),old=prior["columns"][col][i],new=value)
        for (i,col),value in changes.items()],other_group_unchanged=True,restored=True)


def edit_probes(s,plan,out,copy,original):
    data=plan["data_analysis"]
    first=plan["chart_semantics"]["traces"][0]
    inner=[i for i in range(first["last"]) if 0<data["rows"][i]["x"]<1]
    require(inner, "No non-endpoint composition for the verification copy")
    i=inner[0]
    current=original["columns"]
    def change_reading(n, name, axis=False):
        if "optical" in data:
            value=current[20][n]
            multiplier=(Decimal("0.8") if name=="endpoint" else
                        Decimal(2) if value<=native_optical.maximum(data)/2 else Decimal("0.5"))
            target=float(Decimal(str(value))*multiplier)
            if target/native_optical.maximum(data)<=0 or target==value:
                target=native_optical.maximum(data)/2
            require(target!=value and 0<target<=native_optical.maximum(data),"Cannot test a T change")
            expected=native_optical.reading(data,target)
            new,record=change_set(s,plan,out,copy,original,name,{(n,20):target},
                                  f"col(U)[{n+1}]={target:.17g};",axis=axis)
            require(native_optical.close(new["columns"][1][n],expected)
                    and all(a==b for j,(a,b) in enumerate(zip(current[1],new["columns"][1],strict=True)) if j!=n),
                    "Expected exactly one absorbance change")
            return new,record,expected-current[1][n]
        new,record=change_set(s,plan,out,copy,original,name,{(n,1):current[1][n]+.125},
                             f"col(B)[{n+1}]=col(B)[{n+1}]+0.125;",axis=axis)
        return new,record,.125
    altered,record,delta=change_reading(i,"edited",axis=True)
    require(current[0]==altered["columns"][0] and current[1][i]!=altered["columns"][1][i],
            "An input edit failed to reach the original graph")
    if corrected(data):
        require(current[2]==altered["columns"][2] and
                near(altered["columns"][3][i]-current[3][i],delta),
                "An internal change affected the baseline or failed to reach the second graph")
    checks={"interior":record}
    if corrected(data):
        zero=endpoints(data)[first["group_value"],0]-1
        changed,entry,delta=change_reading(zero,"endpoint")
        require(near(changed["columns"][3][zero],0) and
                near(changed["columns"][2][i]-current[2][i],(1-current[0][i])*delta) and
                near(changed["columns"][3][i]-current[3][i],-(1-current[0][i])*delta),
                "The baseline did not follow its own measured endpoints")
        checks["endpoint"]=entry
    # Keep pure endpoints in place. A second distinct interior recipe is optional.
    j=next((n for n in inner if current[0][n]!=current[0][i]),None)
    if j is not None:
        switches={(a,col):current[col][b] for a,b in ((i,j),(j,i)) for col in (10,11)}
        commands="".join(f"stV=col({c})[{i+1}];col({c})[{i+1}]=col({c})[{j+1}];"
                         f"col({c})[{j+1}]=stV;" for c in ("K","L"))
        changed,entry=change_set(s,plan,out,copy,original,"volumes",switches,commands)
        require(current[1]==changed["columns"][1] and near(changed["columns"][0][j],current[0][i])
                and near(changed["columns"][0][i],current[0][j]), "Recipe edit did not update the X coordinates")
        checks["volumes"]=entry
    return checks


def report(plan,observed,checks):
    data=plan["data_analysis"]
    job=data["job"]
    reports=[]
    values=observed["columns"]
    for index,r in enumerate(data["rows"]):
        reports.append(dict(group=r["group"],sample=r["sample"],worksheet_row=index+1,
                            reading_row=r["source_row"],recipe_row=r["recipe_row"],
                            reading_cells=r["cell_refs"],recipe_cells=r["recipe_cell_refs"],
                            metal_volume=r["metal_volume"],ligand_volume=r["ligand_volume"],
                            metal_concentration=r["metal_concentration"],ligand_concentration=r["ligand_concentration"],
                            metal_mol=r["metal_mol"],ligand_mol=r["ligand_mol"],total_mol=r["total_mol"],
                            final_mL=r["final_volume"],wavelength_nm=r["wavelength"],reference=r["reference"],
                            x=values[0][index],A=values[1][index],A_text=r["y_text"],
                            baseline=values[2][index] if corrected(data) else None,
                            delta_A=values[3][index] if corrected(data) else None))
        if "optical" in data:
            # Only the original tokens establish exact ties. Keep the separate Origin reading
            # so worksheet rounding remains visible and independently verifiable.
            row=reports[-1]
            row["origin_readback"]={k:row[k] for k in ("x","A","baseline","delta_A")}
            row.update(x=r["x"],A=r["y"],baseline=r["baseline"],delta_A=r["corrected"])
    return dict(data_kind=data["data_kind"],source_sha256=data["sha256"],plan_id=plan["plan_id"],
                reading_range=[data["sheet"],data["cell_range"]],reading_range_sha256=data["range_sha256"],
                recipe_range=[job["recipe_sheet"],job["recipe_range"]],recipe_range_sha256=job["recipe_range_sha256"],
                readings=job["reading"],recipes=job["recipe"],units=job["units"],fraction=job["fraction"],
                baseline=job["baseline"],reason=job.get("reason"),endpoints=job["endpoints"],
                species_basis=job.get("species_basis"),
                conditions=job["conditions"],warnings=job["warnings"],group_details=job["group_details"],
                observations=reports,native_pages=observed["pages"],formulas=observed["formulas"],copy_edits=checks,
            **({"optical":data["optical"]} if "optical" in data else {}),
                inferred_stoichiometry=None,stability_constant=None)


def report_text(r):
    def f(value):
        return format(value,".12g") if value is not None else "—"
    direction="配体" if r["fraction"]=="ligand" else "金属"
    on=r["baseline"]=="endpoints"
    rows=["Fe³⁺–钛铁试剂 · 连续变化法 · "+r["data_kind"],"",
          "原始吸光度与端点校正图" if on else "仅原始吸光度图，未应用基线。",
          "读数　"+" / ".join(r["reading_range"]),"配方　"+" / ".join(r["recipe_range"]),
          "配对键　组别和样号逐字匹配。每组保留读数表中的原始顺序。",
          "横轴　"+direction+"物质的量分数。n = cV，x = n"+direction+" / (n金属 + n配体)。",
          "波长　"+f(r["conditions"]["wavelength_nm"])+" nm，参比　"+literal(r["conditions"]["reference"])]
    if "optical" in r:
        rows[2]="换算吸光度与端点校正图" if on else "仅换算吸光度图，未应用端点校正。"
        rows.extend(["由透光率先换算为 A。工程输入在 XYData 的 U 列，详见 optical.txt。",
                     "最高点按原文复算后发布的数值判定，数值相同的样号全部保留。",
                     "工程工作表的计算末位可能略有不同。实际读回值另列于 job.json 的 origin_readback。"])
    if r.get("species_basis"):
        rows.append("试剂代号与物种对应　"+" ".join(r["species_basis"].split()))
    rows.extend(r["warnings"])
    if on:
        rows.extend(["依据　"+" ".join(r["reason"].split()),
                     "按每组自己的实测端点计算 A₀ = (1 − x)A(0) + xA(1)，ΔA = A − A₀。"])
    for group in r["group_details"]:
        label=group["group"]
        rows.extend(["",literal(label)+" 组　"+str(group["n"])+" 点，总量 "+f(group["total_mol"]*1e6)+
                     " μmol，定容 "+f(group["final_volume"])+" mL。"])
        if on:
            for x in (0,1):
                v=next(o for o in r["observations"] if o["group"]==label and o["x"]==x)
                rows.append(f"端点 x={x}，读数行 {v['reading_row']}，配方行 {v['recipe_row']}，A={v['A_text']}。")
        for val in (["y","corrected"] if on else ["y"]):
            selected=group[val+"_max_rows"]
            points=[p for p in r["observations"] if p["group"]==label and p["reading_row"] in selected]
            note="（并列）" if len(points)>1 else "（端点）" if points[0]["x"] in (0,1) else ""
            rows.append(("ΔA" if val=="corrected" else "A")+" 观测最高点"+note+"　"+
                        "，".join(literal(p["sample"])+" / x="+f(p["x"]) for p in points))
    note=("表中分数按当前方向计算。x、A、A₀、ΔA 列保留复算值，透光率原文见换算报告。"
          if "optical" in r else "表中分数按当前方向计算。数值显示保留至多 12 位有效数字，原始 A 保留录入文本。")
    if "optical" in r and not on:
        note="表中分数按当前方向计算。x 和 A 保留复算值。未校正，A₀ 和 ΔA 列均为空。透光率原文见换算报告。"
    def numeric(value):
        return str(value) if "optical" in r and value is not None else f(value)
    rows.extend(["",note,
                 "组别\t样号\t读数行\t配方行\t工程行\t金属体积(mL)\t配体体积(mL)\t金属浓度("+
                 r["units"]["metal_concentration"]+")\t配体浓度("+r["units"]["ligand_concentration"]+
                 ")\tn金属(mol)\tn配体(mol)\t定容(mL)\tx\tA\tA₀\tΔA"])
    for p in r["observations"]:
        rows.append("\t".join([literal(p["group"]),literal(p["sample"]),str(p["reading_row"]),str(p["recipe_row"]),
                               str(p["worksheet_row"]),f(p["metal_volume"]),f(p["ligand_volume"]),
                               f(p["metal_concentration"]),f(p["ligand_concentration"]),
                               f(p["metal_mol"]),f(p["ligand_mol"]),f(p["final_mL"]),
                               numeric(p["x"]),p["A_text"].strip(),numeric(p["baseline"]),numeric(p["delta_A"])]))
    rows.extend(["","离散观测的最大值不能确定唯一配位比。未推断配比、稳定常数或光谱峰位。",
                 "工程中的端点和样品行位置固定。更改组别、样号、端点、配方或方法后应重新生成并核验。",
                 "本记录对应原工程。手动修改不更新已导出的图件和报告。","原工作簿 SHA-256　"+r["source_sha256"]])
    return "\n".join(rows)+"\n"


def exercise(s,out,plan):
    setup(s,plan)
    original=observe(s,plan)
    persist(out/"before.json",original)
    project=s.save(out/"project.opju")
    digest=file_hash(project)
    generated={"project.opju":digest}
    frames = export_pages(s,plan,out,original,generated)
    probes=out/"reopen"
    probes.mkdir()
    copy=probes/"original.opju"
    shutil.copyfile(project,copy)
    s.reopen(copy)
    reopened=observe(s,plan)
    persist(probes/"readback.json",reopened)
    require(original==reopened,"Reopening changed a continuous-variation page or data")
    checks=edit_probes(s,plan,probes,copy,reopened)
    restored=observe(s,plan)
    persist(probes/"restored.json",restored)
    require(restored==original and file_hash(copy)==file_hash(project)==digest,"Original project not restored")
    results=report(plan,restored,checks)
    persist(out/"job.json",results)
    generated["job.json"]=file_hash(out/"job.json")
    with (out/"job.txt").open("x",encoding="utf-8",newline="\n") as stream:
        stream.write(report_text(results))
    generated["job.txt"]=file_hash(out/"job.txt")
    if "optical" in plan["data_analysis"]:
        generated.update(native_optical.reports(plan,restored,checks,out))
    return dict(project_sha256=digest,generated_sha256=generated,pdf_frames=frames,
                edited_sha256=checks["interior"]["edited_sha256"],readback=True,
                saved_and_reopened=True,original_restored=True,plot_row_count=len(restored["source_rows"]),
                series_count=2,page_count=len(restored["pages"]),edited_series=1,untouched_series=[2],
                type="Origin continuous variation",inputs_preserved=True,copy_edits=checks)
