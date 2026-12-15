"""Versioned, local-only visual properties, independent of any experimental table."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import tempfile
import unicodedata

from .source import SourceError

DEFAULT_RUNS = Path(__file__).resolve().parents[1] / "runs"
SCHEMA = "studio.style/1"
POINT = {"color", "symbol", "fill", "symbol_size"}
LINE = {"color", "line", "line_width"}
FIELDS = {"scatter": POINT, "line": LINE, "linesymbol": POINT | LINE}
COMPATIBILITY = ("kind", "count", "has_fit", "has_error")
DIGEST = re.compile(r"[0-9a-f]{64}")
ENUMS = {"symbol": ("circle", "square", "triangle"), "fill": ("solid", "open"),
         "line": ("solid", "dash", "dot")}
MAX_BYTES = 16_384


def check(ok, field, message):
    if not ok:
        raise SourceError("STYLE_INVALID", field, message)


def redirected(path):
    """Reject symbolic links and Windows reparse points, including junctions."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def property_value(key, value, field):
    if key == "color":
        check(isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value), field,
              "颜色需要完整的 #RRGGBB。")
        check(min(bytes.fromhex(value[1:])) < 232, field, "白底上无法辨认近白色，请选择较深的颜色。")
        return value.upper()
    if key in ENUMS:
        check(value in ENUMS[key], field, "支持的取值为 " + "、".join(ENUMS[key]) + "。")
        return value
    check(type(value) in (int, float) and 0 < value <= 20 and math.isfinite(value), field,
          "点径和线宽须为范围内的有限数字。")
    if key == "symbol_size":
        check(value >= 2 and float(value).is_integer(), field, "点径须为 2–20 的整数。")
    else:
        check(0.5 <= value <= 5 and float(2 * value).is_integer(), field, "线宽须在 0.5–5 之间，步长 0.5。")
    return float(value)


def checked_values(values, kind, field, *, complete=False, fit=False):
    check(isinstance(values, dict) and values, field, "每个目标需要明确的外观属性。")
    allowed = LINE if fit else FIELDS[kind]
    result = {}
    for key, value in values.items():
        where = f"{field}.{key}"
        check(key in allowed, where, "此图型或目标不支持该属性。误差棒颜色仅随父系列。")
        if fit and key == "line":
            check(value == "solid", where, "当前原生拟合线只支持实线。")
        result[key] = property_value(key, value, where)
    if complete:
        check(set(values) == allowed, field, "预设未完整记录适用的外观字段。")
        check(encoded(values) == encoded(result), field, "预设属性未采用规范格式。")
    return result


def capabilities(chart, style):
    return dict(kind=chart["kind"], count=chart["series"], has_fit="fit_line" in style,
                has_error="error_color" in style)


def check_distinct(slots, kind, field):
    """Compare only what the chart and its legend can actually render."""
    attributes = sorted(FIELDS[kind])
    seen = {}
    for index, slot in enumerate(slots, 1):
        signature = tuple(slot[key] for key in attributes)
        target = slot.get("id", str(index))
        if signature in seen:
            first = seen[signature]
            options = {"line": "颜色、线型或线宽", "scatter": "颜色、点形、填充或点径",
                       "linesymbol": "颜色、点形、填充、点径、线型或线宽"}
            raise SourceError("STYLE_COLLISION", field,
                              f"系列 {first} 和 {target} 的有效外观相同，请调整其中一条的{options[kind]}。")
        seen[signature] = target


def valid_order(order,count=None):
    """A one-based permutation of logical data slots, excluding error bars and fits."""
    return (type(order) is list and 1<=len(order)<=6
            and (count is None or len(order)==count)
            and all(type(n) is int for n in order)
            and sorted(order)==list(range(1,len(order)+1)))


def apply_style(style, chart, request, saved):
    """Work only on freshly compiled slots. Logical slots never include error plots."""
    if saved is None and "style_overrides" not in request and "style_order" not in request:
        return
    slots = style.get("series", [style])
    if saved is not None:
        for key, expected in capabilities(chart, style).items():
            check(saved[key] == expected, "style_ref." + key, "预设与当前图型、系列数、拟合或误差能力不兼容。")
        for slot, values in zip(slots, saved["slots"], strict=True):
            slot.update(values)
        if "fit_line" in saved:
            style["fit_line"].update(saved["fit_line"])
        style["style_ref"] = deepcopy(saved["ref"])
    if "style_order" in request:
        order=request["style_order"]
        check(valid_order(order,len(slots)),"style_order","请为每个数据系列指定一个不同的画笔位置，从 1 起完整排列。")
        # Only move pens. The IDs remain tied to the current scientific selection.
        brushes=[{k:s[k] for k in FIELDS["linesymbol"] if k in s} for s in slots]
        for slot,index in zip(slots,order,strict=True):
            slot.update(brushes[index-1])
        style["style_order"]=list(order)
    targets = {slot.get("id", "y1"): slot for slot in slots}
    if "fit_line" in style:
        targets["fit_line"] = style["fit_line"]
    if "style_overrides" in request:
        edits = request["style_overrides"]
        check(isinstance(edits, dict) and edits, "style_overrides", "请指定逻辑系列及所修改的属性。")
        applied = {}
        for target, values in edits.items():
            field = f"style_overrides.{target}"
            check(target in targets, field, "没有此逻辑系列，误差对象不能单独设置。")
            applied[target] = checked_values(values, chart["kind"], field, fit=target == "fit_line")
            targets[target].update(applied[target])
        style["style_overrides"] = applied
    check_distinct(slots, chart["kind"], "style_overrides" if "style_overrides" in request else "style_ref")
    for slot in slots:
        if "error_color" in slot:
            slot["error_color"] = slot["color"]
    if "series" in style:
        # The P1-compatible top-level fields describe the first logical series.
        fields=FIELDS["linesymbol"] if "style_order" in style else FIELDS[chart["kind"]]
        for key in fields.intersection(slots[0]):
            style[key] = slots[0][key]
        if "error_color" in style:
            style["error_color"] = slots[0]["color"]


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf8")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def display_name(name):
    check(isinstance(name, str), "name", "请提供预设显示名。")
    name = unicodedata.normalize("NFC", name).strip()
    check(0 < len(name) <= 60 and not any(unicodedata.category(c).startswith("C") for c in name),
          "name", "预设名需为 1–60 个可显示字符。")
    check(not re.search(r"[/\\:]", name) and name not in (".",".."), "name", "预设名不能是路径。")
    return name


def validate_file(body, identifier, version):
    required = {"schema", "name", "id", "version", "preset", "slots", *COMPATIBILITY}
    if body.get("has_fit") is True:
        required.add("fit_line")
    check(set(body) == required and body["schema"] == SCHEMA, "style_ref", "预设格式或字段不匹配。")
    name = display_name(body["name"])
    check(name == body["name"] and body["id"] == identifier == sha(name.encode("utf8"))
          and type(body["version"]) is int and body["version"] == version,
          "style_ref", "预设名称、身份或版本不一致。")
    check(body["preset"] in ("clean", "mono", "talk") and isinstance(body["kind"], str)
          and body["kind"] in FIELDS and type(body["count"]) is int and 1 <= body["count"] <= 6
          and (body["count"]<=3 or (body["kind"]!="line" and not body["has_error"]))
          and type(body["has_fit"]) is bool and type(body["has_error"]) is bool,
          "style_ref", "预设兼容信息无效。")
    check(not body["has_fit"] or (body["count"] == 1 and body["kind"] == "scatter" and not body["has_error"]),
          "style_ref", "拟合预设与系列能力不一致。")
    check(isinstance(body["slots"], list) and len(body["slots"]) == body["count"],
          "style_ref.slots", "预设系列数与属性数量不一致。")
    for index, values in enumerate(body["slots"]):
        checked_values(values, body["kind"], f"slots[{index}]", complete=True)
    check_distinct(body["slots"], body["kind"], "style_ref.slots")
    if body["has_fit"]:
        checked_values(body["fit_line"], "line", "fit_line", complete=True, fit=True)


def metadata(body, raw):
    ref = dict(id=body["id"], version=body["version"], sha256=sha(raw))
    return dict(ref=ref, **{k:body[k] for k in ("name", "preset", *COMPATIBILITY)})


class StyleLibrary:
    """Append complete immutable editions. Always resolve a pinned version."""
    def __init__(self, runs=None):
        self.runs = Path(runs) if runs is not None else DEFAULT_RUNS
        self.root = self.runs / "styles"

    def _folder(self, identifier):
        check(isinstance(identifier, str) and DIGEST.fullmatch(identifier), "style_ref.id", "预设 ID 无效。")
        folder = self.root / identifier
        for path in (self.runs, self.root, folder):
            check(not redirected(path) and (not path.exists() or path.is_dir()),
                  "style_ref", "预设目录不可用或被重定向。")
        return folder

    def _read(self, identifier, version, expected=None):
        folder = self._folder(identifier)
        check(type(version) is int and 1 <= version <= 99_999_999, "style_ref.version", "请输入确切的正整数版本。")
        path = folder / f"{version:08d}.json"
        check(not redirected(path) and path.is_file(), "style_ref.version", "指定的预设版本缺失或被重定向。")
        try:
            with path.open("rb") as stream:
                raw = stream.read(MAX_BYTES + 1)
        except OSError as exc:
            raise SourceError("STYLE_IO", "style_ref", "无法读取已指定的本机预设版本。") from exc
        check(len(raw) <= MAX_BYTES and (expected is None or sha(raw) == expected),
              "style_ref.sha256", "预设文件过大或与已选版本摘要不一致。")
        try:
            record = json.loads(raw.decode("utf8"))
            check(isinstance(record, dict) and encoded(record) == raw,
                  "style_ref", "预设文件格式不一致。")
            content_hash = record.pop("content_sha256", None)
            check(sha(encoded(record)) == content_hash, "style_ref.sha256", "预设内容已改变。")
            validate_file(record, identifier, version)
        except SourceError:
            raise
        except (ValueError, TypeError, RecursionError, OverflowError) as exc:
            raise SourceError("STYLE_INVALID", "style_ref", "预设文件内容无效。") from exc
        return record, raw

    def read(self, ref):
        check(isinstance(ref, dict) and set(ref) == {"id","version","sha256"},
              "style_ref", "请同时指定预设 ID、版本和文件摘要。")
        expected = ref["sha256"]
        check(isinstance(expected, str) and DIGEST.fullmatch(expected), "style_ref.sha256", "预设文件摘要无效。")
        record, raw = self._read(ref["id"], ref["version"], expected)
        # A later edition may not be replayed across a missing or corrupt predecessor.
        for version in range(1,ref["version"]):
            self._read(ref["id"],version)
        return {**metadata(record, raw), **{k:record[k] for k in ("slots","fit_line") if k in record}}

    def _editions(self, identifier):
        return list(self._verified_editions(identifier))

    def _verified_editions(self, identifier):
        folder = self._folder(identifier)
        for number,path in enumerate(sorted(folder.glob("*.json")),1):
            check(re.fullmatch(r"[0-9]{8}\.json",path.name), "style_ref.version", "预设文件名无效。")
            version = int(path.stem)
            check(version == number, "style_ref.version", "预设版本不连续，请核对本机文件。")
            record, raw = self._read(identifier, version)
            yield metadata(record, raw)

    def list(self):
        return self.scan()[0]

    def scan(self):
        """List verified prefixes, isolating each family's first broken edition."""
        check(not redirected(self.runs) and not redirected(self.root), "style_ref", "预设目录被重定向。")
        records, issues = [], []
        if not self.root.exists():
            return records, issues
        for folder in sorted(self.root.iterdir()):
            start=len(records)
            try:
                records.extend(self._verified_editions(folder.name))
            except (SourceError,OSError) as exc:
                detail = str(exc) if isinstance(exc,SourceError) else "文件不可读取"
                family = folder.name[:12] if DIGEST.fullmatch(folder.name) else "未识别目录"
                issues.append(dict(code="STYLE_UNAVAILABLE",location=f"styles/{family}",
                                   reason=f"预设 {family} 从第 {len(records)-start+1} 版起不可用。{detail}"))
        return records, issues

    def save(self, plan, name):
        name = display_name(name)
        identifier = sha(name.encode("utf8"))
        folder = self._folder(identifier)
        style = plan["appearance"]
        limits = capabilities(plan["chart_semantics"], style)
        fields = FIELDS[limits["kind"]]
        slots = [{key:slot[key] for key in fields} for slot in style.get("series", [style])]
        body = dict(schema=SCHEMA, name=name, id=identifier, preset=style["preset"], slots=slots, **limits)
        if limits["has_fit"]:
            body["fit_line"] = {key:style["fit_line"][key] for key in LINE}
        folder.mkdir(parents=True, exist_ok=True)
        version = len(self._editions(identifier))+1
        while True:
            body["version"] = version
            validate_file(body, identifier, version)
            raw = encoded({**body, "content_sha256":sha(encoded(body))})
            target = folder / f"{version:08d}.json"
            stream = tempfile.NamedTemporaryFile(dir=folder, delete=False)
            stage = Path(stream.name)
            try:
                with stream:
                    stream.write(raw)
                # Windows rename and POSIX hard-link both fail if the destination exists.
                if os.name == "nt":
                    os.rename(stage, target)
                else:
                    os.link(stage, target)
                return metadata(body, raw)
            except FileExistsError:
                self._read(identifier, version)
                version += 1
            finally:
                stage.unlink(missing_ok=True)
