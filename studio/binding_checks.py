"""Cross-check named responses, actual track neighbours and measurement conditions."""
import re

from .scientific_checks import CYCLE_NAMES, key, lookup, norm
from .scientific_scope import _tracks, problem

_CYCLE_KEYS=CYCLE_NAMES | {
    "圈次","圈次编号","循环次序","循环次数","循环数","循环序号","循环圈号","回合",
    "cyclenumber","cycleindex","cyclenum","cyc","scancycle","scancycleno","scancycleid",
    "scancyclenumber","scanno","扫描圈","扫描圈次","扫描圈号","扫描循环","扫描循环号",
}
_RESPONSE=r"响应电压|响应电流|响应值|实测值|电压|电流|信号|响应|读数|response|voltage|current|signal|reading"
_WIDTH=r"对称绝对半宽|绝对半宽|误差半宽|半宽|误差棒|误差|偏移量|halfwidth|errorbar|error|width"
_PROBE=r"探头|传感器|probe|sensor"
_OFF=r"不是|并非|不来自|不使用|不用|不取|排除|而非|非|勿用|not|without"
_OWNER_LINK=r"来自|取自|属于|归属|对应于?|适用于|用于|只供|仅供|采用|提供给|提供的?|给出的?|给定的?|记录的|测得的"
_OWNER_NEGATED=re.compile(rf"(?:{_OFF}|不|没有|禁止|不得|不应|不能|不要|不允许|未)(?:{_OWNER_LINK})?$")
_OWNER_PREFIX=re.compile(rf"(?:{_OWNER_LINK}|仪器|[,、:。;])$")
_OWNER_SUFFIX=re.compile(rf"(?:{_PROBE}|{_RESPONSE}|{_WIDTH}|样|的|逐行|逐点|测量|给定|(?:模拟)?仪器|提供|对应|记录|而非|[,、:。;])")
_CROSS=re.compile(r"(?:不同|跨|两个)(?:探头|通道|电极|传感器)(?:之间|间)?(?:也|要|仍|应|按原序|全部|首尾)*"
                  r"(?:相连|连接|连线|连起来)|(?:connect|join) (?:across|between) (?:different )?(?:probes|sensors|channels)")
_NO_CROSS=re.compile(r"(?:不|禁止|避免|不得|不要|不能|不可|拒绝|无需|do not|never|avoid)\s*$")
_NON_READING=re.compile(r"标准偏差|标准偏误|(?:最[大小]|极[大小]|平均|均|峰|中位)值|变化量|改变量|变化率|增量|"
                        r"平均透[光射过]率|(?<![a-z])(?:sd|sem)(?![a-z])|"
                        r"standard deviation|(?:^|\W)(?:minimum|maximum|mean|delta|average|change)(?:\W|$)")
_REFLECT=re.compile(r"(?:实测|所选|原始|本|该|此|这)(?:列|值|数据|变量|读数|测量值)(?:是|为|表示|记录的是)反射率|"
                    r"(?:禁止|不得|不可|不允许)(?:将透光率)?(?:换算|转化|转换)(?:为|成)?吸光度|"
                    r"(?:measured|selected) (?:column|signal|value) is reflectance")
_SELECT=re.compile(r"(?:仅|只)(?:使用|保留|选择|纳入|选取|取|用|采用).{0,8}(?:吸光度|(?<![a-z])a(?![a-z]))"
                   r"[^,;。]{0,12}[\d.]+\s*(?:到|至|~|–|—|-)\s*[\d.]+[^,;。]{0,9}(?:标准|标液|拟合|校准)")


def cycle_column(title):
    return key(title).rstrip(".。") in _CYCLE_KEYS


def sample_column(col):
    # "通道 [mV]" denotes a reading, while the bare channel name can be an identifier.
    return not col.get("unit") and key(col["quantity"]) in {"通道","探头","电极","channel","probe","electrode"}


def _stem(name,width=False):
    """Strip a known quantity only at the boundary of a header. Never infer a mapping."""
    title=key(name).strip("·:()[]")
    marker=_WIDTH if width else _RESPONSE
    suffix=re.sub(f"({marker})$","",title)
    if suffix==title:
        suffix=re.sub(f"^({marker})","",title)
    if suffix==title:
        return ""
    if width:
        suffix=re.sub(f"({_RESPONSE})$","",suffix)
    return suffix.strip("·:()[]")


def _subject(text,names,*,label=False):
    """Only count an explicit, non-negated reference to an existing named series."""
    title=key(text)
    found=set()
    for name in names:
        if label and re.fullmatch(re.escape(name)+rf"(?:{_PROBE}|样|样品|组|路|{_RESPONSE})?",title):
            found.add(name)
        if label:
            continue
        for m in re.finditer(re.escape(name),title):
            left,right=title[:m.start()],title[m.end():]
            if _OWNER_NEGATED.search(left):
                continue
            if (not left or _OWNER_PREFIX.search(left)
                    or re.match(r"(?:探头|传感器|样品|样响应|响应电压)",right)):
                if not right or _OWNER_SUFFIX.match(right):
                    found.add(name)
    return next(iter(found)) if len(found)==1 else None


def _pairs(snapshot,q):
    ys=q.get("y")
    if not isinstance(ys,list) or len(ys)!=2 or q.get("phases") or q.get("replicates"):
        return
    axes=[lookup(snapshot,v) for v in ys]
    if not all(axes):
        return
    names=[_stem(c["quantity"]) for c in axes]
    if not all(names) or names[0]==names[1]:
        return
    labels=q.get("labels")
    errors=q.get("error_columns")
    for i,col in enumerate(axes):
        other=names[1-i]
        if isinstance(labels,list) and len(labels)==2 and _subject(labels[i],names,label=True)==other:
            yield problem(snapshot,col,"SAMPLE_LABEL",f"labels[{i}]","图例指向另一条响应列",labels[i],col["header"],
                          "请将响应、半宽和图例整组核对，或使用不冲突的别名。")
        if not isinstance(errors,list) or len(errors)!=2 or not isinstance(errors[i],dict):
            continue
        entry=errors[i]
        width=lookup(snapshot,entry.get("header"))
        for field in ("header","source","definition"):
            if field=="header" and not width:
                continue
            stated=_stem(width["quantity"],True) if field=="header" else _subject(entry.get(field),names)
            if stated!=other:
                continue
            yield problem(snapshot,width or col,"SAMPLE_WIDTH",f"error_columns[{i}].{field}",
                          "误差归属指向另一条响应列",entry.get(field),col["header"],
                          "请逐组核对响应列、半宽原列、来源和定义，调换次序时整组移动。",
                          parent_header=col["header"],error_header=width["header"] if width else None,
                          parent_column=col["column"],error_column=width["column"] if width else None)
            break


def _edges(snapshot,q):
    if q.get("connect") is not True or q.get("kind") not in ("line","linesymbol"):
        return
    reason=norm(q.get("connect_reason"))
    for m in _CROSS.finditer(reason):
        if not _NO_CROSS.search(reason[:m.start()]):
            col=lookup(snapshot,(q.get("partition") or {}).get("sample_column") or q.get("group_by"))
            yield problem(snapshot,col,"TRACE_BOUNDARY","connect_reason","依据要求跨样品连线",m[0],
                          "同一样品内按原序连接","请核实实际分组和连接依据，或只看原值。")
            break
    if isinstance(q.get("x"),list):
        return
    tracks=_tracks(snapshot,q)
    for col in snapshot.source["columns"]:
        cycle=cycle_column(col["quantity"])
        if not cycle and not sample_column(col):
            continue
        j=col["column"]-1
        if not cycle and len({row[j] for _,row in snapshot.records})==len(snapshot.records):
            continue
        for rows in tracks.values():
            boundaries=[[a,b] for (a,left),(b,right) in zip(rows,rows[1:]) if left[j]!=right[j] or not left[j].strip()]
            if not boundaries:
                continue
            values={n:v[j] for n,v in rows}
            a,b=boundaries[0]
            label="圈次" if cycle else "样品"
            yield problem(snapshot,col,"CYCLE_BREAK" if cycle else "INTERLEAVED_SAMPLES","connect_reason",
                          f"相邻观测 {a}→{b} 跨越或缺少{label}",f"{values[a]} → {values[b]}",f"同一{label}内连接",
                          "请按样品和圈次原文分别分组，或仅画原始点；不能从 X 折返猜测圈界。",
                          list(dict.fromkeys(n for edge in boundaries for n in edge)),blocked_edges=boundaries)


def _standard_count(snapshot,q):
    if q.get("fit")!="calibration":
        return
    col=lookup(snapshot,q.get("role_column"))
    if not col and not q.get("all_standards"):
        return
    lines=[line for line,row in snapshot.records if not col or row[col["column"]-1]==q.get("standard_value")]
    numbers={v:i+1 for i,v in enumerate("一二三四五六七八九十")}
    for field,raw in (("inverse.reason",(q.get("inverse") or {}).get("reason")),("fit_reason",q.get("fit_reason")),
                      ("optical.reason",(q.get("optical") or {}).get("reason"))):
        text=norm(raw)
        for m in re.finditer(r"(?:只|仅)(?:拟合|使用|选取|保留|取|用|采用)\s*[前后]\s*(\d{1,4}|[一二三四五六七八九十])\s*(?:个|条|行)?标准(?:点|行|样)?",text):
            if re.search(r"(?:不|不得|不允许|不应|禁止|避免|拒绝)$",text[:m.start()].rstrip()):
                continue
            count=numbers.get(m[1]) or int(m[1])
            if count!=len(lines):
                yield problem(snapshot,col or lookup(snapshot,q.get("x")),"INVERSE_STANDARD_COUNT" if "inverse" in q else "FIT_STANDARD_COUNT",
                              field,"标准点条数与明确要求不符",m[0],f"全部 {len(lines)} 个有效标准点",
                              "请核对逐字角色与拟合范围。不能按位置擅自删选标准点。",lines)


def _optical(snapshot,q):
    spec=q.get("optical")
    if not isinstance(spec,dict):
        return
    job=q.get("job") or {}
    name=(job.get("reading") or {}).get("absorbance") if job else q.get("y")
    axis=lookup(snapshot,name)
    if not axis:
        return
    if _NON_READING.search(norm(axis["quantity"])):
        yield problem(snapshot,axis,"OPTICAL_QUANTITY","optical.input","所选列是统计量或变化量",name,
                      "逐次测量的原始透光率","请选择原始透光率列，不能将派生量当作单次响应。")
    for field,value in (("optical.reason",spec.get("reason")),("job.reason",job.get("reason")),
                        ("fit_reason",q.get("fit_reason")),("inverse.reason",(q.get("inverse") or {}).get("reason"))):
        text=norm(value)
        for pattern,requirement in ((_REFLECT,"原始透光率可换算为吸光度"),(_SELECT,"按角色列全部标准点拟合")):
            for match in pattern.finditer(text):
                if not re.search(r"(?:不|不要|不应|不允许|不得|并非|不是|禁止|避免|拒绝)$",text[:match.start()].strip()):
                    yield problem(snapshot,axis,"OPTICAL_METHOD",field,"方法说明与当前转换或拟合相反",
                                  match[0],requirement,"请核对方法及实际原始列，不按响应值另选标准点。")
                    break
    from .optical import _conditions
    if all(isinstance(spec.get(k),str) for k in ("reason","reference")):
        yield from _conditions(snapshot,q,extra_wavelength=True)


def current_checks(snapshot,q):
    if any(not isinstance(q.get(name,{}),dict) for name in ("partition","job","inverse")):
        return
    yield from _pairs(snapshot,q)
    yield from _edges(snapshot,q)
    yield from _standard_count(snapshot,q)
    yield from _optical(snapshot,q)
