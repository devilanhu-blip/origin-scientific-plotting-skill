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
    if "partition" in data:
        result="样品与条件 · "+str(chart["series"])+" 条轨迹 · "+result
    elif "replicates" in data:
        result={"raw":"原始重复与计数","mean_sd":"均值与样本 SD","mean_sem":"均值与 SEM"}[data["replicates"]["mode"]]
    elif "job" in data:
        what="配体" if data["job"]["fraction"]=="ligand" else "金属"
        result="连续变化法 · "+what+"物质的量分数"+(" · 原始与校正" if data["job"]["baseline"]=="endpoints" else " · 原始")
    elif "arrhenius" in data:
        result="Arrhenius 线性拟合"
    elif "calibration" in data:
        result="标准曲线 · 线性拟合"
    elif "standards" in data:
        result="仅标准点 · 未拟合"
    elif "segments" in chart:
        result="分阶段"+result
    if "replicates" not in data and ("errors" in data or "error" in data):
        result+=" · Y 半宽"
    return result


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
    if "partition" in d:
        routes=plan["chart_semantics"]["traces"]
        n=sum(len(t["edges"]) for t in routes)
        data_section+=f'<p>{len(d["rows"])} 个观测，{n} 对组内连接。不同组合之间断开。</p>'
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
</style>
<main><b>ORIGIN STUDIO　/　{VERSION}</b>
<h1>{result}</h1><p>{escape(title)}　·　{escape(description)}</p>
{data_section}<p class="detail">{guide}</p>
{"".join(sections)}
<div class="images">{"".join(previews)}</div>
<details><summary>任务与文件校验</summary><p>{escape(folder.name)}</p><dl><dt>计划编号</dt><dd>{escape(plan_id)}</dd>
{"".join(proofs)}</dl></details>
<small>这是生成时的本机索引。文件后续如有变化，请在选图台复核。链接与本目录相对，移动时应保留全部文件和目录结构。这里包括 {snapshot} 原始副本及可能含路径和样品名的记录。分享前请另选允许提供的文件。</small></main></html>""".encode("utf8")
