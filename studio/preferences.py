"""Optional delivery preferences beside a pinned look. No input data or executable grants."""
import json
from pathlib import Path
from .plan import digest
from .selection import ChoiceError, require
from .style_presets import DIGEST, encoded, redirected

SCHEMA = "studio.finish/1"


def _entry(runs, ref):
    require(type(ref) is dict and type(ref.get("sha256")) is str and DIGEST.fullmatch(ref["sha256"]),
            "成品偏好缺少版本摘要")
    base = Path(runs)
    target = base / "preferences" / (ref["sha256"] + ".json")
    require(not any(redirected(p) for p in (base, target.parent, target)), "无法读取被重定向的偏好目录")
    return target


def _clean(page, formats):
    require(page in ("origin_default", "85mm", "16:9") and
            formats in (["pdf"], ["png"], ["png", "pdf"]) and
            (page != "85mm" or "pdf" in formats), "偏好中的图页或图件格式不可用")
    return dict(page=page, formats=formats.copy())


def remember(runs, ref, delivery):
    """Only the verified plan or an explicitly imported edition supplies settings."""
    value = _clean(delivery["page"], delivery["formats"])
    body = dict(schema=SCHEMA, ref=ref, **value)
    target = _entry(runs, ref)
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = encoded(dict(body, content_sha256=digest(body)))
    with target.open("xb") as out:
        require(out.write(raw) == len(raw), "偏好未完整写入")
    require(read(runs, ref) == value, "本机偏好核对未通过")
    return value


def read(runs, ref):
    path = _entry(runs, ref)
    if not path.exists():
        return None
    require(path.is_file(), "偏好文件不可用")
    with path.open("rb") as f:
        raw = f.read(4097)
    require(len(raw) <= 4096, "偏好文件过大")
    try:
        data = json.loads(raw.decode("utf8"))
        require(type(data) is dict, "偏好格式有误")
        clean = _clean(data.get("page"), data.get("formats"))
        body = dict(schema=SCHEMA, ref=ref, **clean)
        require(raw == encoded(dict(body, content_sha256=digest(body))), "偏好与外观版本不匹配")
        return clean
    except (ValueError, RecursionError) as exc:
        raise ChoiceError("无法验证页宽与文件偏好") from exc


def describe(runs, style):
    """A damaged delivery preference never hides a good pinned style."""
    try:
        options = read(runs, style["ref"])
    except (OSError, ChoiceError):
        return dict(style, finish_issue="图页和格式记录已隔离，仍可单独使用点线。")
    return dict(style, finish=options) if options else style
