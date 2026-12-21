"""One immutable cache for verified shared-X CSV scatter and line+symbol previews."""
from dataclasses import dataclass
import hashlib
import json

from .plan import base_appearance, delivery_for, digest
from .style_presets import apply_style
from .source import is_managed_csv

VISUAL = frozenset(("preset","page","formats","style_order","style_overrides","style_ref"))
BASIC = frozenset(("data_kind","x","y","x_unit","y_unit","y_quantity","labels",
                   "kind","connect","connect_reason","expected_sha256","requirements"))
TTL = 600
MIN_ROWS = 2400


def _encoded(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(",",":")).encode("utf8")


def _science(request):
    if set(request)-BASIC-VISUAL or type(request.get("x")) is not str:
        return None
    if request.get("kind","scatter")=="scatter":
        if request.get("connect",False) is not False or "connect_reason" in request:
            return None
    elif request.get("kind")=="linesymbol":
        if request.get("connect") is not True or type(request.get("connect_reason")) is not str:
            return None
    else:
        return None
    return _encoded({k:v for k,v in request.items() if k not in VISUAL})


def header(plan):
    """Compare the complete sealed plan except for rows already represented by its digests."""
    data={k:v for k,v in plan["data_analysis"].items() if k!="rows"}
    return dict(plan,data_analysis=data)


def _identity(unsealed,data_bytes):
    """Stream the same canonical object used by plan.digest without decoding the rows."""
    h=hashlib.sha256()
    h.update(b"{")
    for index,key in enumerate(sorted(unsealed)):
        if index:
            h.update(b",")
        h.update(_encoded(key))
        h.update(b":")
        h.update(data_bytes if key=="data_analysis" else _encoded(unsealed[key]))
    h.update(b"}")
    return h.hexdigest()


@dataclass(frozen=True,slots=True)
class VerifiedScatter:
    session: str
    path: str
    resolved: str
    sha256: str
    browser_import: bool
    until: float
    key: bytes
    known: tuple
    data: bytes
    metadata: bytes

    @classmethod
    def capture(cls,session,path,browser_import,request,plan,now):
        data=plan["data_analysis"]
        chart=plan["chart_semantics"]
        profile=(plan["compiler_version"],chart["kind"],chart["connect"])
        if (path.suffix.casefold()!=".csv" or is_managed_csv(path)
                or profile not in (("P1","scatter",False),("P2","scatter",False),("P3","linesymbol",True))
                or len(data["rows"])<=MIN_ROWS
                or data["model"]!="none" or data["error_bindings"] or data["transformations"]
                or "traces" in chart or "segments" in chart or data.get("format")=="xlsx"):
            return None
        key=_science(request)
        if key is None:
            return None
        groups=plan["digests"]
        data_bytes=_encoded(data)
        head=header(plan)
        parts={k:v for k,v in head.items() if k not in ("plan_id","digests")}
        # Fail closed if the regular compiler ever changes its identity format.
        if (hashlib.sha256(data_bytes).hexdigest()!=groups["data_analysis"]
                or digest(chart)!=groups["chart_semantics"]
                or _identity(parts,data_bytes)!=plan["plan_id"]):
            return None
        metadata={k:v for k,v in parts.items() if k not in ("appearance","delivery")}
        return cls(session,str(path),data["source_ref"],data["sha256"],browser_import,now+TTL,key,
                   (groups["data_analysis"],groups["chart_semantics"]),data_bytes,_encoded(metadata))

    def matches(self,path,source,browser_import,request,known):
        return (type(known) is list and len(known)==2 and all(type(h) is str for h in known)
                and tuple(known)==self.known and self.key==_science(request)
                and self.path==str(path) and self.resolved==source.get("source_ref")
                and self.sha256==source.get("sha256") and self.browser_import is browser_import
                and source.get("format")!="xlsx" and not source.get("cell_range"))

    def refresh(self,request,runs):
        # No rows, statistics, serialized plans or file locations come from the client.
        plan=json.loads(self.metadata)
        chart=plan["chart_semantics"]
        style,saved=base_appearance(chart,request,runs)
        apply_style(style,chart,request,saved)
        style["preset_sha256"]=digest(style)
        plan["appearance"]=style
        plan["delivery"]=delivery_for(request)
        identity=_identity(plan,self.data)
        plan["digests"]=dict(data_analysis=self.known[0],chart_semantics=self.known[1],
                             appearance=digest(style),delivery=digest(plan["delivery"]))
        plan["plan_id"]=identity
        return plan
