"""Strict inspection of the native single-page Origin PDF-1.2 vector profile.

This is not a PDF repairer, renderer or general PDF reader. Restrict the accepted
container, the actual page stream, and its two filled paths to known syntax.
"""
from decimal import Decimal, localcontext
from io import BytesIO
import re
import zlib

_MAX_RAW = 32 << 20
_MAX_CONTENT = 64 << 20
_MAX_OBJECTS = 8192
_MAGIC = b"%PDF-1.2\n%\xe2\xe3\xcf\xd3\n"
_NUM = re.compile(rb"-?\d{1,8}(?:\.\d{1,10})?")
_PAGE = re.compile(
    rb"<</Type/Page\n/Resources 5 0 R\n/Parent 2 0 R\n/MediaBox \[0 0 (\d{1,5}) (\d{1,5})\]\n"
    rb"/Group <</S /Transparency  /CS /DeviceRGB  /I false  /K false>>\n/Contents 7 0 R\n>>\n")
_RESOURCES = re.compile(
    rb"<<\n/ExtGState<</ExtGState1 (\d{1,4}) 0 R\n>>\n/Font<<((?:/Font\d{1,3} \d{1,4} 0 R\n){1,256})>>\n"
    rb"/ProcSet\[/ImageB\n/ImageC\n/ImageI\n/PDF\n/Text\n\]\n>>\n")
_STREAM = re.compile(rb"<<\n/Length (\d{1,4}) 0 R\n/Filter /FlateDecode\n>>\nstream\n")
_FONT = re.compile(
    rb"<</Type/Font\n/Widths (\d{1,4}) 0 R\n/FirstChar 1\n/LastChar (\d{1,3})\n"
    rb"/Encoding (\d{1,4}) 0 R\n/Resources (\d{1,4}) 0 R\n/CharProcs (\d{1,4}) 0 R\n"
    rb"/Subtype /Type3\n/Name /[A-Za-z0-9_+.-]{1,100}\n/FontBBox \[[ 0-9.+-]{7,80}\]\n"
    rb"/FontMatrix \[[ 0-9.+-]{11,120}\]\n>>\n")
_EPS = Decimal("1.5")
# Integer drawing grid and two-decimal path coordinates are independently rounded.
_CLIP = Decimal("0.05")
_UNKNOWN = "无法核实原生单页矢量 PDF 结构，请重新导出。"


def _need(ok, message=_UNKNOWN):
    if not ok:
        raise ValueError(message)


def _objects(raw):
    """Resolve only the final classic xref. Never search arbitrary bytes for a page."""
    _need(type(raw) is bytes and len(raw)<=_MAX_RAW and raw.startswith(_MAGIC))
    end = re.search(rb"\nstartxref\n(\d{1,9})\n%%EOF\n\Z", raw[-64:])
    _need(end)
    start = int(end[1])
    head = re.compile(rb"xref\n0 ([0-9]{1,4})\n0000000000 65535 f \n").match(raw,start)
    _need(head)
    size = int(head[1])
    _need(8<size<=_MAX_OBJECTS)
    cursor = head.end()
    refs = []
    for number in range(1,size):
        entry = raw[cursor:cursor+20]
        _need(re.fullmatch(rb"[0-9]{10} 00000 n \n",entry))
        refs.append((int(entry[:10]),number))
        cursor += 20
    _need(raw[cursor:]==f"trailer\n<<\n/Size {size}\n/Root 1 0 R\n>>\nstartxref\n{start}\n%%EOF\n".encode())
    refs.sort()
    _need(refs[0][0]==len(_MAGIC))
    refs.append((start,0))
    objects = {}
    for (pos,number),(stop,_) in zip(refs,refs[1:]):
        prefix=f"{number} 0 obj\n".encode()
        _need(pos<stop and raw.startswith(prefix,pos) and raw[stop-7:stop]==b"endobj\n")
        obj=raw[pos+len(prefix):stop-7]
        _need(number==3 or obj)
        _need(obj.endswith(b"endstream\n") or (len(obj)<=65536 and b"endobj" not in obj and b"stream" not in obj))
        objects[number]=obj
    return objects


def _decode(obj,objects,limit):
    match=_STREAM.match(obj)
    _need(match)
    size=objects[int(match[1])]
    _need(re.fullmatch(rb"\d{1,9}\n",size))
    end=match.end()+int(size)
    _need(obj[end:]==b"endstream\n")
    decoder=zlib.decompressobj()
    decoded=decoder.decompress(obj[match.end():end],limit+1)
    _need(len(decoded)<=limit and decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail,
          "矢量 PDF 内容流损坏或超过核验上限。")
    return decoded


def _font_count(objects,index,state,used):
    font=_FONT.fullmatch(objects[index])
    _need(font)
    width,count,encoding,resources,procs=map(int,font.groups())
    _need(1<=count<=255 and index not in used)
    used.update((index,width,encoding,resources,procs))
    _need(objects[resources]==b"<<\n/ExtGState<</ExtGState1 "+state+b" 0 R\n>>\n>>\n")
    _need(re.fullmatch(rb"\[(?: \d{1,6}){1,255}\]\n",objects[width]) and
          len(objects[width][1:-2].split())==count)
    codes=re.fullmatch(rb"<</Type/Encoding\n/Differences\[1\n((?:/s\d{1,8}\n){1,255})\]\n>>\n",
                       objects[encoding])
    paths=re.fullmatch(rb"<<\n((?:/s\d{1,8} \d{1,4} 0 R\n){1,255})>>\n",objects[procs])
    _need(codes and paths)
    entries=[row.split() for row in paths[1].splitlines()]
    _need(len(entries)==count and len(set(codes[1].splitlines()))==count and
          sorted(codes[1].splitlines())==sorted(row[0] for row in entries))
    for _,ref,_,_ in entries:
        stream=_STREAM.match(objects[int(ref)])
        _need(stream)
        used.update((int(ref),int(stream[1])))
    return count


def _page(raw):
    objects=_objects(raw)
    _need(objects[1]==b"<</Type/Catalog\n/Pages 2 0 R\n>>\n" and
          objects[2]==b"<</Type/Pages\n/Count 1\n/Kids [4 0 R\n]\n>>\n" and not objects[3])
    box=_PAGE.fullmatch(objects[4])
    resources=_RESOURCES.fullmatch(objects[5])
    _need(box and resources)
    width,height=map(int,box.groups())
    _need(10<=width<=14400 and 10<=height<=14400)
    _need(objects[int(resources[1])]==b"<</Type/ExtGState\n/LW 0/LC 0/LJ 0/ML 10/FL 1/SA true\n>>\n")
    used={1,2,3,4,5,6,7,int(resources[1])}
    fonts={}
    for name,index in re.findall(rb"(/Font\d+) (\d+) 0 R",resources[2]):
        _need(name not in fonts)
        fonts[name]=_font_count(objects,int(index),resources[1],used)
    _need(used==objects.keys())
    _need(objects[7].startswith(b"<<\n/Length 6 0 R\n"))
    page=_decode(objects[7],objects,_MAX_CONTENT)
    budget=8<<20
    for number,obj in objects.items():
        if number>7 and obj.endswith(b"endstream\n"):
            glyph=_decode(obj,objects,min(budget,1<<20))
            _need(not glyph or (b" d1\n" in glyph[:128] and b" Do" not in glyph))
            budget-=len(glyph)
    return width,height,page,fonts


def _numbers(line,op,count):
    _need(len(line)==count+len(op) and line[count:]==op and all(_NUM.fullmatch(s) for s in line[:count]))
    return tuple(Decimal(v.decode("ascii")) for v in line[:count])


def _matrix(ctm,args):
    # This particular profile scales and flips the Y axis before both frames.
    a,b,c,d,x,y=args
    _need(not b and not c and a>0 and d)
    sx,sy,u,v=ctm
    return sx*a,sy*d,u+sx*x,v+sy*y


def _point(matrix,x,y,height):
    sx,sy,u,v=matrix
    return u+x*sx,height-v-y*sy


def _rectangle(matrix,rect,height):
    x,y,w,h=rect
    _need(w>0 and h>0)
    left,a=_point(matrix,x,y,height)
    right,b=_point(matrix,x+w,y+h,height)
    return left,min(a,b),right,max(a,b)


def _corners(bounds):
    l,t,r,b=bounds
    return [(l,t),(r,t),(r,b),(l,b)]


def _distance(actual,expected):
    return max(abs(x-y) for p,q in zip(actual,expected,strict=True) for x,y in zip(p,q,strict=True))


def _frame(stream,matrix,height):
    points=[]
    for op in (b"m",b"l",b"l",b"l"):
        x,y=_numbers(stream.readline(256).split(),[op],2)
        points.append(_point(matrix,x,y,height))
    _need(stream.readline(16)==b"h\n" and stream.readline(16)==b"f*\n",
          "缺少可核实的矢量实填图框。")
    bounds=(*points[0],*points[2])
    _need(points==_corners(bounds) and bounds[0]<bounds[2] and bounds[1]<bounds[3],
          "矢量图框的形状或顺序无效。")
    return bounds


def _frames(stream,w,h):
    def line():
        return stream.readline(256).split()
    for expected in (b"/ExtGState1 gs",b"/DeviceRGB CS",b"/DeviceRGB cs",b"0 0 0 SC",b"0 0 0 sc"):
        _need(line()==expected.split())
    outer=_matrix((1,1,0,0),_numbers(line(),[b"cm"],6))
    clip1=_rectangle(outer,_numbers(line(),[b"re",b"W*",b"n"],4),h)
    for expected in (b"1 1 1 sc",b"1 w",b"1 J",b"1 j",b"q"):
        _need(line()==expected.split())
    inner=_matrix(outer,_numbers(line(),[b"cm"],6))
    clip2=_rectangle(inner,_numbers(line(),[b"re"],4),h)
    _need(line()==[b"W*",b"n"])
    middle=_matrix(inner,_numbers(line(),[b"cm"],6))
    _need(line()==[b"q"])
    final=_matrix(middle,_numbers(line(),[b"cm"],6))
    background=_rectangle(final,_numbers(line(),[b"re",b"f"],4),h)
    page=_frame(stream,final,h)
    layer=_frame(stream,final,h)
    _need(line()==[b"Q"])
    error=_distance(_corners(page),_corners((0,0,w,h)))
    _need(error<=_EPS,"PDF 实绘页框与物理页面不符，可能缩放或裁切，已停止交付。")
    _need(all(_distance(_corners(page),_corners(rect))<=_CLIP for rect in (clip1,clip2,background)),
          "PDF 内部裁切范围与实绘页框不符，已停止交付。")
    l,t,r,b=layer
    _need(max(0,page[0])<l<r<min(w,page[2]) and max(0,page[1])<t<b<min(h,page[3])
          and r-l>=1 and b-t>=1,"PDF 图层框不在有效页面内部。")
    return page,layer,error,outer,middle


_DRAW={b"m":2,b"l":2,b"c":6,b"SC":3,b"sc":3,b"w":1,b"J":1,b"j":1}
_TEXT=re.compile(rb"(?:-?\d{1,8}(?:\.\d+)? 0 Td )?\(\\([0-7]{1,3})\) Tj")


def _check_drawing(stream,fonts,page,layer,h,outer,middle):
    """The frame prefix alone does not prove the chart survived the export."""
    stack=[outer]
    matrix=middle
    pending=False
    text=False
    font=None
    path=False
    strokes=glyphs=0
    for _ in range(3000000):
        raw=stream.readline(256)
        _need(raw.endswith(b"\n") and b"\0" not in raw)
        if raw==b"%%EOF\n":
            _need(stream.read(5)==b"Q\nQ\n" and len(stack)==2 and not (text or path or pending)
                  and strokes>=2 and glyphs>0,"矢量 PDF 未见完整图线、文字或图形状态。")
            return
        line=raw.split()
        _need(line)
        op=line[-1]
        if pending:
            _need(line==[b"W*",b"n"],"PDF 绘图裁切方式不受支持。")
            pending=False
        elif text:
            if op==b"Tf":
                _need(len(line)==3 and line[0] in fonts and _NUM.fullmatch(line[1]) and float(line[1])>0)
                font=line[0]
            elif raw==b"ET\n":
                _need(font)
                text=False
            else:
                match=_TEXT.fullmatch(raw[:-1])
                _need(font and match and 0<int(match[1],8)<=fonts[font])
                glyphs+=1
        elif raw==b"BT\n":
            _need(not path)
            text=True
            font=None
        elif raw==b"q\n":
            _need(len(stack)<32 and not path)
            stack.append(matrix)
        elif raw==b"Q\n":
            _need(stack and not path)
            matrix=stack.pop()
        elif op==b"cm":
            args=_numbers(line,[b"cm"],6)
            if args==(0,1,-1,0,0,0):
                # Origin rotates the vertical title inside a saved graphics state.
                matrix=None
            elif matrix is not None:
                matrix=_matrix(matrix,args)
        elif op==b"re":
            _need(not path and matrix is not None)
            bounds=_rectangle(matrix,_numbers(line,[b"re"],4),h)
            _need(min(_distance(_corners(bounds),_corners(box)) for box in (page,layer))<=_EPS,
                  "PDF 绘图裁切范围未覆盖图层，已停止交付。")
            pending=True
        elif op in _DRAW:
            _need(len(line)==_DRAW[op]+1 and all(_NUM.fullmatch(x) for x in line[:-1]))
            if op==b"m":
                _need(matrix is not None)
                path=True
            elif op in (b"l",b"c"):
                _need(path)
        elif raw in (b"h\n",b"S\n",b"b*\n"):
            _need(path)
            if op!=b"h":
                path=False
                strokes+=op==b"S"
        else:
            raise ValueError("PDF 含未知绘图操作，不能确认图框。")
    raise ValueError("PDF 绘图操作超过核验上限。")


def inspect_frame(raw:bytes):
    """Return top-left page and layer corners in points. No files or application access."""
    try:
        w,h,content,fonts=_page(raw)
        stream=BytesIO(content)
        with localcontext() as ctx:
            ctx.prec=128
            page,layer,error,outer,middle=_frames(stream,w,h)
            _check_drawing(stream,fonts,page,layer,h,outer,middle)
            return dict(width_pt=float(w),height_pt=float(h),max_error_pt=float(error),
                        page_pt=[[float(x),float(y)] for x,y in _corners(page)],
                        layer_pt=[[float(x),float(y)] for x,y in _corners(layer)])
    except (ArithmeticError,LookupError,TypeError,AttributeError,zlib.error) as exc:
        raise ValueError(_UNKNOWN) from exc
