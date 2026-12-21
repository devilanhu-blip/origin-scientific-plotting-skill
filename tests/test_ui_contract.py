"""SIMULATED tests for Studio, local HTTP and worker handoff. No native software."""
import argparse
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import csv
from hashlib import sha256
from http.client import HTTPConnection
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Thread
import unittest
from unittest.mock import patch
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT/"tests"))
from simulated_vector import native_pdf

BLOCKED = (
    "originpro",
    "originext",
    "origin_tools",
    "studio.native",
    "studio.guard",
    "pyorigin",
    "doctor",
    "pythoncom",
    "win32com",
    "comtypes",
    "psutil",
)
PROTECTED = False
ATTEMPTS = []
OBSERVATIONS = []


def protect(event, args):
    if not PROTECTED:
        return
    native_import = event == "import" and args[0].casefold().startswith(BLOCKED)
    if native_import or event.startswith(
        ("subprocess.Popen", "os.startfile", "os.system", "winreg.", "ctypes.dlopen")
    ):
        ATTEMPTS.append(event)
        raise AssertionError(f"Forbidden call during offline test: {event}")


sys.addaudithook(protect)
PROTECTED = True
try:
    import launch
    from studio import selection, web
finally:
    PROTECTED = False


X = "驻留时长 [ms]"
Y = "光电信号 (回扫) (mV)"
HEADER = f"序列,{Y},备注,{X}\n"
CSV = HEADER + 'A,-2,"跨\n行",0\nB,0.500,,4\nC,3.125,,1\nD,3.125,,1\n'
CHOICE = dict(x=X, y=Y, preset="clean", formats=["png", "pdf"], data_kind="SIMULATED")
STYLE = {"clean": ("#0072B2", 5), "mono": ("#000000", 5), "talk": ("#174C80", 8)}


def read(path):
    return json.loads(path.read_text("utf-8"))


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def submission(offer, action="plan"):
    return dict(token=offer["token"], plan_id=offer["plan_id"], action=action)


def browser_submission(offer, content, action="plan"):
    return {**submission(offer, action), "browser_sha256": sha256(content).hexdigest()}


def upload(call, name, content, **overrides):
    encoded = quote(name, safe="-_.!~*'()")
    headers = {"Content-Type": "text/csv", "X-CSV-Name": encoded, **overrides}
    status, body = call("import", content, **headers)
    return status, json.loads(body)


class UIContract(unittest.TestCase):
    def setUp(self):
        global PROTECTED
        PROTECTED = True
        self.addCleanup(self.stop_protection)
        temporary = TemporaryDirectory(prefix="SIMULATED_界面_")
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "SIMULATED_光电响应 δ.csv"
        self.path.write_text(CSV, "utf-8-sig")
        self.runs = self.path.parent / "SIMULATED_结果"
        self.studio = selection.Studio(self.path, runs=self.runs)
        self.app = web.App(self.studio)
        self.worker = self.enterContext(
            patch.object(web.subprocess, "run", side_effect=AssertionError("Unexpected launch"))
        )
        self.enterContext(patch.object(selection, "RUNS", self.runs))
        self.enterContext(redirect_stdout(io.StringIO()))

    def stop_protection(self):
        global PROTECTED
        PROTECTED = False
        self.assertEqual(ATTEMPTS, [])
        self.assertFalse([name for name in sys.modules if name.casefold().startswith(BLOCKED)])

    def offer(self, **edits):
        return self.app.dispatch(
            "offer", {"session": self.studio.session_id, "choice": {**CHOICE, **edits}}
        )

    def test_launcher_defaults_to_offline_without_probing(self):
        with patch.object(
            launch, "native_issue", side_effect=AssertionError("Unexpected probe")
        ), patch.object(web, "serve", return_value=0) as serve:
            for arguments in ([], ["--demo"], ["--plan-only", str(self.path)]):
                self.assertEqual(launch.main(arguments), 0)
                studio = serve.call_args.args[0]
                self.assertFalse(studio.enabled())
                if arguments == ["--demo"]:
                    self.assertTrue(studio.state()["source"]["simulated"])
                    self.assertTrue(studio.state()["source"]["demo"])
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                launch.main(["--worker", "SIMULATED_20261212_010101_abcdef01"])
            self.assertEqual(error.exception.code, 2)
            self.assertEqual(serve.call_count, 3)
        self.worker.assert_not_called()

    def test_native_requires_platform_version_and_every_module(self):
        self.enterContext(patch.object(launch.sys, "platform", "win32"))
        self.enterContext(patch.object(launch.sys, "version_info", (3, 12, 1)))
        self.enterContext(patch.object(launch.sysconfig, "get_platform", return_value="win-amd64"))
        lookup = self.enterContext(patch.object(launch, "find_spec"))
        serve = self.enterContext(patch.object(web, "serve", return_value=0))
        for module in ("originpro", "OriginExt", "numpy", "pandas"):
            with self.subTest(module=module):
                lookup.side_effect = lambda name: None if name == module else object()
                with redirect_stderr(io.StringIO()) as diagnostic, self.assertRaises(SystemExit):
                    launch.main(["--native"])
                self.assertIn(module, diagnostic.getvalue())
        serve.assert_not_called()
        lookup.side_effect = None
        with patch.object(launch.sys, "version_info", (3, 11, 9)):
            self.assertTrue(launch.native_issue())
        with patch.object(launch.sysconfig, "get_platform", return_value="win32"):
            self.assertTrue(launch.native_issue())
        with patch.object(launch.sys, "platform", "linux"):
            self.assertTrue(launch.native_issue())
        self.assertEqual(launch.main(["--native", "--no-browser"]), 0)
        self.assertTrue(serve.call_args.args[0].enabled())
        self.worker.assert_not_called()

    def finish(self, app=None):
        app = app or self.app
        app.worker.join(5)
        self.assertFalse(app.worker.is_alive())
        return app.job

    def test_nine_choices_and_separate_runs(self):
        original = sha(self.path)
        saved = {}
        for preset, (color, size) in STYLE.items():
            for formats in (["png"], ["pdf"], ["png", "pdf"]):
                with self.subTest(preset=preset, formats=formats):
                    offer = self.offer(preset=preset, formats=formats)
                    self.assertEqual(
                        offer["rows"], [[2, 0, -2], [4, 4, 0.5], [5, 1, 3.125], [6, 1, 3.125]]
                    )
                    self.assertEqual(offer["csv_rows"], [2, 6])
                    self.assertEqual(offer["style"]["color"], color)
                    self.assertEqual(offer["style"]["symbol_size"], size)
                    files = ["project.opju", *[f"graph.{ext}" for ext in formats]]
                    self.assertEqual(offer["delivery"]["files"], files)
                    self.assertEqual(offer["delivery"]["page"], "origin_default")
                    folder = self.studio.confirm(**submission(offer))
                    self.assertEqual(folder, self.runs / offer["run"])
                    self.assertNotIn(folder, saved)
                    self.assertEqual(read(folder / "evidence.json")["native_execution"], "NOT_EXECUTED")
                    self.assertEqual(sha(folder / "input_snapshot.csv"), original)
                    self.assertEqual(read(folder / "plan.json")["plan_id"], offer["plan_id"])
                    receipt = read(folder / "confirmation.json")
                    self.assertEqual(receipt["selected"], files)
                    self.assertFalse(receipt["native_authorized"])
                    with (folder / "rows.csv").open(encoding="utf-8-sig", newline="") as stream:
                        self.assertEqual(
                            list(csv.reader(stream))[1:],
                            [
                                ["2", "0", "-2"],
                                ["4", "4", "0.500"],
                                ["5", "1", "3.125"],
                                ["6", "1", "3.125"],
                            ],
                        )
                    saved[folder] = {p.name: sha(p) for p in folder.iterdir()}
                    OBSERVATIONS.append(
                        dict(
                            preset=preset,
                            formats=formats,
                            selected=files,
                            rows=offer["rows"],
                            plan_id=offer["plan_id"],
                        )
                    )
        self.assertEqual(len(saved), 9)
        for folder, hashes in saved.items():
            self.assertEqual(hashes, {p.name: sha(p) for p in folder.iterdir()})
        self.assertEqual(sha(self.path), original)
        self.worker.assert_not_called()

    def test_second_page_and_reload(self):
        earlier, later = self.offer(), self.offer(preset="mono")
        with self.assertRaises(selection.ChoiceError):
            self.app.dispatch("submit", submission(earlier))
        self.studio.confirm(**submission(later))
        with self.assertRaises(selection.ChoiceError):
            self.studio.confirm(**submission(later))
        old_session, old_offer = self.studio.session_id, self.offer()
        self.app.dispatch("reload", {})
        with self.assertRaises(selection.ChoiceError):
            self.studio.offer(old_session, CHOICE)
        with self.assertRaises(selection.ChoiceError):
            self.studio.confirm(**submission(old_offer))
        self.worker.assert_not_called()

    def test_concurrent_submission_consumes_one_token(self):
        offer = self.offer()
        gate = Barrier(3, timeout=5)
        outcomes = []

        def submit():
            gate.wait()
            try:
                self.app.dispatch("submit", submission(offer))
            except selection.ChoiceError:
                outcomes.append("blocked")
            else:
                outcomes.append("accepted")

        tabs = [Thread(target=submit) for _ in range(2)]
        for tab in tabs:
            tab.start()
        gate.wait()
        for tab in tabs:
            tab.join(5)
        self.assertCountEqual(outcomes, ["accepted", "blocked"])
        self.assertEqual(self.finish()["status"], "done")
        self.assertEqual(list(self.runs.iterdir()), [Path(offer["target"])])
        self.worker.assert_not_called()

    def test_switch_table_invalidates_old_preview(self):
        old = self.offer()
        other = self.path.parent / "SIMULATED_切换.csv"
        other.write_text("距离 [mm],计数 [1]\n3,8\n0,1\n", "utf-8")
        state = self.app.import_csv(other.name, other.read_bytes())
        self.assertEqual(state["source"]["name"], other.name)
        self.assertEqual(self.studio.path, self.runs / "imports" / sha(other) / other.name)
        self.assertEqual(self.studio.path.read_bytes(), other.read_bytes())
        with self.assertRaises(selection.ChoiceError):
            self.app.dispatch("submit", browser_submission(old, other.read_bytes()))
        new = self.offer(x="距离 [mm]", y="计数 [1]")
        self.assertEqual(new["rows"], [[2, 3, 8], [3, 0, 1]])
        self.assertNotEqual(old["plan_id"], new["plan_id"])
        self.worker.assert_not_called()

    def test_cancel_expiry_and_disabled(self):
        offer = self.offer()
        self.app.dispatch("cancel", {})
        with self.assertRaises(selection.ChoiceError):
            self.app.dispatch("submit", submission(offer))
        offer = self.offer()
        with patch.object(selection.time, "monotonic", return_value=self.studio.current["until"]):
            with self.assertRaisesRegex(selection.ChoiceError, "过期"):
                self.studio.confirm(**submission(offer))
        with self.assertRaisesRegex(selection.ChoiceError, "离线"):
            self.app.dispatch("submit", submission(self.offer(), "native"))
        self.assertFalse(self.runs.exists())
        self.worker.assert_not_called()

    def test_source_change_and_collision(self):
        offer = self.offer()
        self.path.write_text(CSV.replace("-2", "-9"), "utf-8-sig")
        with self.assertRaisesRegex(selection.ChoiceError, "来源|变化"):
            self.studio.confirm(**submission(offer))
        self.assertFalse(self.runs.exists())
        self.studio.load(self.path)
        offer = self.offer()
        target = Path(offer["target"])
        target.mkdir(parents=True)
        sentinel = target / "plan.json"
        sentinel.write_text("SIMULATED sentinel", "utf-8")
        with self.assertRaisesRegex(selection.ChoiceError, "已存在"):
            self.studio.confirm(**submission(offer))
        self.assertEqual(sentinel.read_text("utf-8"), "SIMULATED sentinel")
        self.assertEqual(list(target.iterdir()), [sentinel])
        self.worker.assert_not_called()

    def test_bad_choices_and_identity(self):
        for invalid in (
            dict(preset="missing"),
            dict(formats=["svg"]),
            dict(output="SIMULATED"),
            dict(data_kind="MEASURED"),
            dict(y_unit="V"),
            dict(connect=True),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(selection.ChoiceError):
                self.offer(**invalid)
        for edit in (
            dict(plan_id="0" * 64),
            dict(token="wrong"),
            dict(action="print"),
            dict(path="extra"),
        ):
            with self.subTest(edit=edit), self.assertRaises(selection.ChoiceError):
                self.app.dispatch("submit", {**submission(self.offer()), **edit})
        offer = self.offer()
        self.studio.current["request"]["preset"] = "mono"
        with self.assertRaises(selection.ChoiceError):
            self.app.dispatch("submit", submission(offer))
        self.worker.assert_not_called()
        self.assertFalse(self.runs.exists())

    def test_one_row_inspection_only(self):
        self.path.write_text(HEADER + "A,0.250,,0\n", "utf-8")
        self.studio.load(self.path)
        self.studio.allow_native = True  # In-memory fixture. All launches remain intercepted.
        offer = self.offer()
        self.assertIn("两条", offer["native_issue"])
        with self.assertRaises(selection.ChoiceError):
            self.app.dispatch("submit", submission(offer, "native"))
        self.app.dispatch("submit", submission(self.offer()))
        self.assertEqual(self.finish()["status"], "done")
        self.worker.assert_not_called()

    def test_source_gate_is_rechecked_on_confirmation(self):
        allowed = {sha(self.path)}

        def ready(*, source):
            return source is not None and source["sha256"] in allowed

        self.studio.allow_native = ready
        self.assertTrue(self.studio.state()["native"])
        offer = self.offer()
        self.assertEqual(offer["native_issue"], "")
        allowed.clear()
        with self.assertRaisesRegex(selection.ChoiceError, "离线"):
            self.app.dispatch("submit", submission(offer, "native"))
        self.assertFalse(self.studio.state()["native"])
        self.assertIn("离线", self.offer()["native_issue"])
        self.assertFalse(self.runs.exists())
        self.worker.assert_not_called()

    def fake_worker(self, command, *, cwd, input, **kwargs):
        self.assertEqual(command[-2], "--worker")
        self.assertEqual(command[-3], "--native")
        self.assertEqual(Path(command[-4]), web.LAUNCHER)
        self.assertEqual(cwd, ROOT)
        folder = self.runs / command[-1]
        self.assertEqual(input, sha(folder / "confirmation.json"))
        plan = selection.revalidate(folder)
        self.assertEqual(plan["data_analysis"]["data_kind"], "SIMULATED")
        files = list(plan["delivery"]["files"])
        if self.scenario == "failure":
            return subprocess.CompletedProcess(command, 1, "", "SIMULATED worker error")
        if self.scenario == "incomplete":
            files.remove("project.opju")
        if self.scenario == "wrong_format":
            files = ["project.opju", "graph.png"]
        (folder / "delivery").mkdir()
        # Placeholders only, discarded with the test fixture. Never presented as graphics or OPJU.
        originals = ("project.opju", "graph.png", "graph.pdf")
        if "calibration" in plan["data_analysis"]:
            originals += ("calibration.json",)
        if plan["delivery"]["page"] == "85mm":
            originals += ("origin-original.pdf", "layout.json")
        if plan["delivery"]["page"] == "16:9":
            originals += ("layout.json",)
        for name in originals:
            (folder / name).write_bytes(native_pdf(name) if name.endswith(".pdf") else
                                        f"SIMULATED placeholder for {name}".encode())
        if plan["delivery"]["page"] == "85mm":
            fake = dict(profile=plan["delivery"]["layout"],
                        original=dict(sha256=sha(folder/"origin-original.pdf")),
                        final=dict(sha256=sha(folder/"graph.pdf"),width_mm=85.0,
                                   min_font_pt=6.99 if self.scenario=="small_type" else 7.0))
            if self.scenario=="missing_type":
                del fake["final"]["min_font_pt"]
            (folder/"layout.json").write_text(json.dumps(fake),encoding="utf8")
        if plan["delivery"]["page"] == "16:9":
            import struct
            pixels = (2400,1350 if self.scenario!="wrong_pixels" else 1250)
            (folder/"graph.png").write_bytes(
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"+struct.pack(">II",*pixels)+b"SIMULATED")
            fake = dict(profile=plan["delivery"]["layout"],engine="Origin native presentation page",
                        final=dict(sha256=sha(folder/"graph.pdf"),height_mm=180,width_mm=320,
                                   min_font_pt=15 if self.scenario!="small_type" else 9,
                                   text_margins_pt=dict(left=8,right=8,top=9,bottom=10)),
                        png=dict(width=2400,height=1350,sha256=sha(folder/"graph.png")),
                        page=dict(width=8000,height=4500,resx=600,resy=600,ratio=16/9,
                                  layer=dict(unit=1,left=13,top=15,width=67,height=66)))
            (folder/"layout.json").write_text(json.dumps(fake),encoding="utf8")
        for name in files:
            shutil.copyfile(folder / name, folder / "delivery" / name)
        generated = {name: sha(folder / name) for name in originals}
        hashes = {**generated, "rows.csv": sha(folder / "rows.csv")}
        evidence = dict(
            status="NATIVE_VERIFIED_VISUAL_PENDING",
            files=files,
            native_execution="FINISHED",
            generated_sha256=generated,
            project_sha256=generated["project.opju"],
            plan_id=plan["plan_id"],
            simulated_worker=True,
            sha256=hashes,
            visual_review="pending",
        )
        if self.scenario == "bad_hash":
            # Internally consistent metadata, contradicted only by the actual file bytes.
            evidence["project_sha256"] = "0" * 64
            generated["project.opju"] = "0" * 64
            hashes["project.opju"] = "0" * 64
        elif self.scenario == "wrong_project_sha256":
            evidence["project_sha256"] = "0" * 64
        elif self.scenario.startswith("wrong_generated:"):
            generated[self.scenario.split(":", 1)[1]] = "0" * 64
        elif self.scenario.startswith("missing_field:"):
            del evidence[self.scenario.split(":", 1)[1]]
        elif self.scenario == "wrong_plan":
            evidence["plan_id"] = "0" * 64
        elif self.scenario == "changed_copy":
            (folder / "delivery" / "graph.pdf").write_bytes(b"SIMULATED changed copy")
        elif self.scenario == "changed_review_png":
            (folder / "graph.png").write_bytes(b"SIMULATED changed review artifact")
        elif self.scenario == "changed_rows":
            (folder / "rows.csv").write_bytes(b"SIMULATED changed rows")
        elif self.scenario == "changed_calibration":
            (folder / "calibration.json").write_bytes(b"SIMULATED changed calibration")
        elif self.scenario == "changed_measurements":
            (folder / "layout.json").write_bytes(b"SIMULATED changed measurements")
        elif self.scenario == "changed_confirmation":
            receipt = read(folder / "confirmation.json")
            receipt["confirmed"] = "SIMULATED modified timestamp"
            (folder / "confirmation.json").write_text(json.dumps(receipt), "utf-8")
        elif self.scenario == "changed_source":
            self.path.write_text(CSV.replace("-2", "99"), "utf-8-sig")
        selection.persist(folder / "evidence.json", evidence)
        return subprocess.CompletedProcess(command, 0, "", "")

    def test_reviewed_standard_rows_and_result_identity(self):
        self.worker.side_effect = self.fake_worker
        self.studio.allow_native = True
        for case in ("changed_calibration", "wrong_generated:calibration.json", "normal"):
            self.worker.reset_mock()
            self.scenario = case
            state = self.app.dispatch("calibration", {})
            self.assertTrue(state["calibration_demo"])
            request = dict(data_kind="SIMULATED", x="浓度 [mg/L]", y="吸光度 [1]",
                           role_column="角色", standard_value="标准", fit="calibration",
                           fit_reason="模拟方法规定浓度和吸光度呈线性关系", formats=["pdf"])
            offer = self.app.dispatch("offer", dict(session=state["session"], choice=request))
            self.assertEqual([row[0] for row in offer["rows"]], [3, 4, 6, 8, 9, 10, 11])
            self.assertEqual([r["source_row"] for r in offer["calibration"]["excluded_rows"]], [2, 5, 7])
            self.app.dispatch("submit", submission(offer, "native"))
            result = self.finish()
            self.worker.assert_called_once()
            if case == "normal":
                self.assertEqual(result["status"], "done")
                self.assertIn("拟合参数与残差", [f["name"] for f in result["files"]])
            else:
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["files"], [])
        state = self.app.dispatch("cycle", {})
        self.assertFalse(state["calibration_demo"])

    def mock_submit(self, scenario):
        self.scenario = scenario
        self.worker.side_effect = self.fake_worker
        self.studio.allow_native = True
        offer = self.offer(preset="talk", formats=["pdf"])
        self.app.dispatch("submit", submission(offer, "native"))
        job = self.finish()
        self.worker.assert_called_once()
        OBSERVATIONS.append(
            dict(
                mock_worker=scenario,
                requested=offer["delivery"]["files"],
                status=job["status"],
                names=[f["name"] for f in job["files"]],
            )
        )
        return job

    def test_worker_handoff(self):
        self.studio.allow_native = True
        self.scenario = "ok"
        self.worker.side_effect = self.fake_worker
        for preset in STYLE:
            for formats in (["png"], ["pdf"], ["png", "pdf"]):
                with self.subTest(preset=preset, formats=formats):
                    offer = self.offer(preset=preset, formats=formats)
                    self.app.dispatch("submit", submission(offer, "native"))
                    job = self.finish()
                    self.assertEqual(job["status"], "done", job["message"])
                    expected = ["project.opju", *[f"graph.{ext}" for ext in formats]]
                    delivered = [
                        f["name"] for f in job["files"] if f["name"].startswith(("project.", "graph."))
                    ]
                    self.assertEqual(sorted(delivered), sorted(expected))
                    reviews = [f["name"] for f in job["files"] if f["name"].startswith("查看验收")]
                    self.assertCountEqual(
                        reviews, ["查看验收 " + ext.upper() for ext in ("png", "pdf") if ext not in formats]
                    )
                    OBSERVATIONS.append(
                        dict(
                            mock_worker="ok",
                            preset=preset,
                            requested=expected,
                            delivered=delivered,
                            review_links=reviews,
                            status=job["status"],
                        )
                    )
        self.assertEqual(self.worker.call_count, 9)

    def test_worker_failure(self):
        job = self.mock_submit("failure")
        self.assertEqual(job["status"], "failed")
        self.assertIn("SIMULATED worker error", job["message"])
        self.assertFalse(job["files"])

    def test_missing_opju_in_worker_manifest(self):
        self.assertEqual(self.mock_submit("incomplete")["status"], "failed")

    def test_wrong_format_in_worker_manifest(self):
        self.assertEqual(self.mock_submit("wrong_format")["status"], "failed")

    def test_wrong_worker_hash(self):
        self.assertEqual(self.mock_submit("bad_hash")["status"], "failed")

    def test_generation_and_readback_digests(self):
        cases = ["wrong_project_sha256", "missing_field:project_sha256", "missing_field:generated_sha256"]
        cases.extend("wrong_generated:" + name for name in ("project.opju", "graph.png", "graph.pdf"))
        for scenario in cases:
            with self.subTest(scenario=scenario):
                self.worker.reset_mock()
                job = self.mock_submit(scenario)
                self.assertEqual(job["status"], "failed")
                self.assertIn("回执", job["message"])
                self.assertEqual(job["files"], [])
                self.assertEqual(self.app.files, {})

    def test_wrong_worker_plan(self):
        self.assertEqual(self.mock_submit("wrong_plan")["status"], "failed")

    def test_changed_delivery_copy(self):
        self.assertEqual(self.mock_submit("changed_copy")["status"], "failed")

    def test_changed_review_png(self):
        self.assertEqual(self.mock_submit("changed_review_png")["status"], "failed")

    def test_changed_rows_at_publish(self):
        self.assertEqual(self.mock_submit("changed_rows")["status"], "failed")

    def test_changed_confirmation_at_publish(self):
        self.assertEqual(self.mock_submit("changed_confirmation")["status"], "failed")

    def test_changed_source_at_publish(self):
        self.assertEqual(self.mock_submit("changed_source")["status"], "failed")

    def test_equivalent_output_spelling_and_wrong_root(self):
        self.studio.allow_native = True
        folder = self.studio.confirm(**submission(self.offer(), "native"))
        stage = self.runs / "SIMULATED_stage"
        stage.mkdir()
        alias = stage / ".." / folder.name
        self.assertTrue(alias.samefile(folder))
        self.assertEqual(selection.revalidate(alias), selection.revalidate(folder))
        with patch.object(selection, "RUNS", stage):
            with self.assertRaises(selection.ChoiceError):
                selection.revalidate(alias)
        with patch.object(selection, "redirected", side_effect=lambda p: p == folder.parent):
            with self.assertRaises(selection.ChoiceError):
                selection.revalidate(folder)
        self.worker.assert_not_called()

    def test_revalidate_exported_rows(self):
        self.studio.allow_native = True
        folder = self.studio.confirm(**submission(self.offer(), "native"))
        selection.revalidate(folder)
        rows = folder / "rows.csv"
        rows.write_text(rows.read_text("utf-8-sig").replace("0.500", "500"), "utf-8-sig")
        with self.assertRaises(selection.ChoiceError):
            selection.revalidate(folder)

    def test_changed_after_confirmation(self):
        self.studio.allow_native = True
        for name in ("plan.json", "confirmation.json", "input_snapshot.csv", "original"):
            with self.subTest(name=name):
                folder = self.studio.confirm(**submission(self.offer(), "native"))
                if name == "original":
                    self.path.write_text(CSV.replace("-2", "20"), "utf-8-sig")
                elif name == "input_snapshot.csv":
                    (folder / name).write_text(CSV.replace("-2", "20"), "utf-8-sig")
                else:
                    saved = read(folder / name)
                    if name == "plan.json":
                        saved["appearance"]["color"] = "#FF0000"
                    else:
                        saved["selected"] = ["graph.pdf"]
                    (folder / name).write_text(json.dumps(saved), "utf-8")
                with self.assertRaises(selection.ChoiceError):
                    selection.revalidate(folder)
        self.worker.assert_not_called()

    @contextmanager
    def local_http(self):
        with web.LocalServer(self.app) as server:
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.03})
            thread.start()
            try:

                def call(key, body=None, **overrides):
                    headers = {
                        "Origin": server.origin,
                        "X-Studio": self.app.token,
                        "Content-Type": "application/json",
                        **overrides,
                    }
                    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                    try:
                        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                        conn.request(
                            "GET" if body is None else "POST",
                            self.app.prefix + key,
                            None if body is None else raw,
                            headers,
                        )
                        response = conn.getresponse()
                        return response.status, response.read()
                    finally:
                        conn.close()

                yield call
            finally:
                server.shutdown()
                thread.join(5)

    def test_role_warning_and_confirmation_round_trip(self):
        source = "身份,含量 [mg/L],吸光度 [1]\nSTD,0,0.10\nstd ,1,0.25\nSTD,2,0.30\nSTD,3,0.42\n"
        self.path.write_text(source, "utf-8")
        self.studio.load(self.path)
        q = dict(x="含量 [mg/L]", y="吸光度 [1]", data_kind="SIMULATED",
                 fit="calibration", fit_reason="模拟方法规定标准范围内吸光度与浓度呈线性",
                 role_column="身份", standard_value="STD")
        with self.local_http() as call:
            def attempt(**change):
                status, raw = call("offer", dict(session=self.studio.session_id, choice={**q, **change}))
                return status, json.loads(raw)

            status, body = attempt()
            self.assertEqual(status, 400)
            self.assertNotIn("token", body)
            alert = next(x for x in body["diagnostics"] if x["code"] == "SIMILAR_ROLES")
            self.assertNotIn("pending_seed", alert)
            self.assertEqual(alert["standard_rows"], [2, 4, 5])
            self.assertEqual(alert["similar_roles"][0]["source_rows"], [3])
            self.assertEqual(alert["similar_roles"][0]["role"], "std ")
            self.assertEqual(attempt(acknowledge_similar_roles=True)[0], 400)
            self.assertEqual(attempt(acknowledge_similar_roles=True, similar_roles_sha256="a"*64)[0], 400)
            status, offer = attempt(acknowledge_similar_roles=True,
                                    similar_roles_sha256=alert["similar_roles_sha256"])
            self.assertEqual(status, 200)
            self.assertEqual([row[0] for row in offer["rows"]], [2, 4, 5])
            self.assertEqual(call("submit", submission(offer))[0], 200)
            self.assertEqual(self.finish()["status"], "done")
            folder = self.app.folder
            request = read(folder/"confirmation.json")["request"]
            self.assertEqual(request["similar_roles_sha256"], alert["similar_roles_sha256"])
            self.assertTrue(request["acknowledge_similar_roles"])
            self.worker.assert_not_called()

    def test_report_conflicting_concentration_scale_without_token(self):
        self.path.write_text("时间 [s],甲 [mM],乙 [μM]\n0,1,1000\n1,2,2000\n", "utf8")
        self.studio.load(self.path)
        with self.local_http() as call:
            q = dict(x="时间 [s]", y=["甲 [mM]", "乙 [μM]"], y_quantity="浓度",
                     labels=["甲", "乙"], data_kind="SIMULATED", y_unit="mM")
            status, raw = call("offer", dict(session=self.studio.session_id, choice=q))
            self.assertEqual(status, 400)
            detail = json.loads(raw)
            self.assertNotIn("token", detail)
            self.assertIn("UNIT_CONFLICT", [d["code"] for d in detail["diagnostics"]])
            self.assertIsNone(self.studio.current)
            self.worker.assert_not_called()

    def test_close_acknowledged_before_shutdown(self):
        with self.local_http() as call:
            status, raw = call("close", {})
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(raw), {"closed": True})
            self.assertTrue(self.app.closing)
            self.assertTrue(self.app.close_reply.wait(2))

    def test_local_http(self):
        with self.local_http() as call:
            status, html = call("")
            self.assertEqual(status, 200)
            self.assertIn(self.app.token.encode(), html)
            self.assertNotIn(b"__STUDIO_TOKEN__", html)
            state = json.loads(call("state")[1])
            self.assertNotIn("source_ref", state["source"])
            payload = dict(session=state["session"], choice=CHOICE)
            for headers in [{"X-Studio": "stale"}, {"Origin": "null"}, {"Content-Type": "text/plain"}]:
                # Check header rejection without leaving an unread body on the socket.
                self.assertEqual(call("offer", b"", **headers)[0], 403)
            self.assertEqual(call("offer", b'{"choice":{},"choice":{}}')[0], 400)
            self.assertEqual(call("offer", {**payload, "path": "SIMULATED"})[0], 400)
            status, body = call("offer", payload)
            self.assertEqual(status, 200)
            submit = submission(json.loads(body))
            self.assertEqual(call("submit", submit)[0], 200)
            self.assertEqual(self.finish()["status"], "done")
            job = json.loads(call("status")[1])
            self.assertEqual(call("submit", submit)[0], 400)
            self.assertEqual(
                [f["name"] for f in job["files"]], ["rows.csv", "plan.json", "evidence.json"]
            )
            url = job["files"][0]["url"]
            self.assertEqual(call(url)[1], (self.app.folder / "rows.csv").read_bytes())
            (self.app.folder / "rows.csv").write_text("SIMULATED changed", "utf-8")
            self.assertEqual(call(url)[0], 400)
            self.worker.assert_not_called()

    def test_immediate_and_history_links_share_one_checked_root(self):
        # A spelling which does not need 8.3 names to be enabled on this volume.
        anchor = self.path.parent / "SIMULATED_anchor"
        anchor.mkdir()
        self.runs = anchor / ".." / self.runs.name
        self.studio = selection.Studio(self.path, runs=self.runs)
        self.app = web.App(self.studio)
        self.app.dispatch("submit", submission(self.offer()))
        job = self.finish()
        self.assertEqual(job["status"], "done")
        folder = self.app.folder
        canonical = self.runs.resolve(strict=True)
        self.assertNotEqual(self.runs, canonical)
        with self.local_http() as call:
            for ref in job["files"]:
                self.assertEqual(self.app.files[ref["url"]].root, canonical)
                self.assertEqual(call(ref["url"]), (200, (folder / ref["path"]).read_bytes()))
            detail = self.app.dispatch("inspect-run", dict(
                run_id=folder.name, scope="current", published_sha256=sha(folder / "published.json")))
            history_link = detail["files"][0]["url"]
            self.assertEqual(call(history_link)[0], 200)
            rows = folder / "rows.csv"
            original = rows.read_bytes()
            rows.write_bytes(original + b"!")
            self.assertEqual(call(history_link)[0], 400)
            rows.write_bytes(original)
            for ref in job["files"]:
                self.assertNotIn(ref["url"], self.app.files)
                self.assertNotEqual(call(ref["url"])[0], 200)
        self.worker.assert_not_called()

    def test_immediate_collection_pins_the_verified_workspace(self):
        anchor = self.path.parent / "SIMULATED_anchor"
        anchor.mkdir()
        self.runs = anchor / ".." / self.runs.name
        self.studio = selection.Studio(self.path, runs=self.runs)
        self.app = web.App(self.studio)
        result = self.mock_submit("ok")
        self.assertEqual(result["status"], "done", result["message"])
        key = result["collection"]
        self.assertEqual(self.app.access[key].root, self.runs.resolve(strict=True))
        for ref in result["files"]:
            self.assertEqual(self.app.files[ref["url"]].root, self.app.access[key].root)
        self.app.dispatch("collect-run", {"collection": key})
        other = self.runs.parent / "SIMULATED_other"
        shutil.copytree(self.runs, other)
        self.studio.runs = other
        with self.assertRaises(selection.ChoiceError):
            self.app.dispatch("collect-run", {"collection": key})
        self.studio.runs = self.runs
        self.assertNotIn(key, self.app.access)
        for ref in result["files"]:
            self.assertNotIn(ref["url"], self.app.files)

    def test_http_import_reimport_cancel_and_submit(self):
        self.studio = selection.Studio(runs=self.runs)
        self.app = web.App(self.studio)
        name = "SIMULATED_波形 β + 5% (甲).CSV"
        plain = CSV.replace("\n", "\r\n").encode("utf-8")
        raw = b"\xef\xbb\xbf" + plain
        with self.local_http() as call:
            self.assertIsNone(json.loads(call("state")[1])["source"])
            previous = None
            for round_name, content in (("bom", raw), ("repeat", raw), ("plain", plain)):
                status, state = upload(call, name, content)
                self.assertEqual(status, 200, state)
                self.assertIs(state["browser_import"], True)
                source = state["source"]
                expected = sha256(content).hexdigest()
                self.assertEqual(source["sha256"], expected)
                self.assertEqual(source["name"], name)
                self.assertTrue(source["simulated"])
                self.assertNotIn("source_ref", source)
                self.assertEqual(source["headers"], ["序列", Y, "备注", X])
                self.assertEqual(source["row_count"], 4)
                self.assertEqual(source["preview_rows"], [2, 4, 5])
                self.assertEqual([source["columns"][i]["unit"] for i in (3, 1)], ["ms", "mV"])
                stored = self.runs / "imports" / expected / name
                self.assertEqual(self.studio.path, stored)
                self.assertEqual(stored.read_bytes(), content)
                if previous is not None:
                    old_state, old_offer = previous
                    self.assertNotEqual(old_state["session"], state["session"])
                    self.assertEqual(call("submit", browser_submission(old_offer, content))[0], 400)
                    self.assertEqual(
                        call("offer", dict(session=old_state["session"], choice=CHOICE))[0], 400
                    )
                payload = dict(session=state["session"], choice=CHOICE)
                status, body = call("offer", payload)
                self.assertEqual(status, 200)
                offer = json.loads(body)
                self.assertEqual((offer["x"]["unit"], offer["y"]["unit"]), ("ms", "mV"))
                self.assertEqual(offer["rows"], [[2, 0, -2], [4, 4, 0.5], [5, 1, 3.125], [6, 1, 3.125]])
                if round_name == "repeat":
                    self.assertEqual(previous[1]["plan_id"], offer["plan_id"])
                if round_name == "plain":
                    self.assertNotEqual(previous[1]["plan_id"], offer["plan_id"])
                OBSERVATIONS.append(
                    dict(
                        http_import=round_name,
                        name=name,
                        sha256=expected,
                        byte_count=len(content),
                        original_bytes_match=True,
                        headers=source["headers"],
                        xy_units=["ms", "mV"],
                        rows=offer["rows"],
                    )
                )
                previous = state, offer
            self.assertEqual(len(list((self.runs / "imports").glob("*/*"))), 2)
            self.assertEqual((self.runs / "imports" / sha256(raw).hexdigest() / name).read_bytes(), raw)
            self.assertEqual(call("cancel", {})[0], 200)
            self.assertEqual(call("submit", browser_submission(offer, plain))[0], 400)
            self.assertEqual(list(self.runs.iterdir()), [self.runs / "imports"])
            active = json.loads(call("offer", payload)[1])
            self.assertEqual(call("submit", browser_submission(active, plain))[0], 200)
            self.assertEqual(self.finish()["status"], "done")
            self.assertEqual(call("submit", browser_submission(active, plain))[0], 400)
            folder = self.app.folder
            self.assertEqual((folder / "input_snapshot.csv").read_bytes(), plain)
            receipt = read(folder / "confirmation.json")
            self.assertEqual(receipt["source_mode"], "browser")
            self.assertEqual(receipt["source_sha256"], sha256(plain).hexdigest())
            self.assertEqual(receipt["browser_sha256"], receipt["source_sha256"])
            self.assertEqual(read(folder / "evidence.json")["native_execution"], "NOT_EXECUTED")
            self.worker.assert_not_called()

    def test_browser_refresh_requires_file_and_reselection(self):
        name = "SIMULATED_刷新.csv"
        raw = self.path.read_bytes()
        changed = raw.replace(b"0.500", b"9.125")
        with self.local_http() as call:
            status, state = upload(call, name, raw)
            self.assertEqual(status, 200)
            old_offer = self.offer()
            self.assertEqual(call("")[0], 200)
            status, body = call("state")
            self.assertEqual(status, 200)
            refreshed = json.loads(body)
            self.assertIs(refreshed["browser_import"], True)
            self.assertIs(refreshed["requires_file"], True)
            self.assertIsNone(refreshed["source"])
            self.assertIsNone(refreshed["session"])
            self.assertNotIn(state["source"]["sha256"].encode(), body)
            self.assertEqual(call("offer", dict(session=refreshed["session"], choice=CHOICE))[0], 400)
            self.assertEqual(call("submit", submission(old_offer))[0], 400)
            self.assertEqual(call("reload", {})[0], 400)
            self.assertEqual(call("submit", browser_submission(old_offer, raw))[0], 400)
            self.assertEqual(list(self.runs.iterdir()), [self.runs / "imports"])
            status, selected = upload(call, name, changed)
            self.assertEqual(status, 200)
            self.assertNotEqual(selected["session"], state["session"])
            self.assertEqual(selected["source"]["sha256"], sha256(changed).hexdigest())
            payload = dict(session=selected["session"], choice=CHOICE)
            status, body = call("offer", payload)
            self.assertEqual(status, 200)
            new_offer = json.loads(body)
            self.assertEqual(new_offer["rows"][1][2], 9.125)
            self.assertEqual(call("submit", browser_submission(new_offer, changed))[0], 200)
            self.assertEqual(self.finish()["status"], "done")
            self.assertEqual((self.app.folder / "input_snapshot.csv").read_bytes(), changed)
            OBSERVATIONS.append(
                dict(
                    http_import="refresh",
                    requires_file=True,
                    source=None,
                    session=None,
                    reload_status=400,
                    old_offer_after_reload=400,
                    reselected_status=200,
                    old_sha256=sha256(raw).hexdigest(),
                    new_sha256=sha256(changed).hexdigest(),
                )
            )
            self.worker.assert_not_called()

    def test_browser_submit_requires_current_digest(self):
        raw = self.path.read_bytes()
        changed = raw.replace(b"0.500", b"5.000")
        self.studio.allow_native = True
        with self.local_http() as call:
            self.assertEqual(upload(call, self.path.name, raw)[0], 200)
            variants = {
                "missing": {},
                "null": {"browser_sha256": None},
                "modified": {"browser_sha256": sha256(changed).hexdigest()},
                "bom_stripped": {"browser_sha256": sha256(raw.removeprefix(b"\xef\xbb\xbf")).hexdigest()},
            }
            for action in ("plan", "native"):
                for variant, fields in variants.items():
                    with self.subTest(action=action, variant=variant):
                        offer = self.offer()
                        status, body = call("submit", {**submission(offer, action), **fields})
                        self.assertEqual(status, 400)
                        self.assertIn("error", json.loads(body))
                        self.assertFalse(Path(offer["target"]).exists())
                        self.assertIsNone(self.app.worker)
                        OBSERVATIONS.append(
                            dict(
                                http_import="digest_rejected",
                                action=action,
                                variant=variant,
                                status=status,
                                worker_created=False,
                            )
                        )
            self.worker.assert_not_called()

    def test_browser_worker_revalidates_receipt(self):
        raw = self.path.read_bytes()
        self.studio.allow_native = True
        self.app.import_csv(self.path.name, raw)
        self.scenario = "ok"
        self.worker.side_effect = self.fake_worker
        self.app.dispatch("submit", browser_submission(self.offer(), raw, "native"))
        job = self.finish()
        self.assertEqual(job["status"], "done", job["message"])
        self.worker.assert_called_once()
        folder = self.app.folder
        path = folder / "confirmation.json"
        receipt = read(path)
        self.assertEqual(receipt["source_mode"], "browser")
        self.assertEqual(receipt["browser_sha256"], sha256(raw).hexdigest())
        receipt["browser_sha256"] = "0" * 64
        path.write_text(json.dumps(receipt), "utf-8")
        with self.assertRaises(selection.ChoiceError):
            selection.revalidate(folder)

    def test_path_source_rejects_browser_digest(self):
        self.assertFalse(self.studio.state()["browser_import"])
        with self.assertRaises(selection.ChoiceError):
            self.app.dispatch("submit", browser_submission(self.offer(), self.path.read_bytes()))
        self.assertFalse(self.runs.exists())
        self.worker.assert_not_called()

    def test_publication_must_use_confirmed_bytes(self):
        for action in ("plan", "native"):
            for target in ("rows.csv","plan.json","input_snapshot.csv","confirmation.json",
                           "evidence.json","source","rows_and_receipt"):
                if action == "native" and target == "evidence.json":
                    continue
                with self.subTest(action=action, target=target):
                    self.path.write_text(CSV, "utf-8-sig")
                    s = selection.Studio(self.path, runs=self.runs, allow_native=True)
                    app = web.App(s, once=True)
                    offer = app.dispatch("offer",dict(session=s.session_id,choice=CHOICE))
                    folder = s.confirm(**submission(offer,action))
                    if target=="source":
                        self.path.write_text(CSV.replace("-2","20"),"utf-8-sig")
                    elif target=="rows_and_receipt":
                        rows=folder/"rows.csv"
                        rows.write_bytes(rows.read_bytes().replace(b"0.500",b"500"))
                        receipt=read(folder/"confirmation.json")
                        receipt["rows_sha256"]=sha(rows)
                        (folder/"confirmation.json").write_text(json.dumps(receipt),"utf8")
                    elif target.endswith(".json"):
                        data=read(folder/target)
                        if target=="plan.json":
                            data["data_analysis"]["rows"][0]["y"]=22
                        else:
                            data["plan_id"]="b"*64
                        (folder/target).write_text(json.dumps(data),"utf8")
                    else:
                        (folder/target).write_bytes(b"SIMULATED altered bytes")
                    app.work(folder,action)
                    self.assertEqual(app.job["status"], "failed")
                    self.assertEqual(app.job["files"], [])
                    self.assertEqual(app.files,{})
                    self.assertFalse((folder/"delivery").exists())
        self.worker.assert_not_called()

    def test_agent_receipt_uses_local_paths_and_hashes_without_live_urls(self):
        self.app.once = True
        job = self.mock_submit("normal")
        self.assertTrue(self.app.complete)
        self.assertEqual(job["native_execution"], "FINISHED")
        self.assertEqual(job["plan_id"], read(self.app.folder / "plan.json")["plan_id"])
        self.assertEqual(self.app.files, {})
        delivered = [f["path"] for f in job["files"] if f["purpose"] == "delivery"]
        self.assertEqual(delivered, ["delivery/project.opju", "delivery/graph.pdf"])
        self.assertEqual([f["path"] for f in job["files"] if f["purpose"] == "review"], ["graph.png"])
        for f in job["files"]:
            self.assertNotIn("url", f)
            self.assertEqual(f["sha256"], sha(self.app.folder / f["path"]))

    def test_agent_prefill_session_and_clear(self):
        from studio.review import prefill
        suggestion = prefill(self.studio, CHOICE)
        self.assertIsNone(self.studio.current)
        with self.local_http() as call:
            first = json.loads(call("state")[1])
            self.assertEqual(first["proposal"]["plan_id"], suggestion["plan_id"])
            self.assertNotIn("token",first["proposal"])
            self.assertNotIn("source_ref",first["proposal"])
            offer = json.loads(call("offer",dict(session=first["session"],choice=CHOICE))[1])
            self.assertEqual(offer["plan_id"],suggestion["plan_id"])
            self.assertEqual(call("demo",{})[0],200)
            self.assertNotIn("proposal",json.loads(call("state")[1]))
            self.assertEqual(call("submit",submission(offer))[0],400)
        self.worker.assert_not_called()

    def test_wide_delivery_with_only_png_and_bad_measurements(self):
        self.worker.side_effect = self.fake_worker
        self.studio.allow_native = True
        with patch.object(web, "dependency_issue",return_value="missing PDF verification"):
            offer = self.offer(page="16:9",formats=["png"])
            self.assertIn("missing PDF",offer["native_issue"])
            with self.assertRaises(selection.ChoiceError):
                self.app.dispatch("submit",submission(offer,"native"))
        for case in ("changed_measurements","wrong_generated:layout.json","small_type","wrong_pixels","normal"):
            self.scenario=case
            with patch.object(web, "dependency_issue",return_value=""):
                offer=self.offer(page="16:9",formats=["png"])
                self.app.dispatch("submit",submission(offer,"native"))
                result=self.finish()
            if case=="normal":
                self.assertEqual(result["status"],"done")
                names={item["path"] for item in result["files"]}
                self.assertIn("layout.json",names)
                self.assertIn("graph.pdf",names)
                self.assertNotIn("origin-original.pdf",names)
                self.assertEqual({p.name for p in (self.app.folder/"delivery").iterdir()},
                                 {"graph.png","project.opju"})
            else:
                self.assertEqual(result["status"],"failed")
                self.assertFalse(result["files"])

    def test_layout_delivery_and_offline_fallback(self):
        self.worker.side_effect = self.fake_worker
        self.studio.allow_native = True
        with patch.object(web, "dependency_issue", return_value="pypdf unavailable"):
            offer = self.offer(page="85mm", formats=["pdf"])
            self.assertIn("pypdf", offer["native_issue"])
            with self.assertRaisesRegex(selection.ChoiceError, "pypdf"):
                self.app.dispatch("submit", submission(offer, "native"))
            self.worker.assert_not_called()
            self.app.dispatch("submit", submission(offer, "plan"))
            self.assertEqual(self.finish()["status"], "done")
        for case in ("wrong_generated:origin-original.pdf","changed_measurements","small_type","missing_type","normal"):
            self.worker.reset_mock()
            self.scenario = case
            with patch.object(web, "dependency_issue", return_value=""):
                offer = self.offer(page="85mm", formats=["pdf"])
                self.app.dispatch("submit", submission(offer, "native"))
                result = self.finish()
            self.worker.assert_called_once()
            if case == "normal":
                self.assertEqual(result["status"], "done")
                files = [f["name"] for f in result["files"]]
                self.assertIn("页面尺寸与字号", files)
                self.assertIn("查看 Origin 原始 PDF", files)
                self.assertEqual(sorted(p.name for p in (self.app.folder/"delivery").iterdir()),
                                 ["graph.pdf", "project.opju"])
            else:
                self.assertEqual(result["status"], "failed")
                self.assertFalse(result["files"])

    def test_style_library_and_local_override_http(self):
        with self.local_http() as call:
            def post(key, data, expected=200):
                status, raw = call(key, data)
                self.assertEqual(status, expected, raw[:280])
                return json.loads(raw)
            session = post("channels", {})["session"]
            base = dict(data_kind="SIMULATED", x="时间 [s]", y=["通道 C [mV]", "通道 A [mV]"],
                        y_quantity="电压", labels=["试样丙", "试样甲"])
            versions = []
            for number, color in enumerate(("#006D65", "#7836AB", "#B84630"), 1):
                c = dict(base, style_overrides={"y2":{"symbol":"circle", "fill":"open", "color":color}})
                p = post("offer", dict(session=session, choice=c))
                self.assertEqual(set(p["baseline"]), {"mono", "clean", "talk"})
                self.assertEqual(p["style"]["series"][0], p["baseline"]["clean"]["series"][0])
                self.assertEqual(p["style"]["series"][1]["color"], color)
                if versions:
                    self.assertEqual(science, p["digests"]["data_analysis"])
                science = p["digests"]["data_analysis"]
                save = dict(session=session, plan_id=p["plan_id"], name="SIMULATED 光谱组")
                post("save-style", dict(save, plan_id="outdated"), 400)
                saved = post("save-style", save)
                versions.append(saved)
                self.assertEqual(saved["ref"]["version"], number)
            self.assertEqual(post("list-styles", {})["styles"], versions)
            ref = versions[1]["ref"]
            edition = post("read-style", dict(ref=ref))
            self.assertEqual(edition["slots"][1]["color"], "#7836AB")
            self.assertNotIn("试样丙", json.dumps(edition, ensure_ascii=False))
            post("read-style", dict(ref={**ref,"sha256":"0"*64}), 400)
            single = dict(data_kind="SIMULATED", x=base["x"], y=base["y"][0], style_ref=ref)
            post("offer", dict(session=session,choice=single), 400)
            another = dict(base, labels=["一号","二号"], style_ref=ref, formats=["pdf"])
            replay = post("offer", dict(session=session, choice=another))
            self.assertEqual(replay["style"]["series"][1]["color"], "#7836AB")
            self.assertEqual(replay["style"]["style_ref"], ref)
            self.assertEqual(replay["legend"][0]["label"], "一号")
            self.assertEqual(replay["delivery"]["formats"], ["pdf"])
            self.assertEqual(replay["digests"]["data_analysis"], science)
            self.assertIn(post("submit", submission(replay))["status"], ("running", "done"))
            self.assertEqual(self.finish()["status"], "done")
        self.worker.assert_not_called()

    def test_page_through_all_reviewed_rows_with_original_tokens(self):
        rows = [f"{n},0.{n:03d},备注,{90-n}" for n in range(85)]
        raw = (HEADER + "\n".join(rows) + "\n").encode("utf8")
        with self.local_http() as call:
            status, state = upload(call, self.path.name, raw)
            self.assertEqual(status, 200)
            payload = dict(session=state["session"], page=1)
            self.assertEqual(call("source-page", payload)[0], 400)
            payload["browser_sha256"] = sha256(raw).hexdigest()
            all_rows = []
            for index, length in enumerate([40,40,5],1):
                status, body = call("source-page", dict(payload, page=index))
                self.assertEqual(status,200,body[:180])
                result = json.loads(body)
                self.assertEqual((result["page"], result["count"], result["pages"]), (index,85,3))
                self.assertEqual(len(result["rows"]),length)
                all_rows.extend(result["rows"])
            self.assertEqual(all_rows, [[i,*row.split(",")] for i,row in enumerate(rows,2)])
            for bad in (dict(page=0),dict(page=4),dict(page=True),dict(page="1"),
                        dict(session="stale"),dict(browser_sha256="bad"),dict(path="other.csv")):
                self.assertEqual(call("source-page",{**payload,**bad})[0],400)
            self.studio.path.write_bytes(raw.replace(b"0.003", b"9.000"))
            self.assertEqual(call("source-page",payload)[0],400)
            self.assertEqual(call("demo",{})[0],200)
            self.assertEqual(call("source-page",payload)[0],400)
        self.worker.assert_not_called()

    def test_source_page_keeps_multiline_record_numbers(self):
        session = self.studio.session_id
        result = self.app.dispatch("source-page", dict(session=session,page=1))
        self.assertEqual([r[0] for r in result["rows"]],[2,4,5,6])
        with self.path.open(encoding="utf-8-sig", newline="") as f:
            self.assertEqual(result["rows"][0][3], list(csv.reader(f))[1][2])
        self.path.write_bytes(b"SIMULATED replacement")
        with self.assertRaises(ValueError):
            self.app.dispatch("source-page", dict(session=session,page=1))

    def test_workbook_http_select_change_and_snapshot(self):
        from studio.workbook_demo import example_workbook
        raw, ranges = example_workbook()
        headers = {"Content-Type":web.XLSX_MIME,
                   "X-Workbook-Name":quote("SIMULATED_原始表 + 2.xlsx", safe="")}
        with self.local_http() as call:
            status, body = call("import-xlsx", raw, **headers)
            self.assertEqual(status, 200, body[:200])
            initial = json.loads(body)
            self.assertTrue(initial["browser_import"])
            self.assertEqual(initial["source"]["format"], "xlsx")
            self.assertIsNone(initial["source"]["cell_range"])
            self.assertEqual(len(initial["source"]["sheets"]), 3)
            refresh = json.loads(call("state")[1])
            self.assertIsNone(refresh["source"])
            self.assertTrue(refresh["requires_file"])
            area = dict(session=initial["session"], sheet="升降温", cell_range="C4:F14")
            self.assertEqual(call("range", area)[0], 400)
            self.assertEqual(call("range", dict(area, browser_sha256="0"*64))[0], 400)
            area["browser_sha256"] = sha256(raw).hexdigest()
            self.assertEqual(call("range", dict(area, path="other.xlsx"))[0], 400)
            self.assertEqual(call("range", dict(area, cell_range="C1:F90"))[0], 400)
            status, body = call("range", area)
            self.assertEqual(status, 200, body[:200])
            source = json.loads(body)
            self.assertNotEqual(source["session"], initial["session"])
            self.assertEqual(source["source"]["column_letters"], list("CDEF"))
            self.assertEqual(source["source"]["preview_rows"], [5,6,7])
            request = dict(session=source["session"], page=1, browser_sha256=sha256(raw).hexdigest())
            status, body = call("source-page", request)
            self.assertEqual(status, 200, body[:200])
            self.assertEqual(json.loads(body)["rows"][-1], [14,"降温","290","0.92","0.05"])
            xy = dict(data_kind="SIMULATED", x="温度 [K]", y="电压 [mV]")
            status, body = call("offer", dict(session=source["session"], choice=xy))
            self.assertEqual(status, 200, body[:200])
            prior = json.loads(body)
            self.assertEqual(prior["x"]["header_cell"], "D4")
            self.assertEqual(prior["cell_refs"][0], ["C5","D5","E5","F5"])
            area.update(session=source["session"], sheet="标准曲线")
            self.assertEqual(call("range", dict(area, browser_sha256="bad"))[0], 400)
            status, body = call("range", area)
            self.assertEqual(status, 200, body[:200])
            current = json.loads(body)
            self.assertTrue(current["browser_import"])
            self.assertNotEqual(current["source"]["range_sha256"], prior["range_sha256"])
            self.assertEqual(call("submit", browser_submission(prior, raw))[0], 400)
            choice = dict(data_kind="SIMULATED", x="浓度 [mg/L]", y="吸光度 [1]",
                          fit="calibration", role_column="角色", standard_value="标准",
                          fit_reason="模拟方法规定标准范围内吸光度与浓度呈线性")
            status, body = call("offer", dict(session=current["session"], choice=choice))
            self.assertEqual(status, 200, body[:200])
            plan = json.loads(body)
            self.assertEqual(plan["calibration"]["standard_rows"], [6,7,9,11,12,13,14])
            self.assertEqual(call("submit", browser_submission(plan, raw))[0], 200)
            self.assertEqual(self.finish()["status"], "done")
            self.assertEqual((self.app.folder/"input_snapshot.xlsx").read_bytes(), raw)
            self.assertFalse((self.app.folder/"input_snapshot.csv").exists())
            self.assertEqual(read(self.app.folder/"plan.json")["data_analysis"]["sheet"], "标准曲线")
        self.worker.assert_not_called()

    def test_workbook_http_rejects_wrong_file_and_media(self):
        from studio.workbook_demo import example_workbook
        raw, _ = example_workbook()
        with self.local_http() as call:
            for name in ("file.csv", "tmp/file.xlsx", "CON.xlsx", "../source.xlsx", "book.xlsm"):
                fields = {"Content-Type":web.XLSX_MIME, "X-Workbook-Name":quote(name, safe="")}
                self.assertEqual(call("import-xlsx", raw, **fields)[0], 400)
            fields = {"Content-Type":web.XLSX_MIME, "X-Workbook-Name":"table.xlsx"}
            self.assertEqual(call("import-xlsx", b"broken", **fields)[0], 400)
            self.assertEqual(call("import-xlsx", b"", **{"Content-Type":"text/csv"})[0], 403)
            self.assertEqual(call("import", b"", **fields)[0], 403)
            self.assertFalse(self.runs.exists())
        self.worker.assert_not_called()

    def test_http_import_invalid_input(self):
        name = "SIMULATED_不能写入.csv"
        raw = CSV.encode("utf-8")
        old_offer = self.offer()
        with self.local_http() as call:
            for headers in (
                {"X-Studio": "stale"},
                {"Origin": "null"},
                {"Content-Type": "application/json"},
            ):
                self.assertEqual(upload(call, name, b"", **headers)[0], 403)
            for invalid in (
                "",
                "../" + name,
                "目录/" + name,
                "目录\\" + name,
                " " + name,
                "SIMULATED_文件.txt",
                "SIMULATED_冒号:文件.csv",
                "SIMULATED_换\n行.csv",
            ):
                with self.subTest(invalid=invalid):
                    status, error = upload(call, invalid, raw)
                    self.assertEqual(status, 400)
                    self.assertIn("文件名", error["error"])
                    OBSERVATIONS.append(dict(http_import="invalid_basename", name=invalid, status=status))
            for label, content, hint in (
                ("empty", b"", "空"),
                ("invalid_utf8", b"\xff\xfe" + raw, "UTF-8"),
            ):
                status, error = upload(call, name, content)
                self.assertEqual(status, 400)
                self.assertIn(hint, error["error"])
                OBSERVATIONS.append(dict(http_import=label, status=status, reason=error["error"]))
            self.assertEqual(call("submit", submission(old_offer))[0], 400)
            self.assertEqual(self.studio.path, self.path)
            self.assertFalse(self.runs.exists())
            self.worker.assert_not_called()

    def test_http_import_rejects_changed_copy(self):
        raw = self.path.read_bytes()
        with self.local_http() as call:
            self.assertEqual(upload(call, self.path.name, raw)[0], 200)
            stored = self.studio.path
            modified = raw.replace(b"0.500", b"0.999")
            stored.write_bytes(modified)
            status, error = upload(call, self.path.name, raw)
            self.assertEqual(status, 400)
            self.assertIn("副本", error["error"])
            self.assertEqual(stored.read_bytes(), modified)
            self.assertEqual(self.path.read_bytes(), raw)
            self.worker.assert_not_called()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, help="Write a new SIMULATED_* report outside the checkout")
    args = parser.parse_args()
    if args.record is None:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
    folder = args.record.resolve()
    if folder.is_relative_to(ROOT) or not folder.name.startswith("SIMULATED"):
        parser.error("Use a new SIMULATED_<unique> directory outside the checkout")
    folder.mkdir(parents=True, exist_ok=False)
    paths = [Path(__file__), web.HTML, web.LAUNCHER, Path(web.__file__), Path(selection.__file__)]
    paths += [ROOT / "studio" / f"{name}.py" for name in ("agent_entry", "source", "plan")]
    before = {str(path.relative_to(ROOT)): sha(path) for path in paths}
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(UIContract)
    with (folder / "tests.log").open("x", encoding="utf-8") as log:
        result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    summary = dict(
        data_kind="SIMULATED",
        native_execution="NOT_EXECUTED",
        monitored_attempts=ATTEMPTS,
        worker="mock only",
        checks=result.testsRun,
        failures=[t.id() for t, _ in result.failures],
        errors=[t.id() for t, _ in result.errors],
        observations=OBSERVATIONS,
        sha256=before,
        stable=all(sha(ROOT / key) == value for key, value in before.items()),
    )
    selection.persist(folder / "summary.json", summary)
    print((folder / "tests.log").read_text("utf-8"))
    sys.exit(0 if result.wasSuccessful() and summary["stable"] else 1)
