"""Offline install smoke test. Run under isolated CPython without site packages."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def main():
    check(sys.flags.no_site and sys.flags.isolated and sys.flags.dont_write_bytecode,
          "Run with python -I -B -S -X utf8")
    cmd = [sys.executable, "-I", "-B", "-S", "-X", "utf8", str(ROOT/"launch.py")]
    data = json.loads(subprocess.check_output([*cmd, "--doctor"], encoding="utf8"))
    check(data["schema"] == "studio.doctor/1" and data["native_execution"] == "NOT_EXECUTED"
          and data["license_checked"] is False, "Doctor did not return a passive report")
    check(data["offline"]["status"] == "AVAILABLE", "Offline files unavailable")
    check(data["native"]["status"] == "BLOCKED" and data["layout_85mm"]["status"] == "BLOCKED",
          "The standard-library environment must refuse native rendering")
    check(all(not value["discoverable"] for value in data["dependencies"].values()),
          "Unexpected optional module in standard-library environment")
    refused = subprocess.run([*cmd, "--native", "--demo", "--no-browser"],
                             capture_output=True, timeout=15, encoding="utf8")
    check(refused.returncode == 2 and "originpro" in refused.stderr, "Missing module must prevent native startup")
    from studio.selection import Studio, ChoiceError
    from studio.web import App
    from studio.review import prefill

    with tempfile.TemporaryDirectory(prefix="SIMULATED_ci_") as d, contextlib.redirect_stdout(io.StringIO()):
        studio = Studio(runs=Path(d))
        app = App(studio)
        app.dispatch("workbook", {})
        choice = dict(data_kind="SIMULATED", x="浓度 [mg/L]", y="吸光度 [1]",
                      fit="calibration", fit_reason="模拟方法给定的标准范围内使用无权线性校准",
                      role_column="角色", standard_value="标准",
                      style_overrides={"y1":{"color":"#7037A8"}}, page="85mm", formats=["pdf"])
        proposal = prefill(studio, {**choice, "sheet":"标准曲线", "cell_range":"C4:F14"})
        check(studio.current is None, "Agent suggestions must not authorize execution")
        request = dict(session=studio.session_id, choice=choice)
        for action in ("native", "plan"):
            offer = app.dispatch("offer", request)
            check(offer["plan_id"] == proposal["plan_id"] and offer["calibration"]["n"] == 7
                  and offer["cell_refs"][0][2] == "E6", "Wrong selection or changed plan")
            try:
                app.dispatch("submit", dict(action=action, token=offer["token"], plan_id=offer["plan_id"]))
            except ChoiceError:
                check(action == "native" and app.worker is None, "Unexpected submission rejection")
            else:
                check(action == "plan", "Offline server accepted native work")
        app.worker.join(15)
        check(app.job["status"] == "done" and app.job["action"] == "plan", "Offline plan failed")
        check(json.loads((app.folder/"evidence.json").read_text("utf8"))["native_execution"] == "NOT_EXECUTED",
              "Offline plan marked as a native result")
        from studio.history import inspect_run
        record = inspect_run(app.folder.parent, app.folder.name, details=True)
        check(record["can_view"] and record["has_index"] and record["action"] == "plan"
              and app.job["index"]["path"] == "result.html", "Offline history or static index unavailable")
        check("未生成工程或图件" in (app.folder/"result.html").read_text("utf8"), "Unclear offline result")
        check(not any(n in sys.modules for n in ("studio.native","studio.guard","originpro","OriginExt","pypdf")),
              "The offline planner imported a native or optional package")
    summary = dict(system=data["platform"]["system"], registration=data["origin"]["registration"],
                   existing_session=data["origin"]["existing_session"], offline="AVAILABLE",
                   native="BLOCKED", native_execution="NOT_EXECUTED", xlsx_standards=7, review_bound=True)
    print("STUDIO_STDLIB " + json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
