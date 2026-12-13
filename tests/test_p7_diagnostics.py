"""SIMULATED, fully substituted diagnostic contracts. Never probe the running host."""
import argparse
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
OUTPUT = ROOT / "acceptance/P7"
CASES = []
BLOCKED = []
PRIVATE = r"SIMULATED-PRIVATE-HOST C:\SIMULATED-PRIVATE-USER\license\key-123 PID=7654321"


def deny_probes(event, args):
    if event == "import" and args[0].lower().startswith((
        "studio.guard", "studio.native", "origin", "pyorigin", "win32com", "comtypes",
        "pythoncom", "pypdf", "psutil", "getpass", "winreg",
    )):
        BLOCKED.append([event, args[0]])
    elif event.startswith(("subprocess.Popen", "winreg.", "socket.connect", "os.startfile", "os.system",
                          "ctypes.dlopen", "os.getlogin")):
        BLOCKED.append([event])
    else:
        return
    raise AssertionError("Unexpected probe during the simulated test")


if __name__ == "__main__":
    sys.addaudithook(deny_probes)

from studio import diagnostics as diag


class MetadataOnly(unittest.TestCase):
    def setUp(self):
        OUTPUT.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(prefix="SIMULATED_doctor_", dir=OUTPUT)
        self.addCleanup(temp.cleanup)
        self.fake = Path(temp.name)
        self.files = self.fake / "studio"
        self.files.mkdir()
        for name in (*diag.OFFLINE_FILES, *diag.NATIVE_FILES):
            (self.files / name).write_text("SIMULATED marker", "ascii")
        self.enterContext(patch.object(diag,"__file__",str(self.files/"diagnostics.py")))
        self.system = SimpleNamespace(
            implementation=SimpleNamespace(name="cpython"), platform="win32", maxsize=2**63-1,
            version_info=(3,12,15), getwindowsversion=lambda:SimpleNamespace(major=10,minor=0,build=26300))
        self.enterContext(patch.object(diag,"sys",self.system))
        self.platform = self.enterContext(patch.object(diag,"sysconfig",
            SimpleNamespace(get_platform=Mock(return_value="win-amd64"))))
        self.versions = dict(diag.TESTED_PACKAGES)
        self.lookup = self.enterContext(patch.object(diag,"find_spec",return_value=object()))
        self.version = self.enterContext(patch.object(diag.metadata,"version",side_effect=self.versions.get))
        self.registration = Mock(return_value=PRIVATE)
        self.build = Mock(return_value=(10,3,5,243))
        self.sessions = Mock(return_value=[])
        self.processes = Mock(return_value=SimpleNamespace(snapshot=self.sessions))
        self.enterContext(patch.dict(sys.modules, {
            "studio.guard":SimpleNamespace(registered_program=self.registration),
            "studio.guard_windows":SimpleNamespace(file_version=self.build,_ProcessTable=self.processes),
        }))

    def report(self, tag, *, native=False, offline=True, layout=False):
        result = diag.doctor()
        text = json.dumps(result,ensure_ascii=False,allow_nan=False)
        for fragment in ("SIMULATED-PRIVATE", "7654321", "key-123", "raw_error", "session_identity",
                         "executable_path", '"pid"', "C:\\", str(self.fake)):
            self.assertNotIn(fragment,text)
        self.assertFalse(result["license_checked"])
        self.assertEqual(result["native_execution"],"NOT_EXECUTED")
        self.assertEqual(result["native"]["status"],"PRECHECK_OK" if native else "BLOCKED")
        self.assertEqual(result["layout_85mm"]["status"],"PRECHECK_OK" if layout else "BLOCKED")
        self.assertEqual(result["layout_16_9"]["status"],"PRECHECK_OK" if layout else "BLOCKED")
        self.assertEqual(result["offline"]["status"],"AVAILABLE" if offline else "BLOCKED")
        for section in ("offline","native","layout_85mm"):
            reasons = result[section]["blockers"]
            self.assertEqual(bool(reasons),result[section]["status"]=="BLOCKED")
            self.assertTrue(all(d["reason"] and d["action"] and d["code"] for d in reasons))
        CASES.append(dict(kind="SIMULATED",scenario=tag,report=result))
        return result

    def test_metadata_only_and_tested_build(self):
        result = self.report("tested",native=True,layout=True)
        self.assertEqual(result["python"],dict(implementation="CPython",version="3.12.15",bits=64))
        self.assertEqual(result["platform"]["version"], "10.0.26300")
        self.assertEqual(result["origin"]["file_version"], "10.3.5.243")
        self.assertEqual(result["origin"]["build_status"],"TESTED")
        self.assertIs(result["origin"]["existing_session"],False)
        self.assertEqual(self.build.call_count,1)
        self.assertEqual(self.sessions.call_count,1)
        self.assertEqual({call.args[0] for call in self.lookup.call_args_list},set(diag.TESTED_PACKAGES))
        self.assertTrue(all(v["status"]=="TESTED" for v in result["dependencies"].values()))

    def test_launcher_takes_only_explicit_doctor(self):
        import launch
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(launch.main(["--doctor"]),0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["schema"],"studio.doctor/1")
        self.assertEqual(result["native_execution"],"NOT_EXECUTED")
        self.assertNotIn("SIMULATED-PRIVATE", output.getvalue())
        self.registration.assert_called_once()
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            launch.main(["--doctor","--native"])
        self.registration.assert_called_once()

    def test_dependency_manifest_and_pdf_isolation(self):
        expected = {}
        for name in ("requirements-native.txt","requirements-layout.txt"):
            for line in (ROOT/name).read_text("utf8").splitlines():
                if line.strip() and not line.startswith("#"):
                    key, value = line.split()[0].split("==")
                    expected[key] = value
        self.assertEqual(expected, diag.TESTED_PACKAGES)
        for name in expected:
            with self.subTest(package=name):
                self.lookup.side_effect = lambda item: None if item == name else object()
                result = self.report(name+" missing", native=name=="pypdf")
                self.assertEqual(result["dependencies"][name]["status"],"MISSING")
                self.lookup.side_effect = None
                self.versions[name] = "99.8.7"
                result = self.report(name+" unverified",native=name=="pypdf")
                self.assertEqual(result["dependencies"][name]["status"],"UNVERIFIED")
                self.versions[name]=expected[name]

    def test_session_unknown_busy_and_build_mismatch(self):
        self.sessions.return_value=[dict(pid=7654321,executable_path=PRIVATE,identity_error=PRIVATE)]
        self.assertIs(self.report("busy")["origin"]["existing_session"], True)
        self.sessions.side_effect=OSError(PRIVATE)
        self.assertIsNone(self.report("session unreadable")["origin"]["existing_session"])
        self.sessions.side_effect=None
        self.sessions.return_value=[]
        self.build.return_value=(10,3,5,244)
        self.assertEqual(self.report("different build")["origin"]["build_status"], "UNVERIFIED")
        self.build.side_effect=PermissionError(PRIVATE)
        self.assertEqual(self.report("build unreadable")["origin"]["build_status"], "UNKNOWN")
        self.registration.side_effect=FileNotFoundError(PRIVATE)
        self.assertEqual(self.report("unregistered")["origin"]["registration"],"MISSING")
        self.registration.side_effect=PermissionError(PRIVATE)
        self.assertEqual(self.report("registration unreadable")["origin"]["registration"],"UNKNOWN")

    def test_unverified_platform_or_python(self):
        self.system.platform="linux"
        self.platform.get_platform.return_value="linux-x86_64"
        self.assertEqual(self.report("linux")["origin"]["registration"],"NOT_APPLICABLE")
        self.registration.assert_not_called()
        self.sessions.assert_not_called()
        self.system.platform="win32"
        self.platform.get_platform.return_value="win-arm64"
        self.report("arm64")
        self.platform.get_platform.return_value="win-amd64"
        self.system.maxsize=2**31-1
        self.report("32 bit")
        self.system.maxsize=2**63-1
        self.system.version_info=(3,11,9)
        self.report("untested Python",offline=False)
        self.system.version_info=(3,12,10)
        self.system.implementation.name="pypy"
        self.report("untested interpreter",offline=False)

    def test_redaction_and_failed_queries(self):
        self.system.getwindowsversion=Mock(side_effect=OSError(PRIVATE))
        self.assertIsNone(self.report("unreadable Windows version")["platform"]["version"])
        self.system.getwindowsversion=lambda:SimpleNamespace(major=10,minor=0,build=26300)
        self.versions["OriginExt"]="1.2.5+"+PRIVATE
        self.assertIsNone(self.report("private metadata")["dependencies"]["OriginExt"]["version"])
        self.version.side_effect=RuntimeError("raw_error "+PRIVATE)
        self.lookup.side_effect=RuntimeError("raw_error "+PRIVATE)
        self.build.return_value=(10,3,5,PRIVATE)
        self.platform.get_platform.return_value=PRIVATE
        self.system.getwindowsversion=Mock(side_effect=OSError(PRIVATE))
        result = self.report("multiple failures")
        self.assertTrue(all(p["status"]=="UNKNOWN" for p in result["dependencies"].values()))
        self.assertEqual(result["origin"]["build_status"],"UNKNOWN")
        self.assertEqual(result["platform"]["architecture"],"unknown")
        self.lookup.side_effect=None
        self.version.side_effect=diag.metadata.PackageNotFoundError(PRIVATE)
        result=self.report("missing metadata")
        self.assertTrue(all(p["status"]=="UNKNOWN" for p in result["dependencies"].values()))

    def test_missing_components(self):
        self.assertIn("review.py",diag.OFFLINE_FILES)
        for name in ("native.py","native_fit.py","native_errors.py","guard.py","guard_windows.py","review.py"):
            with self.subTest(name=name):
                path = self.files/name
                path.unlink()
                result=self.report("component missing "+name,offline=name!="review.py")
                code="OFFLINE_COMPONENTS" if name=="review.py" else "NATIVE_COMPONENTS"
                self.assertIn(code,[r["code"] for r in result["native"]["blockers"]])
                path.write_text("SIMULATED marker","ascii")

    def test_preview_never_probes(self):
        from studio.agent_entry import prepare
        from studio.selection import Studio
        path = ROOT / "examples/SIMULATED_sensor_response.csv"
        choice = dict(data_kind="SIMULATED", x="输入电压 (mV)", y="电流 (μA)")
        result = prepare(path, choice)
        self.assertEqual(result["status"],"PLAN_READY")
        studio = Studio(path,runs=self.fake/"runs")
        offer = studio.offer(studio.session_id,choice)
        studio.confirm(offer["token"],offer["plan_id"],"plan")
        for stub in (self.lookup,self.version,self.registration,self.build,self.sessions):
            stub.assert_not_called()


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record",type=Path)
    args=parser.parse_args()
    if args.record is None:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
    folder=args.record.resolve()
    if folder.parent != OUTPUT.resolve() or not folder.name.startswith("SIMULATED_"):
        parser.error("Choose an unused acceptance/P7/SIMULATED_* directory")
    folder.mkdir(parents=True)
    with (folder/"tests.log").open("x",encoding="utf8") as log:
        result=unittest.TextTestRunner(stream=log,verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(MetadataOnly))
    with (folder/"metadata-only.json").open("x",encoding="utf8") as out:
        json.dump(dict(kind="SIMULATED",actual_host_probed=False,cases=CASES,blocked=BLOCKED),
                  out,ensure_ascii=False,allow_nan=False,indent=2)
    print((folder/"tests.log").read_text("utf8"))
    sys.exit(0 if result.wasSuccessful() and not BLOCKED else 1)
