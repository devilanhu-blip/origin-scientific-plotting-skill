"""Recheck optical calibration limits and link verified boundary evidence to Origin.

Reference columns contain source readings and method inputs. The response
difference in AG is in absorbance units, not a stored concentration. A change
invalidates that difference before the live FitLinear model is used.
"""
from decimal import Decimal, localcontext
import math
from .selection import require
from .source import SourceError
from .inverse import optical_limits, recheck_optical

SIDES={"below_range":-1,"lower":0,"in_range":0,"upper":0,"above_range":1}
KEYS=("AD","AE","AF","AG","AH","AI","AJ","AK")
TITLES=("Reviewed input T", "Response anchor", "Inputs unchanged", "Response difference",
        "Reviewed X lower", "Reviewed X upper", "Reviewed QC tolerance", "Reviewed QC target")
BAND=64*math.ulp(1.0)


def decisions(data, edits=None):
    """The same source identities are required even for a failed QC edit."""
    try:
        return optical_limits(data,raw_by_row=edits)
    except SourceError as exc:
        require(False,"Cannot establish optical boundaries from the original readings: "+str(exc))


def recheck(data, edits=None):
    try:
        return recheck_optical(data,raw_by_row=edits)
    except SourceError as exc:
        if edits and exc.diagnostic["code"]=="INVERSE_QC":
            return None
        require(False,"Cannot verify optical inverse results: "+str(exc))


def references(data):
    """Independent 112-digit fit using original tokens and a natural logarithm ratio."""
    inv=data["inverse"]
    scale=100 if data["optical"]["input"]=="percent" else 1
    sides=decisions(data)
    require(recheck(data)==inv,"The optical reconstruction differs from the reviewed inversion")
    lines={s["source_row"]:s["cells"] for s in data["source_rows"]}
    xcol=data["x"]["column"]-1
    ycol=data["optical"]["source_axis"]["column"]-1
    fields={k:[] for k in KEYS if k!="AF"}
    with localcontext() as ctx:
        ctx.prec=112
        log10=Decimal(10).ln()
        def absorbance(n):
            return -(Decimal(lines[n][ycol].strip())/scale).ln()/log10
        standards=[t["source_row"] for t in inv["standards"]]
        xs=[Decimal(lines[n][xcol].strip()) for n in standards]
        ys=[absorbance(n) for n in standards]
        n=len(xs)
        sx=sum(xs)
        sy=sum(ys)
        # Uncentred normal equations, evaluated separately from the compiler.
        slope=(n*sum(x*y for x,y in zip(xs,ys,strict=True))-sx*sy)/(n*sum(x*x for x in xs)-sx*sx)
        a=(sy-slope*sx)/n
        require(slope and math.isclose(float(slope),data["calibration"]["slope"],rel_tol=1e-9),
                "The source transmittances give a different slope")
        lo,hi=(Decimal(str(v)) for v in inv["x_range"])
        checks=inv["unknowns"]+inv["qc"]
        require(set(sides)=={r["source_row"] for r in checks},"Incorrect optical reference rows")
        for j,r in enumerate(checks):
            line=r["source_row"]
            qc=j>=len(inv["unknowns"])
            y=absorbance(line)
            z=(y-a)/slope
            side=sides[line]
            confirmed=SIDES[side]
            # This diagnostic scale is used only to cross-check high precision.
            # It can neither promote an outside result nor establish equality.
            fuzz=max(abs(lo),abs(hi))*Decimal("1e-82")
            if side=="lower" or side=="upper":
                require(abs(z-(lo if side=="lower" else hi))<=fuzz,
                        "Original response disagrees with the exact fitted endpoint")
            elif confirmed:
                require(not qc and (z<lo if confirmed<0 else z>hi),
                        "Out-of-range direction differs from the original response")
            else:
                require(lo<=z<=hi,"Measured value outside the independently checked range")
            if qc:
                target=Decimal(lines[line][xcol].strip())
                require(not confirmed and abs(z-target)<=Decimal(str(inv["qc_tolerance"]))+fuzz,
                        "Optical QC disagrees with the reviewed method")
            else:
                require(confirmed==SIDES[r["status"]],"Optical status has changed")
            # Apply a cancellation-resistant formula only in the round-off band.
            # Unedited rows outside the range have no stored response difference.
            anchor=0
            delta=Decimal(0)
            band=Decimal(str(inv["residual_floor"]))/abs(slope)+Decimal(str(BAND))*(abs(hi)+abs(lo))
            if not confirmed:
                if side=="lower" or side=="upper":
                    anchor=-1 if side=="lower" else 1
                elif min(z-lo,hi-z)<=band:
                    anchor=-1 if z-lo<=hi-z else 1
                    delta=y-a-slope*(lo if anchor==-1 else hi)
                elif qc and abs(z-target)<=band:
                    anchor=2
                    delta=y-a-slope*target
                    if r["abs_error"]==0:
                        delta=Decimal(0)
            values={"AD":float(lines[line][ycol]),"AE":anchor,"AG":float(delta),
                    "AH":float(lo),"AI":float(hi),"AJ":inv.get("qc_tolerance",0.),"AK":r.get("x",0.)}
            for key,col in fields.items():
                col.append(values[key])
    return fields


def formulas(raw_x,tol,safe):
    """A changed, indistinguishable bound is a review case, never an estimate."""
    near=f"abs({raw_x}-col(N))<={tol} || abs({raw_x}-col(O))<={tol}"
    # AF compares the current inputs to the reviewed originals. A changed
    # response or standard invalidates the original boundary evidence.
    unchanged=("min(XYData!I)==1 && abs(col(AA)-col(AD))==0 && "
               "col(N)==col(AH) && col(O)==col(AI) && col(Q)==col(AJ) && "
               "if(col(Z)==2,col(K)==col(AK),1)")
    live=f"if({raw_x}<col(N),-1,if({raw_x}>col(O),1,0))"
    prior="if(col(Z)==2,0,col(Z))"
    approved=f"if(col(AF)==1,{prior},4)"
    # Near a bound a reviewed input uses only the certified side. Away
    # from it a mismatch indicates changed fit settings or stale outputs.
    status=f"if({safe},2,if({near},{approved},{live}))"
    chosen=("if(col(AE)==-1,col(N),if(col(AE)==1,col(O),col(K)))+col(AG)/col(R)")
    stable=f"if(col(AF)==1 && col(AE)!=0,{chosen},{raw_x})"
    return {
        "AF":f"if({unchanged},1,0)",
        "Y":status,
        "L":f"if(col(Z)==2 && col(Y)==0,abs({stable}-col(K)),NANUM)",
        "M":("if(col(Z)!=2,1,if(col(Y)==0 && col(K)>=col(N) && col(K)<=col(O) && "
             f"if(col(AF)==1,col(L)<=col(Q)+{tol},col(L)+{tol}<col(Q)),1,0))"),
        "F":f"if(col(E)==0,{stable},NANUM)",
    }


def check_inputs(data, columns, edit, reading_edit):
    """Cross-check live changes with raw readings and the pre-approval archive."""
    edits={}
    if edit is not None:
        row=data["rows"][0]["source_row"]
        edits[row]=str(edit["after"])
    if reading_edit:
        edits[reading_edit["source_row"]]=str(reading_edit["raw_after"])
    for k,ref in references(data).items():
        require(columns[k]==ref,"A reviewed reference on the prediction sheet changed: "+k)
    expected=[int(not edit and n not in edits) for n in columns["J"]]
    require(columns["AF"]==expected,"Edited transmittance did not invalidate boundary evidence")
    return decisions(data,edits),recheck(data,edits)


def measured(model,inv,y,factor,side,unchanged):
    x=(y-model["intercept"])/model["slope"]
    lo,hi=inv["x_range"]
    band=BAND*(abs(lo)+abs(hi))+model["residual_floor"]/abs(model["slope"])
    near=min(abs(x-lo),abs(x-hi))<=band
    if near and not unchanged:
        return 4,None,None,None,None
    code=SIDES[side]
    if not near:
        require(code==(-1 if x<lo else 1 if x>hi else 0),"Optical interval and actual fit disagree")
    if code:return code,None,None,None,None
    if side=="lower":x=lo
    if side=="upper":x=hi
    u=None
    if model["sy"]>model["residual_floor"]:
        u=model["sy"]/abs(model["slope"])*math.sqrt(1+1/model["n"]+(x-model["x_mean"])**2/model["sxx"])
    return 0,x,x*factor,u,None if u is None else u*factor
