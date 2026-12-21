"""Named, append-only local drafts. No file paths, working copies or execution permissions."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from copy import deepcopy
from datetime import datetime, timezone

from .calibration import ROLE_ACK
from .choices import purpose_defaults
from .drafts import draft
from .selection import ChoiceError, KEYS, Studio, file_hash, redirected, require
from .style_presets import StyleLibrary
from .source import is_managed_csv
from .workspace import root_path

SCHEMA = "studio.local-draft/1"
IDENTIFIER = re.compile(r"DRAFT_\d{8}_\d{12}_[a-f0-9]{12}_[a-f0-9]{24}")
LIMIT = 65536
FIELDS = {"schema", "key", "saved", "note", "source", "choice", "missing"}
SOURCE = ("sha256", "name", "format", "sheet", "cell_range", "range_sha256")


def _serialize(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf8")


def _directory(runs):
    base = root_path(runs)
    path = base / "drafts"
    require(not redirected(path) and path.resolve().parent == base and (not path.exists() or path.is_dir()),
            "草稿目录无效，请核对当前工作区。")
    return path


def _choice(choice):
    require(type(choice) is dict and not set(choice) - KEYS - {"purpose"} and not set(choice).intersection(ROLE_ACK),
            "草稿只接受当前绘图选项，不包含路径、角色确认或执行许可。")
    require(len(_serialize(choice)) < LIMIT, "草稿内容过长。")
    def checked(value):
        if isinstance(value, dict):
            require(all(type(k) is str and k not in ("token", "action", "session", "plan_id", "target",
                    "native", "source_ref", "folder", "browser_sha256", "path", "request", "proposal")
                    for k in value), "草稿不能携带路径、许可或执行请求。")
            for item in value.values():
                checked(item)
        elif isinstance(value, list):
            for item in value:
                checked(item)
        elif isinstance(value, str):
            require("\x00" not in value, "草稿内不能含有空字符。")
    checked(choice)


def _note(note):
    require(type(note) is str and len(note) <= 60 and not re.search(r"[\x00-\x1f\x7f]", note),
            "请使用不超过 60 个字的单行草稿备注。")
    return note.strip()


def _read(runs, draft_id):
    require(type(draft_id) is str and IDENTIFIER.fullmatch(draft_id), "无效的草稿编号。")
    folder = _directory(runs)
    path = folder / (draft_id + ".json")
    require(not redirected(path) and path.is_file() and path.resolve(strict=True).parent == folder,
            "本机草稿缺失或位置发生变化。")
    with path.open("rb") as f:
        raw = f.read(LIMIT + 1)
    require(len(raw) <= LIMIT and hashlib.sha256(raw).hexdigest()[:24] == draft_id.rsplit("_", 1)[1],
            "草稿内容已改变。请保留原文件并另选有效草稿。")
    data = json.loads(raw.decode("utf8"))
    require(type(data) is dict and data.keys() == FIELDS and data["schema"] == SCHEMA
            and data["key"] == draft_id.rsplit("_", 1)[0] and _serialize(data) == raw, "草稿记录不完整。")
    src = data["source"]
    require(type(src) is dict and set(src) <= set(SOURCE) | {"original_sha256"}
            and all(type(s) is str for s in src.values())
            and src.get("format") in ("csv", "xlsx") and src.get("name")
            and re.fullmatch("[a-f0-9]{64}", src.get("sha256", "")), "草稿缺少可核对的来源。")
    require(type(data["saved"]) is str and isinstance(data["missing"], list)
            and all(type(s) is str for s in data["missing"]), "草稿的时间或待办信息无效。")
    datetime.fromisoformat(data["saved"])
    _note(data["note"])
    _choice(data["choice"])
    return data


def _safe_shape(q,missing):
    """Display only bounded counts and known values, never names taken from the source."""
    require(all(isinstance(q.get(k,{}),dict) for k in ("partition","phases","replicates","job")),
            "草稿结构无效。")
    y=q.get("y")
    series=len(y) if isinstance(y,list) else (1 if y else None)
    if "partition" in q:
        series=len(q["partition"].get("groups",[])) or None
    elif "phases" in q:
        series=2*len(q["phases"].get("values",[])) or None
    elif "job" in q:
        series=2
    elif "replicates" in q:
        series=1
    elif q.get("group_values") or q.get("segments"):
        series=len(q.get("group_values") or q["segments"])
    mode="none"
    if q.get("replicates",{}).get("mode") in ("mean_sd","mean_sem"):
        mode="stat"
    elif "error_columns" in q:
        mode="dual"
    elif any(k.startswith("error_") for k in q):
        mode="single"
    require(isinstance(q.get("requirements",{}),dict),"草稿要求无效。")
    if (any(k.startswith("error_") for k in missing) or
            (q.get("requirements",{}).get("errors") in ("dual","single","stat") and mode=="none")):
        mode="pending"
    formats=q.get("formats",["png","pdf"])
    kind=q.get("kind","scatter")
    require(kind in ("scatter","line","linesymbol") and isinstance(formats,list)
            and formats and all(f in ("pdf","png") for f in formats)
            and q.get("page","origin_default") in ("origin_default","85mm","16:9")
            and q.get("preset","clean") in ("clean","mono","talk"),"草稿显示选项无效。")
    return dict(kind=kind,series=series,has_error=mode in ("single","dual","stat"),
                error_mode=mode,formats=[f for f in ("png","pdf") if f in formats],purpose=q.get("purpose"))


def _summary(runs,draft_id,data,*,details=False):
    q=dict(data["choice"])
    if "style_ref" in q:
        style=StyleLibrary(runs).read(q["style_ref"])
        require(q.get("preset",style["preset"])==style["preset"],"已选基准与固定预设不一致。")
        q["preset"]=style["preset"]
    if "purpose" in q:
        q={**purpose_defaults(q["purpose"]),**q}
    result = dict(draft_id=draft_id, saved=data["saved"], status="draft",
                  pending=len(data["missing"]), format=data["source"]["format"],
                  page=q.get("page", "origin_default"), preset=q.get("preset", "clean"),
                  method=next((text for key, text in (("inverse", "校准反算"), ("job", "连续变化法"),
                      ("phases", "双列分阶段"), ("partition", "样品分组"), ("replicates", "重复测量"),
                      ("segments", "分段"), ("standards_only", "标准点"), ("fit", "拟合"),
                      ("group_by", "分组")) if key in q), "坐标与图形"))
    result.update(_safe_shape(q,data["missing"]))
    if q.get("fit")=="arrhenius":
        result["method"]="一级反应 · Arrhenius"
    if "optical" in q:
        result["method"]="透光率换算 · "+result["method"]
    if "partition" in q and q["partition"].get("cycle_column"):
        result["method"]="样品分圈"
    if details:
        result.update(note=data["note"], source=data["source"], missing=data["missing"],
                      x=q.get("x"), y=q.get("y"), has_style="style_ref" in q)
    return result


def detail(runs, draft_id):
    try:
        return _summary(runs,draft_id,_read(runs,draft_id),details=True)
    except ChoiceError:
        raise
    except (OSError, TypeError, ValueError, RecursionError, OverflowError) as exc:
        raise ChoiceError("草稿不完整或已移动。请核对工作区。") from exc


def recent(runs, *, offset=0, limit=6):
    require(type(offset) is int and 0 <= offset <= 1000000 and type(limit) is int and 1 <= limit <= 20,
            "草稿页码无效。")
    folder = _directory(runs)
    names = sorted((f.stem for f in folder.iterdir() if f.suffix == ".json" and IDENTIFIER.fullmatch(f.stem)),
                   reverse=True) if folder.is_dir() else []
    items = []
    for name in names[offset:offset + limit]:
        try:
            items.append(_summary(runs,name,_read(runs,name)))
        except (OSError, ChoiceError, TypeError, ValueError, RecursionError, OverflowError):
            items.append(dict(status="invalid", draft_id=name))
    return dict(entries=items, offset=offset, more=len(names) > offset + limit)


def _source(s):
    info = {k: v for k in SOURCE if (v := s.source.get(k)) is not None}
    info.setdefault("format", "csv")
    if is_managed_csv(s.path):
        from .import_table import verify_managed
        from .source import CSV_LIMIT
        with s.path.open("rb") as f:
            managed = verify_managed(s.path, f.read(CSV_LIMIT + 1))
        info["original_sha256"] = managed["files"]["original.bin"]
    return info


def _fresh(studio, session, browser_sha256, stored=None):
    require(studio.source and studio.session_id == session and studio.path,
            "请先选择原表，或在换表后重新打开草稿。")
    active = _source(studio)
    require(browser_sha256 == (active["sha256"] if studio.browser_import else None),
            "浏览器原表已发生变化，请重新选择。")
    src = stored if stored is not None else active
    require(all(src.get(k) == active.get(k) for k in ("sha256", "format", "original_sha256")),
            "来源值已变或整理依据不同。请重新选择与草稿同内容的原表，不能把方法带到另一份数据。")
    if active.get("cell_range"):
        require(all(src.get(k) == active.get(k) for k in ("sheet", "cell_range", "range_sha256")),
                "当前选区与草稿不同，请选择原工作表和原范围。")
    fresh = Studio(runs=studio.runs)
    fresh.load(studio.path, browser_import=studio.browser_import)
    if src.get("cell_range"):
        fresh.select_range(fresh.session_id, src["sheet"], src["cell_range"])
    actual = _source(fresh)
    require({k:v for k,v in src.items() if k != "name"} == {k:v for k,v in actual.items() if k != "name"},
            "整份文件或选区已变。请重新核对原件。")
    return fresh


def save(studio, session, choice, *, note="", browser_sha256=None):
    """Store valid, potentially incomplete draft inputs only. Never persist the compiled seed."""
    studio.cancel()
    try:
        _choice(choice)
        studio.check_draft_intent(choice)
        note = _note(note)
        fresh = _fresh(studio, session, browser_sha256)
        require(fresh.source.get("format") != "xlsx" or fresh.source.get("cell_range"),
                "请先选定工作表和区域，草稿才能记住对应的原格。")
        seed = draft(fresh, choice)
        source = _source(fresh)
        now = datetime.now(timezone.utc)
        key = now.strftime("DRAFT_%Y%m%d_%H%M%S%f_") + secrets.token_hex(6)
        data = dict(schema=SCHEMA, key=key, saved=now.astimezone().isoformat(), note=note,
                    choice=choice, source=source, missing=seed["missing"])
        raw = _serialize(data)
        require(len(raw) <= LIMIT, "草稿过大，请减少备注或不必要的文字。")
        draft_id = key + "_" + hashlib.sha256(raw).hexdigest()[:24]
        folder = _directory(studio.runs)
        folder.mkdir(exist_ok=True, parents=True)
        require(_directory(studio.runs) == folder and file_hash(fresh.path) == source["sha256"],
                "工作区或来源已变化，未保存草稿。")
        with (folder / (draft_id + ".json")).open("xb") as f:
            require(f.write(raw) == len(raw), "草稿没有写入完整。")
        return _summary(studio.runs,draft_id,_read(studio.runs,draft_id),details=True)
    except ChoiceError:
        raise
    except (OSError, TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise ChoiceError("未保存草稿。请核对选项、原件及工作区写入权限。") from exc


def restore(studio, runs, draft_id, *, session, browser_sha256=None):
    studio.cancel()
    studio.proposal = None
    studio._look = None
    try:
        data = _read(runs, draft_id)
        fresh = _fresh(studio, session, browser_sha256, data["source"])
        seed = draft(fresh, data["choice"])
        require(_read(runs, draft_id) == data and file_hash(fresh.path) == data["source"]["sha256"],
                "草稿或来源已变化，请重新打开。")
        seed.update(local_draft=draft_id, draft_note=data["note"])
        studio.session_id, studio.source = fresh.session_id, fresh.source
        studio.proposal = (studio.session_id, deepcopy(seed))
        studio.bind_requirements(seed)
        studio.linked_record = None
        studio._confirmed = None
        return seed
    except ChoiceError:
        raise
    except (OSError, TypeError, ValueError, KeyError, RecursionError, OverflowError) as exc:
        raise ChoiceError("未取回草稿。请核对原件、工作区和固定样式。") from exc
