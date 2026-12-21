"""Explain confirmed choices without changing plan identity or editing older reports."""


def goal_values(goal):
    values = {k:v for k,v in (goal or {}).items() if k not in ("previous", "origin")}
    if "formats" in values:
        values["formats"] = sorted(values["formats"])
    return values


def changed_fields(goal):
    """Do not describe an operator acknowledging an unchanged draft as a new layout."""
    if not goal or not goal.get("previous"):
        return []
    before, now = goal_values(goal["previous"]), goal_values(goal)
    return sorted(k for k in before.keys() | now.keys() if before.get(k) != now.get(k))


def additions(studio, plan):
    """Only claim an addition for a missing field of the same response and source."""
    seed = getattr(studio, "proposal", None)
    data = plan["data_analysis"]
    if (not seed or seed[0] != studio.session_id or not seed[1].get("draft")
            or not studio.source or studio.source["sha256"] != data["sha256"]
            or len(data.get("errors", ())) != 2):
        return []
    draft = seed[1]
    if any(draft.get(k) != data.get(k) for k in ("sheet", "cell_range")):
        return []
    changes = []
    for slot,(y,h) in enumerate(zip(data["ys"], data["errors"], strict=True), 1):
        found = [item for item in draft.get("error_tasks", ())
                 if item.get("y_header")==y["header"] and item.get("y_column")==y["column"]]
        if len(found) != 1:
            continue
        task, = found
        if task.get("header") and (task["header"] != h["header"] or task["column"] != h["column"]):
            continue
        fields = [name for name in ("header", "source", "definition")
                  if f"error_columns[{task['index']}].{name}" in task["missing"] and h.get(name)]
        if fields:
            changes.append(dict(slot=slot, fields=fields))
    return changes


def completed_text(changes):
    names = {"header":"半宽列", "source":"来源", "definition":"定义"}
    return "，".join(f"第 {c['slot']} 组" + "和".join(names[v] for v in c["fields"])
                    for c in changes)


def requirement_change_text(goals):
    names = {"structure":"结构", "series":"系列数", "kind":"图型", "connect":"连接",
             "page":"图幅", "black":"用色", "formats":"图件格式", "opju":"工程要求",
             "errors":"误差棒", "next_edition":"另版要求"}
    return "、".join(names[k] for k in changed_fields(goals))
