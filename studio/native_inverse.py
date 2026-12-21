"""Check and link range-limited inverse predictions to the verified FitLinear operation."""
from __future__ import annotations

import json
import math
import statistics
import sys
from fractions import Fraction

from .selection import require, file_hash, persist
from . import native_limits, native_optical

TAB = "Prediction"
NAME = "[StudioData]"+TAB
COLUMNS = ("Sample ID", "Role", "Response", "Dilution", "Status code", "X measured",
           "X original", "u measured", "u original", "Source row", "QC target",
           "QC abs error", "QC gate", "X lower", "X upper", "Min abs slope", "QC tolerance",
           "Slope", "Intercept", "Mean X", "Sxx", "Residual s", "Standards n",
           "Precision floor", "Range code", "Original code (2 for QC)")
NAMES = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
CODES = {"in_range":0, "below_range":-1, "above_range":1}
TEXT = {"in_range":"范围内", "below_range":"测液低于下限", "above_range":"测液高于上限"}
EPS = 64 * sys.float_info.epsilon


def finite(x):
    return type(x) in (int,float) and math.isfinite(x)


def match(x, expected, scale=0):
    if expected is None:
        return x is None
    return finite(x) and finite(expected) and math.isclose(x,expected,rel_tol=2e-9,abs_tol=abs(scale)*2e-11)


def required(v, key):
    require(key in v, "Missing inverse-calibration input "+key)
    return v[key]


def units(inv):
    x,y,b=inv["x_unit"],inv["y_unit"],inv["slope_unit"]
    return ["","",y,"1","1",x,x,x,x,"1",x,x,"1",x,x,b,x,b,y,x,"("+x+")^2",y,"1",y,"1","1"]


def rebuild(xs,ys,inv):
    """Separate floating-point calculation over actual standard values."""
    n=len(xs)
    require(n>=3 and len(set(xs))>=3 and len(ys)==n, "Not enough distinct standards")
    mx=statistics.fmean(xs)
    ss=math.fsum((v-mx)**2 for v in xs)
    b,a=statistics.linear_regression(xs,ys)
    residuals=[y-(a+b*x) for x,y in zip(xs,ys,strict=True)]
    rss=math.fsum(v*v for v in residuals)
    sy=math.sqrt(rss/(n-2))
    xmin,xmax=inv["x_range"]
    limits=sorted((a+b*xmin,a+b*xmax))
    scale=max(abs(v) for v in [*ys,*limits,a+b*min(xs),a+b*max(xs),inv.get("blank_y") or 0.])
    floor=EPS*scale
    minimum=max(floor/(max(xs)-min(xs)),2*sy/math.sqrt(ss))
    require(all(finite(d) for d in (a,b,ss,sy,floor,minimum,*limits)) and scale>0,
            "Non-finite calibration")
    return dict(n=n,df=n-2,x_mean=mx,sxx=ss,slope=b,intercept=a,sy=sy,rss=rss,
                slope_floor=minimum,residual_floor=floor,y_range=limits)


def evaluate(model,inv,response,factor,initial=0):
    """Apply the pre-dilution interval. Do not return a numeric result for an invalid row."""
    lo,hi=inv["x_range"]
    b,a=model["slope"],model["intercept"]
    if (abs(b)<inv["min_abs_slope"]*(1-EPS) or abs(b)<=model["slope_floor"]
            or not finite(factor) or factor<1):
        return 2,None,None,None,None
    x=(response-a)/b
    tol=EPS*(abs(lo)+abs(hi))+model["residual_floor"]/abs(b)
    # A point known to lie beyond an endpoint must cross *inside* the
    # precision band before a recalculation may expose a number for it.
    if x<lo-tol or (initial==-1 and x<=lo+tol):
        return -1,None,None,None,None
    if x>hi+tol or (initial==1 and x>=hi-tol):
        return 1,None,None,None,None
    x=min(hi,max(lo,x))
    u=None
    if model["sy"]>model["residual_floor"]:
        u=model["sy"]/abs(b)*math.sqrt(1+1/model["n"]+(x-model["x_mean"])**2/model["sxx"])
    return 0,x,factor*x,u,None if u is None else u*factor


def validate(plan,folder,headers):
    """Execute after source text, membership, coordinates and current file were checked."""
    data=plan["data_analysis"]
    inv=data["inverse"]
    fit=data["calibration"]
    request=json.loads((folder/"confirmation.json").read_text("utf8"))["request"]
    q=required(request,"inverse")
    require(plan["chart_semantics"].get("inverse") is True and not fit["all_standards"]
            and request["fit"]=="calibration" and request["fit_reason"]==fit["reason"]
            and fit["role_column"]==request["role_column"] and fit["standard_value"]==request["standard_value"],
            "Calibration or standard selection changed")
    require(isinstance(q,dict) and all(required(inv,k)==v for k,v in q.items())
            and q["independent"] is True and q["homoscedastic"] is True
            and q["blank"] in ("none","already_corrected") and q["reason"].strip()
            and finite(q["min_abs_slope"]) and q["min_abs_slope"]>0,
            "Explicit inverse-calibration choices changed")
    for key in ("blank_value","qc_value","qc_tolerance","dilution","dilution_column"):
        require((key in q)==(key in inv), "A method field is missing or added")
    require(("dilution" in q)!=("dilution_column" in q)
            and ("qc_tolerance" in q)==("qc_value" in q), "Invalid quality control or dilution")
    roles={fit["standard_value"]:"standards",q["unknown_value"]:"unknowns"}
    for key,group in (("blank_value","blank"),("qc_value","qc")):
        if key in q:roles[q[key]]=group
    require(len(roles)==2+sum(k in q for k in ("qc_value","blank_value")), "Roles must be distinct")
    indices=[headers.index(key) for key in (fit["role_column"],q["id_column"],data["x"]["header"],data["y"]["header"])]
    if "dilution_column" in q:indices.append(headers.index(q["dilution_column"]))
    require(len(set(indices))==len(indices), "Inverse input columns overlap")
    by_role={key:[] for key in ("standards","unknowns","qc","blank")}
    optical=native_optical.by_line(data) if "optical" in data else None
    for item in data["source_rows"]:
        row=item["cells"]
        r,sid,x,y=[row[i] for i in indices[:4]]
        require(r in roles and r==item["role"] and item["included"]==(roles[r]=="standards"),
                "Unreviewed row role")
        yy=float(y)
        if optical:
            evidence=optical[item["source_row"]]
            require(evidence["raw_text"]==y and evidence["id"]==sid and
                    native_optical.close(evidence["absorbance"],native_optical.reading(data,yy)),
                    "Changed raw transmittance or inverse role")
            yy=evidence["absorbance"]
        require(finite(yy), "Missing response")
        record=dict(source_row=item["source_row"],id=sid,y=yy,raw_y=yy)
        label=roles[r]
        if label=="unknowns":
            require(not x.strip() and sid.strip(), "Missing identity or unknown X already filled")
            factor=float(row[indices[-1]]) if len(indices)==5 else q["dilution"]
            require(finite(factor) and factor>=1,"Invalid dilution factor")
            record["dilution"]=factor
        elif label=="blank":
            require(not x.strip() or float(x)==0,"Blank X must be empty or zero")
        else:
            record["x"]=float(x)
        by_role[label].append(record)
    require(0<len(by_role["unknowns"])<=500 and data["row_count"]<=1000 and
            all(by_role[k] for k in roles.values()) and len(by_role["blank"])<=1,
            "Missing role or unsupported inverse table")
    for key in ("standards","unknowns","qc"):
        require(len(by_role[key])==len(inv[key]) and
                all(all(saved[k]==v for k,v in rec.items()) for rec,saved in zip(by_role[key],inv[key],strict=True)),
                "Incorrect calibration mapping for "+key)
    blank=by_role["blank"][0] if by_role["blank"] else {}
    require(inv["blank_row"]==blank.get("source_row") and inv["blank_y"]==blank.get("y"),
            "Blank provenance changed")
    xs=[t["x"] for t in by_role["standards"]]
    ys=[t["y"] for t in by_role["standards"]]
    lo,hi=q["x_range"]
    require([v["source_row"] for v in inv["standards"]]==fit["standard_rows"] and
            inv["x_unit"]==data["x"]["unit"] and inv["y_unit"]==data["y"]["unit"]
            and inv["slope_unit"]==fit["slope_unit"] and min(xs)<=lo<hi<=max(xs) and lo>=0
            and lo==inv["x_min"] and hi==inv["x_max"], "Invalid units, standard rows or report interval")
    model=rebuild(xs,ys,inv)
    scale=max(abs(v) for v in model["y_range"]+ys)
    require(all(match(model[k],fit[k],scale if k=="intercept" else 0) for k in ("slope","intercept")) and
            all(match(model[k],inv[k],scale if k=="sy" else scale*scale if k=="rss" else 0)
                for k in ("x_mean","sxx","n","df","rss","sy","slope_floor","residual_floor")) and
            all(match(v,x,scale) for x,v in zip(inv["y_range"],model["y_range"],strict=True)) and
            match(inv["sy2"],model["sy"]**2,scale*scale),
            "Independent standard fit or variance check failed")
    require(inv["uncertainty_status"]==("estimated" if model["sy"]>model["residual_floor"] else "not_estimable"),
            "Wrong uncertainty availability")
    # Independently solve the two normal equations in the original decimal
    # domain. A rounded native endpoint cannot authorize a borderline result.
    exact=lambda v: Fraction(str(v))
    ax,ay=list(map(exact,xs)),list(map(exact,ys))
    n=len(ax)
    b=(n*sum(x*y for x,y in zip(ax,ay,strict=True))-sum(ax)*sum(ay))/(n*sum(x*x for x in ax)-sum(ax)**2)
    a=(sum(ay)-b*sum(ax))/n
    if optical:
        native_limits.references(data)
        sides=native_limits.decisions(data)
    for sample in inv["unknowns"]:
        if optical:
            code,x,original,u,uo=native_limits.measured(
                model,inv,sample["y"],sample["dilution"],sides[sample["source_row"]],True)
        else:
            xv=(exact(sample["y"])-a)/b
            original_code=-1 if xv<exact(lo) else 1 if xv>exact(hi) else 0
            require(original_code==CODES.get(sample["status"]),"Exact inverse interval mismatch")
            code,x,original,u,uo=evaluate(model,inv,sample["y"],sample["dilution"],original_code)
        require(CODES.get(sample["status"])==code and sample["uncertainty_status"]==
                (inv["uncertainty_status"] if code==0 else "out_of_range") and
                all(match(sample[key],v,hi*mult) for key,v,mult in
                    (("x_measured",x,1),("x_original",original,sample["dilution"]),
                     ("u_measured",u,1),("u_original",uo,sample["dilution"]))),
                "Range decision, concentration or uncertainty disagrees with independent calculation")
    for qc in inv["qc"]:
        if optical:
            code,x,_,_,_=native_limits.measured(model,inv,qc["y"],1.,sides[qc["source_row"]],True)
        else:
            code,x,_,_,_=evaluate(model,inv,qc["y"],1.)
        require(code==0 and qc["passed"] is True and lo<=qc["x"]<=hi and match(x,qc["x_measured"],hi)
                and match(qc["abs_error"],abs(x-qc["x"]),hi) and qc["abs_error"]<=q["qc_tolerance"],
                "Quality-control check failed")
    return model

def formulas(data=None):
    """Fixed LabTalk formulas. Every sheet/column reference and operation is a constant."""
    value="((col(C)-col(S))/col(R))"
    tol="(col(X)/abs(col(R))+1.4210854715202e-14*(abs(col(N))+abs(col(O))))"
    safe=("abs(col(R))<col(P)*(1-1.4210854715202e-14) || "
          "abs(col(R))<=2*col(V)/sqrt(col(U)) || "
          "abs(col(R))<=col(X)/(max(XYData!A)-min(XYData!A)) || col(D)<1")
    optical=bool(data and "optical" in data)
    if optical:
        safe="min(XYData!F)<1 || col(AC)!=1 || isna(col(C)) || isna(col(R)) || "+safe
    extra=native_optical.formulas(data,"prediction") if optical else {}
    if optical:
        limits=native_limits.formulas(value,tol,safe)
        extra["AF"]=limits["AF"]
    expressions={**extra,
        "R":"(FitLinearCurve1!col(B)[501]-FitLinearCurve1!col(B)[1])/"
            "(FitLinearCurve1!col(A)[501]-FitLinearCurve1!col(A)[1])+0*col(C)",
        "S":"FitLinearCurve1!col(B)[1]-col(R)*FitLinearCurve1!col(A)[1]",
        "T":"mean(XYData!A)+0*col(C)",
        "U":"total((XYData!A-mean(XYData!A))^2)+0*col(C)",
        "V":"sqrt(total(FitLinearCurve1!D^2)/(col(W)-2))",
        "Y":f"if({safe},2,if({value}<col(N)-{tol} || (col(Z)==-1 && {value}<=col(N)+{tol}),-1,"
            f"if({value}>col(O)+{tol} || (col(Z)==1 && {value}>=col(O)-{tol}),1,0)))",
        "L":f"if(col(Z)==2 && col(Y)==0,abs({value}-col(K)),NANUM)",
        "M":f"if(col(Z)!=2,1,if(col(Y)==0 && col(L)<=col(Q)+{tol} && col(K)>=col(N) && col(K)<=col(O),1,0))",
        "E":"if(min(col(M))<1,3,col(Y))",
        "F":f"if(col(E)==0,if({value}<col(N),col(N),if({value}>col(O),col(O),{value})),NANUM)",
        "G":"if(col(E)==0 && col(Z)!=2,col(F)*col(D),NANUM)",
        "H":"if(col(E)==0 && col(Z)!=2 && col(V)>col(X),col(V)/abs(col(R))*"
            "sqrt(1+1/col(W)+(col(F)-col(T))^2/col(U)),NANUM)",
        "I":"if(col(E)==0 && col(Z)!=2 && col(V)>col(X),col(H)*col(D),NANUM)",
    }
    if optical:
        expressions.update(limits)
    return expressions


def metadata(data):
    a=data["inverse"]
    optical="optical" in data
    return {
        "Inverse analysis":"Prediction / one independent response per sample / no extrapolation",
        "X interval":f"Measured X in [{a['x_min']}, {a['x_max']}] {a['x_unit']} before dilution",
        "Source identity":"Sample ID column = "+a["id_column"],
        "Dilution":("Table column = "+a["dilution_column"] if "dilution_column" in a else
                    "Common factor = "+str(a["dilution"])),
        "Blank":("Previously corrected" if a["blank"]=="already_corrected" else "No subtraction required")
                +" / no new correction / source row = "+str(a["blank_row"]),
        "Status":"E = 0 accepted, -1 below X, 1 above X, 2 invalid model or D, 3 QC failure"
                 +(", 4 reimport to resolve edited limit" if optical else ""),
        "Resolution":("Z = range verified from raw T or 2 for QC. AF = 1 while reviewed inputs match. "
                      "Edit only D in XYData and AA in Prediction. Reimport for critical limits."
                      if optical else "Z = original exact range code or 2 for QC. Originally excluded rows stay blank inside the edge tolerance."),
        "Predictions":"F = measured X, G = original X = F * D, H and I = conditional u. Empty cells have no result.",
        "Conditions":"Fixed X and D / independent equal-variance responses / first-order u, not a confidence interval",
        "User basis":"Method = "+a["reason"],
        "Recheck":"Recalculate FitLinear after standard changes. Review scope and QC. Reports are snapshots.",
    }


def inputs(inv,edit=None):
    """A, B and J record source identity. C is the editable response. D applies only to unknowns."""
    fields={letter:[] for letter in NAMES if letter not in formulas()}
    for is_qc,records in enumerate((inv["unknowns"],inv["qc"])):
        for row in records:
            response=row["y"]
            if edit and row["source_row"]==edit["source_row"]:
                response=edit["after"]
            values=dict(A=json.dumps(row["id"],ensure_ascii=False),B="QC" if is_qc else "Unknown",
                        C=response,D=1. if is_qc else row["dilution"],J=row["source_row"],
                        K=row.get("x"),N=inv["x_min"],O=inv["x_max"],P=inv["min_abs_slope"],
                        Q=inv.get("qc_tolerance",0.),W=inv["n"],X=inv["residual_floor"],
                        Z=2 if is_qc else CODES[row["status"]])
            for col in fields:
                fields[col].append(values[col])
    return fields


def recalculate(s):
    require(s.op.lt_exec("run -p au;doc -uw;"), "Cannot update prediction worksheet")


def configure(s,data):
    """The plotted sheet still contains standards only. Nothing on this sheet feeds FitLinear."""
    a=data["inverse"]
    s.check("inverse-worksheet")
    w=s.op.find_book("w","StudioData").add_sheet(TAB)
    s.sheets.append(TAB)
    w.activate()
    require(s.op.lt_exec("page.xlcolname=0;"),"Cannot select Origin formula notation")
    base=inputs(a)
    optical="optical" in data
    cols=formulas(data)
    n=len(base["C"])
    keys,titles,labels=layout(data)
    if optical:
        base.update(dict(zip(keys[26:29],native_optical.vectors(data,base["J"]),strict=True)))
        s.prediction_refs=native_limits.references(data)
        base.update(s.prediction_refs)
    w.cols=len(keys)
    for j,(name,unit) in enumerate(zip(titles,labels,strict=True)):
        values=base.get(keys[j],[None]*n)
        w.from_list(j,[math.nan if v is None else v for v in values],lname=name,units=unit,axis="N")
    for letter,expression in cols.items():
        w.set_formula(keys.index(letter),expression)
    recalculate(s)
    s.prediction_spec=a
    s.prediction_edit=None
    inspect_sheet(s)
    s.prediction_ready=True


def values(w,i,n):
    col=w.to_list(i)
    require(len(col)<=n, "Unexpected prediction rows")
    return [None if isinstance(v,float) and math.isnan(v) else v for v in col]+[None]*(n-len(col))


def layout(data):
    keys,titles,labels=list(NAMES),list(COLUMNS),units(data["inverse"])
    if "optical" in data:
        keys.extend(("AA","AB","AC"))
        titles[2]="Derived absorbance A"
        titles.extend(native_optical.labels(data))
        labels.extend(native_optical.units(data))
        keys.extend(native_limits.KEYS)
        titles.extend(native_limits.TITLES)
        labels.extend([native_optical.units(data)[0],"1","1","1"]+[data["inverse"]["x_unit"]]*4)
    return keys,titles,labels


def inspect_sheet(s,*,source_only=False):
    inv=s.prediction_spec
    w=s.op.find_sheet("w",NAME)
    fields=inputs(inv,s.prediction_edit)
    n=len(fields["C"])
    data=getattr(s,"optical_data",None) or dict(inverse=inv)
    keys,titles,labels=layout(data)
    require(w is not None and w.cols==len(keys) and w.rows==n
            and w.get_labels("L")==titles and w.get_labels("U")==labels,
            "Prediction sheet, labels or units changed")
    expressions=formulas(data)
    columns={}
    if "optical" in data:
        fields.pop("C")
        override=s.prediction_edit
        originals=native_optical.vectors(data,fields["J"],
                  {override["source_row"]:override["raw_after"]} if override else {})
        fields["AA"]=originals[0]
        fields.update(s.prediction_refs)
    for j,letter in enumerate(keys):
        expected=expressions.get(letter,"")
        require(w.obj[j].GetStrProp("formula")==expected, "Prediction formula changed in column "+letter)
        if source_only and expected:
            continue
        observed=values(w,j,n)
        if letter in fields:
            require(observed==fields[letter], "Inverse input or binding changed in column "+letter)
        columns[letter]=observed
    if "optical" in data and not source_only:
        native_optical.validate_series(data,fields["J"],[columns[k] for k in keys[26:29]],columns["C"],
                         {override["source_row"]:override["raw_after"]} if override else {})
    return dict(sheet=TAB,n=n,titles=titles,units=labels,columns=columns,
                formulas=expressions,input_edit=s.prediction_edit)


def verify(obs,data,edit=None,reading_edit=None):
    inv=data["inverse"]
    view=obs["prediction"];cols=view["columns"]
    keys,titles,labels=layout(data)
    require(view["input_edit"]==reading_edit and view["formulas"]==formulas(data) and view["sheet"]==TAB
            and isinstance(view["titles"],(tuple,list)) and tuple(view["titles"])==tuple(titles)
            and view["units"]==labels and set(cols)==set(keys)
            and all(len(col)==view["n"] for col in cols.values()),"Prediction worksheet unavailable or altered")
    base=inputs(inv,reading_edit)
    if "optical" in data:
        native_optical.validate_series(data,base["J"],[cols[k] for k in keys[26:29]],cols["C"],
                  {reading_edit["source_row"]:reading_edit["raw_after"]} if reading_edit else {})
        require(all(native_optical.close(v,e) for v,e in zip(cols["C"],base.pop("C"),strict=True)),
                "Derived unknown or QC response changed")
    require(all(cols[k]==v for k,v in base.items()), "Wrong input row, identity or response")
    model=rebuild(obs["x"],obs["plots"][0]["y"],inv)
    a,b=model["intercept"],model["slope"]
    lo,hi=inv["x_range"]
    scale=max(abs(v) for v in model["y_range"]+obs["plots"][0]["y"])
    require(match(obs["fit"]["intercept"],a,scale) and match(obs["fit"]["slope"],b),
            "Prediction and FitLinear disagree")
    optical="optical" in data
    if optical:
        sides,rechecked=native_limits.check_inputs(data,cols,obs["optical"]["input_edit"],reading_edit)
        calc=[native_limits.measured(model,inv,y,d,sides[int(row)],bool(same))
              for y,d,row,same in zip(cols["C"],cols["D"],cols["J"],cols["AF"],strict=True)]
        band=EPS*(abs(lo)+abs(hi))+inv["residual_floor"]/abs(b)
    else:
        calc=[evaluate(model,inv,y,d,prior) for y,d,prior in zip(cols["C"],cols["D"],cols["Z"],strict=True)]
    checks=[]
    for j,(code,x,*_) in enumerate(calc):
        qc=base["Z"][j]==2
        error=abs(x-base["K"][j]) if qc and code==0 else None
        ok=not qc or (code==0 and lo<=base["K"][j]<=hi and error<=inv["qc_tolerance"]+EPS*hi)
        if optical and qc and code==0:
            ok=lo<=base["K"][j]<=hi and (error<=inv["qc_tolerance"]+band if cols["AF"][j]
                                        else error+band<inv["qc_tolerance"])
        checks.append(ok)
        require(match(cols["L"][j],error,hi) and cols["M"][j]==int(ok),
                "Quality-control result disagrees with the recheck")
    passed=all(checks)
    if optical and passed:
        require(rechecked is not None,"A failed optical control still exposed results")
        for j,sample in enumerate(rechecked["unknowns"]):
            if calc[j][0]!=4:
                require(CODES[sample["status"]]==calc[j][0],"Changed optical response is on the wrong side")
                for k,name in zip("FGHI",("x_measured","x_original","u_measured","u_original"),strict=True):
                    scale_x=hi*(sample["dilution"] if k in "GI" else 1)
                    require(match(cols[k][j],sample[name],scale_x),"Source T and linked result disagree in "+k)
    plain=edit is None and reading_edit is None
    if plain:
        require(passed,"Quality control did not pass on reopening")
    for j,(code,x,original,u,uo) in enumerate(calc):
        qc=base["Z"][j]==2
        require(cols["Y"][j]==code and cols["E"][j]==(code if passed else 3),
                "Prediction interval check failed. Check precision near the boundaries.")
        for name,target,unit in (("R",b,0),("S",a,scale),("T",model["x_mean"],hi),("U",model["sxx"],0),
                                 ("V",model["sy"],scale)):
            require(match(cols[name][j],target,unit),"Linked regression value changed in column "+name)
        if qc:original=u=uo=None
        if not passed:x=original=u=uo=None
        for key,v in zip("FGHI",(x,original,u,uo),strict=True):
            mult=base["D"][j] if key in "GI" else 1
            require(match(cols[key][j],v,hi*mult),"Wrong or out-of-scope inverse result in column "+key)
        if plain and not qc:
            require(CODES[inv["unknowns"][j]["status"]]==code,"Published status differs from input review")
    return dict(model=model,quality_passed=passed,n_unknown=len(inv["unknowns"]),
                n_qc=len(inv["qc"]),status=list(cols["E"]))

def changed_standard(data):
    item=data["inverse"]
    x0,x1=data["calibration"]["x_range"]
    span=abs(data["calibration"]["slope"])*(x1-x0)
    y=data["rows"][0]["y"]
    for delta in (span/40,-span/40,span/20,-span/20):
        if finite(y+delta) and y+delta!=y:
            return y+delta
    require(False,"No distinct response for the edit test")


def limit_probe(data):
    """If possible, move an included sample to a different, proven fitted endpoint."""
    if "optical" not in data:
        return None
    inv=data["inverse"]
    codes=native_limits.decisions(data)
    samples=inv["unknowns"]+inv["qc"]
    values=native_optical.by_line(data)
    choices=[]
    for k,target in enumerate(samples):
        n=target["source_row"]
        if codes[n] not in ("lower","upper"):continue
        raw=values[n]["raw_value"]
        for j,source in enumerate(inv["unknowns"]):
            if source["status"]!="in_range":continue
            delta=abs(values[source["source_row"]]["raw_value"]-raw)
            if delta>0:choices.append((delta,j,k))
    return min(choices)[1:] if choices else None


def change_response(s,inv,*,qc=False,edge=None):
    """Exercise either one unknown response or one quality-control response on a separate copy."""
    lo,hi=inv["y_range"]
    if edge is not None:
        j,k=edge
        row=inv["unknowns"][j]
        target=(inv["unknowns"]+inv["qc"])[k]
        trial=target["y"]
    elif qc:
        j=len(inv["unknowns"])
        row=inv["qc"][0]
        choices=(hi+(hi-lo),lo-(hi-lo))
    else:
        j=next((i for i,v in enumerate(inv["unknowns"]) if v["status"]=="in_range"),0)
        row=inv["unknowns"][j]
        mid=lo+(hi-lo)/2
        step=(hi-lo)/15
        choices=(row["y"]+step,row["y"]-step,mid,lo,hi)
    optical=getattr(s,"optical_data",None)
    if optical and qc:
        choices=(*choices, hi+max(0.05,abs(hi)*1e-5), 0.)
    if edge is None:
        trial=next((x for x in choices if finite(x) and x!=row["y"] and
                    (not optical or native_optical.to_raw(optical,x) is not None)
                    and (x<lo or x>hi if qc else lo<=x<=hi)),None)
    require(trial is not None,"No independent edit possible in this response interval")
    s.check("prediction-edit")
    w=s.op.find_sheet("w",NAME)
    w.activate()
    # The row index and finite numeric literal are generated by this probe.
    input_column="AA" if optical else "C"
    if edge is not None:
        # Copy a reviewed value in the sheet without a text conversion to LabTalk.
        value=native_optical.by_line(optical)[target["source_row"]]["raw_value"]
        change=f"col(AD)[{k+1}]"
    else:
        value=native_optical.to_raw(optical,trial) if optical else trial
        change=format(value,".17g")
    require(s.op.lt_exec(f"col({input_column})[{j+1}]={change};"),"Calibration response edit failed")
    s.prediction_edit=dict(cell=f"{input_column}{j+1}",role="qc" if qc else "unknown",
                           source_row=row["source_row"],before=row["y"],after=trial)
    if optical:
        actual=w.to_list(26)[j]
        raw=native_optical.by_line(optical)[row["source_row"]]["raw_value"]
        require(native_optical.close(actual,value) and raw!=actual,"Raw prediction input did not change")
        s.prediction_edit.update(raw_before=raw,raw_after=actual,derived_cell=f"C{j+1}")
        if edge is not None:
            require(value==actual,"The exact endpoint changed during the edit probe")
            s.prediction_edit["endpoint_row"]=target["source_row"]
    recalculate(s)
    return s.prediction_edit


def report_text(data):
    spec=data["inverse"]
    fit=data["calibration"]
    x,y=spec["x_unit"],spec["y_unit"]
    blank="方法无需扣空白" if spec["blank"]=="none" else "输入已在上游统一扣空白"
    def note(v):
        return json.dumps(v,ensure_ascii=False)
    def fmt(v):
        return format(v,".12g")
    lines=["标准曲线与未知样 · "+data["data_kind"],"生成时快照，编辑副本后请重新计算并核对。","",
           "标准模型　Y = a + bX，无权，自由截距，仅标准点入模。","线性依据　"+fit["reason"],
           "反算依据　"+spec["reason"],
           f"X　{data['x']['quantity']} / {x}　　 Y　{data['y']['quantity']} / {y}",
           f"标准数 n = {spec['n']}　自由度 = {spec['df']}　原行 {fit['standard_rows']}",
           f"截距 a = {fmt(fit['intercept'])} {y}　斜率 b = {fmt(fit['slope'])} {spec['slope_unit']}",
           f"R² = {fmt(fit['r_squared'])}　残差标准差 s_y = {fmt(spec['sy'])} {y}",
           f"方法所需最小斜率绝对值 {fmt(spec['min_abs_slope'])}，另须大于筛查阈值 {fmt(spec['slope_floor'])}。",
           f"测液 X 有效闭区间 [{fmt(spec['x_min'])}, {fmt(spec['x_max'])}] {x}",
           f"拟合响应范围 [{fmt(spec['y_range'][0])}, {fmt(spec['y_range'][1])}] {y}",
           "空白处理　"+blank+"。程序未再扣除。"]
    if "optical" in data:
        lines.extend(["响应为换算后的吸光度 A。原始透光率、原文、原格和依据见 optical.txt。",
                      "修改副本时，标准输入在 XYData 的 D 列，未知样与质控输入在 Prediction 的 AA 列。",
                       "范围依据为原始透光率和整组标准的拟合端点，恰好等于端点时纳入。先核测液，再乘稀释倍数。",
                       "Prediction 的 AF 列为 1 时输入与复核记录一致。修改后若接近判定边界，E=4 时不出估计，请重新导入。",
                       "AD–AK 是复核辅助列，AG 以吸光度记录与参照响应的差。编辑副本请保留这些列和公式。",
                       "条件标准不确定度只在已确认的吸光度模型下计算，不另传播透光率仪器误差。"])
    if any(v["status"]!="in_range" and any(fmt(v["y"])==fmt(y) for y in spec["y_range"])
           for v in spec["unknowns"]):
        lines.append("超限响应与端点的显示值相同，按原始透光率复核后仍超限。" if "optical" in data else
                     "有超限响应和端点按显示精度相同。判定用未舍入的拟合系数，不能据显示值改为范围内。")
    if spec["blank_row"] is not None:
        lines.append(f"留存原行 {spec['blank_row']}，响应 {fmt(spec['blank_y'])} [{y}]，不参与拟合。")
    lines.extend(["","质控"])
    if not spec["qc"]:
        lines.append("未提供质控记录，本次未检验质控。")
    for v in spec["qc"]:
        lines.append(f"原行 {v['source_row']}　{note(v['id'])}　响应 {fmt(v['y'])} [{y}]　已知 X {fmt(v['x'])}　"
                     f"回算 {fmt(v['x_measured'])}　绝对偏差 {fmt(v['abs_error'])} ≤ {fmt(spec['qc_tolerance'])} {x}，通过。")
    lines.extend(["","未知样 · X = (Y − a) / b，在测液范围内才计算原样浓度 D × X",
                  f"浓度和标准不确定度 u 的单位均为 {x}。原样 u 按给定倍数 D 折算。"])
    for v in spec["unknowns"]:
        lines.append(f"原行 {v['source_row']}　{note(v['id'])}　Y = {fmt(v['y'])} [{y}]　D = {fmt(v['dilution'])}　{TEXT[v['status']]}")
        if v["status"]=="in_range":
            lines.append(f"    测液 X = {fmt(v['x_measured'])}　原样浓度 = {fmt(v['x_original'])}")
            if v["u_measured"] is not None:
                lines.append(f"    测液 u = {fmt(v['u_measured'])}　原样 u = {fmt(v['u_original'])}")
        if v["diagnostic"]:
            lines.append("    "+v["diagnostic"])
    lines.extend(["","范围与限制",
                  "单次响应的一阶估计 u = s_y / |b| × √(1 + 1/n + (X − X均值)² / Sxx)。",
                  *spec["limitations"],"","原生工作表",
                  "XYData 只含标准。调整标准后请重算 FitLinear，复核斜率、范围与质控。",
                  "Prediction 的 C 列为响应，D 为倍数，J 为原行。F/G 为测液和原样浓度，H/I 为对应的 u。",
                  "E 列状态码 0 为范围内，−1 低，1 高，2 为模型或倍数失效，3 为质控未通过。",
                  "Z 列保留原始范围状态，2 表示质控。原超限样需明确进入范围才恢复数值。临界变化请重新导入核对。",
                  "只可按本次方法和原分组理解列公式。改变表结构、方法或样品信息时请重新导入。"])
    return "\n".join(lines)+"\n"


def reports(plan,reopened,checks,folder):
    data=plan["data_analysis"]
    result=dict(schema="studio.inverse/1",snapshot=True,plan_id=plan["plan_id"],
                source_sha256=data["sha256"],header=data["headers"],
                source_rows=data["source_rows"],data_kind=data["data_kind"],
                calibration=data["calibration"],inverse=data["inverse"],
                operation_uid=reopened["fit"]["uid"],worksheet=reopened["prediction"],
                edit_checks={k:v for k,v in checks.items() if k.startswith("inverse_")})
    if "optical" in data:
        result["optical"]=data["optical"]
    persist(folder/"inverse.json",result)
    with (folder/"inverse.txt").open("x",encoding="utf8",newline="\n") as f:
        f.write(report_text(data))
    return {item:file_hash(folder/item) for item in ("inverse.json","inverse.txt")}
