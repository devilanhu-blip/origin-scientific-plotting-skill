"""Reopen verified local publications as choices only. No browser or Origin imports."""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import math
import re
import struct

from .agent_entry import _unique_fields
from .artifacts import generated_names
from .calibration import ROLE_ACK
from .plan import digest
from .review import _seed
from .selection import (ChoiceError, compile_checked, native_issue, require,
                        snapshot_name, rows_digest)
from .style_presets import redirected

RUN = re.compile(r"(SIMULATED|MEASURED|PROCESSED)_[0-9]{8}_[0-9]{6}_[0-9a-f]{8}")
INVALID = (KeyError,TypeError,IndexError,ValueError,OSError,OverflowError,RecursionError)


def _hash(path):
    require(not redirected(path) and path.is_file(),"交付文件缺失或位置异常")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def _check_index(folder,marker):
    """Validate an optional, local result index as a file, never as executable content."""
    index=folder/"result.html"
    if "studio_version" not in marker and "index_sha256" not in marker:
        require(not redirected(index) and not index.exists(),"结果索引未登记，无法核对")
        return {}
    version=marker.get("studio_version")
    expected=marker.get("index_sha256")
    require(type(version) is str and re.fullmatch(r"v?\d+\.\d+\.\d+(?:-[a-zA-Z0-9]+(?:[.-][a-zA-Z0-9]+)*)?",version)
            and type(expected) is str and re.fullmatch("[0-9a-f]{64}",expected)
            and _hash(index)==expected,"结果索引、版本号或摘要无效")
    return {"result.html":expected}


def _read(file, expected=None):
    require(not redirected(file) and file.is_file(),"找不到完整的本机交付记录")
    raw = file.read_bytes()
    if expected is not None:
        require(hashlib.sha256(raw).hexdigest()==expected,"记录文件摘要已改变")
    body = json.loads(raw.decode("utf8"),object_pairs_hook=_unique_fields)
    require(isinstance(body,dict),"交付记录格式不正确")
    return body


def _positive(value):
    require(type(value) in (int,float) and math.isfinite(value) and value>0,
            "页面尺寸、分辨率及字号必须是有限正数")
    return value


def _verify_wide(folder,profile,generated,*,corrected=False):
    """Check the native export's own measurements, without loading a PDF engine."""
    prefix = "corrected-" if corrected else ""
    stem = "corrected" if corrected else "graph"
    layout = _read(folder/(prefix+"layout.json"),generated[prefix+"layout.json"])
    original = folder/(prefix+"origin-original.pdf")
    require(layout["profile"]==profile and "original" not in layout and "scale" not in layout
            and layout.get("engine","Origin native presentation page")=="Origin native presentation page"
            and not original.exists() and not redirected(original),"宽屏须使用原生图页与同一份直接导出的 PDF")
    final,png,page = layout["final"],layout["png"],layout["page"]
    require(final["sha256"]==generated[stem+".pdf"] and png["sha256"]==generated[stem+".png"],
            "宽屏量测与导出文件摘要不符")
    with (folder/(stem+".png")).open("rb") as stream:
        header = stream.read(33)
    size = profile["width_px"],profile["height_px"]
    require(len(header)==33 and header[:16]==b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
            and struct.unpack(">II",header[16:24])==size==(png["width"],png["height"]),
            "宽屏 PNG 不是核定像素尺寸")
    target = size[0]/size[1]
    pdf_ratio = _positive(final["width_mm"])/_positive(final["height_mm"])
    require(abs(pdf_ratio/target-1)<=profile["pdf_ratio_tolerance"]+1e-12
            and _positive(final["min_font_pt"])>=profile["min_font_pt"],
            "历史 PDF 的宽高比或最小字号不符合宽屏要求")
    if "text_margins_pt" in final:
        require(all(_positive(final["text_margins_pt"][side])>=1 for side in ("left","right","top","bottom")),
                "宽屏文字边距不符合要求")
    width = _positive(page["width"])/_positive(page["resx"])
    height = _positive(page["height"])/_positive(page["resy"])
    ratio = _positive(width)/_positive(height)
    require(abs(ratio/target-1)<=0.001+1e-12 and math.isclose(_positive(page["ratio"]),ratio),
            "原生图页的实际宽高比与宽屏记录不符")
    if "layer" in page:
        layer = page["layer"]
        left,top,w,h = (_positive(layer[k]) for k in ("left","top","width","height"))
        require(_positive(layer["unit"])==1 and left>=7 and top>=8 and w>=47.9 and h>=50
                and left+w<=98 and top+h<=87,"原生宽屏图层超出可用版心")


def _verify_narrow(folder,profile,generated,*,corrected=False):
    """Bind the current 85 mm measurements to their own original and final PDF."""
    prefix = "corrected-" if corrected else ""
    name = prefix+"layout.json"
    initial = prefix+"origin-original.pdf"
    output = "corrected.pdf" if corrected else "graph.pdf"
    try:
        require(not redirected(folder) and not redirected(folder.parent)
                and folder.resolve(strict=True).parent==folder.parent.resolve(strict=True),
                "单栏交付目录发生变化")
        require(profile==dict(width_mm=85,tolerance_mm=0.1,min_font_pt=7.0,purpose="tested single-column request"),
                "单栏计划规格无效")
        layout = _read(folder/name,generated[name])
        final = layout["final"]
        require(layout["profile"]==profile and isinstance(final,dict)
                and layout["original"]["sha256"]==generated[initial]==_hash(folder/initial)
                and final["sha256"]==generated[output]==_hash(folder/output),
                f"{name} 与单栏原件或导出文件摘要不符")
        require(abs(_positive(final["width_mm"])-profile["width_mm"])<=profile["tolerance_mm"],
                f"{name} 实测宽度不符合 85 mm 规格")
        require("min_font_pt" in final and _positive(final["min_font_pt"])>=profile["min_font_pt"],
                f"{name} 缺少有效的最小字号量测或实测低于 7 pt")
        if "text_margins_pt" in final:
            require(all(_positive(final["text_margins_pt"][k])>=1 for k in ("left","bottom","right","top")),
                    f"{name} 单栏文字边距不符合要求")
    except ChoiceError:
        raise
    except INVALID as exc:
        raise ChoiceError(f"{name} 单栏版式记录不完整或数值无效") from exc


def _verify_native(folder,plan,evidence,hashes,expected):
    delivery = plan["delivery"]
    files = delivery["files"]
    require(not native_issue(plan) and evidence["files"]==files
            and evidence["status"]=="NATIVE_VERIFIED_VISUAL_PENDING","原生记录不完整")
    delivered = folder/"delivery"
    require(not redirected(delivered) and sorted(p.name for p in delivered.iterdir())==sorted(files),
            "交付目录已改变")
    generated = {name:_hash(folder/name) for name in generated_names(plan)}
    if "optical" in plan["data_analysis"]:
        from .optical import REPORTS
        require(all(name in generated and name in delivery["attachments"] for name in REPORTS),
                "光学转换报告登记不完整。")
    require(evidence["generated_sha256"]==generated and evidence["project_sha256"]==generated["project.opju"]
            and evidence["sha256"]=={**generated,"rows.csv":hashes["rows.csv"]},"原生原件与生成记录不符")
    for name in files:
        rel = "delivery/"+name
        require(_hash(delivered/name)==hashes[rel]==generated[name],"已交付副本与生成原件不一致")
        expected.add(rel)
    for name in generated.keys()-set(files):
        require(hashes[name]==generated[name],"附属验收文件与发布记录不一致")
        expected.add(name)
    from .page_layout import verify_original
    second = plan["data_analysis"].get("job",{}).get("baseline")=="endpoints"
    frames = evidence.get("pdf_frames")
    if "pdf_frames" in evidence:
        require(type(frames) is dict and len(frames) == (2 if second else 1), "原页核验记录不完整。")
    for corrected in ((False,True) if second else (False,)):
        if delivery["page"] == "85mm":
            original = "corrected-origin-original.pdf" if corrected else "origin-original.pdf"
        else:
            original = "corrected.pdf" if corrected else "graph.pdf"
        # Older receipts do not have native corner readings. In all cases
        # verify the actual PDF, including any unselected verification page.
        page = None if frames is None else frames[original]["native"]
        checked = verify_original(folder/original, generated[original], page)
        if frames is not None:
            require(page is not None and checked == frames[original], "PDF 与图页核验记录不一致。")
        if delivery["page"]=="16:9":
            _verify_wide(folder,delivery["layout"],generated,corrected=corrected)
        elif delivery["page"]=="85mm":
            _verify_narrow(folder,delivery["layout"],generated,corrected=corrected)


def _verified(studio,run_id):
    require(studio.source and type(run_id) is str and RUN.fullmatch(run_id),"请重选原件及有效版本")
    folder = studio.runs/run_id
    require(not redirected(studio.runs) and not redirected(folder)
            and folder.resolve(strict=True).parent==studio.runs.resolve(strict=True),"版本目录异常")
    record_hash = _hash(folder/"published.json")
    marker = _read(folder/"published.json",record_hash)
    index_files = _check_index(folder,marker)
    action = marker["action"]
    require(marker["schema"]=="studio.published/1" and marker["status"]=="done"
            and action in ("plan","native"),"仅接受成功发布的版本")
    hashes = marker["sha256"]
    require(isinstance(hashes,dict) and all(isinstance(v,str) and re.fullmatch("[0-9a-f]{64}",v)
            for v in hashes.values()),"发布清单摘要无效")
    receipt = _read(folder/"confirmation.json",hashes["confirmation.json"])
    datetime.fromisoformat(receipt["confirmed"])
    source = studio.source
    require(receipt["schema"]=="origin-studio/confirmation-1" and receipt["run"]==run_id
            and receipt["target"]==str(folder.resolve()) and receipt["source_sha256"]==source["sha256"]
            and receipt["source_mode"]==("browser" if studio.browser_import else "path")
            and receipt["browser_sha256"]==(source["sha256"] if studio.browser_import else None)
            and receipt["action"]==action and receipt["native_authorized"] is (action=="native"),
            "原件、交付位置或确认方式与所选版本不一致")
    plan = _read(folder/"plan.json",hashes["plan.json"])
    data = plan["data_analysis"]
    require(data["source_ref"]==str(studio.path.resolve()) and data["sha256"]==source["sha256"]
            and run_id.startswith(data["data_kind"]+"_"),"请重新选择同一原始文件")
    if source.get("sheet"):
        require(all(source[k]==data[k] for k in ("sheet","cell_range","range_sha256")),
                "当前工作表或区域与历史版本不同，请重新选择原区")
    request = receipt["request"]
    if "job" in data:
        require(isinstance(request,dict) and isinstance(request.get("job"),dict)
                and request["job"].get("expected_recipe_sha256")==data["job"]["recipe_range_sha256"],
                "确认缺少配方选区绑定")
    require(type(request) is dict and request.get("expected_sha256")==source["sha256"]
            and request.get("expected_range_sha256")==data.get("range_sha256"),"确认缺少来源绑定")
    # Only the current selected source is ever opened. Serialized paths are comparisons.
    fresh = compile_checked(studio.path,request,runs=studio.runs)
    require(fresh==plan and digest(fresh)==digest(plan) and receipt["plan_sha256"]==hashes["plan.json"]
            and receipt["selected"]==plan["delivery"]["files"],"历史计划、外观预设版本或版式已变化")
    snap = snapshot_name(data)
    require(_hash(folder/snap)==hashes[snap]==source["sha256"],"原件快照不一致")
    require(rows_digest(fresh)==receipt["rows_sha256"]==hashes["rows.csv"]==_hash(folder/"rows.csv"),
            "原始行与历史选择不一致")
    evidence = _read(folder/"evidence.json",hashes["evidence.json"])
    require(marker["plan_id"]==plan["plan_id"]==receipt["plan_id"]==evidence["plan_id"]
            and marker["native_execution"]==evidence["native_execution"]==
                ("FINISHED" if action=="native" else "NOT_EXECUTED"),"历史交付状态与确认不符")
    expected = {snap,"confirmation.json","plan.json","rows.csv","evidence.json"}
    if action=="native":
        _verify_native(folder,plan,evidence,hashes,expected)
    else:
        require(evidence["status"]=="OFFLINE_ONLY","历史离线回执无效")
    require(set(hashes)==expected,"交付文件清单不完整或含未知项目")
    summary = dict(run_id=run_id,action=action,plan_id=plan["plan_id"],kind=plan["chart_semantics"]["kind"],
                   preset=plan["appearance"]["preset"],formats=plan["delivery"]["formats"],
                   page=plan["delivery"]["page"],sheet=data.get("sheet"),cell_range=data.get("cell_range"),
                   confirmed=receipt["confirmed"])
    from .history import description
    summary.update(description(plan,marker,run_id,folder=folder))
    # Parent metadata describes a completed publication, never a request or grant.
    provenance = dict(resumed_from=run_id, resumed_plan_id=plan["plan_id"],
                      resumed_record_sha256=record_hash, resumed_digests=plan["digests"])
    # Only include paths from the checked allowlist, plus independently verified
    # original exports that may not appear among the published links.
    checked = dict(hashes)
    checked.update(index_files)
    if action=="native":
        checked.update(evidence["generated_sha256"])
    checked["published.json"] = record_hash
    return summary,request,provenance,checked


def _recheck(studio,session,run_id,request,files):
    """Verify the original approved bytes again after rebuilding display choices."""
    folder = studio.runs/run_id
    require(studio.session_id==session and studio.current is None and studio.source
            and not redirected(studio.runs) and not redirected(folder)
            and folder.resolve(strict=True).parent==studio.runs.resolve(strict=True),
            "恢复期间会话或历史目录已变化")
    if "style_ref" in request:
        studio.read_style(request["style_ref"])
    if "result.html" not in files:
        _check_index(folder,{})
    if request.get("page")=="16:9":
        original = folder/"origin-original.pdf"
        require(not original.exists() and not redirected(original),"恢复期间出现额外的 PDF 原件")
        if "corrected.pdf" in files:
            extra = folder/"corrected-origin-original.pdf"
            require(not extra.exists() and not redirected(extra),"恢复期间校正图出现额外的 PDF 原件")
    delivered = [name.split("/",1)[1] for name in files if name.startswith("delivery/")]
    if delivered:
        directory = folder/"delivery"
        require(not redirected(directory) and sorted(p.name for p in directory.iterdir())==sorted(delivered),
                "恢复期间交付目录已变化")
    for name,expected in files.items():
        require(_hash(folder/name)==expected,f"恢复期间 {name} 已变化，请重新核对")
    require(_hash(studio.path)==studio.source["sha256"]==request["expected_sha256"],
            "恢复期间原件已变化，请重新选择")


def versions(studio):
    """Only summaries of runs that match the current local source are visible."""
    if not studio.source or redirected(studio.runs) or not studio.runs.is_dir():
        return []
    result = []
    for entry in studio.runs.iterdir():
        if RUN.fullmatch(entry.name):
            try:
                summary,_,_,_ = _verified(studio,entry.name)
                result.append(summary)
            except INVALID:
                continue
    return sorted(result,key=lambda v:v["confirmed"],reverse=True)


def resume(studio,run_id,*,browser_sha256=None):
    """Reapply verified options to a reselected original, discarding prior consent."""
    studio.cancel()
    studio.proposal = None
    try:
        require(studio.source and browser_sha256==(studio.source["sha256"] if studio.browser_import else None),
                "请重新选择当前原始文件并核对摘要")
        summary,request,provenance,files = _verified(studio,run_id)
        if summary["sheet"] and not studio.source.get("sheet"):
            studio.select_range(studio.session_id,summary["sheet"],summary["cell_range"])
        choice = {k:v for k,v in request.items() if k not in
                  (*ROLE_ACK,"sheet","cell_range","expected_sha256","expected_range_sha256")}
        session = studio.session_id
        seed = _seed(studio,choice)
        require(seed.get("pending_roles") or seed["plan_id"]==summary["plan_id"],"当前重编结果与历史计划不同")
        seed.update(provenance)
        proposal = (session,deepcopy(seed))
        _recheck(studio,session,run_id,request,files)
        studio.proposal = proposal
        studio.bind_requirements(seed)
        return seed
    except INVALID as exc:
        studio.cancel()
        studio.proposal = None
        if isinstance(exc,ChoiceError):
            raise
        raise ChoiceError("无法复核这一版，请检查原件、完整交付目录和风格预设") from exc
