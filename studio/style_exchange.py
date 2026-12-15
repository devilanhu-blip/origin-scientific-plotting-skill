"""Portable paint attributes, with a separate, optional output preference."""
from copy import deepcopy
from pathlib import Path

from . import preferences
from .selection import ChoiceError, require
from .style_presets import (COMPATIBILITY, MAX_BYTES, SCHEMA as LOCAL_SCHEMA, StyleLibrary,
                            display_name, encoded, redirected, sha, validate_file)

SCHEMA="studio.style-exchange/1"
PAINT = {"preset","slots",*COMPATIBILITY}


def _root(runs):
    path=Path(runs).absolute()
    require(not any(redirected(p) for p in (path,*path.parents)),"所选目录被重定向，未读取或写入")
    return path


def _body(item):
    fields=PAINT | ({"fit_line"} if item["has_fit"] else set())
    body=deepcopy({k:item[k] for k in fields})
    # JSON.stringify emits 5 for 5.0. Keep whole sizes and widths integral on
    # the wire so browser serialization preserves the same canonical digest.
    for pen in [*body["slots"],body.get("fit_line",{})]:
        for field in ("symbol_size","line_width"):
            n=pen.get(field)
            if type(n) is float and n.is_integer():
                pen[field]=int(n)
    return body


def _local_pens(item):
    """Local immutable style editions use canonical floats for pen measurements."""
    body=deepcopy(item)
    require(type(body["slots"]) is list and 1<=len(body["slots"])<=6,"画笔数组无效")
    for pen in [*body["slots"],body.get("fit_line",{})]:
        require(type(pen) is dict,"画笔需要属性对象")
        for field in ("symbol_size","line_width"):
            if type(pen.get(field)) is int:
                pen[field]=float(pen[field])
    return body


def _check_option(value):
    require(type(value) is bool,"请明确是否同时传递成品偏好")


def inspect_style(payload):
    """Only a closed, bounded JSON vocabulary may leave or enter the library."""
    try:
        require(type(payload) is dict and len(encoded(payload))<=MAX_BYTES,"样式交换文件无效或超过大小限制")
        value=deepcopy(payload)
        expected=value.pop("content_sha256",None)
        require(value.get("schema")==SCHEMA and expected==sha(encoded(value)),"样式交换摘要或版本不一致")
        value.pop("schema")
        if "finish" in value:
            finish=value.pop("finish")
            require(type(finish) is dict and set(finish)=={"page","formats"},"成品偏好只能指定图页和文件格式")
            preferences._clean(finish["page"],finish["formats"])
        require(set(value)==PAINT | ({"fit_line"} if value.get("has_fit") is True else set()),
                "仅允许交换生效的画笔和兼容条件")
        # Reuse the same shape, field, collision and numeric checks as local editions.
        label="exchange"
        identifier=sha(label.encode())
        validate_file(dict(_local_pens(value),schema=LOCAL_SCHEMA,name=label,id=identifier,version=1),identifier,1)
        return deepcopy(payload)
    except ChoiceError:
        raise
    except (OSError,ValueError,KeyError,TypeError,OverflowError,RecursionError) as exc:
        raise ChoiceError("样式交换文件无效，请检查字段、画笔和成品偏好") from exc


def export_style(runs,ref,*,include_finish=False):
    _check_option(include_finish)
    try:
        root=_root(runs)
        entry=StyleLibrary(root).read(ref)
        payload=dict(schema=SCHEMA,**_body(entry))
        if include_finish:
            finish=preferences.read(root,ref)
            require(finish is not None,"未找到该版的成品偏好，可明确选择仅导出画笔")
            payload["finish"]=finish
        payload["content_sha256"]=sha(encoded(payload))
        return inspect_style(payload)
    except ChoiceError:
        raise
    except (OSError,ValueError,KeyError,TypeError,RecursionError,OverflowError) as exc:
        raise ChoiceError("无法核对指定的实验室预设，未导出") from exc


def import_style(runs,payload,name,*,include_finish=False):
    """User supplies a local display name. No path or source identities are imported."""
    _check_option(include_finish)
    item=_local_pens(inspect_style(payload))
    require(not include_finish or "finish" in item,"此文件未附成品偏好，请选择仅导入画笔")
    try:
        root=_root(runs)
        label=display_name(name)
        if include_finish:
            pref=root/"preferences"
            require(not redirected(pref) and (not pref.exists() or pref.is_dir()),"成品偏好目录异常")
        style=dict(preset=item["preset"],series=item["slots"])
        if item["has_fit"]:
            style["fit_line"]=item["fit_line"]
        if item["has_error"]:
            style["error_color"]=item["slots"][0]["color"]
        # StyleLibrary.save consumes visual properties only, never any prior request.
        visual=dict(appearance=style,chart_semantics=dict(kind=item["kind"],series=item["count"]))
        result=StyleLibrary(root).save(visual,label)
    except ChoiceError:
        raise
    except (OSError,ValueError,KeyError,TypeError,OverflowError,RecursionError) as exc:
        raise ChoiceError("无法追加本机预设，请核对新名称和目标目录") from exc
    if include_finish:
        try:
            result["finish"]=preferences.remember(root,result["ref"],item["finish"])
        except (OSError,ValueError,TypeError) as exc:
            raise ChoiceError("已追加画笔版本，成品偏好写入失败，请检查本机偏好目录") from exc
    return result
