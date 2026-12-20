"""An explicit local export of bounded UI timings. Not a measurement or a plan proof."""
import json
from datetime import datetime, timezone
from math import isfinite
import secrets

from .selection import ChoiceError, redirected, require
from .workspace import root_path, VERSION


def _ms(x, nullable=False):
    require(nullable and x is None or type(x) in (int, float) and 0 <= x <= 86400000 and isfinite(x),
            "耗时必须是有效的毫秒数。")
    return x


def record(s, *, session, view, samples, first_ms):
    """Write numbers, flags and UI counts only, never paths, cell contents or host identifiers."""
    require(session == s.session_id and view in ("history", "looks"), "请从当前会话另存计时。")
    require(type(samples) is list and 1 <= len(samples) <= 40, "请先完成一项操作。")
    payload = dict(schema="studio.ui-timing/1", version=VERSION, view=view, samples=samples,
                   created=datetime.now(timezone.utc).isoformat())
    if view == "looks":
        require(s.source and s.current and s.current.get("plan"), "请等当前预览复核完成。")
        chart = s.current["plan"]["chart_semantics"]
        payload.update(rows=s.source["row_count"], series=chart["series"], kind=chart["kind"],
                       first_ms=_ms(first_ms, True))
        names = ("draw_ms","frames_ms","ready_ms")
    else:
        require(first_ms is None, "历史和首张预览的计时应分开保存。")
        names = ("listed_ms","first_checked_ms","page_checked_ms")
    last = 0
    for item in samples:
        schema = {"number","visible","focus",*names} | ({"interrupted"} if view == "looks" else {"cards"})
        require(type(item) is dict and item.keys() == schema and
                type(item["number"]) is int and last < item["number"] <= 1000000 and
                type(item["visible"]) is bool and type(item["focus"]) is bool, "本次时间记录无效。")
        last = item["number"]
        for key in names:
            _ms(item[key], view == "looks")
        if view == "history":
            require(type(item["cards"]) is int and 1 <= item["cards"] <= 8 and
                    item["listed_ms"] <= item["first_checked_ms"] <= item["page_checked_ms"],
                    "历史核对的计时顺序无效。")
        else:
            require(type(item["interrupted"]) is bool, "切换状态无效。")
    try:
        base = root_path(s.runs)
        directory = base / "timing"
        path = directory / ("timing_" + secrets.token_hex(8) + ".json")
        require(not redirected(directory) and directory.resolve().parent == base,
                "请核对本机计时目录。")
        directory.mkdir(parents=True, exist_ok=True)
        require(not redirected(directory) and directory.resolve(strict=True).parent == base,
                "计时目录位置已改变。")
        with path.open("x", encoding="utf8", newline="\n") as f:
            json.dump(payload, f, indent=2, allow_nan=False)
            f.write("\n")
        return dict(file=path.name, count=len(samples))
    except OSError as exc:
        raise ChoiceError("无法另存时间记录。请检查当前工作区。") from exc
