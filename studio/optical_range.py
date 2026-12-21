"""Decide inverse limits on original transmittance, independently of display precision."""
from decimal import Decimal, localcontext
from fractions import Fraction
from math import lcm

from .source import Snapshot, SourceError


def _sign(x):
    return (x > 0) - (x < 0)


def _q(value):
    return Fraction(str(value))


def _log_value(t):
    # Decimal.log10 is correctly rounded. Enclose its absolute error by one
    # last place. All subsequent sign tests use rational arithmetic.
    with localcontext() as context:
        context.prec = 96
        a = -t.log10()
        # Exact decimal powers return short integers (e.g. -log10(.1) == 1),
        # whose stored exponent is not the precision used for the operation.
        error = Fraction(0) if t == Decimal(1).scaleb(t.adjusted()) else Fraction(10) ** (a.adjusted()-context.prec+1)
        return Fraction(a),error


def _product_sign(values):
    """Sign of the log of a product with rational exponents, or None if too large."""
    powers = [(t, w) for t, w in values.items() if w and t != 1]
    denominator = 1
    for _, w in powers:
        denominator = lcm(denominator, w.denominator)
        if denominator.bit_length() > 20:
            return None
    product = Fraction(1)
    budget = 262144
    for t, w in powers:
        k = int(w * denominator)
        budget -= abs(k) * (t.numerator.bit_length() + t.denominator.bit_length())
        if budget < 0:
            return None
        product *= t ** k
    return _sign(product - 1)


class OpticalRange:
    def __init__(self, block, standards, limits):
        self.low, self.high = map(_q, limits)
        self.raw = {}
        self.log = {}
        self.location = {}
        for r in block["records"]:
            line = r["source_row"]
            self.location[line] = (r["sheet"]+"!" if r.get("sheet") else "")+r["cell"]
            value = Decimal(r["raw_text"].strip())
            # Validated upstream. Scaling by a power of ten needs no rounding.
            if block["input"] == "percent":
                sign, digits, exponent = value.as_tuple()
                value = Decimal((sign, digits, exponent-2))
            self.raw[line] = Fraction(value)
            self.log[line] = _log_value(value)
        self.xs = [(r["source_row"], _q(r["x"])) for r in standards]
        n = len(self.xs)
        self.mean = sum(x for _,x in self.xs)/n
        sxx = sum((x-self.mean)**2 for _,x in self.xs)
        self.y_mean = sum(self.log[i][0] for i,_ in self.xs)/n
        self.mean_error = sum(self.log[i][1] for i,_ in self.xs)/n
        self.coeffs = [(i,(x-self.mean)/sxx) for i,x in self.xs]
        self.slope = sum(self.log[i][0]*w for i,w in self.coeffs)
        self.slope_error = sum(self.log[i][1]*abs(w) for i,w in self.coeffs)
        self._cache = {}
        if abs(self.slope) <= self.slope_error:
            raise SourceError("INVERSE_PRECISION","fit","透光率原文无法可靠辨别斜率方向，请核对标准点。")

    def compare(self, line, x):
        """Sign of measured X minus x. Distinguish proven equality from a close result."""
        a, error = self.log[line]
        delta = a - self.y_mean - self.slope*(x-self.mean)
        bound = error + self.mean_error + abs(x-self.mean)*self.slope_error
        if abs(delta) > bound:
            return _sign(delta)*_sign(self.slope)
        # Aobs - Afit = log10(product(Ti**wi)/Tobs). Only the
        # unresolved cases pay for the exact product. Never snap to a limit.
        key = (self.raw[line], x)
        if key not in self._cache:
            powers = {self.raw[line]:Fraction(-1)}
            base = Fraction(1,len(self.xs))
            for i,w in self.coeffs:
                t = self.raw[i]
                powers[t] = powers.get(t,0) + base + w*(x-self.mean)
            decision = _product_sign(powers)
            if decision is None:
                raise SourceError("INVERSE_PRECISION",self.location[line],
                                  "原始透光率过于接近判据，无法可靠判定。请核实原始精度和方法，暂停反算。")
            self._cache[key] = decision*_sign(self.slope)
        return self._cache[key]

    def side(self, line):
        low = self.compare(line,self.low)
        if low <= 0:
            return "below_range" if low < 0 else "lower"
        high = self.compare(line,self.high)
        return "above_range" if high > 0 else "upper" if high == 0 else "in_range"

    def measured(self, line, side, prior):
        # Exact endpoints are method values. Keep the established fitted
        # double response for ordinary interior readings, not for lost detail.
        if side == "lower":
            return self.low
        if side == "upper":
            return self.high
        if self.low < prior < self.high and float(prior) not in (float(self.low),float(self.high)):
            return prior
        return self.mean + (self.log[line][0]-self.y_mean)/self.slope


def edited_inputs(data, raw_by_row):
    """Rebuild row roles and numeric values from a previously verified in-memory plan."""
    from copy import deepcopy
    from .optical import _reading

    block = deepcopy(data["optical"])
    result = data["inverse"]
    spec = data["calibration"]
    edits = {} if raw_by_row is None else raw_by_row
    lines = {r["source_row"]:r["cells"] for r in data["source_rows"]}
    if (not isinstance(edits,dict) or any(type(i) is not int or i not in lines or
            not isinstance(value,str) for i,value in edits.items())):
        raise SourceError("OPTICAL_EDIT","optical.records","请按实际原行提供改后的原始透光率文本。")
    names = data["headers"]
    role = names.index(spec["role_column"])
    identity = names.index(result["id_column"])
    x = data["x"]["column"]-1
    axis = block["source_axis"]
    y = axis["column"]-1
    roles = {spec["standard_value"]:"standard", result["unknown_value"]:"unknown"}
    for key in ("qc","blank"):
        if key+"_value" in result:
            roles[result[key+"_value"]] = key
    records = {k:[] for k in ("standard","unknown","qc","blank")}
    snapshot = Snapshot(data,[])
    if list(lines) != [r["source_row"] for r in block["records"]]:
        raise SourceError("OPTICAL_EDIT","optical.records","换算记录与原行不一致。")
    for r in block["records"]:
        i = r["source_row"]
        row = lines[i]
        if r["raw_text"]!=row[y] or r["role"]!=row[role] or row[role] not in roles:
            raise SourceError("OPTICAL_EDIT",r["cell"],"透光率或角色与原格不一致。")
        token = edits.get(i,row[y])
        _,_,value = _reading(snapshot,axis,i,token,block["input"]=="percent")
        r["raw_text"] = token
        item = dict(source_row=i,id=row[identity],raw_y=float(value),y=float(value))
        kind = roles[row[role]]
        if kind in ("standard","qc"):
            item["x"] = float(row[x])
        elif kind=="unknown":
            item["dilution"] = (float(row[names.index(result["dilution_column"])])
                                if "dilution_column" in result else result["dilution"])
        records[kind].append(item)
    return block,records
