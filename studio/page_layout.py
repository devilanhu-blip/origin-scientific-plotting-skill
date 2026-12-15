"""Optional vector-only sizing of a fresh, single-page native Origin export."""
from __future__ import annotations

from collections import Counter
import hashlib
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec
from io import BytesIO
import math
import struct

from .selection import file_hash, persist, require

PROFILE = dict(width_mm=85, tolerance_mm=0.1, min_font_pt=7.0, purpose="tested single-column request")
WIDE = dict(width_px=2400, height_px=1350, pdf_ratio_tolerance=0.005,
            min_font_pt=12.0, purpose="presentation")
PDF_VERSION = "6.20.0"
POINTS_PER_MM = 72 / 25.4
ORIGIN_PDF = "origin-original.pdf"
MEASUREMENTS = "layout.json"


def dependency_issue():
    """Metadata only. Do not load a PDF package while making an offline plan."""
    try:
        if find_spec("pypdf") and version("pypdf") == PDF_VERSION:
            return ""
    except (PackageNotFoundError, ValueError, OSError):
        pass
    return "85 mm 和 16∶9 实绘需要当前 Python 环境具备 pypdf " + PDF_VERSION + "。可保存离线计划。"


def check_request(delivery):
    if delivery["page"] == "origin_default":
        require("layout" not in delivery, "Unexpected layout override")
        return
    if delivery["page"] == "16:9":
        require(delivery.get("layout") == WIDE and delivery["formats"] in
                (["png"], ["pdf"], ["png", "pdf"]), "Unknown presentation profile")
    else:
        require(delivery["page"] == "85mm" and delivery.get("layout") == PROFILE
                and "pdf" in delivery["formats"], "Unknown PDF profile")
    issue = dependency_issue()
    require(not issue, issue)


def _matrix(a, b):
    x, y, z, w, u, v = map(float, a)
    d, e, f, g, h, i = b
    return (x*d+y*f, x*e+y*g, z*d+w*f, z*e+w*g, u*d+v*f+h, u*e+v*g+i)


def _point(matrix, x, y):
    a,b,c,d,e,f = matrix
    return a*x+c*y+e, b*x+d*y+f


def _glyphs(font, pdf):
    """Bounding points of Origin's embedded vector glyphs, including curve controls."""
    from pypdf.generic import ContentStream

    require(font["/Subtype"] == "/Type3", "Unverified PDF font format")
    result = {}
    code = None
    for key in font["/Encoding"]["/Differences"]:
        if isinstance(key, int):
            code = int(key)
            continue
        require(code is not None, "Missing PDF glyph index")
        proc = font["/CharProcs"][key]
        points = []
        for operands, token in ContentStream(proc, pdf).operations:
            if token in (b"m", b"l", b"c", b"v", b"y"):
                points.extend(zip(operands[::2],operands[1::2],strict=True))
            elif token == b"re":
                x, y, w, h = operands
                points.extend(((x,y),(x+w,y+h)))
            elif token in (b"cm", b"Do", b"BI"):
                raise ValueError("Unrecognized PDF glyph transformation")
        if points:
            xs,ys=zip(*points)
            result[code]=[(x,y) for x in (min(xs),max(xs)) for y in (min(ys),max(ys))]
        else:
            result[code]=[]
        code+=1
    return result


def _text_metrics(page, operations):
    """Measure the effective text em and conservative ink bounds in PDF points."""
    fonts=page["/Resources"]["/Font"]
    info={}
    ctm=(1,0,0,1,0,0)
    saved=[]
    ink=[]
    sizes=[]
    for values, op in operations:
        if op==b"q":
            saved.append(ctm)
        elif op==b"Q":
            ctm=saved.pop()
        elif op==b"cm":
            ctm=_matrix(values,ctm)
        elif op==b"BT":
            tm=(1,0,0,1,0,0)
        elif op==b"Tf":
            name, size = values[0], float(values[1])
            font = fonts[name]
            if name not in info:
                info[name] = _glyphs(font, page.pdf)
        elif op==b"Td":
            tm=_matrix((1,0,0,1,*values),tm)
        elif op==b"Tm":
            tm=tuple(map(float,values))
        elif op==b"Tj":
            require(size>0, "Invalid PDF type size")
            text=_matrix(tm,ctm)
            glyph_matrix=_matrix(font["/FontMatrix"],_matrix((size,0,0,size,0,0),text))
            codes=values[0].original_bytes
            require(len(codes)==1, "Cannot verify this multi-character text run")
            points=info[name][codes[0]]
            if points:
                sizes.append(size*math.hypot(text[2],text[3]))
                ink.extend(_point(glyph_matrix,float(x),float(y)) for x,y in points)
        elif op in (b"TJ",b"'",b'"',b"TD",b"T*",b"Tz",b"Ts",b"Do",b"INLINE IMAGE"):
            raise ValueError("The PDF uses an unsupported text or object encoding")
    require(sizes and ink and not saved, "Cannot verify final text geometry")
    xs,ys=zip(*ink)
    x0,y0,x1,y1=map(float,page.cropbox)
    margins=[min(xs)-x0,min(ys)-y0,x1-max(xs),y1-max(ys)]
    require(all(math.isfinite(z) for z in [*margins,*sizes]), "Nonfinite page measurements")
    return dict(font_sizes_pt=sorted({round(v,4) for v in sizes}), min_font_pt=min(sizes),
                glyph_count=len(sizes), text_margins_pt=dict(zip(("left","bottom","right","top"),margins)))


def measure(raw):
    from pypdf import PdfReader

    reader=PdfReader(BytesIO(raw), strict=True)
    require(not reader.is_encrypted and len(reader.pages)==1, "Expected one unencrypted Origin PDF page")
    page=reader.pages[0]
    require(page.user_unit==1 and page.rotation==0 and list(page.cropbox)==list(page.mediabox)
            and not page.get("/Annots") and not len(page.images)
            and page.cropbox.left == page.cropbox.bottom == 0, "Unexpected PDF page or raster content")
    width, height = float(page.cropbox.width), float(page.cropbox.height)
    require(0<width<5000 and 0<height<5000,"Invalid page extent")
    operations=page.get_contents().operations
    counts=Counter(op for _,op in operations)
    require(counts[b"l"] and counts[b"S"] and counts[b"Tj"], "Expected text and native vector strokes")
    return dict(sha256=hashlib.sha256(raw).hexdigest(), width_mm=width/POINTS_PER_MM,
                height_mm=height/POINTS_PER_MM, width_pt=width, height_pt=height,
                vector_ops={k.decode():counts[k] for k in (b"m",b"l",b"c",b"S",b"Tj")},
                **_text_metrics(page, operations))


def verify_dimensions(source, final):
    factor = PROFILE["width_mm"] / source["width_mm"]
    require(abs(final["width_mm"]-PROFILE["width_mm"]) <= PROFILE["tolerance_mm"]
            and abs(final["height_mm"]-source["height_mm"]*factor) < 0.01,
            "PDF 页宽或纵横比超出允许偏差")
    require(source["vector_ops"] == final["vector_ops"] and source["glyph_count"] == final["glyph_count"],
            "Native vector or glyph counts changed")
    require(final["min_font_pt"] >= PROFILE["min_font_pt"], "85 mm 成品字号低于 7 pt，请核对刻度或标签")
    require(min(final["text_margins_pt"].values()) >= 1.0,
            "85 mm 版面文字过于靠近页边，请缩短轴题、图例或改用默认页宽")
    return factor


def finish(folder, source_digest, *, corrected=False):
    """Retain the untouched native file, transform its page, then reopen and measure."""
    from pypdf import PdfReader, PdfWriter

    original=folder/("corrected-"+ORIGIN_PDF if corrected else ORIGIN_PDF)
    measurement="corrected-"+MEASUREMENTS if corrected else MEASUREMENTS
    raw=original.read_bytes()
    source=measure(raw)
    require(source["sha256"] == source_digest, "Original Origin PDF has changed")
    reader=PdfReader(BytesIO(raw),strict=True)
    writer=PdfWriter()
    page=writer.add_page(reader.pages[0])
    page.scale_by(PROFILE["width_mm"]/source["width_mm"])
    dest=folder/("corrected.pdf" if corrected else "graph.pdf")
    buffer=BytesIO()
    writer.write(buffer)
    body=buffer.getvalue()
    digest=hashlib.sha256(body).hexdigest()
    with dest.open("xb") as handle:
        handle.write(body)
    final=measure(dest.read_bytes())
    require(final["sha256"] == digest and file_hash(original) == source_digest, "PDF changed while measuring")
    factor=verify_dimensions(source,final)
    persist(folder/measurement, dict(profile=PROFILE, scale=factor, engine="Origin export + pypdf uniform scaling",
                                     original=source, final=final, visual_review="pending"))
    return {dest.name:digest, measurement:file_hash(folder/measurement)}


def legend_band(used_width, used_height, left):
    """Reserve a separate band between the heading and plot on a single-column page."""
    require(0 < used_width <= 94 and 0 < used_height <= 25,
            "完整图例超过单栏可用范围，请缩短图例或改用宽屏。")
    # Keep the same page, title, legend object, source bindings and font sizes.
    # The plot still ends at 78 percent to keep tick labels and the X title clear.
    top = 15 + used_height
    height = 78 - top
    width = 94 - left
    require(width >= 62 and height >= 38, "单栏图例与绘图区无法同时容纳。")
    return dict(top=top, width=width, height=height, title_y=5.5, legend_y=12.5 + used_height/2)


def position(op, layer, title, legend, left, top, width, height, *, wide=False):
    """Position labels by their final size. All layer values are percent of the full page."""
    def center(label, axis, fraction):
        low, high, _ = layer.axis(axis).limits
        label.set_float(axis, low + (high - low)*fraction)

    if legend is not None:
        legend.set_float("attach", 0)
        require(op.lt_exec("doc -uw;"), "Cannot measure the formatted legend")
        xmin, xmax, _ = layer.axis("x").limits
        used = width*legend.get_float("dx")/(xmax-xmin)
        require(0 < used < 80, "Cannot measure legend width")
        target = min(68 if wide else 58, 97-left-4-used)
        if not wide and target < 39:
            ymin, ymax, _ = layer.axis("y").limits
            high = height * legend.get_float("dy") / (ymax - ymin)
            band = legend_band(used, high, left)
            width, height, top = band["width"], band["height"], band["top"]
            title.set_float("attach", 0)
            require(op.lt_exec(f"layer.width={width:.6f};layer.top={top:.6f};"
                               f"layer.height={height:.6f};doc -uw;"), "不能为长图例留出独立区域")
            xmin, xmax, _ = layer.axis("x").limits
            ymin, ymax, _ = layer.axis("y").limits
            box_width = width * legend.get_float("dx") / (xmax - xmin)
            box_height = height * legend.get_float("dy") / (ymax - ymin)
            require(0 < box_width <= 94 and 0 < box_height <= high + 1,
                    "长图例无法排入单栏，请缩短显示名或改用宽屏。")
            for obj, y in ((title, band["title_y"]), (legend, band["legend_y"])):
                center(obj, "x", (50-left)/width)
                center(obj, "y", 1 + (top-y)/height)
            require(op.lt_exec("doc -uw;"), "不能更新单栏版式")
            return
        require(target >= (48 if wide else 39), "图例过宽，请缩短显示名或选择 Origin 默认页宽。")
        if abs(width-target) > .1:
            require(op.lt_exec(f"layer.width={target:.6f}; doc -uw;"), "Cannot reserve space for the legend")
            width = target
        xmin, xmax, _ = layer.axis("x").limits
        used = width*legend.get_float("dx")/(xmax-xmin)
        require(left+width+used <= 95, "右侧空间不足，请缩短图例或改用默认页宽。")
        center(legend, "x", 1 + ((100-left-width)/2)/width)
        center(legend, "y", 0.76)
    title.set_float("attach", 0)
    require(op.lt_exec("doc -uw;"), "Cannot measure the formatted title")
    center(title, "x", (50-left)/width)
    center(title, "y", 1 + top/(2*height))
    require(op.lt_exec("doc -uw;"), "Cannot refresh the final page layout")


def set_presentation_page(op):
    """Set actual page units before laying out the layer, symbols and labels."""
    x, y = (float(op.lt_float("page.res"+key)) for key in ("x","y"))
    require(0 < x <= 50000 and 0 < y <= 50000, "无法核实图页分辨率")
    # A 960 by 540 point native page, in device dots.
    width, height = round(x*40/3), round(y*7.5)
    # page.kar couples the two dimensions on most Origin templates.
    # On this newly created page only, unlock, set both dimensions and relock.
    require(op.lt_exec(f"page.kar=0;page.width={width};page.height={height};page.kar=1;doc -uw;"),
            "无法设置原生宽屏图页")
    require(abs(op.lt_float("page.width")-width)<1 and abs(op.lt_float("page.height")-height)<1,
            "原生图页宽高未能同时生效")


def geometry(op):
    def value(key):
        n = float(op.lt_float(key))
        require(math.isfinite(n), "无效的原生图页量测")
        return n
    page = {k:value("page."+k) for k in ("width", "height", "resx", "resy")}
    layer = {k:value("layer."+k) for k in ("unit", "left", "top", "width", "height")}
    require(min(page.values()) > 0, "原生图页尺寸或分辨率不可读")
    page["ratio"] = page["width"]*page["resy"]/(page["height"]*page["resx"])
    require(abs(page["ratio"]*9/16-1) <= .001, "原生工程的图页不是 16∶9")
    require(layer["unit"] == 1 and layer["left"] >= 7 and layer["top"] >= 8
            and layer["width"] >= 47.9 and layer["height"] >= 50
            and layer["left"]+layer["width"] <= 98 and layer["top"]+layer["height"] <= 87,
            "宽屏图层超出可用版心")
    return dict(**page, layer=layer)


def check_wide_export(png, pdf):
    require(png["width"] == WIDE["width_px"] and png["height"] == WIDE["height_px"],
            "实际导出像素与 2400 × 1350 不符，未交付")
    require(pdf["height_mm"] > 0 and abs(pdf["width_mm"]/pdf["height_mm"]*9/16-1) <= WIDE["pdf_ratio_tolerance"],
            "PDF 可见页的宽高比超出 16∶9 容差")
    require(pdf["min_font_pt"] >= WIDE["min_font_pt"] and min(pdf["text_margins_pt"].values()) >= 1,
            "宽屏图页字号不足或文字可能越界，建议缩短轴题和图例")


def finish_wide(folder, generated, page, *, corrected=False):
    png_name,pdf_name,layout=("corrected.png","corrected.pdf","corrected-"+MEASUREMENTS) if corrected else (
        "graph.png","graph.pdf",MEASUREMENTS)
    raw = (folder/png_name).read_bytes()
    require(raw[:8] == bytes.fromhex("89504e470d0a1a0a") and raw[12:16] == b"IHDR" and len(raw) > 32,
            "PNG header is invalid")
    width, height = struct.unpack(">II",raw[16:24])
    png = dict(width=width,height=height,sha256=hashlib.sha256(raw).hexdigest())
    pdf = measure((folder/pdf_name).read_bytes())
    require(png["sha256"] == generated[png_name] and pdf["sha256"] == generated[pdf_name],
            "导出图件已变化，未交付")
    check_wide_export(png,pdf)
    persist(folder/layout,dict(profile=WIDE,engine="Origin native presentation page",
                                     page=page, png=png, final=pdf, visual_review="pending"))
    return {layout:file_hash(folder/layout)}
