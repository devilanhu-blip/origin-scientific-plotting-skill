"""SIMULATED byte fixtures. No PDF package, renderer, files or native APIs needed."""
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zlib

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import vector_frame as vf
from simulated_vector import drawing, fixture, native_pdf, path


class OriginFrame(unittest.TestCase):
    def test_simulated_pdf_factory(self):
        names=("graph.pdf","corrected.pdf","origin-original.pdf","corrected-origin-original.pdf")
        docs={native_pdf(name) for name in names}
        self.assertEqual(len(docs),len(names))
        for raw in docs:
            self.assertEqual(vf.inspect_frame(raw)["max_error_pt"],0)
        for scale in (0.8,1.2):
            self.reject(native_pdf(scale=scale))

    def reject(self,raw):
        with self.assertRaisesRegex(ValueError,"[\u4e00-\u9fff]"):
            vf.inspect_frame(raw)

    def test_top_left_and_inclusive_limit(self):
        r=vf.inspect_frame(fixture())
        self.assertEqual(r,dict(width_pt=100.,height_pt=80.,max_error_pt=0.,
                        page_pt=[[0,0],[100,0],[100,80],[0,80]],
                        layer_pt=[[20,10],[80,10],[80,60],[20,60]]))
        for v in (1.5,-1.5):
            b=drawing().replace(b"1 0 0 1 0 0 cm",f"1 0 0 1 {v} {v} cm".encode(),1)
            r=vf.inspect_frame(fixture(b))
            self.assertEqual(r["max_error_pt"],1.5)
            self.assertEqual(r["page_pt"][0],[v,-v])
            self.assertTrue(all(math.isfinite(v) for row in r["layer_pt"] for v in row))
        for cm in (b"1 0 0 1 1.500001 0",b"1 0 0 1 0 -1.500001",b"1.2 0 0 1.2 0 0",
                   b"0.833 0 0 0.833 0 0",b"1 0.1 0 1 0 0",b"nan 0 0 1 0 0"):
            self.reject(fixture(drawing().replace(b"1 0 0 1 0 0 cm",cm+b" cm",1)))

    def test_actual_fills_clips_and_nonempty_drawing(self):
        page=path(0,0,100,80)
        layer=path(20,10,60,50)
        for before,after in (
            (page,path(0,0,120,96)),(page,path(4,0,100,80)),(layer,path(20,0,60,50)),
            (layer,path(20,10,0,50)),(layer,path(20,10,100,50)),(layer,b""),
            (b"80 10 l",b"80 11 l"),(b"h\nf*\n",b"h\nS\n"),
            (b"100 80 re W*",b"90 80 re W*"),(b"100 80 re\nW*",b"80 60 re\nW*"),
            (b"100 80 re f",b"10 8 re f"),(b"Q\nq\n0 0 100 80 re",b"Q\nq\n0 0 60 80 re"),
            (b"BT\n",b"/XObject1 Do\nBT\n"),(b"BT\n",b"Q\nBT\n"),
            (b"(\\1) Tj",b"(\\2) Tj"),(b"ET\n",b""),(b"20 20 m",b"20 20 garbage")):
            self.assertIn(before,drawing())
            self.reject(fixture(drawing().replace(before,after,1)))
        self.reject(fixture(drawing().split(layer)[0]+layer+b"Q\nQ\nq\nq\n%%EOF\nQ\nQ\n"))

    def test_container_and_substitution(self):
        raw=fixture()
        for broken in (None,b"",b"SIMULATED",raw[:120],raw[:-9],raw+b"\n",raw+raw,
                       raw.replace(b"xref\n0 16",b"xref\n0 17"),raw.replace(b"0000000015 00000 n",b"0000000025 00000 n"),
                       raw.replace(b"/Size 16",b"/Size 15"),raw.replace(b"/Root 1",b"/Root 4")):
            self.reject(broken)
        for edit in ((1,b"/Pages",b"/OpenAction"),(2,b"/Count 1",b"/Count 2"),
                     (4,b"/MediaBox",b"/CropBox [0 0 90 60]\n/MediaBox"),
                     (4,b"/Resources",b"/Rotate 90\n/Resources"),(4,b"/Contents 7",b"/Contents 14"),
                     (4,b"/Contents",b"/Contents 7 0 R\n/Contents"),
                     (4,b"/MediaBox [0 0",b"/MediaBox [3 0"),
                     (5,b"/Font<<",b"/XObject<<"),(7,b"FlateDecode",b"LZWDecode"),
                     (7,b"/Length 6",b"/Length 13"),(8,b"/Type3",b"/Type1"),(15,b"/SA true",b"/CA 0")):
            self.reject(fixture(edit=edit))
        fake=zlib.compress(drawing())
        for stream in (b"broken",fake[:-1],fake+b"x",fake+fake,zlib.compress(drawing()[:160])):
            self.reject(fixture(compressed=stream))

    def test_bounds(self):
        raw=fixture()
        for field,limit in (("_MAX_RAW",len(raw)-1),("_MAX_OBJECTS",15),("_MAX_CONTENT",len(drawing())-1)):
            with patch.object(vf,field,limit):
                self.reject(raw)
        with patch.object(vf,"_MAX_CONTENT",1024):
            self.reject(fixture(drawing()+b" "*500000))
        self.reject(fixture(drawing().replace(b"20 20 m",b"q\n"*40+b"20 20 m",1)))
