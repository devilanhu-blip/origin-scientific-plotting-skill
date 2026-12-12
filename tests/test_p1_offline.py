"""SIMULATED inputs for the Studio A offline API and CLI."""
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

# Isolated unittest discovery places tests/ on sys.path, but omits its parent.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.agent_entry import main, prepare, revise_plan

X = "采样时刻 (s)"
Y = "响应电压 (V)"
REQUEST = dict(x=X, y=Y, data_kind="SIMULATED")
POINTS = [(0, 0), (3, 1.25), (1, 0.5), (3, 1.5), (2, 0.75), (2, 0.75)]
HEADER = f"备注,{Y},{X}\n"
SAMPLE = HEADER + "".join(f",{y},{x}\n" for x, y in POINTS)
UNIT_CASES = [
    ("桥路偏压（样品甲）", None, "NEEDS_CONFIRMATION", None),
    ("桥路偏压（样品甲）", "mV", "PLAN_READY", "mV"),
    ("桥路偏压 (mV) [V]", None, "REJECTED", None),
    ("桥路偏压 (mV) [V]", "V", "REJECTED", None),
    ("桥路偏压 [V]（mV）", "mV", "REJECTED", None),
    ("桥路偏压 / mV [V]", None, "REJECTED", None),
    ("桥路偏压 (上行) (mV)", None, "PLAN_READY", "mV"),
    ("桥路偏压 [待确认]", None, "NEEDS_CONFIRMATION", None),
    ("桥路偏压 [待确认]", "mV", "PLAN_READY", "mV"),
    ("桥路偏压", "待确认", "NEEDS_CONFIRMATION", None),
    ("桥路偏压（mV）", None, "PLAN_READY", "mV"),
    ("位移 [µm]", None, "PLAN_READY", "µm"),
    ("热导率 (W/(m·K))", None, "PLAN_READY", "W/(m·K)"),
    ("热导率 / W/(m·K)", None, "PLAN_READY", "W/(m·K)"),
    ("热导率 [W/(m·K)]", None, "PLAN_READY", "W/(m·K)"),
    ("浓度 (mg/L)", None, "PLAN_READY", "mg/L"),
    ("相对量 [1]", None, "PLAN_READY", "1"),
    ("通道 (sample)", None, "NEEDS_CONFIRMATION", None),
    ("通道 (12)", None, "NEEDS_CONFIRMATION", None),
]


def canonical_digest(obj):
    text = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(text.encode()).hexdigest()


class OfflineTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "SIMULATED_非升序 样本.csv"
        self.path.write_text(SAMPLE, "utf-8-sig")

    def receipt(self, status="PLAN_READY", **kwargs):
        result = prepare(self.path, {**REQUEST, **kwargs})
        self.assertEqual(status, result["status"], result["diagnostics"])
        self.assertEqual(result["native_execution"], "NOT_EXECUTED")
        if result["plan"] is not None:
            self.assertFalse(result["plan"]["execution"]["native_authorized"])
        return result

    def test_exact_rows_source_and_chart(self):
        before = self.path.read_bytes()
        info = prepare(self.path)
        self.assertEqual(info["status"], "NEEDS_CONFIRMATION")
        self.assertIsNone(info["plan"])
        self.assertEqual(info["source"]["sha256"], sha256(before).hexdigest())
        ready = self.receipt(expected_sha256=info["source"]["sha256"])
        data = ready["plan"]["data_analysis"]
        self.assertEqual(data["headers"], ["备注", Y, X])
        self.assertEqual([data[k]["column"] for k in ("x", "y")], [3, 2])
        self.assertEqual([data[k]["unit"] for k in ("x", "y")], ["s", "V"])
        self.assertEqual([(p["x"], p["y"]) for p in data["rows"]], POINTS)
        self.assertEqual([p["source_row"] for p in data["rows"]], list(range(2, 8)))
        self.assertEqual(data["model"], "none")
        self.assertEqual(data["error_bindings"], [])
        self.assertFalse(ready["plan"]["chart_semantics"]["connect"])
        self.assertEqual(before, self.path.read_bytes())

    def test_changed_name_columns_and_physical_lines(self):
        path = self.path.parent / "SIMULATED_二号.CSV"
        path.write_text('距离 [mm],说明,信号（mV）\n0,"换\n行",0.10\n-2,甲,9\n', "utf-8")
        result = prepare(path, dict(x="距离 [mm]", y="信号（mV）", data_kind="SIMULATED"))
        data = result["plan"]["data_analysis"]
        self.assertEqual([row["source_row"] for row in data["rows"]], [2, 4])
        self.assertEqual(data["rows"][0]["y_text"], "0.10")
        self.assertEqual(data["y"]["unit"], "mV")
        self.assertEqual(data["name"], path.name)

    def test_row_threshold(self):
        for count, status in enumerate(("REJECTED", "OFFLINE_ONLY", "PLAN_READY")):
            with self.subTest(count=count):
                lines = [",0.25,0\n", ",0.75,0\n"]
                self.path.write_text(HEADER + "".join(lines[:count]), "utf-8")
                result = self.receipt(status)
                self.assertEqual(result["source"]["row_count"], count)
                if count:
                    self.assertEqual(result["plan"]["execution"]["row_requirement_met"], count == 2)
                    self.assertEqual(
                        [r["x"] for r in result["plan"]["data_analysis"]["rows"]], [0] * count
                    )
                else:
                    self.assertIsNone(result["plan"])

    def test_missing_unit_conflict_and_explicit_dimensionless(self):
        self.path.write_text(SAMPLE.replace(Y, "A"), "utf-8")
        missing = self.receipt("NEEDS_CONFIRMATION", y="A")
        self.assertIn("column[2]", missing["diagnostics"][0]["location"])
        supplied = self.receipt(y="A", y_unit="1")
        self.assertEqual(supplied["plan"]["data_analysis"]["y"]["unit_source"], "request")
        self.receipt("REJECTED", y="A", y_unit="1", x_unit="K")

    def test_header_annotations_and_unit_conflicts(self):
        for header, explicit, status, unit in UNIT_CASES:
            with self.subTest(header=header, explicit=explicit):
                self.path.write_text(SAMPLE.replace(Y, header), "utf-8")
                options = {"y_unit": explicit} if explicit is not None else {}
                receipt = self.receipt(status, y=header, **options)
                self.assertEqual(receipt["source"]["headers"][1], header)
                if unit is None:
                    self.assertIsNone(receipt["plan"])
                    error = receipt["diagnostics"][0]
                    self.assertIn("column[2]", error["location"])
                    if status == "REJECTED":
                        self.assertEqual(error["code"], "UNIT_CONFLICT")
                        self.assertIn("mV", error["reason"])
                    continue
                data = receipt["plan"]["data_analysis"]
                self.assertEqual(data["y"]["unit"], unit)
                self.assertEqual(data["y"]["header"], header)
                self.assertEqual([(row["x"], row["y"]) for row in data["rows"]], POINTS)
                if "上行" in header:
                    self.assertEqual(data["y"]["quantity"], "桥路偏压 (上行)")

    def test_repeated_headers_and_bad_cells(self):
        self.path.write_text(SAMPLE.replace("备注", X), "utf-8")
        duplicate = self.receipt("REJECTED")["diagnostics"][0]
        self.assertEqual(duplicate["code"], "DUPLICATE_HEADER")
        self.assertIn("column[3]", duplicate["location"])
        for token in ("", " ", "NaN", "inf", "1e999", "-1.23456789e-300", "1.00000000000000001", "3V"):
            with self.subTest(token=token):
                self.path.write_text(SAMPLE.replace(",1.25,", f",{token},"), "utf-8")
                error = self.receipt("REJECTED")["diagnostics"][0]
                self.assertIn("row[3].column[2]", error["location"])

    def test_unit_evidence_on_both_axes(self):
        examples = [
            ("电位 [mV]（回扫）", "mV", "V", "回扫"),
            ("电位（回扫） [mV]", "mV", "V", "回扫"),
            ("电位 (mV) (样品乙)", "mV", "V", "样品乙"),
            ("电位 / mV [样品乙]", "mV", "V", "样品乙"),
            ("温度 [K] (升温)", "K", "°C", "升温"),
            ("温度（升温） [K]", "K", "°C", "升温"),
            ("热导率 / W/(m·K) [干燥]", "W/(m·K)", "mW/(m·K)", "干燥"),
            ("相对响应 [1]（降温）", "1", "%", "降温"),
            ("电位 [mV]（回扫） (mV)", "mV", "V", "回扫"),
        ]
        for role, original, index in (("x", X, 3), ("y", Y, 2)):
            for header, unit, conflict, qualifier in examples:
                with self.subTest(role=role, header=header):
                    self.path.write_text(SAMPLE.replace(original, header), "utf-8")
                    key = role + "_unit"
                    bad = self.receipt("REJECTED", **{role: header, key: conflict})
                    self.assertIsNone(bad["plan"])
                    error = bad["diagnostics"][0]
                    self.assertEqual(error["code"], "UNIT_CONFLICT")
                    self.assertIn(f"{key} column[{index}]", error["location"])
                    for options in ({role: header}, {role: header, key: unit}):
                        data = self.receipt(**options)["plan"]["data_analysis"]
                        axis = data[role]
                        self.assertEqual(axis["header"], header)
                        self.assertIn(qualifier, axis["quantity"])
                        self.assertEqual(axis["unit"], unit)
                        self.assertEqual(set(axis["header_units"]), {unit})
                        self.assertEqual(axis["unit_source"], "request" if key in options else "header")
                        self.assertEqual([(row["x"], row["y"]) for row in data["rows"]], POINTS)

    def test_unknown_options_rejected_individually(self):
        for key, value in dict(
            y_error="σ",
            weight="w",
            fix_intercept=0,
            x_range=[0, 2],
            y=[Y, "y2"],
            segments=[[1, 3]],
            connect=True,
            kind="line",
            surprise=True,
            formats=["svg"],
            preset="other",
            fit="linear",
            sort="x",
        ).items():
            with self.subTest(key=key):
                result = self.receipt("REJECTED", **{key: value})
                self.assertIsNone(result["plan"])
                self.assertEqual(result["diagnostics"][0]["location"], key)
        fields = dict(weight="w", fix_intercept=0, x_range=[0, 1], custom=1)
        result = self.receipt("REJECTED", fit=fields)
        self.assertEqual({d["location"] for d in result["diagnostics"]}, {"fit." + key for key in fields})

    def test_change_only_one_group(self):
        original = self.receipt()["plan"]
        self.assertEqual(original, self.receipt(formats=["pdf", "png"])["plan"])
        choices = [
            ("appearance", {"preset": "mono"}),
            ("appearance", {"preset": "talk"}),
            ("delivery", {"formats": ["pdf"]}),
            ("delivery", {"formats": ["png"]}),
        ]
        for group, choice in choices:
            with self.subTest(choice=choice):
                after = revise_plan(original, choice)["plan"]
                changes = {key for key in original if original[key] != after[key]}
                self.assertEqual(changes, {group, "digests", "plan_id"})
                self.assertNotEqual(after["digests"][group], original["digests"][group])
                self.assertEqual(
                    after["digests"], {k: canonical_digest(after[k]) for k in original["digests"]}
                )
                self.assertEqual(
                    after["plan_id"],
                    canonical_digest({k: v for k, v in after.items() if k not in {"digests", "plan_id"}}),
                )
        self.assertEqual(revise_plan(original, {"connect": True})["status"], "REJECTED")

    def test_tamper_and_replacement(self):
        original = self.receipt()["plan"]
        for key in ("plan_id", "chart_semantics", "execution", "digests"):
            altered = deepcopy(original)
            altered[key] = "changed"
            self.assertEqual(revise_plan(altered, {"preset": "mono"})["status"], "REJECTED")
        self.path.write_text(SAMPLE.replace("1.25", "2.50"), "utf-8")
        result = revise_plan(original, {"formats": ["png"]})
        self.assertEqual(result["diagnostics"][0]["code"], "SOURCE_CHANGED")

    def test_cli(self):
        args = [str(self.path), "--x", X, "--y", Y, "--data-kind", "SIMULATED"]
        for extra in ([], ["--unexpected"], ["--y", "other"], ["--formats", "jpeg"]):
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(args + extra)
            receipt = json.loads(out.getvalue())
            self.assertEqual(code, 2 if extra else 0)
            self.assertEqual(receipt["native_execution"], "NOT_EXECUTED")
            if not extra:
                self.assertEqual(receipt, self.receipt())


if __name__ == "__main__":
    unittest.main()
