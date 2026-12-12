"""No COM activation. Test the public native worker at both trust boundaries."""
from __future__ import annotations

from contextlib import nullcontext
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio import guard, native, selection


class FakeHost:
    """Owns a fake server only. No native runtime or registry access."""

    def __init__(self):
        self.program = Path(sys.executable)
        self.exits = 0
        self.alive = False
        self.pid = 110
        self.competing = False
        self.project = "UNTITLED"
        self.proxy = SimpleNamespace(thisown=False, Exit=self.exit)
        self.op = SimpleNamespace(
            po=SimpleNamespace(_app=None, GetPages=lambda: []),
            path=lambda kind: str(self.program.parent) if kind == "e" else "",
            get_lt_str=lambda _: self.project,
            pages=lambda _: [],
            lt_float=lambda _: 10.350243,
        )

    def prepare(self):
        pass

    def activate(self):
        self.alive = True
        return self.proxy

    def server_pid(self, raw):
        return self.pid

    def bind(self, raw):
        self.op.po._app = raw
        return self.op

    def unbind(self):
        self.op.po._app = None

    def exit(self, release):
        self.exits += 1
        self.alive = False

    def clock(self):
        return 9

    def snapshot(self):
        row = dict(pid=110, creation_filetime=10, executable_path=str(self.program))
        if self.competing:
            return [row, dict(row, pid=111)]
        return [row] if self.alive else []

    def pin(self, row, verify):
        verify(row)
        return 3

    def exited(self, handle, timeout):
        return not self.alive

    def release(self, handle):
        pass


class NativeContract(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="SIMULATED-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.host = FakeHost()
        self.session = guard.GuardedSession(self.root, table=self.host, host=self.host, enabled=True)

    def test_exit_exactly_once(self):
        with self.session as session:
            session.check("test")
        self.session.close()
        self.assertEqual(self.host.exits, 1)

    def test_existing_project_untouched(self):
        self.host.alive = True
        with self.assertRaises(RuntimeError):
            self.session.__enter__()
        self.assertEqual(self.host.exits, 0)
        self.assertFalse(any(e["event"] == "activate" for e in self.session.events))

    def test_wrong_proxy_is_never_closed(self):
        self.host.pid = 111
        with self.assertRaises(RuntimeError):
            self.session.__enter__()
        self.assertEqual(self.host.exits, 0)

    def test_transient_identity_failure_stays_revoked(self):
        with self.assertRaises(RuntimeError):
            with self.session as session:
                self.host.competing = True
                with self.assertRaises(RuntimeError):
                    session.check("before-mutation")
                self.host.competing = False
                session.check("retry")
        self.assertEqual(self.host.exits, 0)

    def test_wrong_project_not_closed(self):
        with self.assertRaises(RuntimeError):
            with self.session:
                self.host.project = "SomeOtherProject"
        self.assertEqual(self.host.exits, 0)

    def test_source_reconciliation_precedes_activation(self):
        s = selection.Studio(selection.DEMO, runs=self.root)
        h = s.source["headers"]
        offer = s.offer(s.session_id, dict(x=h[1], y=h[2], data_kind="SIMULATED"))
        out = s.confirm(offer["token"], offer["plan_id"], "plan")
        plan = json.loads((out / "plan.json").read_text(encoding="utf8"))
        plan["data_analysis"]["rows"][0]["x"] += 1
        with self.assertRaises(ValueError):
            native.validate_xy(plan, out)

    def test_replacement_during_close_never_reaches_delivery(self):
        # The placeholders below are temporary bytes, never Origin artifacts.
        for name in ("project.opju", "graph.png", "graph.pdf"):
            with self.subTest(name=name):
                s = selection.Studio(selection.DEMO, runs=self.root, allow_native=True)
                h = s.source["headers"]
                offer = s.offer(s.session_id, dict(x=h[1], y=h[2], data_kind="SIMULATED"))
                out = s.confirm(offer["token"], offer["plan_id"], "native")
                receipt = selection.file_hash(out / "confirmation.json")

                class Worker:
                    used = False
                    cleanup = dict(api_close="passed", exit_attempts=1)
                    op = SimpleNamespace(lt_float=lambda _: 10.350243)

                    def __enter__(self):
                        return self

                    def __exit__(self, *_):
                        (out / name).write_bytes(b"changed")

                def fake_exercise(session, folder, plan):
                    generated = {}
                    for path in ("project.opju", "graph.png", "graph.pdf"):
                        (folder / path).write_bytes(b"SIMULATED")
                        generated[path] = selection.file_hash(folder / path)
                    return dict(generated_sha256=generated, project_sha256=generated["project.opju"])

                with patch.object(selection, "RUNS", self.root), patch.object(
                    guard, "single_worker", nullcontext
                ), patch.object(native, "checked_session", return_value=Worker()), patch.object(
                    native, "exercise", fake_exercise
                ):
                    with self.assertRaisesRegex(ValueError, "文件变化"):
                        native.run(out, receipt)
                self.assertFalse((out / "delivery").exists())
                self.assertEqual(json.loads((out / "evidence.json").read_text("utf8"))["status"], "failed")


if __name__ == "__main__":
    unittest.main()
