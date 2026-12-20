"""Read-only picker defaults and bounded source evidence, independent of execution."""
from copy import deepcopy
from decimal import Decimal, InvalidOperation
import re
import unicodedata

_PURPOSES = {
    "paper": dict(title="论文单栏",preset="mono",page="85mm",formats=["pdf"],
                  note="单色点线，PDF 总宽 85 mm。需核对实际排版与期刊要求。"),
    "talk": dict(title="组会汇报",preset="talk",page="16:9",formats=["png"],
                 note="放大点线并选宽屏图页，PNG 目标尺寸 2400 × 1350。"),
    "print": dict(title="黑白打印",preset="mono",page="origin_default",formats=["pdf"],
                  note="优先以点形或线型区分系列，使用原生默认图页。"),
    "daily": dict(title="日常查看",preset="clean",page="origin_default",formats=["png","pdf"],
                  note="清晰点线与默认图页，同时选择 PNG 和 PDF。"),
}


def _sample(key,title,desc,preset,borrow,requires,recheck,*,page=None,overrides=None):
    return dict(title=title,desc=desc,preset=preset,source="gallery/"+key,
                borrow=borrow,requires=requires,recheck=recheck,page=page,overrides=overrides or {})


_GALLERY = {
    "widths": _sample("widths","分段误差棒","分段点线与逐点绝对半宽","clean",
                      ["清晰基准和系列配色"],["分段须有连续原行区间","竖向误差须给定同单位 Y 半宽"],
                      ["阶段边界","连接依据","半宽列、来源和定义"]),
    "dual": _sample("dual","双样品误差棒","同一横轴下两个响应分别带半宽","clean",
                    ["清晰基准和系列配色"],["独立半宽需两个 Y 共用一个 X"],
                    ["样品和图例顺序","每组的 Y、半宽与端点"]),
    "calibration": _sample("calibration","标准曲线","原始标准点与线性拟合","clean",
                           ["清晰基准和点形"],["拟合需明确标准集合和方法"],
                           ["明确是否拟合","角色原文与标准行","测量条件"]),
    "energy": _sample("energy","Arrhenius","一级反应速率常数与温度倒数","clean",
                      ["清晰基准和配色"],["分析需同一反应的一级速率常数"],
                      ["温度、速率和单位","变换、温区与条件","方法依据"]),
    "jobraw": _sample("jobraw","原始 A","连续变化法的原始吸光度","clean",
                      ["清晰基准和两组配色"],["该实验需读数表与配方表"],
                      ["物种","组别和样号","配方、单位与横轴方向"]),
    "jobdelta": _sample("jobdelta","校正 ΔA","连续变化法的组内端点校正","clean",
                        ["清晰基准和两组配色"],["校正另需两端点、同波长与明确参比"],
                        ["两表与物种映射","横轴方向","校正依据和确认"]),
    "scatter": _sample("scatter","原序散点","观测顺序与重合点均保留","clean",
                       ["清晰基准和点形"],["有点的图型才能展示点形"],["坐标和量名","原行与单位"]),
    "mono": _sample("mono","黑白打印","单色基准，第二组可用空心三角","mono",
                    ["单色基准","有点时第二系列为空心三角","点线图第二系列可用虚线"],
                    ["须有第二组或第二段才应用第二套画笔","纯折线只借黑白线型"],
                    ["第二组实际身份","阶段和连接依据","文件格式"],
                    overrides=dict(second=dict(symbol="triangle",symbol_size=7,fill="open"),
                                   connected=dict(line="dash",line_width=2))),
    "talk": _sample("talk","汇报点形","三路共轴与汇报点线","talk",
                    ["汇报基准和点线"],["实际系列数取决于原表"],["系列、单位与图例","图页和格式"]),
    "slide": _sample("slide","16∶9 宽屏","独立宽屏图页与汇报点线","talk",
                     ["汇报基准","16∶9 图页建议"],["原生宽屏需版式依赖"],
                     ["各轴文字与图例","最终图件格式"],page="16:9"),
}


def catalog():
    """Return detached JSON data. A consumer can never mutate subsequent choices."""
    return deepcopy(dict(purposes=_PURPOSES,gallery=_GALLERY))


def purpose_defaults(name):
    if not isinstance(name,str) or name not in _PURPOSES:
        raise ValueError("用途可选 paper、talk、print 或 daily。")
    item=_PURPOSES[name]
    return {k:deepcopy(item[k]) for k in ("preset","page","formats")}


def quantity_title(value):
    raw=unicodedata.normalize("NFKC",value).strip()
    return re.sub(r"\([^()]*\)|\[[^\[\]]*\]","",raw).strip() or raw


DRIVER=re.compile(
    r"时间|时刻|温度|槽温|液温|浴温|浓度|波长|频率|^(?:x|t)$|"
    r"(?<![a-z])(?:time|temperature|temp|wavelength|frequency|concentration)(?![a-z])",re.I)
STAGE=re.compile(r"阶段|温程|行程|过程|进程|往返|扫向|方向|段别|分段|程别|stage|phase|direction",re.I)
GROUP=re.compile(r"^(?:样品|试样|样本|样品组|分组|样品名|样品名称|组别|组|样品代号|通道名|sample|sample.?group|group|specimen)$",re.I)
ROLE=re.compile(r"角色|样品类型|样品类别|样品属性|标样类别|标准[/、]质控|^类型$|^类别$|role|sample.?type",re.I)
CYCLE=re.compile(r"^(?:第几圈|圈号?|循环(?:数|号|编号)?|cycle(?:[ _-]?(?:no|id|number))?)$",re.I)
META=re.compile(
    r"^(?:(?:原始|原|源)?记录(?:起始)?行|原行|源行|原始行|原始数据行|"
    r"(?:source|original)[ _-]*(?:record[ _-]*)?(?:row|line)(?:[ _-]*(?:no\.?|number))?)"
    r"(?:\s*[·•_-]\s*SIMULATED)?$|"
    r"编号|序号|批号|批次|行号|记录号|记录代号|记录ID|索引|试样号|样号|样本号|样品号|仪器号|文件号|测点号|"
    r"试验号|实验号|通道号|流水号|序列号|条码|条形码|姓名|备注|说明|注释|样品名|"
    r"^(?:序|序列|号|记录|原记录行|原始记录行|源记录行|记录行|原行|批|代码|代号|标识|索引值|id|no\.?|row|record|index|number)$|"
    r"(?<![a-z])(?:record|row|entry|sample|run|test|batch|serial|measurement)[ _-]*(?:id|no\.?|key|index|number|code|#)(?![a-z])|"
    r"(?<![a-z])(?:id|index|no|number|code|batch|notes?|comments?)(?![a-z])",re.I)
ERROR=re.compile(
    r"半宽|误差|偏差|上下限|上端点|下端点|上界|下界|标准差|不确定度|置信区间|"
    r"(?<![a-z])(?:sd|sem|error|uncertainty|half[ _-]?width|upper bound|lower bound)(?![a-z])",re.I)


def column_kind(col):
    """Use original quantity names, never infer an axis from a unit alone."""
    name=quantity_title(col["quantity"])
    if CYCLE.search(name):
        return "cycle"
    if META.search(name):
        return "metadata"
    if ERROR.search(name):
        return "error"
    if GROUP.search(name):
        return "sample"
    if ROLE.search(name):
        return "role"
    if STAGE.search(name) and (col.get("segment_candidates") or name in {"行程","阶段","方向","温程","扫向"}):
        return "stage"
    if DRIVER.search(name):
        return "axis"
    return "other"


MAX_ROWS = 4096
MAX_CELLS = 32768
MAX_VALUES = 8
MAX_LINES = 8


def _number(raw):
    if not raw.strip() or len(raw)>160:
        return None
    try:
        number=Decimal(raw.strip())
        if number.is_finite() and abs(number.as_tuple().exponent)<=1000:
            return number
    except InvalidOperation:
        pass
    return None


def _coincident(columns,records,limit):
    """Report actual matches for a unique candidate X, without merging any points."""
    drivers=[c for c in columns if column_kind(c)=="axis"]
    if len(drivers)!=1:
        return []
    x=drivers[0]
    ys=[c for c in columns if column_kind(c)=="other" and c.get("unit_key")]
    if not ys or len(ys)>MAX_VALUES:
        return []
    inspected=min(limit,MAX_ROWS//len(ys))
    seen={}
    repeats=[]
    for i in range(inspected):
        line,cells=records[i]
        xval=_number(cells[x["column"]-1])
        if xval is None:
            continue
        for y in ys:
            yval=_number(cells[y["column"]-1])
            if yval is None:
                continue
            key=(xval,yval,y["unit_key"])
            point=seen.setdefault(key,[])
            if len(point)<MAX_LINES:
                point.append([line,y["column"]])
            if len(point)==2 and len(repeats)<MAX_VALUES:
                repeats.append(point)
    return [dict(role="overlap",column=x["column"],points=points,checked_rows=inspected,
                 truncated=inspected<len(records) or len(points)==MAX_LINES) for points in repeats]


def table_facts(columns,records):
    """Bound work independently of total table size. No derived field is a plan input."""
    if not columns or not records:
        return []
    limit=min(MAX_ROWS,MAX_CELLS//len(columns),len(records))
    facts=[]
    for col in columns:
        role=column_kind(col)
        if role not in ("sample","cycle","role","axis"):
            continue
        idx=col["column"]-1
        values={}
        prior=None
        interleaved=False
        omitted=False
        examples=[]
        for index in range(limit):
            line,cells=records[index]
            raw=cells[idx]
            if not raw.strip() or len(raw)>160:
                omitted=True
                continue
            value=raw
            if role=="axis":
                value=_number(raw)
                if value is None:
                    omitted=True
                    continue
            if value not in values:
                if role!="axis" and len(values)>=MAX_VALUES:
                    omitted=True
                    continue
                values[value]=dict(value=raw,source_rows=[],count=0)
            entry=values[value]
            if role in ("sample","cycle") and entry["count"] and prior!=value:
                interleaved=True
            prior=value
            if len(entry["source_rows"])<MAX_LINES:
                entry["source_rows"].append(line)
            entry["count"]+=1
            if role=="axis" and entry["count"]==2 and len(examples)<3:
                examples.append(entry)
        items=examples if role=="axis" else list(values.values())
        if not items:
            continue
        facts.append(dict(column=col["column"],role=role,items=items,interleaved=interleaved,
                          checked_rows=limit,truncated=omitted or limit<len(records)))
    facts.extend(_coincident(columns,records,limit))
    return facts
