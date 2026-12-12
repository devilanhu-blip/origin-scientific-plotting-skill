"""SIMULATED agent-to-picker checks. All cases run without native activation."""
from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import launch
from studio import review, web
from studio.selection import ChoiceError, Studio, file_hash
from studio.workbook_demo import example_workbook, BOOK_NAME

BASIC = dict(data_kind="SIMULATED", x="时间 [s]", y=["通道 C [mV]", "通道 A [mV]"],
             y_quantity="电压", x_unit="s", y_unit="mV", labels=["丙","甲"],
             style_overrides={"y2":{"color":"#A44C65","symbol_size":8}}, formats=["pdf"], page="85mm")


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(prefix="SIMULATED_review_")
        self.addCleanup(self.tmp.cleanup)
        self.parent = Path(self.tmp.name)
        self.csv = ROOT/"examples/SIMULATED_sensor_channels.csv"
        self.book = self.parent/BOOK_NAME
        self.book.write_bytes(example_workbook()[0])
        self.proposal = self.parent/"SIMULATED_review.json"
        self.runs = self.parent/"runs"

    def test_cli_prefill_cancels_server_token(self):
        self.proposal.write_text(json.dumps({**BASIC,"expected_sha256":file_hash(self.csv)}), encoding="utf8")
        with patch.object(web, "serve", return_value=0) as serve, patch.object(
            launch, "native_issue", side_effect=AssertionError("Native check in preview")
        ):
            result = launch.main(["--once","--review",str(self.proposal),str(self.csv),"--no-browser"])
        self.assertEqual(result, 0)
        studio = serve.call_args.args[0]
        self.assertIsNone(studio.current)
        session, suggestion = studio.proposal
        self.assertEqual(session, studio.session_id)
        self.assertEqual(suggestion["explicit_units"], {"x_unit":"s", "y_unit":"mV"})
        self.assertTrue({"token","source_ref","path","target","rows"}.isdisjoint(suggestion))
        self.assertEqual(suggestion["delivery"]["page"], "85mm")
        self.assertEqual(suggestion["style"]["series"][1]["symbol_size"], 8)
        with self.assertRaises(ChoiceError):
            studio.confirm("",suggestion["plan_id"],"native")
        offer = studio.offer(session, BASIC)
        self.assertEqual(offer["plan_id"], suggestion["plan_id"])
        self.assertFalse(studio.enabled())

    def test_mixed_standards_in_workbook(self):
        s = Studio(self.book, runs=self.runs)
        proposal = dict(data_kind="SIMULATED", sheet="标准曲线",cell_range="C4:F14",
                        x="浓度 [mg/L]",y="吸光度 [1]",fit="calibration",role_column="角色",
                        standard_value="标准",fit_reason="模拟方法规定标准范围内作线性校准")
        seed = review.prefill(s,proposal)
        self.assertEqual(seed["fit"]["standard_value"], "标准")
        self.assertEqual(seed["x"]["header_cell"], "E4")
        self.assertIsNone(s.current)
        with self.assertRaisesRegex(ChoiceError, "选区"):
            review.prefill(Studio(self.book, runs=self.runs), {**proposal,"expected_range_sha256":"0"*64})
        self.assertFalse(self.runs.exists())

    def test_reject_file_or_scope_mismatch(self):
        for payload in (dict(BASIC, expected_sha256="0"*64), dict(BASIC, sheet="Data"),
                        dict(BASIC, data_kind="MEASURED"), dict(BASIC, data_kind="PROCESSED"),
                        dict(BASIC, formats=["png"])):
            with self.subTest(fields=list(payload)), self.assertRaises(ChoiceError):
                review.prefill(Studio(self.csv, runs=self.runs), payload)
        self.assertFalse(self.runs.exists())

    def test_review_object_is_not_a_command_or_path(self):
        for content in ('{"x":"first","x":"second"}', '[]', '{"x":NaN}', '{"path":"SIMULATED.csv"}',
                        '{"action":"native"}', '{"worker":"123"}', '{"native_authorized":true}',
                        '{"x":"'+"x"*review.MAX_REQUEST+'"}'):
            self.proposal.write_text(content, encoding="utf8")
            with self.subTest(prefix=content[:24]), self.assertRaises(ChoiceError):
                review.read_request(self.proposal)
        self.assertFalse(self.runs.exists())

    def test_review_does_not_override_worker_or_diagnostic_modes(self):
        with patch.object(web,"serve",side_effect=AssertionError("No page should be served")):
            for args in (["--review",str(self.proposal)], ["--doctor","--native"],
                         ["--doctor",str(self.csv)],["--doctor","--review",str(self.proposal)],
                         ["--worker","PROCESSED_20261201_000000_31415926","--native","--review",str(self.proposal)]):
                with self.subTest(args=args[:1]), redirect_stderr(StringIO()), self.assertRaises(SystemExit) as err:
                    launch.main(args)
                self.assertEqual(err.exception.code,2)


if __name__ == "__main__":
    unittest.main()
