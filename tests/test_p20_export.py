"""No renderer. Exercise the supported wide-page export contract with SIMULATED data."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from simulated_vector import native_pdf
from studio import page_layout
from studio.selection import ChoiceError


class VectorExport(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory(prefix="SIMULATED_presentation_")
        self.addCleanup(temporary.cleanup)
        self.folder=Path(temporary.name).resolve()/"SIMULATED_稿件 试排"
        self.folder.mkdir()
        self.host=Mock()
        self.page=Mock()
        self.session=SimpleNamespace(wide_page=True,folder=self.folder,op=self.host)
        self.host.get_lt_str.side_effect=lambda _: str(self.staging())

    def staging(self):
        name,value=self.host.set_lt_str.call_args.args
        self.assertEqual(name,"stVerifiedFolder")
        self.assertEqual(Path(value).parent,self.folder)
        return Path(value)

    def test_both_page_names_use_explicit_resolution_and_never_replace(self):
        for name in ("graph","corrected"):
            with self.subTest(name=name):
                path=self.folder/(name+".pdf")
                def make(command):
                    self.assertNotIn(str(self.folder),command)
                    self.assertIn('filename:="'+name+'"',command)
                    self.assertIn("tr.Advanced.Resolution:=0 tr.Advanced.DPI:=600",command)
                    self.assertIn("overwrite:=skip",command)
                    (self.staging()/path.name).write_bytes(b"SIMULATED")
                    return True
                self.host.lt_exec.side_effect=make
                self.assertEqual(page_layout.export_figure(self.session,self.page,path),str(path))
                self.assertEqual(path.read_bytes(),b"SIMULATED")
                self.assertFalse(self.staging().exists())
                with self.assertRaises(ChoiceError):
                    page_layout.export_figure(self.session,self.page,path)
        self.assertEqual(self.host.lt_exec.call_count,2)
        self.page.save_fig.assert_not_called()

    def test_bad_path_failed_command_and_empty_result_are_not_deliveries(self):
        p=self.folder/"graph.pdf"
        for name in (self.folder.parent/p.name,self.folder/"another.pdf"):
            with self.assertRaises(ChoiceError):
                page_layout.export_figure(self.session,self.page,name)
        self.host.get_lt_str.side_effect=lambda _: "SIMULATED_other"
        with self.assertRaises(ChoiceError):
            page_layout.export_figure(self.session,self.page,p)
        self.host.lt_exec.assert_not_called()
        self.host.get_lt_str.side_effect=lambda _: str(self.staging())
        for flag in (False,True):
            self.host.lt_exec.return_value=flag
            with self.assertRaises(ChoiceError):
                page_layout.export_figure(self.session,self.page,p)
        self.assertFalse(p.exists())

    def test_unrelated_file_appears_while_preparing_or_during_export(self):
        for name in ("graph.pdf","corrected.pdf"):
            for point in ("get","skip","write"):
                with self.subTest(name=name,point=point):
                    path=self.folder/name
                    def get(_):
                        if point=="get":
                            path.write_bytes(b"SIMULATED_prior")
                        return str(self.staging())
                    def export(_):
                        self.assertNotEqual(point,"get")
                        path.write_bytes(b"SIMULATED_prior")
                        if point=="write":
                            (self.staging()/name).write_bytes(b"SIMULATED_new")
                        return True
                    self.host.get_lt_str.side_effect=get
                    self.host.lt_exec.side_effect=export
                    with self.assertRaises(ChoiceError):
                        page_layout.export_figure(self.session,self.page,path)
                    self.assertEqual(path.read_bytes(),b"SIMULATED_prior")
                    path.unlink()

    def test_painted_frames_must_agree_even_when_font_and_margins_pass(self):
        page=dict(width=8000,height=4500,resx=600,resy=600,
                  layer=dict(left=13,top=15,width=68,height=66))
        def paint(x, y, w, h):
            return [([x,y],b"m"),([x+w,y],b"l"),([x+w,y+h],b"l"),
                    ([x,y+h],b"l"),([],b"h"),([],b"f*")]
        def paths(scale=1, offset=0):
            # A full-size clipping rectangle, followed by actual transformed fills.
            return [([0,0,961,540],b"re"),([],b"W*"),([],b"n"),([],b"q"),
                    ([1,0,0,-1,0,540],b"cm"),([scale,0,0,scale,0,0],b"cm"),
                    ([],b"q"),([3,0,0,3,0,0],b"cm"),([],b"Q")] + (
                     paint(0,0,960,540)+paint(124.8+offset,81,652.8,356.4))
        checked=page_layout._wide_frames(paths(),961,540,page)
        self.assertEqual(checked["max_error_pt"],1)
        self.assertEqual(checked["layer_pt"][0],(124.8,81))
        for ops in [paths(5/6),paths(1.2),paths(offset=2),paths()[:-1],paths()[:3]]:
            with self.assertRaises(ChoiceError):
                page_layout._wide_frames(ops,961,540,page)

    def test_other_native_pdf_profiles_share_the_same_export_isolation(self):
        self.session.wide_page=False
        for narrow,name in [(False,"graph"),(False,"corrected"),(True,"origin-original"),
                            (True,"corrected-origin-original")]:
            self.session.column_width=narrow
            def write(command):
                self.assertIn('filename:="'+name+'"',command)
                self.assertIn("tr.Advanced.DPI:=300 ",command)
                self.assertIn("overwrite:=skip",command)
                (self.staging()/(name+".pdf")).write_bytes(b"SIMULATED output")
                return True
            self.host.lt_exec.side_effect=write
            path=self.folder/(name+".pdf")
            self.assertEqual(page_layout.export_figure(self.session,self.page,path),str(path))
            self.assertFalse(self.staging().exists())
            self.assertEqual(path.read_bytes(),b"SIMULATED output")
        self.page.save_fig.assert_not_called()

    def test_compare_actual_export_to_native_coordinates(self):
        path=self.folder/"graph.pdf"
        path.write_bytes(native_pdf())
        digest=page_layout.file_hash(path)
        layer=dict(unit=1,left=20,top=12.5,width=60,height=62.5)
        page=dict(width=1000,height=800,resx=720,resy=720,layer=layer)
        proof=page_layout.verify_original(path,digest,page)
        self.assertEqual(proof["max_error_pt"],0)
        self.assertEqual(proof["export"]["layer_pt"],[[20,10],[80,10],[80,60],[20,60]])
        for changed in (dict(page,width=1200),dict(page,layer=dict(layer,top=9)),
                        dict(page,layer=dict(layer,left=22)),dict(page,resy=0)):
            with self.assertRaises(ChoiceError):
                page_layout.verify_original(path,digest,changed)
        for scale in (0.8,1.2):
            path.write_bytes(native_pdf(scale=scale))
            with self.assertRaises(ChoiceError):
                page_layout.verify_original(path,page_layout.file_hash(path))
        with self.assertRaises(ChoiceError):
            page_layout.verify_original(path,digest,page)

    def test_other_exports_and_clipping_guard(self):
        for wide,name,width in [(True,"graph.png",2400),(False,"corrected.png",2400)]:
            self.session.wide_page=wide
            page_layout.export_figure(self.session,self.page,self.folder/name)
            self.page.save_fig.assert_called_with(str(self.folder/name),width=width,replace=False)
        self.host.lt_exec.assert_not_called()
        png=dict(width=2400,height=1350)
        pdf=dict(width_mm=339.01944,height_mm=190.5,min_font_pt=19.29556,
                 text_margins_pt=dict(left=82,bottom=-56.59,right=-137.24,top=36))
        with self.assertRaises(ChoiceError):
            page_layout.check_wide_export(png,pdf)


if __name__=="__main__":
    unittest.main()
