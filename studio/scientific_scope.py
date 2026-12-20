"""Checks on the actual locations and observables chosen for one experiment.

These checks add evidence to diagnostics, never mutate a choice or transform a reading.
"""
from collections import defaultdict
from decimal import Decimal, InvalidOperation
import re
import unicodedata

from .scientific_checks import address, conflict, key, lookup, norm
from .choices import column_kind

BATCH={"批次","批号","批次号","批次编号","制备批次","配制批次","配制批号","实验批次","检测批次","分析批次","分析批号","测量批次",
       "校准批次","试剂批号","制备批号","样品批次","样品批号","batch","batchid","batchno","batchnumber",
       "analysisbatch","analyticalbatch","measurementbatch","runbatch","lot","lotid","lotnumber"}
STAGES={"阶段","阶段名","阶段名称","采集阶段","测量阶段","实验阶段","温程","升降温","温度阶段","方向",
        "扫描方向","行程","扫向","往返","stage","phase","direction","scanphase","scandirection","sweep"}
TEMP={"设定温度","温度","测量温度","反应温度","实验温度","槽温","temperature","settemperature","temp"}
STAGE_BREAK=re.compile(r"段间(?:须|必须|应|要)?(?:断|不连)|(?:跨|不同)(?:段|阶段|行程|温程|方向).{0,6}(?:断|不连)"
                       r"|(?:断开|分开|断线|不连|分别|各自).{0,8}(?:升温|降温|阶段|去程|回程)"
                       r"|(?:升温|降温|去程|回程|往返|阶段|分段|温程|换向|正扫|反扫).{0,15}(?:断开|分开|分别|各自|断线|不连)"
                       r"|(?:不|严禁|禁止|不得|不能|不可)跨(?:段|阶段|程)|(?:within|separate|between|across) (?:each |different )?(?:stages?|phases?|sweeps?)")
DIRECTIONS=(("升温","加热","升温段","heating","heat","warming"),("降温","冷却","降温段","cooling","cool"),
            ("去程","正扫","正向","上行","forward","outbound"),("回程","反扫","反向","下行","reverse","return"))
SORT=re.compile(r"排序|重排|按(?:照)?(?:时间|时刻|横坐标|x)(?:的)?(?:升序|降序|从小到大|从大到小)|"
                r"\b(?:reorder|sort(?:ed|ing)?|ascending|descending)\b")
MERGE=re.compile(r"(?:不区分|忽略|合并|拼接|合为|合成)(?:不同|全部|各|所有)?(?:循环|圈次?|样品|分组|轨迹)"
                 r"|(?:全部|各|所有|不同)(?:圈次?|循环|样品).{0,12}(?:拼成|拼接|合并|连成|合成|首尾相连)"
                 r"|(?:ignore|combine|merge|concatenate) (?:different |all )?(?:cycles|groups|samples)")
NEGATED=re.compile(r"(?:不|未|不再|不得|不要|不能|无需|不必|禁止|不予|勿|避免|拒绝|保持原序而不)(?:按(?:时间|时刻|温度|波长|电压|横坐标|x)(?:值)?(?:升序|降序)?|进行|重新|再)?$"
                   r"|\b(?:not|never|no|without|avoid|don't|cannot)(?: any| re)?$")


def positive(pattern,text):
    for match in pattern.finditer(text):
        prefix=text[:match.start()].rstrip()
        if not NEGATED.search(prefix) and not NEGATED.search(re.sub(r"\s+","",prefix)):
            return True
    return False


def problem(snapshot,col,code,field,operation,observed,expected,recovery,lines=(),*,
            effect="本次选择不能直接提交。",pending=False,**info):
    detail=conflict(snapshot,col,code,field,operation,observed,expected,recovery,lines)
    detail.update(level="needs_review" if pending else "conflict",consequence=effect,**info)
    detail["reason"]=f"{operation}。实际为「{observed}」，需要「{expected}」。{effect}{recovery}"
    return detail


def _tracks(snapshot,q):
    p=q.get("partition") or {}
    headers=[p[k] for k in ("sample_column","condition_column","cycle_column") if k in p]
    if q.get("group_by"):
        headers=[q["group_by"]]
    if isinstance(q.get("phases"),dict) and q["phases"].get("column"):
        headers=[q["phases"]["column"]]
    if any(h not in snapshot.source["headers"] for h in headers):
        return {}
    ids=[snapshot.source["headers"].index(h) for h in headers]
    tracks=defaultdict(list)
    segment=0
    ends={s["end"] for s in q.get("segments",[]) if isinstance(s,dict) and type(s.get("end")) is int}
    for line,cells in snapshot.records:
        tracks[tuple(cells[i] for i in ids)+(segment,)].append((line,cells))
        if line in ends:
            segment+=1
    return tracks


def _role(text):
    name=key(text)
    return next((i for i,g in enumerate(DIRECTIONS) if name in g),None)


def _declared_break(reason):
    for clause in re.split(r"[,;。.!?\n]+",reason):
        if re.search(r"(?:不需要|不要求|不必|无需|无须|不应|禁止|不允许|不能|不再|不)(?:在.{0,10})?(?:断开|断线|分开|分段|切断|拆开)"
                     r"|(?:do not|don't|never|no need to|without|avoid) (?:split|break|separat|disconnect)",clause):
            continue
        if re.search(r"(?:同一|每个|各)(?:行程|阶段|温程|段)内.{0,12}(?:连接|相连|连线|相邻)",clause):
            return True
        if STAGE_BREAK.search(clause) and not re.search(r"(?:分别|各自)(?:采集|记录|测量|标记)",clause):
            return True
        if re.search(r"(?:段|阶段|温程|扫向|方向|转向|换向|升降温|交界|边界).{0,12}(?:断开|断线|禁止相连|分开连|分段连|严禁相连)"
                     r"|(?:split|break|separate|disconnect).{0,35}(?:stage|sweep|phase|transition)",clause):
            return True
    return False


def _stages(snapshot,q,reason):
    parts=q.get("segments",[])
    needs_break=_declared_break(reason)
    if not parts and not needs_break:
        return
    if not isinstance(parts,list) or not all(isinstance(v,dict) and isinstance(v.get("label"),str)
            and type(v.get("start")) is int and type(v.get("end")) is int for v in parts):
        return
    if isinstance(q.get("x"),list):
        return
    grouped=bool(q.get("partition") or q.get("group_by") or q.get("phases"))
    tracks=_tracks(snapshot,q) if grouped else {None:snapshot.records}
    ends={part["end"] for part in parts}
    for col in snapshot.source["columns"]:
        if key(col["quantity"]) not in STAGES and column_kind(col)!="stage":
            continue
        idx=col["column"]-1
        boundaries=[(a,b) for records in tracks.values() for (a,v),(b,w) in zip(records,records[1:])
                    if v[idx].strip() and w[idx].strip() and v[idx].strip()!=w[idx].strip()]
        expected=col.get("segment_candidates",[])
        crossed=[[a,b] for a,b in boundaries if a not in ends]
        if crossed:
            a,b=crossed[0]
            bad=next((j for j,(i,_) in enumerate(boundaries) if i==a),0)
            bad=min(bad,max(0,len(parts)-2))
            position="connect_reason" if grouped else f"segments[{bad}].end" if parts else "segments"
            shown="、".join(f"{s['start']}–{s['end']} {s['label']}" for s in expected) or "按原列的实际阶段边界断开"
            yield problem(snapshot,col,"SEGMENT_BOUNDARY",position,"阶段边界与原行不符",
                          f"原行 {a} 与 {b} 仍在同段",shown,
                          "请核实每个样品的阶段键，或先看原序散点。" if grouped else "请核实原列后重设分段，或先看原序散点。",
                          list(dict.fromkeys(n for pair in crossed for n in pair)),
                          expected_segments=[] if grouped else expected,blocked_edges=crossed,
                          effect="按此方案会跨阶段连接。" if q.get("connect") else "当前段内会混入不同阶段。")
            return
        if expected and parts:
            for j,part in enumerate(parts):
                origin=next((e for e in expected if e["start"]<=part["start"]<=e["end"]),None)
                if not origin:
                    continue
                selected=key(part["label"])
                direct=any(selected==key(other["label"]) for other in expected if other!=origin)
                a,b=_role(part["label"]),_role(origin["label"])
                if direct or (a is not None and b is not None and a!=b and a//2==b//2):
                    yield problem(snapshot,col,"SEGMENT_LABEL",f"segments[{j}].label","图例与阶段原文相反",
                                  part["label"],origin["label"],"请核对原行范围和图例，允许使用中性别名。",
                                  [part["start"],part["end"]],expected_segments=expected,
                                  effect="该段数据会标为另一阶段。")
                    return


def _constant(snapshot,tracks,col,kind,field,operation,*,numeric=False):
    idx=col["column"]-1
    for records in tracks.values():
        edges=[]
        for (i,prev),(j,now) in zip(records,records[1:]):
            a,b=prev[idx],now[idx]
            if a==b and a.strip():
                continue
            if numeric:
                try:
                    va,vb=Decimal(a),Decimal(b)
                    if va.is_finite() and va==vb:
                        continue
                except InvalidOperation:
                    pass
            edges.append([i,j])
        if edges:
            i,j=edges[0]
            values={n:r[idx] for n,r in records}
            return problem(snapshot,col,kind,field,operation,f"{values[i]} → {values[j]}",
                           f"同一组内「{col['header']}」一致","请核实分组或另选原值查看。",list(dict.fromkeys(n for e in edges for n in e)),
                           blocked_edges=edges if field=="connect_reason" else [],effect="当前分组会合并不同条件。")


def _connections(snapshot,q):
    connected=q.get("connect") is True and q.get("kind") in ("line","linesymbol")
    reason=norm(q.get("connect_reason")) if connected else ""
    if q.get("segments") or connected:
        yield from _stages(snapshot,q,reason)
    if not connected or not isinstance(q.get("partition",{}),dict) or not isinstance(q.get("segments",[]),list):
        return
    tracks=_tracks(snapshot,q)
    part=q.get("partition") or {}
    if (part or q.get("phases")) and positive(MERGE,reason):
        col=lookup(snapshot,part.get("cycle_column") or part.get("sample_column") or q["phases"].get("column"))
        yield problem(snapshot,col,"TRACE_BOUNDARY","connect_reason","依据要求合并不同轨迹",q["connect_reason"],
                      "每个样品和条件或循环独立成线","请核实实验定义，保留组内原序或选择散点。",
                      [v[0][0] for v in list(tracks.values())[:6]],effect="现有分组不会拼接不同循环。")
    if positive(SORT,reason):
        col=lookup(snapshot,q.get("x"))
        reversals=[]
        if col:
            idx=col["column"]-1
            for records in tracks.values():
                for (a,left),(b,right) in zip(records,records[1:]):
                    try:
                        if Decimal(left[idx])>Decimal(right[idx]):
                            reversals.append([a,b])
                    except InvalidOperation:
                        pass
        yield problem(snapshot,col,"TRACE_SORT","connect_reason","依据要求排序",q["connect_reason"],
                      "按采集原序连接","请核实折返位置，保留原序或选择散点。",
                      [n for pair in reversals[:4] for n in pair],reversal_edges=reversals[:16],
                      effect="排序会改变采集轨迹。")
    if isinstance(q.get("x"),list):
        return
    for col in snapshot.source["columns"]:
        name=key(col["quantity"])
        thermal=name in TEMP and re.search(r"(?:同一|相同|固定|同)温度|温度.{0,9}(?:断开|断线|不连)|same temperature",reason)
        cycle=False
        if q.get("phases"):
            from .partitions import role_of
            cycle=role_of(col)=="cycle"
        if not (thermal or name in BATCH or cycle):
            continue
        d=_constant(snapshot,tracks,col,"CYCLE_BREAK" if cycle else "TRACE_CONDITION","connect_reason",
                    "连线跨越循环" if cycle else "连线跨条件",numeric=bool(thermal))
        if d:
            yield d


# Values appearing in method declarations are comparisons, never replacement inputs.
NUM=r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?"
CONC_UNIT=r"(?:[fpnuμmck]?(?:g|mol)\s*(?:/|·|\s)\s*[μmcdk]?[lL](?:\^?[-−]1)?|ppm|ppb|%|mM|μM|uM|µM)"
INTERVAL=re.compile(
    rf"(?P<open>[\[(])?\s*(?P<a>{NUM})\s*(?P<ua>{CONC_UNIT})?\s*"
    rf"(?:(?P<lower><=|≤|<)\s*(?:测液)?(?:x[＊*]?|c|浓度)\s*(?P<upper><=|≤|<)|至|到|~|—|–|−|-|,|to\b|and\b)\s*"
    rf"(?P<b>{NUM})\s*(?P<close>[\])])?\s*(?P<ub>{CONC_UNIT})?",re.I)
REPORT=re.compile(r"(?:测量?液|待测液|反算|报告|定量|反推|测定|可用|工作|适用|有效|限用)(?:的|有效|报告|浓度|可用|反算|计算|适用|定量|x)*"
                  r"(?:范围|闭区间|开区间|区间|界限|上下限)|(?:反算|报告)(?:仅|只)?(?:限于|使用|允许|限定|在|用)|"
                  r"(?:可|允许|仅允许|限定)(?:报告|反算)(?:的)?(?:未知样的?)?测液浓度|测液浓度(?:仅|只)?(?:允许|限于|限定|报告)|"
                  r"\b(?:reportable|reporting|inverse|allowed|valid|working|quantitation|prediction|measurement)"
                  r"(?: (?:solution|concentration|x|calibration|reporting))* (?:interval|range|limits?)\b",re.I)
QC_LIMIT=re.compile(
    rf"(?:质控(?:样|点|品)?|\bqc\b|quality control)[^。;,\n]{{0,18}}?"
    rf"(?:容差|允差|误差|偏差|允许差|偏离|tolerance|deviation|error|limit)"
    rf"(?:\s*(?:的|绝对值|上限|限值|限|最大值|最多|必须|应当|不得大于|不能超过|不超过|不大于|不得超过|为|是|取|设为|允许|应|须|is|of|[:±]))*"
    rf"\s*(?P<operator><=|≤|=|<|小于等于|小于或等于|小于|低于|严格小于|不得等于或超过|不能达到或超过|at most|must not exceed|(?:must be )?(?:strictly )?less than(?: or equal to)?)?"
    rf"\s*(?P<v>{NUM})\s*(?P<u>{CONC_UNIT})?",re.I)
DILUTION=re.compile(
    rf"(?:稀释(?:倍数|倍率|系数|因子)|dilution (?:factor|ratio)|(?<![a-z])d\b)"
    rf"\s*(?:统一|均|固定|一律|应|必须|规定|设定|采用|设为|为|取|等于|是|:|=|is|of|fixed|at|to|\s)+"
    rf"\s*(?P<d>{NUM})\s*倍?",re.I)
VOLUMES=re.compile(rf"(?:取样?|移取|量取|aliquot(?: of)?)\s*({NUM})\s*(ml|μl|ul|l)"
                   rf"(?:[^。;]{{0,13}}?)(?:定容(?:至|到|为)|dilut(?:e|ed) to)\s*({NUM})\s*(ml|μl|ul|l)",re.I)
EXPANDED=re.compile(r"扩展不确定度|展伸不确定度|扩充不确定度|覆盖因子|包含因子|expanded uncertainty|coverage factor|"
                    r"(?:\bu\b|不确定度).{0,12}(?:\bk\s*=\s*2\b|(?:乘以?|×)\s*2.{0,8}扩展)",re.I)
VARIABLE_VARIANCE=re.compile(r"方差(?:随|依赖|不是恒定|不相同|不恒定|并不相等)|非等方差|不等方差|"
                             r"variance (?:increases|decreases|changes|varies|depends|is not constant)|unequal variance",re.I)
EXCLUDE=re.compile(r"(?:不|未|拒绝|不再|不应|无需|不是|并非|不作|不做|不使用|不采用|不提供|不报告|不计算|不给出|"
                   r"禁止|不表示|不作为|不属于|不得|不可|无须|不按|排除|(?:不|禁止|不得)将(?:一阶|条件|标准){0,3}|不将.{0,14}(?:作为|当作|视为)|"
                   r"\bnot|\bno|\bwithout|\bnever|\bdo not)(?:使用|采用|报告|计算|给出|估算|给| any| an?| the| report| use| calculate)?\s*(?:\d+(?:\.\d+)?\s*%\s*(?:的)?)?$")


def _denied(clause,match):
    return EXCLUDE.search(clause[:match.start()].strip()) or re.match(
        r"\s*(?:已排除|不使用|不适用|不采用|不报告|不计算|is not used|not reported)",clause[match.end():])


def _same_unit(raw,unit):
    from .source import unit_key
    def clean(value):
        # SI prefixes are case sensitive. Only litre and micro spellings are aliases.
        token=unicodedata.normalize("NFKC",unit_key(value))
        token=re.sub(r"[\s·]","",token).replace("−","-").replace("^","")
        token=re.sub(r"(?<=/)[lL]$","L",token)
        token=re.sub(r"[lL]-1$","/L",token)
        return re.sub(r"(^|/)u(?=g|mol|L)",r"\1μ",token)
    return not raw or clean(raw)==clean(unit)


def _method_limits(text):
    # Keep the case of SI prefixes. A clause about acquisition or standard
    # preparation alone does not constrain the reporting interval.
    for line in re.split(r"[;。!?\n]",unicodedata.normalize("NFKC",text)):
        for item in INTERVAL.finditer(line):
            left=line[:item.start()].split(",")[-1]
            right=line[item.end():].split(",")[0]
            subject=REPORT.search(left)
            if (subject and not _denied(left,subject)) or (
                re.search(r"(?:仅在|只在|仅限|限于|仅当|只当|测液(?:浓度)?(?:须|必须)在|only (?:within|between|when))\s*$",left,re.I)
                and re.search(r"反算|报告|定量|回算|prediction|report",right,re.I)):
                yield item


def _inverse(snapshot,q):
    spec=q["inverse"]
    role=lookup(snapshot,q.get("role_column"))
    identity=lookup(snapshot,spec.get("id_column"))
    axis=lookup(snapshot,q.get("x"))
    if not axis or not role or not identity:
        return
    unit=q.get("x_unit") or axis["unit"]
    if not unit:
        return
    unknown=[(n,row) for n,row in snapshot.records if row[role["column"]-1]==spec.get("unknown_value")]
    qc=[(n,row) for n,row in snapshot.records if row[role["column"]-1]==spec.get("qc_value")]
    factor=lookup(snapshot,spec.get("dilution_column"))
    def warning(code,field,desc,observed,expect,remedy,*,records=None,col=None,pending=False):
        subset=unknown if records is None else records
        return problem(snapshot,col or axis,code,field,desc,observed,expect,remedy,
                       [n for n,_ in subset],sample_ids=[r[identity["column"]-1] for _,r in subset],
                       pending=pending,effect="已暂停反算，不报告未知样数值或不确定度。")
    for origin,raw in (("fit_reason",q.get("fit_reason")),("inverse.reason",spec.get("reason"))):
        if not isinstance(raw,str):
            continue
        for item in _method_limits(raw):
            lo,hi=Decimal(item["a"]),Decimal(item["b"])
            interval=spec.get("x_range")
            if not (isinstance(interval,list) and len(interval)==2 and all(type(v) in (int,float) for v in interval)):
                continue
            left,right=map(lambda t:Decimal(str(t)),interval)
            exclusive=(item["lower"]=="<" or item["upper"]=="<" or
                       (item["open"] and item["close"] and (item["open"]=="(" or item["close"]==")")))
            if exclusive:
                yield warning("INVERSE_INTERVAL_REVIEW",origin,"报告范围含严格不等号",item[0].strip(),
                              "当前反算仅支持闭区间","请核实方法端点是否可取，不能自动改为含等号。",pending=True)
            elif (not all(_same_unit(u,unit) for u in (item["ua"],item["ub"])) or
                    not lo<=left<right<=hi):
                d=warning("INVERSE_REPORT_RANGE","inverse.x_range","测液报告范围与方法不符",
                          f"[{left}, {right}] {unit}",item[0].strip(),"请先核对测液报告限值、单位和方法原文。")
                d.update(basis_field=origin,basis=raw)
                yield d
        text=norm(raw)
        for m in QC_LIMIT.finditer(raw):
            tol=spec.get("qc_tolerance")
            if not qc or type(tol) not in (int,float) or _denied(raw,m):
                continue
            operator=(m["operator"] or "").casefold()
            strict=(operator in ("<","小于","严格小于","低于","不得等于或超过","不能达到或超过")
                    or operator.endswith("less than"))
            if strict:
                d=warning("INVERSE_QC_REVIEW",origin,"质控要求严格小于",m[0],
                          f"当前仅支持绝对偏差 ≤ {tol} {unit}","请核实方法是否允许等号；不能自动放宽判据。",
                          pending=True,records=qc)
                d.update(basis_field=origin,basis=raw)
                yield d
            elif not _same_unit(m["u"],unit) or Decimal(str(tol))!=Decimal(m["v"]):
                d=warning("INVERSE_QC_LIMIT","inverse.qc_tolerance","质控绝对容差与声明不一致",
                          f"{tol} {unit}",m[0],"请先核对单位及数值，按 X 的同一单位明确判据。不会自动换算或放宽。",records=qc)
                d.update(basis_field=origin,basis=raw)
                yield d
        factors=[]
        dilution_text=sample_dilution_text(text)
        for m in re.finditer(r"(?:稀释(?:倍数)?(?:固定)?(?:为)?\s*([一二两三四五六七八九十百])\s*倍|"
                             r"(?<![零一二两三四五六七八九十百千万点])([一二两三四五六七八九十百])\s*倍(?:的)?稀释)",dilution_text):
            if not _denied(dilution_text,m):
                digit=m[1] or m[2]
                number={"两":2,"百":100}.get(digit) or "零一二三四五六七八九十".index(digit)
                factors.append((Decimal(number),m[0]))
        for m in DILUTION.finditer(dilution_text):
            if not _denied(dilution_text,m):
                factors.append((Decimal(m["d"]),m[0]))
        for m in VOLUMES.finditer(dilution_text):
            if not _denied(dilution_text,m) and m[2]==m[4] and Decimal(m[1])>0:
                factors.append((Decimal(m[3])/Decimal(m[1]),m[0]))
        for declared,claim in factors:
            bad=[]
            for n,row in unknown:
                value=row[factor["column"]-1] if factor else spec.get("dilution")
                try:
                    if Decimal(str(value))!=declared:
                        bad.append((n,row))
                except InvalidOperation:
                    continue
            if bad:
                seen=list(dict.fromkeys(r[factor["column"]-1] if factor else str(spec.get("dilution")) for _,r in bad))
                d=warning("INVERSE_DILUTION_METHOD","inverse.dilution_column" if factor else "inverse.dilution",
                          "实际稀释倍数与方法不一致","、".join(seen[:8]),claim,
                          "请逐样核实原表倍数和稀释说明，不能重复还原。",records=bad,col=factor or identity)
                d.update(basis_field=origin,basis=raw)
                yield d
                break
        for clause in re.split(r"[,;。!?\n]",text):
            for pat,code,field,expected in (
                    (EXPANDED,"INVERSE_UNCERTAINTY",origin,"仅一阶条件标准不确定度 u"),
                    (VARIABLE_VARIANCE,"INVERSE_VARIANCE","inverse.homoscedastic","单次独立同方差响应")):
                if any(not _denied(clause,m) for m in pat.finditer(clause)):
                    yield warning(code,field,"方法假设或结果定义冲突",clause,expected,
                                  "请核实测量设计和统计口径，或只查看原始标准点。",col=lookup(snapshot,q.get("y")))
            if re.search(r"(?:报告范围|报告区间|稀释倍数|质控容差|质控标准|同方差|空白处理).{0,6}(?:待核实|待确认|尚不明确|待确定|尚未核实|不确定$)",clause):
                yield warning("INVERSE_METHOD_PENDING",origin,"方法条件尚未明确",clause,
                              "可核实的范围、倍数、空白和质控说明","请核实方法后补充依据。",pending=True)


def sample_dilution_text(text):
    """Exclude standard-stock instructions, not unknown-sample dilution evidence."""
    clauses=[]
    for clause in re.split(r"[,;。!?\n]",text):
        if (re.search(r"标准(?:储备液|储液|原液|母液|溶液|液)|标液|standard (?:solution|stock)",clause)
                and not re.search(r"未知|待测|样品|试样|unknown|sample",clause)):
            continue
        clauses.append(clause)
    return "。".join(clauses)


def scope_checks(snapshot,q,recipe=None):
    if any(not isinstance(q.get(name,{}),dict) for name in ("partition","job","replicates","inverse")):
        return
    if "optical" in q:
        from .optical import check
        yield from check(snapshot,q)
    else:
        yield from _role_check(snapshot,q,recipe)
    if q.get("job"):
        yield from _job_batch(snapshot,q,recipe)
    if q.get("replicates"):
        yield from _repeats(snapshot,q)
    if q.get("inverse"):
        yield from _inverse(snapshot,q)
    if q.get("fit")=="arrhenius":
        yield from _kinetics(snapshot,q)
    if not q.get("job"):
        yield from _connections(snapshot,q)


TRANS=re.compile(r"透光率|透射率|透过率|透光度|transmittance|transmission|(?:^|[^a-z])%?t%(?:$|[^a-z])")
DELTA=re.compile(r"δ\s*a(?![a-z])|(?:已|经)?(?:校正|修正|扣除基线|去基线)(?:后|的)?(?:吸光度|a\b)|吸光度差|(?:corrected|delta|net)\s*(?:absorbance|a\b)")
ABSORB=re.compile(r"吸光度|absorbance|(?:^|[^a-z])a(?:$|[^a-z])")
RATE=re.compile(r"频率|采样率|采集率|采集速率|帧率|sampling(?:frequency|rate)|frequency|framerate|repetitionrate")
REFERENCE={"参比","参比液","参比溶液","参照液","空白液","参考液","参比条件","reference","referenceblank","referencesolution","blank"}
WAVELENGTH={"测定波长","测量波长","波长","检测波长","工作波长","wavelength","measurementwavelength","λ"}
CATALYST={"催化剂","催化剂种类","催化剂名称","催化剂浓度","催化剂用量","催化剂含量","catalyst","catalystconcentration","catalystloading"}


def _role_check(snapshot,q,recipe):
    job=q.get("job") or {}
    fit=q.get("fit")
    name=job.get("reading",{}).get("absorbance") if job else q.get("y")
    col=lookup(snapshot,name)
    if not col:
        return
    header=norm(col["header"])
    quantity=key(col["quantity"])
    if fit=="arrhenius" and RATE.search(quantity):
        alternatives=[c["header"] for c in snapshot.source["columns"] if re.search(r"速率常数|rateconstant|^k$",key(c["quantity"]))]
        yield problem(snapshot,col,"RATE_VARIABLE","y","Arrhenius 变量不符",col["header"],"该反应的一级速率常数 k",
                      "请选择已核实的速率常数列，频率即使同为倒秒也不能替代 k。",
                      effect="当前列不能用于推算活化能。",alternatives=alternatives)
        return
    if not job and fit!="calibration":
        return
    method=norm(job.get("reason"))+"。"+norm(q.get("fit_reason"))+"。"+norm((q.get("inverse") or {}).get("reason"))
    trans=TRANS.search(header) or quantity in ("t","t%","%t","百分透光率")
    delta=DELTA.search(header)
    # Negation is local: "no blank subtraction" doesn't cancel a requirement to use A.
    requires_abs=bool(job)
    for clause in re.split(r"[,;。!?\n]",method):
        if re.search(r"(?:不|未|无需|不需|不要|不必|不用|禁止|并非)(?:要|先|求)?(?:转换|换算|转化|转|换|使用|以|用|拟合)"
                     r".{0,12}(?:吸光度|光密度)|(?:do not|without|no need to) (?:use|convert|converting|using).{0,20}absorbance",clause):
            continue
        if re.search(r"(?:转(?:换|化)?为|换成|转成|换算为|以|用|测量|校准量为|根据|拟合|使用|纵轴为|响应为)\s*(?:原始)?吸光度|"
                     r"吸光度\s*a?\s*(?:为纵轴|作为响应|为响应|作纵坐标)|"
                     r"log(?:10)?\s*[(（]?\s*t|convert.{0,25}absorbance|(?:raw|use|using|fit) absorbance|absorbance as",clause):
            requires_abs=True
    if not (trans or delta) or not requires_abs:
        return
    available=[c["header"] for c in snapshot.source["columns"] if c!=col and ABSORB.search(norm(c["quantity"]))
               and not DELTA.search(norm(c["header"])) and not TRANS.search(norm(c["header"]))]
    observed="已校正的差值" if delta else "透光率"
    yield problem(snapshot,col,"OBSERVABLE_CONFLICT","job.reading.absorbance" if job else "y",
                  "原始读数与方法量不符",col["header"]+"（"+observed+"）","已核实的原始吸光度 A",
                  "请选择真实吸光度列。若尚未换算，请先独立核实换算定义并另存；也可仅查看原读数。",
                  effect="未执行自动换算，不能按吸光度校正或拟合。",alternatives=available)


def _job_batch(snapshot,q,recipe):
    job=q["job"]
    if not recipe:
        return
    fields=[]
    for table,side in ((snapshot,"reading"),(recipe,"recipe")):
        cols=[c for c in table.source["columns"] if key(c["quantity"]) in BATCH]
        mapping=job.get(side,{})
        group,sample=lookup(table,mapping.get("group")),lookup(table,mapping.get("sample"))
        if not group or not sample:
            return
        for col in cols:
            entries={(r[group["column"]-1],r[sample["column"]-1]):(n,r[col["column"]-1]) for n,r in table.records}
            fields.append((side,table,col,entries))
    if not fields:
        return
    fixed=bool(re.search(r"同(?:一)?批|批(?:次|号).{0,5}(?:一致|相同|相同批次)|same (?:lot|batch)",norm(job.get("reason"))))
    for side,table,col,entries in fields:
        previous={}
        for identity,(line,value) in entries.items():
            group=identity[0]
            if not fixed and job.get("baseline")!="endpoints":
                continue
            origin,first=previous.setdefault(None if fixed else group,(line,value))
            if value!=first or not value.strip():
                yield problem(table,col,"JOB_BATCH","job."+side,"样品配制批次不一致",f"{first} → {value}",
                              "同一批次","请按组别、样号核实两张表，并分开不同批次。",[line,origin] if line!=origin else [line],
                              effect="不能将不同批次的数据用于同组校正。",sample_ids=[identity[1]])
                return
    for side,t1,c1,left in fields:
        if side!="reading":
            continue
        for second,t2,c2,right in fields:
            if second!="recipe" or (not fixed and key(c1["quantity"])!=key(c2["quantity"])):
                continue
            for identity,(n,one) in left.items():
                if identity not in right:
                    continue
                m,two=right[identity]
                if one!=two:
                    d=problem(t1,c1,"JOB_BATCH","job.recipe","同一样品的两表批次冲突",one,two,
                              "请核实两表对应的配制批次。",[n],sample_ids=[identity[1]],recipe_rows=[m])
                    d["cells"].append(address(t2,c2,m))
                    yield d
                    return


def _repeats(snapshot,q):
    r=q["replicates"]
    if r.get("mode") not in ("mean_sd","mean_sem"):
        return
    if r.get("layout")=="wide":
        known=[]
        for h in q.get("y") or []:
            col=lookup(snapshot,h)
            if col:
                values=set(Decimal(v) for v in re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:nm(?![a-z])|纳米)",norm(h)))
                known.extend((col,v) for v in values)
        if len({v for _,v in known})>1:
            d=problem(snapshot,known[0][0],"REPLICATE_WAVELENGTH","y","重复列测量波长不同",
                      "、".join(f"{v} nm" for _,v in known),"各重复列同波长",
                      "请按同一波长分开整理；可另看原始点。",effect="不同测量量不能合并计算均值和误差。")
            d["cells"]=[address(snapshot,c) for c,_ in known]
            d["headers"]=[c["header"] for c,_ in known]
            yield d
        return
    level=lookup(snapshot,r.get("level_column"))
    if not level:
        return
    tracks=defaultdict(list)
    for line,cells in snapshot.records:
        tracks[cells[level["column"]-1]].append((line,cells))
    source=q.get("y")
    for col in snapshot.source["columns"]:
        name=key(col["quantity"])
        if col["header"] in (q.get("x"),source) or name not in BATCH|REFERENCE|WAVELENGTH|TEMP:
            continue
        if col["header"]==r.get("unit_column"):
            yield problem(snapshot,col,"REPLICATE_CONDITION_ROLE","replicates.unit_column","独立编号与条件冲突",
                          col["header"],"独立制备单位 ID","请改选真实独立编号。")
            continue
        d=_constant(snapshot,tracks,col,"REPLICATE_MIXED","replicates.level_column","同一水平内条件不同",
                    numeric=name in WAVELENGTH|TEMP)
        if d:
            # Keep the established location of the first contradictory observation.
            d["location"]=d["cells"][1]
            yield d
        elif name in REFERENCE:
            from .scientific_checks import REF,physical_value,affirmative
            declared={physical_value(m[0],"reference",None) for m in affirmative(REF,r.get("reason"))}
            if len(declared)==1 and re.search(r"参比|reference",norm(r.get("reason"))):
                expected=next(iter(declared))
                for n,cells in snapshot.records:
                    raw=cells[col["column"]-1]
                    if physical_value(raw,"reference",None)!=expected:
                        yield problem(snapshot,col,"REPLICATE_REFERENCE","replicates.reason","参比与声明不符",raw,expected,
                                      "请核实参比条件或保留原始读数。",[n])
                        break


def _kinetics(snapshot,q):
    reason=norm(q.get("fit_reason"))
    from .arrhenius import fit_intervals
    from .scientific_checks import physical_value
    axis=lookup(snapshot,q.get("x"))
    if not axis:
        return
    temperatures=[(n,physical_value(row[axis["column"]-1],"temperature",q.get("x_unit") or axis["unit"])) for n,row in snapshot.records]
    # Capture declarations that place the fit subject after the interval.
    for clause in re.split(r"[;。\n]",reason):
        if re.search(r"仅在该区间有效|仅在此温区有效|(?:区间|范围|温区)(?:内)?(?:作|做|进行|用于|用作).{0,16}(?:拟合|回归)|"
                     r"(?:以外|之外|区间外|温区外|范围外).{0,12}(?:无效|不适用|不可用|不得拟合)|"
                     r"(?:k|°\s*c|开尔文|摄氏度)\s*(?:温区|范围|区间)?(?:之)?内[^,;。]{0,28}(?:拟合|回归)|"
                     r"(?:fit|regress).{0,30}(?:between|from|within)\s*\d|"
                     r"(?:拟合|回归)(?:仅|只)(?:用|取|采用)|(?:used for|limited to) (?:the )?(?:fit|regression)",clause):
            for text in re.split(r"(?<!\d),|,(?!\d)",clause):
                if re.search(r"采集|记录|观测|采样|原表|acquired|collected",text) or re.search(r"不(?:在|按|用于|作|采用|是)|并非",text):
                    continue
                if not re.search(r"拟合|回归|arrhenius|fit|regression|模型|方法|动力学",text):
                    continue
                span=re.search(r"[+-]?\d+(?:\.\d+)?\s*(?:k|开尔文|°\s*c|摄氏度)?\s*(?:至|到|~|—|–|-|,|to|and)\s*[+-]?\d+(?:\.\d+)?\s*(?:k\b|k(?=[一-鿿])|开尔文|°\s*c|摄氏度)",text)
                if span and temperatures and all(t is not None for _,t in temperatures):
                    selected=q.get("temperature_range_k") or [min(t for _,t in temperatures),max(t for _,t in temperatures)]
                    if not isinstance(selected,list) or len(selected)!=2:
                        continue
                    for a,b in fit_intervals("拟合温区为 "+span[0]):
                        lo,hi=map(lambda n:Decimal(str(n)),selected)
                        if lo<a or hi>b:
                            yield problem(snapshot,axis,"ARRHENIUS_INTERVAL","temperature_range_k","温区超出方法限定",
                                          f"{lo} 至 {hi} K",f"{a} 至 {b} K","请按方法适用范围复核温区，不能自动截取。",
                                          [n for n,t in temperatures if lo<=t<=hi and not a<=t<=b])
    for col in snapshot.source["columns"]:
        name=key(col["quantity"])
        catalyst=name in CATALYST
        if not (catalyst or name in BATCH and re.search(r"同(?:一)?批|same batch",reason)):
            continue
        d=_constant(snapshot,{None:snapshot.records},col,"KINETIC_CONDITION","fit_reason","反应条件不一致",
                    numeric=catalyst)
        if d:
            yield d
