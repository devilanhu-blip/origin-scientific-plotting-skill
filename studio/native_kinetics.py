"""Verify Arrhenius input, linked Origin worksheet formulas and physical parameters."""
from __future__ import annotations

import csv
from decimal import Decimal
import math

from .selection import require, persist, file_hash
from . import native_fit

R = 8.31446261815324
TRANSFORM = "ln_k_over_1s_vs_1_over_T"
FIELDS = ("x","y","temperature","rate","temperature_k","rate_s")
NAMES = ("1/T","ln[k/(1 s⁻¹)]","Source temperature","Source rate","Temperature","Rate constant")


def axes(data):
    return [data["x"], data["y"], data["temperature"], data["rate"],
            {"unit":"K","quantity":"Temperature"}, {"unit":"s⁻¹","quantity":"Rate constant"}]


def transformations(fit):
    """Only these fixed expressions can enter Origin. Use one formula per derived column."""
    require(fit["temperature_unit"] in ("°C","K") and fit["rate_unit"] in ("min⁻¹","s⁻¹"),
            "Unsupported temperature or first-order rate unit")
    return {4:"col(C)+273.15" if fit["temperature_unit"] == "°C" else "col(C)",
            5:"col(D)/60" if fit["rate_unit"] == "min⁻¹" else "col(D)",
            0:"1/col(E)", 1:"ln(col(F))"}


def reciprocal_scale(values, intervals):
    """Leave room for full decimal labels without changing 1/T into a scaled variable."""
    lo, hi = min(values), max(values)
    span = hi-lo
    require(lo > 0 and span > 0 and math.isfinite(span), "Invalid reciprocal temperature span")
    padding = span * 0.045
    base = 10.0 ** math.floor(math.log10(span / intervals))
    for step in (base*k for k in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10, 15, 20)):
        left = max(0, math.floor((lo-padding)/step))
        right = math.ceil((hi+padding)/step)
        if right-left <= intervals:
            return left*step, right*step, step
    raise ValueError("Cannot bound the reciprocal axis")


def set_scale(s,layer):
    values = [row["x"] for row in s.kinetic_data["rows"]]
    count = 3 if s.column_width else 6 if s.wide_page else 5
    scale = reciprocal_scale(values,count)
    layer.axis("x").set_limits(*scale)
    verify_scale(layer.axis("x").limits,values,count)


def verify_scale(limits, values, count):
    lo, hi, step = limits
    require(step > 0 and lo < min(values) and hi > max(values) and
            (hi-lo)/step <= count+1e-6 and math.isfinite(hi-lo), "Reciprocal tick range or labels changed")


def reduced(fit, t, k):
    kelvin = t + 273.15 if fit["temperature_unit"] == "°C" else t
    rate = k / 60 if fit["rate_unit"] == "min⁻¹" else k
    require(math.isfinite(kelvin) and kelvin > 0 and math.isfinite(rate) and rate > 0,
            "Temperature and rate must be positive in standard units")
    return (1/kelvin, math.log(rate), t, k, kelvin, rate)


def near(a, b, tol=1e-12, absolute=1e-12):
    return (type(a) in (float, int) and math.isfinite(a) and math.isfinite(b)
            and math.isclose(a, b, rel_tol=tol, abs_tol=absolute))


def same_number(i, actual, expected):
    if i in (2,3,6):
        return actual == expected
    # A small positive rate must not pass as zero using only an absolute tolerance.
    return near(actual, expected, absolute=0 if i in (0,4,5) else 1e-12)


def check_model(fit, expected):
    for key in ("slope","intercept","r_squared"):
        require(near(fit[key], expected[key], 1e-9, 1e-9), f"Unverified linear parameter {key}")
    require(len(fit["residuals"]) == len(expected["residuals"]) and
            all(near(a,b,1e-9,1e-9) for a,b in zip(fit["residuals"],expected["residuals"],strict=True)),
            "Unverified Arrhenius residuals")


def physical(fit):
    ea = -fit["slope"] * R
    factor = math.exp(fit["intercept"])
    require(math.isfinite(ea) and math.isfinite(factor) and factor > 0,
            "Activation energy or pre-exponential factor cannot be represented")
    return dict(Ea=ea, Ea_unit="J mol⁻¹", A=factor, A_unit="s⁻¹", R=R, R_unit="J mol⁻¹ K⁻¹")


def validate(plan, out, source):
    """Re-evaluate membership, units and both coordinate transforms before native startup."""
    data, chart = plan["data_analysis"], plan["chart_semantics"]
    fit = data["arrhenius"]
    require(chart["series"] == 1 and chart["kind"] == "scatter" and chart["connect"] is False
            and not chart.get("segments") and not chart.get("traces") and data["model"] == "linear"
            and not data["error_bindings"] and not {"calibration","standards","ys","error","errors"}.intersection(data),
            "Arrhenius requires a single unweighted scatter")
    require(fit["transform"] == TRANSFORM and data["transformations"] == ["temperature_k","rate_s",TRANSFORM]
            and fit["method"]=="ordinary_least_squares" and fit["same_reaction"] is True and
            fit["reaction_order"] == "first" and fit["reason"].strip() and
            fit["weights"] == "none" and fit["fixed_intercept"] is False and
            fit["R"] == R and fit["R_unit"]=="J mol⁻¹ K⁻¹" and fit["n"] == len(data["rows"]) >= 3
            and type(fit["all_temperatures"]) is bool and fit["r_squared"] is not None and
            fit["degrees_of_freedom"] == fit["n"]-2, "Unverified first-order model, transform or fit settings")
    require(data["x"]["unit"] == "K⁻¹" and data["y"]["unit"] == "1"
            and data["x"]["quantity"] == "1/T" and data["y"]["quantity"] == "ln[k/(1 s⁻¹)]"
            and fit["Ea_unit"] == "J mol⁻¹" and fit["A_unit"] == "s⁻¹" and fit["slope_unit"] == "K"
            and fit["intercept_unit"] == "1", "Incorrect Arrhenius quantities or units")
    excel = data.get("format") == "xlsx"
    cols = [data["temperature"], data["rate"]]
    lo, hi = fit["temperature_range_k"]
    require(0 < lo < hi and math.isfinite(hi), "Invalid temperature interval")
    fields = ["source_row",*FIELDS]
    require(file_hash(out/("input_snapshot.xlsx" if excel else "input_snapshot.csv")) == data["sha256"],
            "Source snapshot changed")
    kept, excluded, xs, ys = [], [], [], []
    with source(data, out) as (headers, reader), (out/"rows.csv").open(encoding="utf-8-sig", newline="") as f:
        saved = csv.reader(f, strict=True)
        require(next(saved) == fields and headers == data["headers"], "Input or derived column order changed")
        indices = [headers.index(a["header"]) for a in cols]
        require(indices[0] != indices[1] and len(data["source_rows"]) == data["row_count"],
                "Unexpected source set")
        for j,(name,a) in enumerate(zip(("temperature","rate"),cols,strict=True)):
            require(fit[name] == a and fit[name+"_unit"] == a["unit_key"]
                    and a["column"] == chart[("x","y")[j]+"_column"] == indices[j]+1,
                    f"Unverified {name} column")
            if excel:
                letter = data["column_letters"][indices[j]]
                require(a["excel_column"] == letter and a["header_cell"] == letter + str(data["header_row"]),
                        "Wrong source cells for the Arrhenius model")
        for src in data["source_rows"]:
            n, cells = reader.line_num + 1, next(reader)
            require(src["source_row"] == n and src["cells"] == cells, f"Changed source record {n}")
            t,k = [cells[j] for j in indices]
            vals = reduced(fit, float(t), float(k))
            # Compare interval boundaries in the submitted decimal notation.
            temp = Decimal(t) + (Decimal("273.15") if fit["temperature_unit"]=="°C" else Decimal(0))
            selected = fit["all_temperatures"] or Decimal(str(lo)) <= temp <= Decimal(str(hi))
            require(src["included"] is selected, "Temperature selection changed")
            def verify(row):
                require(row["source_row"] == n and [row["temperature_text"], row["rate_text"]] == [t,k] and
                        all(same_number(j,row[key],vals[j]) for j,key in enumerate(FIELDS)),
                        f"Source, rate conversion or reciprocal/log coordinate mismatch at row {n}")
            verify(src)
            if not selected:
                require(src["exclusion_reason"], "Missing temperature exclusion reason")
                excluded.append(n)
                continue
            row = data["rows"][len(kept)]
            verify(row)
            require(float(row["x_text"])==row["x"] and float(row["y_text"])==row["y"], "Derived tokens changed")
            if excel:
                require(row["cell_refs"] == [letter+str(n) for letter in data["column_letters"]],
                        "Incorrect workbook row for an observation")
            tokens = next(saved)
            require(tokens[:5] == [str(n),row["x_text"],row["y_text"],t,k] and
                    list(map(float,tokens[5:])) == [row["temperature_k"],row["rate_s"]],
                    "Saved Arrhenius table differs from the raw and derived values")
            kept.append(n)
            xs.append(vals[0])
            ys.append(vals[1])
        require(next(saved,None) is None and next(reader,None) is None, "Unexpected source or derived rows")
    require(kept == fit["included_rows"] == chart["fit_rows"] and chart["order"]=="source" and
            chart["row_range"]==[kept[0],kept[-1]] and
            excluded == [e["source_row"] for e in fit["excluded_rows"]] and
            len(kept)==fit["n"], "The Arrhenius range does not match the accepted rows")
    require(all(near(a,b) for a,b in zip(fit["x_range"],(min(xs),max(xs)),strict=True)),
            "The declared X range changed")
    if fit["all_temperatures"]:
        temps = [r["temperature_k"] for r in data["source_rows"]]
        require([min(temps),max(temps)] == [lo,hi], "Full-table temperature range changed")
    expected = native_fit.recompute(xs,ys)
    check_model(fit, expected)
    values = physical(expected)
    require(near(fit["Ea"],values["Ea"],1e-9,1e-9) and near(fit["A"],values["A"],1e-8,1e-12)
            and len(fit["fitted"]) == len(ys) and
            all(near(y-r,v,1e-9,1e-9) for y,r,v in zip(ys,expected["residuals"],fit["fitted"],strict=True)),
            "Arrhenius result or fitted observations changed")
    task = dict(schema_version="studio.xy/3", mode="arrhenius", name="Arrhenius",
                source_sha256=data["sha256"], data_kind=data["data_kind"], data_file="rows.csv",
                chart=chart, x="x", y=["y"], plot_kind="scatter", fit={"model":"linear",**fit},
                formulas={chr(65+i):formula for i,formula in transformations(fit).items()})
    if excel:
        task.update(sheet=data["sheet"],cell_range=data["cell_range"],range_sha256=data["range_sha256"])
    if "layout" in plan["delivery"]:
        task["layout"] = plan["delivery"]["layout"]
    persist(out/"task.json",task)
    persist(out/"validation.json",dict(passed=True, rows=len(kept), included_rows=kept,
                                        excluded_rows=excluded, columns=fields, independent=expected, **values))


def configure(s, sheet, data):
    """Link A/B to E/F and E/F to the two raw columns, keeping all inputs editable."""
    sheet.activate()
    require(s.op.lt_exec("page.xlcolname=0;"), "Cannot set worksheet coordinate mode")
    for index,expression in transformations(data["arrhenius"]).items():
        s.check("create-derived-column")
        sheet.set_formula(index,expression)
    require(s.op.lt_exec("run -p au;doc -uw;"), "Column calculations did not finish")
    inspect_sheet(sheet,data)


def inspect_sheet(sheet,data,edits=None):
    """Audit numeric results and stored expressions on every ownership check."""
    require(sheet.cols==7 and sheet.rows==len(data["rows"]), "Arrhenius sheet dimensions changed")
    fit=data["arrhenius"]
    expected=transformations(fit)
    expr=[sheet.obj[i].GetStrProp("formula") for i in range(7)]
    require(expr==[expected.get(i,"") for i in range(7)], "Worksheet formula or original column changed")
    columns=[sheet.to_list(i) for i in range(7)]
    for j,row in enumerate(data["rows"]):
        t=edits.get(("temperature",j),row["temperature"]) if edits else row["temperature"]
        k=edits.get(("rate",j),row["rate"]) if edits else row["rate"]
        vals=(*reduced(fit,t,k),row["source_row"])
        require(all(same_number(i,columns[i][j],v) for i,v in enumerate(vals)),
                f"Source or derived values changed at worksheet row {j+1}")
    return dict(formulas=expr,**dict(zip((*FIELDS,"source_row"),columns,strict=True)))


def compare(o, data, edited=False):
    """Compare the observed native line to the *actual*, checked, unrounded worksheet."""
    result=o["kinetics"]
    observed=o["fit"]
    expected=native_fit.recompute(result["x"],result["y"])
    check_model(observed,expected)
    derived=physical(observed)
    if not edited:
        plan=data["arrhenius"]
        check_model(plan,expected)
        require(near(derived["Ea"],plan["Ea"],1e-9,1e-9) and near(derived["A"],plan["A"],1e-8,1e-12),
                "Native Arrhenius parameters differ from the plan")
    require(result["x"]==o["x"] and result["y"]==o["plots"][0]["y"] and result["source_row"]==o["source_rows"],
            "Arrhenius observations are detached from formula outputs")
    return derived


def metadata(data):
    f=data["arrhenius"]
    return {"Method":"Origin FitLinear / unweighted, free intercept / first order",
            "Transform":"1/T in K^-1 and ln[k/(1 s^-1)] / see XYData formulas",
            "Source inputs":"XYData C, D / selected records only",
            "Standard units":"XYData E, F / K, s^-1",
            "Temperature interval":"K / "+" to ".join(str(v) for v in f["temperature_range_k"]),
            "Fit rows":f"{f['n']} of {data['row_count']} / source rows in G",
            "Energy":"Ea = -slope * R / J mol^-1",
            "Pre-exponential":"A = exp(intercept) / s^-1",
            "Gas constant":f"{R} J mol^-1 K^-1",
            "Review":"Recalculate columns and FitLinear after edits. Reselect rows in Studio for new scope."}


def edit_rate(s, sheet, data):
    first=data["rows"][0]["rate"]
    for multiplier in (1.25,0.75,2.0,0.5):
        new=first*multiplier
        if math.isfinite(new) and 0<new!=first and any(row["rate"]!=new for row in data["rows"][1:]):
            break
    else:
        raise ValueError("No distinct finite rate for the copy-edit check")
    require(s.op.lt_exec(f"col(D)[1]=col(D)[1]*{multiplier};run -p au;doc -uw;"),
            "Cannot change a source rate on the disposable copy")
    s.kinetic_edits={("rate",0):new}
    values=inspect_sheet(sheet,data,s.kinetic_edits)
    require(values["y"][0]!=data["rows"][0]["y"],"The logarithm did not change")
    return values["y"][0]


def summary(data, observation, probe, checks):
    f=data["arrhenius"]
    measured=observation["kinetics"]
    fit=observation["fit"]
    return dict(model="ln[k/(1 s^-1)] = intercept + slope / T", method=f["reason"],
                reaction_order="first", source_sha256=data["sha256"], temperature_range_k=f["temperature_range_k"],
                data_kind=data["data_kind"],all_temperatures=f["all_temperatures"],transform=f["transform"],
                observed_temperature_range_k=[min(measured["temperature_k"]),max(measured["temperature_k"])],
                weights="none",fixed_intercept=False,
                temperature=data["temperature"],rate=data["rate"],included_rows=f["included_rows"],
                excluded_rows=f["excluded_rows"], slope_unit="K",intercept_unit="1",
                independent=native_fit.recompute(measured["x"],measured["y"]),
                parameter_probe=probe,native=fit, linked_columns=measured, **physical(fit),
                copy_edits=checks, observations=[
                    dict(source_row=r["source_row"],temperature_text=r["temperature_text"],rate_text=r["rate_text"],
                         temperature_k=measured["temperature_k"][i],rate_s=measured["rate_s"][i],
                         x=measured["x"][i],y=measured["y"][i],fitted=measured["y"][i]-fit["residuals"][i],
                         residual=fit["residuals"][i]) for i,r in enumerate(data["rows"])
                ])


def report_text(result):
    """A legible, immutable report of the original fit, separate from the edit probes."""
    f = result["native"]
    def interval(values):
        return " – ".join(str(v) for v in values) + " K"
    def safe(text):
        return " ".join(str(text).split())
    scope = "全表" if result["all_temperatures"] else "指定闭区间"
    rows = ["Arrhenius 分析记录 · " + result["data_kind"], "",
            f"活化能 Eₐ = {result['Ea']/1000:.10g} kJ/mol",
            f"指前因子 A = {result['A']:.10g} s⁻¹",
            f"R² = {f['r_squared']:.10g}，纳入 {int(f['n'])} 点，自由度 {int(f['dof'])}。",
            "", "方法和范围",
            "同一反应，一级动力学，无权线性最小二乘，自由截距。",
            "拟合依据　" + safe(result["method"]),
            "温度原列　" + safe(result["temperature"]["header"]) + " → K",
            "速率原列　" + safe(result["rate"]["header"]) + " → s⁻¹",
            scope + "　" + interval(result["temperature_range_k"]),
            "实际纳入温度　" + interval(result["observed_temperature_range_k"]),
            "X = 1/T，Y = ln[k/(1 s⁻¹)]，Y = a + bX",
            f"a = {f['intercept']:.12g}，b = {f['slope']:.12g} K",
            f"Eₐ = −bR，R = {R} J mol⁻¹ K⁻¹，A = exp(a) s⁻¹。",
            "残差为观测 Y 减拟合 Y。重复温度保留，未按拟合优度自动删点。",
            "", "原行\t原温度\t原速率常数\tT(K)\tk(s⁻¹)\t1/T(K⁻¹)\tY\t拟合Y\t残差"]
    for pt in result["observations"]:
        rows.append("\t".join([str(pt["source_row"]),safe(pt["temperature_text"]),safe(pt["rate_text"]),
                               *(format(pt[k],".12g") for k in ("temperature_k","rate_s","x","y","fitted","residual"))]))
    rows.extend(["", "排除记录"])
    rows.extend([f"第 {r['source_row']} 行　{safe(r['reason'])}" for r in result["excluded_rows"]] or ["无"])
    rows.extend(["", "复核",
                 "原表 SHA-256　" + result["source_sha256"],
                 f"Origin FitLinear 任务号　{int(f['uid'])}",
                 "工作表 C、D 为已纳入的原始输入，E、F 为统一单位，A、B 为拟合坐标，G 为物理原行。",
                 "本记录对应导出时的工程。编辑后重算列公式和 FitLinear。更新温区、行集、报告及图件请重新运行选图台。",
                 "方法适用性取决于实验材料，R² 不能确认反应级数或模型适用范围。"])
    return "\n".join(rows)+"\n"
