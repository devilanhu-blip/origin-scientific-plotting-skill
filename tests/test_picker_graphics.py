"""SIMULATED tests of actual picker geometry using an in-memory SVG recorder.

Node is optional for this developer test. It is not used by Studio at runtime.
"""
from pathlib import Path
import shutil
import subprocess
import unittest

HTML = Path(__file__).resolve().parents[1] / "studio/index.html"
NODE = shutil.which("node")


def fragment(begin, end, source=HTML):
    content = source.read_text(encoding="utf8")
    start = content.index(begin)
    return content[start:content.index(end, start)]


@unittest.skipUnless(NODE, "optional JavaScript tests require Node")
class CardGeometry(unittest.TestCase):
    def run_case(self, code):
        script = (
            fragment("function scalar(", "function axisCaption(")
            + fragment("const traceRange=", "const halfWidths=", HTML.with_name("samples.js"))
            + fragment("function sampleRows(", "function evidenceFor(", HTML.with_name("samples.js"))
            + fragment("function drawCards(", "function symbolName(")
            + r"""
const assert=require("node:assert/strict");
const base={color:"#174C80",symbol:"circle",symbol_size:5,line:"solid",line_width:1.5};
const nodes=[], key={replaceChildren:()=>nodes.splice(0)};
const card={dataset:{value:"clean"},querySelector:()=>key};
const $=id=>({children:[card]});
let hint;
function set(id,text){if(id==="miniHint")hint=text}
function svg(g,tag,attrs){nodes.push({tag,...attrs})}
function marker(g,pen,x,y,r){nodes.push({tag:"marker",x,y,r})}
function test(rows,opts={}){
  drawCards({kind:"linesymbol",rows,baseline:{clean:base},...opts});
  return nodes.filter(x=>x.tag==="polyline").map(x=>x.points.split(" ").map(x=>x.split(",").map(Number)))
}
""" + code)
        p = subprocess.run([NODE, "-"], input=script, capture_output=True, encoding="utf8", timeout=20)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_peaks_and_valleys_survive_small_previews(self):
        self.run_case(r"""
for(const n of [120,121,241,500,501,1000]){
  const mid=Math.floor(n/2);
  const rows=Array.from({length:n},(_,i)=>[i+2,i,i===mid?10:i===mid+1?-6:0]);
  const [points]=test(rows);
  assert.equal(points.length,n);
  assert.equal(points[mid][1],7);
  assert.equal(points[mid+1][1],48);
  assert.equal(nodes.filter(x=>x.tag==="marker").length,n);
}
""")

    def test_independent_grids_and_group_ends(self):
        self.run_case(r"""
const rows=[[2,0,6],[3,3,9],[2,0,0],[3,2,1],[4,1,2]];
const parts=test(rows,{traces:[{first:1,last:2},{first:3,last:5}],baseline:{clean:{series:[base,base]}}});
assert.deepEqual(parts.map(a=>a.length),[2,3]);
assert.match(hint,/全部 5 个观测点/);
assert.equal(parts[0][1][1],7);
assert.equal(parts[1][0][1],48);
assert.ok(parts[1][1][0]>parts[1][2][0]);
assert.equal(nodes.filter(x=>x.tag==="marker").length,5);
""")

    def test_each_sample_uses_its_own_endpoints(self):
        self.run_case(r"""
const rows=[[2,0,0,5],[3,3,1,6]];
const errors=[{},{}],error_rows=[[1,-1,1,0,5,5],[0,1,1,2,4,8]];
const parts=test(rows,{ys:[{},{}],errors,error_rows,baseline:{clean:{series:[base,{...base,color:"#D55E00"}]}}});
assert.deepEqual(parts.map(a=>a.length),[2,2]);
assert.match(hint,/全部 4 个观测点/);
const bars=nodes.filter(x=>x.tag==="path"&&x.d.includes("h4"));
assert.deepEqual(bars.map(b=>b.stroke),[base.color,"#D55E00"]);
assert.match(bars[0].d,/M12 48V/);
assert.match(bars[1].d,/M94 [0-9.]+V7/);
assert.ok(parts[1][0][1]<parts[0][0][1]);
""")

    def test_no_surrogate_trace_for_dense_rows(self):
        self.run_case(r"""
const rows=Array.from({length:1001},(_,i)=>[i+2,i,i===250?20:0]);
assert.deepEqual(test(rows),[]);
assert.match(hint,/仅示点线风格/);
assert.equal(nodes.filter(x=>x.tag==="line").length,1);
assert.equal(nodes.filter(x=>x.tag==="marker").length,1);
""")

    def test_segment_break_and_error_whiskers(self):
        self.run_case(r"""
const rows=[[2,0,0,1,-1,1],[3,1,2,8,-6,10],[4,1,1,0,1,1],[5,0,0,1,-1,1]];
const parts=test(rows,{segments:[{first:1,last:2},{first:3,last:4}],error:{},
                       baseline:{clean:{series:[base,base]}}});
assert.deepEqual(parts.map(a=>a.length),[2,2]);
assert.equal(parts[0][1][0],parts[1][0][0]);
assert.notEqual(parts[0][1][1],parts[1][0][1]);
const bars=nodes.filter(x=>x.tag==="path"&&x.d.includes("h4"));
assert.equal(bars.length,3);
assert.match(bars[1].d,/48V7/);
""")


if __name__ == "__main__":
    unittest.main()
