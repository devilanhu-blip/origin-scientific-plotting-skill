"""SIMULATED in-memory Type 3 control. No installed Origin application or private data."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio import page_layout as layout


def control_pdf(size=24, x=40):
    """One hand-drawn test glyph and one polyline in a single page."""
    def stream(value):
        body = value.encode("ascii")
        return b"<< /Length %d >>\nstream\n" % len(body) + body + b"\nendstream"

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /Resources << /Font << /F 4 0 R >> >> "
        b"/MediaBox [0 0 772 548] /Contents 6 0 R >>",
        b"<< /Type /Font /Subtype /Type3 /Name /F /FontBBox [0 0 600 750] "
        b"/FontMatrix [0.001 0 0 0.001 0 0] /CharProcs << /mark 5 0 R >> "
        b"/Encoding << /Type /Encoding /Differences [65 /mark] >> "
        b"/FirstChar 65 /LastChar 65 /Widths [600] /Resources << >> >>",
        stream("600 0 0 0 600 750 d1\n50 0 m 300 750 l 550 0 l h f"),
        stream(f"q 1 0 0 1 {x} 80 cm BT /F {size} Tf (A) Tj ET Q 40 20 m 100 60 l 200 130 l S"),
    ]
    out = bytearray(b"%PDF-1.5\n%SIMULATED\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    start = len(out)
    out.extend(b"xref\n0 7\n0000000000 65535 f \n")
    for n in offsets:
        out.extend(f"{n:010d} 00000 n \n".encode())
    out.extend(f"trailer\n<< /Size 7 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
    return bytes(out)


@unittest.skipIf(layout.dependency_issue(), "Optional requirements-layout.txt is absent")
class VectorPageTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory(prefix="SIMULATED_layout_")
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.source = self.root / layout.ORIGIN_PDF

    def test_vector_page_is_rescaled_and_remeasured(self):
        raw = control_pdf()
        self.source.write_bytes(raw)
        outputs = layout.finish(self.root, sha256(raw).hexdigest())
        self.assertEqual(set(outputs), {"graph.pdf", "layout.json"})
        self.assertEqual(raw, self.source.read_bytes())
        measurements = json.loads((self.root / "layout.json").read_text(encoding="utf8"))
        final = measurements["final"]
        self.assertAlmostEqual(final["width_mm"], 85, places=5)
        self.assertAlmostEqual(final["height_mm"], 85 * 548/772, places=5)
        self.assertEqual(final["vector_ops"]["l"], 2)
        self.assertEqual(final["glyph_count"], 1)
        self.assertAlmostEqual(final["min_font_pt"], 24 * 85 * 72 / (25.4 * 772), places=5)
        self.assertEqual(final["sha256"], outputs["graph.pdf"])
        with self.assertRaises(FileExistsError):
            layout.finish(self.root, sha256(raw).hexdigest())

    def test_rejects_page_with_tiny_type(self):
        raw = control_pdf(size=11)
        self.source.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, "字号"):
            layout.finish(self.root, sha256(raw).hexdigest())
        self.assertFalse((self.root / "layout.json").exists())

    def test_rejects_text_outside_page(self):
        raw = control_pdf(x=770)
        self.source.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, "页边"):
            layout.finish(self.root, sha256(raw).hexdigest())

    def test_rejects_substitution_before_scaling(self):
        self.source.write_bytes(control_pdf())
        with self.assertRaisesRegex(ValueError, "changed"):
            layout.finish(self.root, "0" * 64)
        self.assertFalse((self.root / "graph.pdf").exists())


if __name__ == "__main__":
    unittest.main()
