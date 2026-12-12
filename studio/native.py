"""Origin Studio | one accepted plan, one isolated worker, one new project."""
from __future__ import annotations
import csv, json, shutil, math

from .selection import file_hash, persist, require, revalidate

XY = "[StudioData]XYData"
GRAPH = "StudioGraph"


def validate_xy(plan, out):
    """Independently reconcile source tokens and XY values before any COM call."""
    d = plan["data_analysis"]
    task = dict(
        schema_version="0.2",
        mode="quick",
        name="Studio XY",
        data_kind={"SIMULATED": "simulated", "MEASURED": "measured"}[d["data_kind"]],
        source_note="input_snapshot.csv → rows.csv / source_row, source SHA-256 " + d["sha256"],
        columns=[
            dict(key=k, unit=d[k]["unit"], label=d[k]["quantity"], role=k, status="confirmed")
            for k in ("x", "y")
        ],
        data_file="rows.csv",
        x="x",
        y=["y"],
        plot_kind="scatter",
        fit={"model": "none"},
    )
    persist(out / "task.json", task)
    require(
        len(d["rows"]) >= 2
        and d["model"] == "none"
        and not d["error_bindings"]
        and not d["transformations"]
        and plan["chart_semantics"]["kind"] == "scatter",
        "Only one untransformed XY pair with at least two observations is supported",
    )
    with (out / "input_snapshot.csv").open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        headers = next(reader)
        xi, yi = [headers.index(d[k]["header"]) for k in ("x", "y")]
        require(xi != yi, "Axes must use separate columns")
        for row in d["rows"]:
            start = reader.line_num + 1
            cells = next(reader)
            require(
                start == row["source_row"]
                and all(
                    cells[i] == row[k + "_text"] and math.isfinite(row[k]) and float(cells[i]) == row[k]
                    for i, k in ((xi, "x"), (yi, "y"))
                ),
                "Input records and the selected plan differ",
            )
        require(next(reader, None) is None, "Unexpected observations after the planned range")
    with (out / "rows.csv").open("r", encoding="utf-8-sig", newline="") as f:
        actual = list(csv.DictReader(f))
    require(
        len(actual) == len(d["rows"])
        and all(
            (r["source_row"], r["x"], r["y"]) == (str(v["source_row"]), v["x_text"], v["y_text"])
            for r, v in zip(actual, d["rows"], strict=True)
        ),
        "原表和所选 XY 不一致",
    )
    persist(out / "validation.json", dict(passed=True, rows=len(actual), columns=["x", "y"]))


def axis_text(c):
    return c["quantity"] + " / " + c["unit"]


def title_for(d):
    label = d["y"]["quantity"] + "与" + d["x"]["quantity"] + "的关系"
    if len(label) > 24:
        label = "散点图"
    return label + ("（模拟数据）" if d["data_kind"] == "SIMULATED" else "")


def checked_session(folder, plan):
    from .guard import GuardedSession

    class PlotSession(GuardedSession):
        """Check the planned values again before export, project switches and cleanup."""

        protected = False
        y_override = None
        notes = None

        def _adopt(self, path):
            if getattr(self, "restore_values", False):
                self.y_override = None
                self.restore_values = False
            super()._adopt(path)

        def _contents(self):
            super()._contents()
            if not self.protected:
                return
            sheet = self.op.find_sheet("w", XY)
            data = plan["data_analysis"]
            require(sheet.cols == 3 and sheet.rows == data["row_count"], "已登记工作表的范围发生变化")
            for i, key in enumerate(("x", "y", "source_row")):
                expected = [r[key] for r in data["rows"]]
                if i == 1 and self.y_override is not None:
                    expected[0] = self.y_override
                require(
                    sheet.to_list(i) == expected and not sheet.obj[i].GetStrProp("formula"),
                    "已登记工作表的数据或公式发生变化，已停止",
                )
            require(sheet.get_labels("U")[:2] == [data[k]["unit"] for k in ("x", "y")], "工作表单位变化")
            if self.notes is not None:
                notes = self.op.find_sheet("w", "[StudioData]Provenance")
                require(
                    notes.cols == 2
                    and notes.rows == len(self.notes)
                    and notes.to_list(0) == list(self.notes)
                    and notes.to_list(1) == list(self.notes.values()),
                    "来源工作表内容变化",
                )

    return PlotSession(folder, enabled=True)


def build(s, plan):
    s.check("build")
    op = s.op
    d = plan["data_analysis"]
    x, y = d["x"], d["y"]
    rows = d["rows"]
    style = plan["appearance"]
    sheet = s.workbook()
    sheet.cols = 3
    for index, key in enumerate(("x", "y")):
        axis = d[key]
        sheet.from_list(
            index, [r[key] for r in rows], lname=axis["quantity"], units=axis["unit"], axis=key.upper()
        )
    sheet.from_list(2, [r["source_row"] for r in rows], lname="CSV source row", axis="N")
    s.protected = True
    s.check("xy-written")
    notes = s.provenance()
    notes.cols = 2
    info = {
        "Data kind": d["data_kind"],
        "SHA-256": d["sha256"],
        "Plan": plan["plan_id"],
        "X column": "CSV " + str(x["column"]),
        "Y column": "CSV " + str(y["column"]),
        "Style": style["preset"],
        "Method": "Scatter, no connection, no fit. Source order preserved.",
    }
    notes.from_list(0, list(info), lname="Item")
    notes.from_list(1, list(info.values()), lname="Value")
    s.notes = info
    s.check("graph")
    title = title_for(d)
    graph = s.scatter(sheet, title)
    graph.activate()
    layer = graph[0]
    for name in ["_PTITLE", "Legend"]:
        label = layer.label(name)
        if label is not None:
            label.remove()
    font = op.lt_float("font(微软雅黑)")
    require(font > 1, "需要本地中文字体")
    require(
        op.lt_exec(
            "page.basecolor=color(white);layer.color=color(white);layer.unit=1;"
            "layer.left=18;layer.top=14;layer.width=75;layer.height=69;"
            f"layer.x.label.font={font};layer.y.label.font={font};"
            "layer.x.label.pt=13;layer.y.label.pt=13;"
        ),
        "绘图样式设置失败",
    )
    layer.axis("x").title = axis_text(x)
    layer.axis("y").title = axis_text(y)
    require(
        layer.lt_exec("label -j 1 -p 50 5 -n OA_Title Studio;") is not False, "Cannot add the title"
    )
    obj = layer.label("OA_Title")
    require(obj is not None, "Origin did not create a title")
    obj.text = title
    for key, position in [("x", 0.5), ("y", 1.05)]:
        low, high, _ = layer.axis(key).limits
        obj.set_float(key, low + (high - low) * position)
    for name, sz in [("OA_Title", 16), ("XB", 14), ("YL", 14)]:
        label = layer.label(name)
        require(label is not None, "缺少图形标题或轴题")
        label.set_float("font", font)
        label.set_float("fsize", sz)
    plot = layer.plot_list()[0]
    plot.symbol_kind = 2
    plot.symbol_interior = 0
    plot.color = style["color"]
    plot.symbol_size = float(style["symbol_size"])
    require(op.lt_exec("doc -uw;"), "刷新失败")
    return graph


def observe(s):
    """Query the Plot references, not just the worksheet that we intended to bind."""
    s.check("inspect-graph")
    op = s.op
    g = op.find_graph(GRAPH)
    require(g is not None and len(g) == 1, "图页或图层数不符")
    g.activate()
    layer = g[0]
    plots = layer.plot_list()
    require(len(plots) == 1, "原生 Plot 数量不符")
    p = plots[0]
    ref = f"[{GRAPH}]1!1"
    require(op.lt_exec('stB=0; stE=0; string stXS$=""; string stYS$="";'), "重置读回变量失败")
    require(
        op.lt_exec(
            f"range stP={ref}; range -wx stX={ref}; range -wy stY={ref}; "
            "string stXS$=%(stX);string stYS$=%(stY);get stP -b stB;get stP -e stE;"
        ),
        "无法读回 Plot 来源",
    )
    xref, yref = [op.get_lt_str(k).split('"', 1)[0] for k in ("stXS", "stYS")]
    b, e = op.lt_float("stB"), op.lt_float("stE")
    require(1 == b <= e <= 100000 and int(e) == e, "绘图行域无效")
    require((xref, yref) == (XY + "!A", XY + "!B"), f"曲线绑定错误 {xref} {yref}")
    sheet = op.find_sheet("w", XY)
    require(sheet is not None, "找不到原生数据页")
    # Resolve complete bound columns, and independently sample LabTalk's Plot ranges.
    # This avoids N COM round trips for each single point in a large table.
    values = [sheet.to_list(i) for i in range(3)]
    idx = range(1, int(e) + 1) if e <= 200 else (1, int(e) // 2, int(e))
    trace = [[i, op.lt_float(f"stX[{i}]"), op.lt_float(f"stY[{i}]")] for i in idx]
    return dict(
        workbooks=[w.name for w in op.pages("w")],
        graph=g.name,
        plot_type=layer.get_float("plot1.pid"),
        range=[b, e],
        sources=[xref, yref],
        titles=[layer.axis(a).title for a in ("x", "y")],
        units=sheet.get_labels("U")[:2],
        title=layer.label("OA_Title").text,
        point_color="#%02X%02X%02X" % tuple(p.color),
        point_size=p.symbol_size,
        shape=p.symbol_kind,
        fill=p.symbol_interior,
        x=values[0],
        y=values[1],
        source_rows=values[2],
        plot_trace=trace,
    )


def compare(o, plan, edit=None):
    d = plan["data_analysis"]
    rows = d["rows"]
    style = plan["appearance"]
    titles = [axis_text(d[k]) for k in ("x", "y")]
    if edit is not None:
        titles[0] = "Studio edit check"
    require(o["range"] == [1, len(rows)] and o["plot_type"] == 201, "散点类型或范围不一致")
    require(
        o["units"] == [d[k]["unit"] for k in ("x", "y")]
        and o["titles"] == titles
        and o["title"] == title_for(d),
        "坐标、标题或单位读回不符",
    )
    require(
        (o["point_color"], o["point_size"], o["shape"], o["fill"])
        == (style["color"], style["symbol_size"], 2, 0),
        "样式读回不符",
    )
    require(o["source_rows"] == [r["source_row"] for r in rows], "行号映射不一致")
    for k in ("x", "y"):
        expected = [r[k] for r in rows]
        if k == "y" and edit is not None:
            expected[0] = edit
        require(len(o[k]) == len(rows) and all(a == b for a, b in zip(o[k], expected)), k + " 列读回值变化")
    for i, x, y in o["plot_trace"]:
        require(x == o["x"][i - 1] and y == o["y"][i - 1], "曲线与工作表不一致")


def exercise(s, out, plan):
    g = build(s, plan)
    before = observe(s)
    persist(out / "before.json", before)
    compare(before, plan)
    project = s.save(out / "project.opju")
    sha = file_hash(project)
    generated = {"project.opju": sha}
    for name in ("graph.png", "graph.pdf"):
        s.check("export " + name)
        destination = out / name
        require(not destination.exists(), "Output already exists")
        result = g.save_fig(str(destination), width=2400 if name.endswith(".png") else 0, replace=False)
        require(
            result and destination.is_file() and destination.stat().st_size > 0, "Origin export failed"
        )
        generated[name] = file_hash(out / name)
    del g
    probes = out / "reopen"
    probes.mkdir()
    copy = probes / "original.opju"
    shutil.copyfile(project, copy)
    s.reopen(copy)
    reopened = observe(s)
    persist(probes / "readback.json", reopened)
    compare(reopened, plan)
    s.check("probe")
    op = s.op
    graph = op.find_graph(GRAPH)
    graph[0].axis("x").title = "Studio edit check"
    first = reopened["y"][0]
    changed = 0.125 if first == 0 else 0.0
    sheet = op.find_sheet("w", XY)
    s.check("edit-copy")
    sheet.activate()
    require(op.lt_exec(f"col(B)[1]={changed};"), "副本数值编辑失败")
    s.y_override = changed
    del sheet, graph
    edited = s.save(probes / "edited.opju")
    s.reopen(edited)
    check = observe(s)
    persist(probes / "edited.json", check)
    compare(check, plan, changed)
    s.check("before-restore")
    # Verify edited state up to the project switch, then require the original values.
    s.restore_values = True
    s.reopen(copy)
    restored = observe(s)
    persist(probes / "restored.json", restored)
    compare(restored, plan)
    require(reopened == restored and file_hash(copy) == sha == file_hash(project), "原工程或核验副本变化")
    return dict(
        project_sha256=sha,
        generated_sha256=generated,
        edited_sha256=file_hash(edited),
        readback=True,
        modified_first_y=[first, changed],
        saved_and_reopened=True,
        original_restored=True,
        plot_row_count=len(reopened["x"]),
        type="Origin scatter",
        inputs_preserved=True,
    )


def run(folder, expected_receipt):
    from .guard import single_worker

    require(
        (folder / "confirmation.json").is_file()
        and file_hash(folder / "confirmation.json") == expected_receipt,
        "确认摘要已改变",
    )
    evidence = dict(status="blocked", native_execution="NOT_EXECUTED", visual_review="pending")
    try:
        with (folder / "started").open("x", encoding="utf8") as f:
            f.write(expected_receipt)
    except FileExistsError:
        raise ValueError("此回执已使用") from None
    try:
        with single_worker():
            plan = revalidate(folder)
            evidence["plan_id"] = plan["plan_id"]
            row_sha = file_hash(folder / "rows.csv")
            validate_xy(plan, folder)
            require(file_hash(folder / "confirmation.json") == expected_receipt, "确认已变化")
            require(plan == revalidate(folder), "启动前计划有变更")
            session = checked_session(folder, plan)
            try:
                with session as s:
                    evidence.update(native_execution="STARTED", origin_version=s.op.lt_float("@V"))
                    require(plan == revalidate(folder), "激活期间源数据有变化")
                    facts = exercise(s, folder, plan)
                    evidence.update(facts)
                    # Capture immediately after each Origin operation, before closing the session.
                    generated = dict(facts["generated_sha256"])
                    require(
                        set(generated) == {"project.opju", "graph.png", "graph.pdf"}
                        and facts["project_sha256"] == generated["project.opju"],
                        "原生生成摘要缺失或不一致",
                    )
                    hashes = {**generated, "rows.csv": row_sha}

                    def verify_sources():
                        require(
                            file_hash(folder / "confirmation.json") == expected_receipt
                            and all(file_hash(folder / n) == h for n, h in hashes.items()),
                            "生成、验证与交付之间检测到文件变化，已停止发布",
                        )

                    verify_sources()
            finally:
                evidence["cleanup"] = session.cleanup
                if session.used and any(e["event"] == "activate" for e in session.events):
                    evidence["native_execution"] = "ATTEMPTED"
            require(
                session.cleanup.get("api_close") == "passed"
                and session.cleanup.get("exit_attempts") == 1,
                "未确认自有会话正常退出",
            )
            verify_sources()
            require(plan == revalidate(folder), "运行期间源数据有变化")
            files = plan["delivery"]["files"]
            stage = folder / "selected.tmp"
            stage.mkdir()
            for name in files:
                with (folder / name).open("rb") as source, (stage / name).open("xb") as output:
                    shutil.copyfileobj(source, output)
                require(file_hash(stage / name) == hashes[name], "交付复制失败")
            verify_sources()
            require(all(file_hash(stage / n) == hashes[n] for n in files), "发布前暂存文件变化")
            stage.rename(folder / "delivery")
            verify_sources()
            require(all(file_hash(folder / "delivery" / n) == hashes[n] for n in files), "发布后文件变化")
            evidence.update(
                status="NATIVE_VERIFIED_VISUAL_PENDING",
                native_execution="FINISHED",
                files=files,
                sha256=hashes,
            )
    except BaseException as exc:
        evidence.update(status="failed", error=str(exc) or type(exc).__name__)
        raise
    finally:
        persist(folder / "evidence.json", evidence)
