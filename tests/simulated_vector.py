"""SIMULATED single-page vector fixtures. Test data only, not an Origin output."""
import hashlib
import math
import zlib


def path(x,y,w,h):
    return f"{x} {y} m\n{x+w} {y} l\n{x+w} {y+h} l\n{x} {y+h} l\nh\nf*\n".encode()


def drawing():
    prefix=(b"/ExtGState1 gs\n/DeviceRGB CS\n/DeviceRGB cs\n0 0 0 SC\n0 0 0 sc\n"
            b"1 0 0 1 0 0 cm\n0 0 100 80 re W* n\n1 1 1 sc\n1 w\n1 J\n1 j\n"
            b"q\n1 0 0 -1 0 80 cm\n0 0 100 80 re\nW* n\n1 0 0 -1 0 80 cm\n"
            b"q\n1 0 0 -1 0 80 cm\n0 0 100 80 re f\n")
    tail=(b"Q\nq\n0 0 100 80 re\nW* n\n0 0 0 SC\n20 20 m\n80 20 l\nS\n20 20 m\n20 70 l\nS\n"
          b"BT\n/Font1 20 Tf\n(\\1) Tj\nET\nQ\nQ\nq\n0 0 0 sc\nq\n0 0 0 sc\n%%EOF\nQ\nQ\n")
    return prefix+path(0,0,100,80)+path(20,10,60,50)+tail


def packet(ref,data):
    return (b"<<\n/Length "+str(ref).encode()+b" 0 R\n/Filter /FlateDecode\n>>\nstream\n"
            +data+b"endstream\n")


def fixture(body=None,*,compressed=None,edit=None):
    raw=bytearray(b"%PDF-1.2\n%\xe2\xe3\xcf\xd3\n")
    page=zlib.compress(drawing() if body is None else body) if compressed is None else compressed
    char=zlib.compress(b"400 0 0 0 400 400 d1\n0 0 m\n10 0 l\n0 20 l\nh\nf\n")
    objects=[
        b"<</Type/Catalog\n/Pages 2 0 R\n>>\n",b"<</Type/Pages\n/Count 1\n/Kids [4 0 R\n]\n>>\n",b"",
        b"<</Type/Page\n/Resources 5 0 R\n/Parent 2 0 R\n/MediaBox [0 0 100 80]\n"
        b"/Group <</S /Transparency  /CS /DeviceRGB  /I false  /K false>>\n/Contents 7 0 R\n>>\n",
        b"<<\n/ExtGState<</ExtGState1 15 0 R\n>>\n/Font<</Font1 8 0 R\n>>\n"
        b"/ProcSet[/ImageB\n/ImageC\n/ImageI\n/PDF\n/Text\n]\n>>\n",
        str(len(page)).encode()+b"\n",packet(6,page),
        b"<</Type/Font\n/Widths 9 0 R\n/FirstChar 1\n/LastChar 1\n/Encoding 10 0 R\n"
        b"/Resources 11 0 R\n/CharProcs 12 0 R\n/Subtype /Type3\n/Name /Simulated\n"
        b"/FontBBox [0 0 400 400]\n/FontMatrix [0.001 0 0 0.001 0 0]\n>>\n",
        b"[ 400]\n",b"<</Type/Encoding\n/Differences[1\n/s49\n]\n>>\n",
        b"<<\n/ExtGState<</ExtGState1 15 0 R\n>>\n>>\n",b"<<\n/s49 14 0 R\n>>\n",
        str(len(char)).encode()+b"\n",packet(13,char),
        b"<</Type/ExtGState\n/LW 0/LC 0/LJ 0/ML 10/FL 1/SA true\n>>\n"]
    if edit:
        number,before,after=edit
        assert before in objects[number-1]
        objects[number-1]=objects[number-1].replace(before,after,1)
    offsets=[]
    for i,value in enumerate(objects,1):
        offsets.append(len(raw))
        raw.extend(f"{i} 0 obj\n".encode()+value+b"endobj\n")
    start=len(raw)
    raw.extend(b"xref\n0 16\n0000000000 65535 f \n")
    for offset in offsets:raw.extend(f"{offset:010d} 00000 n \n".encode())
    return bytes(raw)+f"trailer\n<<\n/Size 16\n/Root 1 0 R\n>>\nstartxref\n{start}\n%%EOF\n".encode()


def native_pdf(name="graph.pdf", *, scale=1.0):
    """Return deterministic, distinct drawing bytes. Scaling leaves the physical page unchanged."""
    factor=float(scale)
    if not math.isfinite(factor) or not 0<factor<=10:
        raise ValueError("模拟绘图倍率需大于 0 且不超过 10。")
    tag=hashlib.sha256(str(name).encode("utf8")).hexdigest()[:16].encode("ascii")
    value=f"{factor:.9f}".rstrip("0").rstrip(".").encode("ascii")
    data=drawing().replace(b"1 0 0 1 0 0 cm",value+b" 0 0 "+value+b" 0 0 cm",1)
    return fixture(data,edit=(8,b"/Name /Simulated",b"/Name /Simulated"+tag))
