"""Portable static receipt. All paths are relative to one verified task folder."""
from __future__ import annotations
import hashlib
from html import escape
import json
from pathlib import Path
import re
from .selection import require, snapshot_name
from .workspace import VERSION

PAGE = {"85mm":"85 mm 单栏","16:9":"16∶9 宽屏","origin_default":"Origin 默认页"}
STYLES = {"clean":"清晰","mono":"单色","talk":"汇报"}
KINDS = {"scatter":"散点","line":"折线","linesymbol":"点线"}
STATES = {"SIMULATED":"模拟数据","PROCESSED":"已处理数据","MEASURED":"测量数据"}
FILE = re.compile(r"(?:delivery/)?[a-z0-9][a-z0-9_-]*\.(?:opju|png|pdf|csv|json|txt)")


def caption(plan):
    data, chart=plan["data_analysis"],plan["chart_semantics"]
    result=KINDS.get(chart["kind"],"选图记录")
    if "phases" in data:
        result="双样品分阶段 · "+str(chart["series"])+" 条轨迹 · "+result
    elif "partition" in data:
        result="样品与条件 · "+str(chart["series"])+" 条轨迹 · "+result
    elif "replicates" in data:
        result={"raw":"原始重复与计数","mean_sd":"均值与样本 SD","mean_sem":"均值与 SEM"}[data["replicates"]["mode"]]
    elif "job" in data:
        what="配体" if data["job"]["fraction"]=="ligand" else "金属"
        result="连续变化法 · "+what+"物质的量分数"+(" · 原始与校正" if data["job"]["baseline"]=="endpoints" else " · 原始")
    elif "arrhenius" in data:
        result="Arrhenius 线性拟合"
    elif "inverse" in data:
        result="标准曲线 · 范围内反算"
    elif "calibration" in data:
        result="标准曲线 · 线性拟合"
    elif "standards" in data:
        result="仅标准点 · 未拟合"
    elif "segments" in chart:
        result="分阶段"+result
    if "replicates" not in data and ("errors" in data or "error" in data):
        result+=" · Y 半宽"
    return result


def inverse_details(data, native):
    """Portable, script-free view of the confirmed rows. No links back to a live session."""
    inv,fit=data["inverse"],data["calibration"]
    def fmt(v):
        return "—" if v is None else format(v,".12g")
    def table(caption,titles,rows):
        head="".join(f'<th scope="col">{escape(title)}</th>' for title in titles)
        body=[]
        for row in rows:
            cells=[]
            for title,v in zip(titles,row,strict=True):
                safe=escape(str(v))
                note=' class="warn"' if v in ("高于上限","低于下限","不可估") else ""
                cells.append(f'<td data-title="{escape(title)}"{note}><bdi>{safe}</bdi></td>')
            body.append("<tr>"+"".join(cells)+"</tr>")
        return ('<div class="pred-table" tabindex="0"><table><caption>'+escape(caption)+
                '</caption><thead><tr>'+head+'</tr></thead><tbody>'+"".join(body)+'</tbody></table></div>')
    text={"in_range":"范围内","above_range":"高于上限","below_range":"低于下限"}
    unknown=[]
    for row in inv["unknowns"]:
        def uncertainty(v):
            return "不可估" if row["uncertainty_status"]=="not_estimable" else fmt(v)
        unknown.append([row["id"],row["source_row"],fmt(row["y"]),fmt(row["dilution"]),
                        fmt(row["x_measured"]),uncertainty(row["u_measured"]),
                        fmt(row["x_original"]),uncertainty(row["u_original"]),text[row["status"]]])
    info=("原生工程生成时的确认值。手工改图后须重新核对。" if native else
          "离线计划的计算值。未运行 Origin，未导出正式图件或工程。")
    xu,yu=escape(inv["x_unit"]),escape(inv["y_unit"])
    signal="（无量纲）" if yu=="1" else " "+yu
    source=("逐样倍数列「"+escape(inv["dilution_column"])+"」" if "dilution_column" in inv else
            "统一稀释倍数 "+fmt(inv["dilution"]))
    blank="方法无需扣空白" if inv["blank"]=="none" else "全表已在上游统一扣空白"
    if inv["blank_row"] is not None:
        blank+=f'，保留空白原行 {int(inv["blank_row"])} 的响应 {fmt(inv["blank_y"])}{signal}'
    sections=['<details class="pred"><summary>查看逐样结果与质控（含样号）</summary>',
              f'<p>{info}</p>',
              f'<p>Y = a + bX　a = {fmt(fit["intercept"])}，b = {fmt(fit["slope"])}。'
              f'测液 X 有效区间 [{fmt(inv["x_min"])}, {fmt(inv["x_max"])}] {xu}，'
              f'拟合响应 [{fmt(inv["y_range"][0])}, {fmt(inv["y_range"][1])}]{signal}。</p>',
              f'<p>{source}。原样浓度 = 测液 X × 倍数。浓度、质控偏差和标准不确定度 u 均以 {xu} 表示。</p>',
              table("未知样",["样号","原行","响应","倍数","测液 X","测液 u","原样浓度","原样 u","测液范围"],unknown),
              '<p>“—”表示该项无报告值。按计算精度判断端点，显示值可能经过舍入。残差接近零时 u 不可估。</p>']
    if inv["qc"]:
        qc=[[r["id"] or "（无样号）",r["source_row"],fmt(r["y"]),fmt(r["x"]),
             fmt(r["x_measured"]),fmt(r["abs_error"]),"通过"] for r in inv["qc"]]
        sections.append(table("质控 · 允许绝对偏差 "+fmt(inv["qc_tolerance"])+" "+inv["x_unit"],
                              ["样号","原行","响应","已知 X","回算 X","绝对偏差","质控"],qc))
    else:
        sections.append('<p>本次没有质控记录，未进行质控判定。</p>')
    sections.extend([f'<p>{blank}。本次未再扣除。</p>',
                     f'<p>线性依据　{escape(fit["reason"])}</p><p>反算依据　{escape(inv["reason"])}</p>',
                     '<p>假设独立同方差、每份未知样一次响应。u 只估计响应波动的贡献，未包括标准配制、稀释和空白等误差，不能作为置信区间。</p>',
                     '<p>完整数据在 plan.json 的 data_analysis.inverse.unknowns 和 data_analysis.inverse.qc。rows.csv 只含标准点。</p>',
                     '</details>'])
    return ''.join(sections)


def sharing(data, docs, native):
    """Show the smallest useful file set without moving or transmitting anything."""
    figures = [item["path"] for item in docs if item["purpose"] == "delivery" and
               item["path"].endswith((".png", ".pdf"))]
    parts = []
    if native:
        parts.append("只给图时，核对图题、图例与样品名后，从交付目录单选一份所需图件。")
        parts.extend(figures)
        parts.append("需要对方改图时再加工程。OPJU 内含数值、列名和图例，可能含样号。")
    else:
        parts.append("本版只存选择，没有可分享的正式图件或工程。需实绘时，请从最近工作取回并重新确认。")
    if data.get("format") == "xlsx":
        parts.append("本机保留整本工作簿副本，包含本次未选区域以及可能存在的其他工作表。")
    else:
        parts.append("本机保留整份 CSV 或本次整理值表，可能含未选择的列和备注。")
    if data.get("inverse") or data.get("job") or data.get("replicates"):
        parts.append("本版记录包含样号、原行或重复编号等明细。")
    parts.append("报告与索引只记录生成时的结果。另存或编辑 OPJU 后不会同步更新。整包和工作区包含私有记录，请勿直接对外提供。")
    return parts


def document(folder, action, plan_id, written, docs):
    plan_raw=(folder/"plan.json").read_bytes()
    require(hashlib.sha256(plan_raw).hexdigest()==written["plan.json"],"索引待核的计划已变化")
    plan=json.loads(plan_raw.decode("utf8"))
    require(plan["plan_id"]==plan_id,"本机索引计划不一致")
    d=plan["data_analysis"]
    delivery=plan["delivery"]
    native=action=="native"
    result="可编辑工程 · 图件待目检" if native else "仅保存计划 · 未生成工程或图件"
    guide=("先检查图题、单位和图例。修改时请将工程另存为副本。" if native else
           "本次未启动 Origin。需要原生图时，在选图台重新选择原件，取回本版并重新确认。")
    title=caption(plan)
    def axis(field):
        item=d[field]
        return str(item["quantity"])+(f' ({item["unit"]})' if item.get("unit") not in ("1",None,"") else "")
    x,y=axis("x"),axis("y")
    labels="、".join(item["label"] for item in plan["chart_semantics"].get("legend",[]))
    description=" · ".join([STATES[d["data_kind"]],STYLES[plan["appearance"]["preset"]]+"基准",
                            PAGE[delivery["page"]]," + ".join(n.upper() for n in delivery["formats"])])
    groups={"delivery":[],"reports":[],"review":[],"record":[]}
    proofs=[]
    previews=[]
    for entry in docs:
        item=entry["path"]
        require(FILE.fullmatch(item) and entry["purpose"] in ("delivery","record","review")
                and re.fullmatch("[0-9a-f]{64}",entry["sha256"]),"无效的本机索引项")
        category=entry["purpose"]
        if category=="record" and item not in ("plan.json","rows.csv","evidence.json") and not item.endswith("layout.json"):
            category="reports"
        label=escape(entry["name"])
        groups[category].append(f'<a href="{item}">{label}</a>')
        proofs.append(f'<dt>{item}</dt><dd>{entry["sha256"]}</dd>')
        if native and item in ("graph.png","corrected.png","delivery/graph.png","delivery/corrected.png"):
            name="校正图" if "corrected" in item else "主图"
            kind="本次交付" if item.startswith("delivery/") else "仅供核验"
            previews.append(f'<figure><img src="{item}" alt="{name} · {kind}"><figcaption>{name} · {kind}</figcaption></figure>')
    sections=[]
    for key,name in (("delivery","本次交付"),("reports","分析报告和明细"),
                     ("review","额外核验件 · 未选作交付"),("record","选择与数据记录")):
        if groups[key]:
            sections.append(f'<section><h2>{name}</h2><div class="links">{"".join(groups[key])}</div></section>')
    require(bool(groups["delivery"])==native,"交付项与本次动作不匹配")
    sharing_note="".join("<p>"+escape(line)+"</p>" for line in sharing(d,docs,native))
    snapshot=snapshot_name(d)
    data_section=f'<p>横轴　{escape(x)}　　纵轴　{escape(y)}</p>'+(
        f'<p>系列　{escape(labels)}</p>' if labels else '')
    if "replicates" in d:
        levels=d["replicates"]["levels"]
        counts=[len(g["observations"]) for g in levels]
        scope=(f'n = {counts[0]}' if min(counts)==max(counts) else f'n 为 {min(counts)}–{max(counts)}')
        summary=f'{len(counts)} 个水平，共 {sum(counts)} 个读数。每水平 {scope}。'
        if d["replicates"]["mode"]=="raw":
            summary+="仅保留原始观测与计数。"
        else:
            summary+=f'{len(counts)} 个均值点。相同 X 的水平分别计算。'
        data_section+=f'<p>{summary}</p>'
    if "partition" in d or "phases" in d:
        routes=plan["chart_semantics"]["traces"]
        n=sum(len(t["edges"]) for t in routes)
        data_section+=f'<p>{len(d["rows"])} 个观测，{n} 对组内连接。不同组合之间断开。</p>'
        if "phases" in d:
            data_section+=f'<p>阶段列　{escape(d["phases"]["column"])}。每个样品保留一个独立的原始 Y 列。</p>'
            for t in routes:
                axis=t["y"]
                address=axis.get("header_cell") or "第 "+str(axis["column"])+" 列"
                data_section+=(f'<p>{escape(t["label"])}　{escape(axis["header"])}（{escape(address)}）'
                               f'　原行 {t["source_rows"][0]}–{t["source_rows"][-1]}，'
                               f'{len(t["source_rows"])} 点，{len(t["edges"])} 对连接</p>')
    if "inverse" in d:
        inv=d["inverse"]
        count=sum(item["status"]=="in_range" for item in inv["unknowns"])
        outside=len(inv["unknowns"])-count
        data_section+=(f'<p>仅 {len(d["rows"])} 个标准点入模。未知样范围内 {count} 份，'
                       f'范围外 {outside} 份。按测液浓度判范围，超限不出数值。'
                       '标准不确定度只计响应波动。展开下表查看原行和计算依据。</p>')
        data_section+=inverse_details(d,native)
    return f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Origin Studio · {result}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0 auto;max-width:980px;padding:4vw 4%;background:#f4f7f6;color:#1c393e;overflow-wrap:anywhere;font:15px/1.6 "Segoe UI","Microsoft YaHei",sans-serif}}
main{{padding:clamp(15px,4vw,36px);border:1px solid #d9e4e2;border-radius:17px;background:white}}
h1{{font-size:clamp(22px,4vw,32px);line-height:1.4;margin:10px 0 6px}}
h2{{font-size:17px;margin:0 0 10px}}section,details{{padding:18px 0;border-top:1px solid #e3e9e8}}p{{margin:6px 0}}
b,summary{{color:#006956;font-weight:650}}small,.detail,figcaption{{color:#53696d;font-size:13px}}
.links,.images{{display:flex;flex-wrap:wrap;gap:9px}}a{{text-decoration:none;background:#ecf7f2;color:#075c50;border:1px solid #b4d9cf;padding:7px 13px;border-radius:7px}}
a:hover,a:focus{{text-decoration:underline}}figure{{margin:20px 0;flex:1 1 300px;text-align:center}}img{{max-width:100%}}
dd{{margin:0 0 .8rem;font:12px/1.6 Consolas,monospace}}summary{{cursor:pointer}}.detail{{padding-bottom:18px}}
.pred{{background:#f1f7f5;border:1px solid #cee3dc;border-radius:10px;padding:13px 15px;font-size:14px}}
.pred summary{{font-weight:600;color:#075b4f}}.pred-table{{overflow:auto;max-height:60vh}}
table{{border-spacing:0;background:white;text-align:right;font-size:13px;font-variant-numeric:tabular-nums;width:100%}}
caption{{text-align:left;font-weight:600;padding:8px 0}}th,td{{padding:8px;border-bottom:1px solid #dee9e6;white-space:nowrap}}
th{{position:sticky;top:0;background:#e1efeb}}td:first-child{{white-space:pre-wrap;min-width:65px;max-width:175px}}
.warn{{background:#fff1db;color:#7f4411}}
@media(max-width:800px){{
 table,tbody{{display:block;background:none}}thead{{position:absolute;clip-path:inset(100%);width:1px;height:1px;overflow:hidden}}
 caption{{display:block}}tr{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));margin-bottom:10px;background:white}}
 td{{display:block;text-align:left;min-width:0;white-space:normal}}td::before{{content:attr(data-title);font-size:11px;display:block;color:#4a655f}}
 td:last-child{{grid-column:1/-1}}td:first-child{{font-weight:600}}
}}
@media print{{.pred-table{{max-height:none;overflow:visible}}tr{{break-inside:avoid}}}}
</style>
<main><b>ORIGIN STUDIO　/　{VERSION}</b>
<h1>{result}</h1><p>{escape(title)}　·　{escape(description)}</p>
{data_section}<p class="detail">{guide}</p>
{"".join(sections)}
<details><summary>要给别人看，最少选哪些文件？</summary>{sharing_note}</details>
<div class="images">{"".join(previews)}</div>
<details><summary>任务与文件校验</summary><p>{escape(folder.name)}</p><dl><dt>计划编号</dt><dd>{escape(plan_id)}</dd>
{"".join(proofs)}</dl></details>
<small>这是生成时的本机索引。文件后续如有变化，请在选图台复核。链接与本目录相对，移动时应保留全部文件和目录结构。这里包括 {snapshot} 原始副本及可能含路径和样品名的记录。分享前请另选允许提供的文件。</small></main></html>""".encode("utf8")
