"""Pass validated scientific choices to the local UI. Never start a worker from an input file."""
from copy import deepcopy
import json
from pathlib import Path

from .agent_entry import _unique_fields
from .calibration import ROLE_ACK
from .selection import ChoiceError, require, KEYS

MAX_REQUEST = 32768


def _reject(value):
    raise ValueError("Non-finite numeric literal")


def read_request(path, *, draft=False):
    path = Path(path)
    require(path.suffix.lower() == ".json", "预填方案需要 JSON 文件")
    try:
        with path.open("rb") as stream:
            content = stream.read(MAX_REQUEST + 1)
        if not content or len(content) > MAX_REQUEST:
            raise ValueError()
        request = json.loads(content.decode("utf-8-sig"), object_pairs_hook=_unique_fields, parse_constant=_reject)
        require(type(request) is dict, "请提供绘图请求对象")
        require(not set(request).intersection(ROLE_ACK), "预填文件不能代为确认近似角色。")
        names = {"expected_sha256", "expected_range_sha256", "sheet", "cell_range"}
        if draft is True:
            names.add("purpose")
        require(not set(request) - KEYS - names, "仅接受绘图选项，不接受路径、执行命令或已保存的回执")
        json.dumps(request, ensure_ascii=False, allow_nan=False).encode("utf8")
        return request
    except ChoiceError:
        raise
    except (ValueError, RecursionError, OSError, OverflowError) as exc:
        raise ChoiceError("无法读取预填方案，请核对 JSON 格式、重复字段及 32 KiB 上限") from exc


def prefill(studio, request):
    """Bind to the selected path and sheet. Expose only display fields to the current page."""
    request = deepcopy(request)
    studio.cancel()
    studio.proposal = None
    require(not set(request).intersection(ROLE_ACK), "预填方案不能代为确认近似角色。")
    source = studio.source
    require(source and not studio.browser_import, "请选择本机数据文件")
    require(request.pop("expected_sha256", source["sha256"]) == source["sha256"], "原表与预填方案的摘要不符")
    if "sheet" in request or "cell_range" in request:
        sheet = request.pop("sheet", None)
        area = request.pop("cell_range", None)
        require(not source.get("cell_range"), "工作表和区域请只在命令行或预填方案中指定一次")
        studio.select_range(studio.session_id, sheet, area)
        source = studio.source
    if "expected_range_sha256" in request:
        require(source.get("range_sha256") and request.pop("expected_range_sha256") == source["range_sha256"],
                "选区与预填方案的摘要不符")
    prepared = _seed(studio,request)
    studio.proposal = (studio.session_id,deepcopy(prepared))
    studio.bind_requirements(prepared)
    return prepared


def _seed(studio, request):
    """Only display a fresh preview of a validated local or resumed selection."""
    require(not set(request).intersection(ROLE_ACK), "预填方案不能代为确认近似角色。")
    try:
        offer = studio.preview(studio.session_id, request, _loading=True)
    except ChoiceError as exc:
        if len(exc.diagnostics) != 1 or exc.diagnostics[0]["code"] != "SIMILAR_ROLES":
            raise
        offer = exc.diagnostics[0]["pending_seed"]
    try:
        if not offer.get("requirement_check",{}).get("matched",True):
            from .requirements import diagnostics
            issues=diagnostics(offer["requirement_check"])
            raise ChoiceError(issues[0]["reason"],diagnostics=issues)
        ref = offer["style"].get("style_ref")
        preset_name = studio.read_style(ref)["name"] if ref else ""
        prepared = dict(
            data_kind=offer["data_kind"], x=offer["x"], y=offer["y"], ys=offer.get("ys"),
            kind=offer["kind"], connect=offer["connect"], connect_reason=offer["connect_reason"],
            segments=offer.get("segments", []), legend=offer.get("legend", []),
            error=offer.get("error"), style=offer["style"], preset_name=preset_name,
            delivery=offer["delivery"], plan_id=offer["plan_id"],
        )
        if "calibration" in offer:
            fit = offer["calibration"]
            prepared["fit"] = {k: fit[k] for k in ("reason", "all_standards", "role_column", "standard_value")}
        if "standards" in offer:
            prepared["standards"] = deepcopy(offer["standards"])
        if "errors" in offer:
            prepared.update(errors=offer["errors"],error_bindings=offer["error_bindings"])
        for key in ("traces","trace_mode","group_by","group_values","arrhenius","temperature","rate","job","partition","replicates","inverse","phases","optical","requirements","requirement_check"):
            if key in offer:
                prepared[key] = offer[key]
        if offer.get("pending_roles"):
            prepared["pending_roles"] = True
            if "fit" in offer:
                prepared["fit"] = deepcopy(offer["fit"])
        prepared["explicit_units"] = {k: request[k].strip() for k in ("x_unit", "y_unit", "error_unit")
                                      if k in request}
        # A resume caller must first recheck the publication before registering a seed.
        return prepared
    finally:
        # A prefill is a suggestion. A fresh browser offer and user confirmation are mandatory.
        studio.cancel()
