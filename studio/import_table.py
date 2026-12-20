"""Prepare one explicitly reviewed instrument value table. Never edit an input."""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
import re
import secrets

from .selection import ChoiceError, require, file_hash, redirected
from .source import CSV_LIMIT, MAX_ROWS, SourceError, describe, recognized_unit, simulated_table, simulation_marker, unit_key
from .workspace import root_path


SEPARATORS = {"comma": ",", "semicolon": ";", "tab": "\t"}
ENCODINGS = {"utf8": "utf-8-sig", "gb18030": "gb18030", "utf16": "utf-16"}
DECIMAL_COMMA = re.compile(r"[+-]?(?:[0-9]+,[0-9]+|,[0-9]+)(?:[Ee][+-]?[0-9]+)?")
PLAIN_INTEGER = re.compile(r"[+-]?[0-9]+(?:[Ee][+-]?[0-9]+)?")
ROW_FIELD = "原记录行"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def serialized(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")).encode("utf8")


def _check(name, content, options):
    require(isinstance(name, str) and len(name) <= 120 and name == name.strip()
            and Path(name).suffix.lower() in {".txt", ".csv", ".tsv"}
            and not re.search(r'[\x00-\x1f\\/:*?"<>|]', name), "请选单个 CSV、TSV 或 TXT 文件。")
    require(type(content) is bytes and 0 < len(content) <= CSV_LIMIT, "文件需非空且不超过 16 MiB。")
    require(type(options) is dict and set(options)=={"encoding","separator","header","units","decimal_columns"},
            "请指定编码、分隔符、表头行、单位行和小数写法。")
    enc, sep = options["encoding"], options["separator"]
    require(isinstance(enc, str) and enc in ENCODINGS and isinstance(sep, str) and sep in SEPARATORS,
            "无法识别编码或分隔符。")
    require(type(options["header"]) is int and 1 <= options["header"] <= 100
            and type(options["units"]) is bool, "请给出 1–100 之间的表头原行号。")
    cols = options["decimal_columns"]
    require(type(cols) is list and len(cols) <= 127 and all(type(v) is int and v > 0 for v in cols)
            and len(cols) == len(set(cols)), "请逐列填写小数逗号所在的列号，不要重复。")
    require(not cols or sep != "comma", "逗号分隔时不做小数逗号换算。请先核对原件。")
    if content.startswith((b"\xff\xfe",b"\xfe\xff")):
        require(enc == "utf16","文件标记为 UTF-16，请明确选择相符的编码。")
    if content.startswith(b"\xef\xbb\xbf"):
        require(enc == "utf8","文件带 UTF-8 标记，请确认读取编码。")
    if enc == "utf16":
        require(content.startswith((b"\xff\xfe",b"\xfe\xff")), "UTF-16 原件需带字节顺序标记。")
    try:
        text = content.decode(ENCODINGS[enc], errors="strict")
    except UnicodeError as exc:
        raise ChoiceError("读取失败，请按仪器导出选项核实文件编码。") from exc
    require("\x00" not in text and "\ufffd" not in text, "发现空字符或替代字符，请核实编码和仪器原件。")
    return text


def _columns(header, units):
    require(2 <= len(header) <= 127, "需要 2–127 列，另加一列保留原行。请检查表头行和分隔符。")
    require(len(header) == len(units),"单位行的列数与表头不一致。")
    output=[]
    for i,(label,item) in enumerate(zip(header,units,strict=True),1):
        require(label.strip() and not re.search(r"[\r\n]",label) and len(label)<=480,
                f"原列 {i} 需要非空单行表头。")
        unit=item.strip()
        if unit:
            if unit[0:1]=="[" and unit.endswith("]"):
                unit=unit[1:-1].strip()
            require(unit and "\n" not in unit and "\r" not in unit and len(unit)<=48
                    and (unit=="1" or recognized_unit(unit)), f"原列 {i} 的单位无法确认，请核对单位行。")
            current=describe(label,i)
            require(not current.get("unit_conflict") and (not current.get("unit") or
                    unit_key(current["unit"])==unit_key(unit)), f"原列 {i} 表头与单位行相互矛盾。")
            if not current.get("unit"):
                label=label.rstrip()+" ["+unit+"]"
        output.append(label)
    require(len(set(h.strip() for h in [*output,ROW_FIELD]))==len(output)+1,
            "表头重复或已含原记录行。请先确认原列身份。")
    return output


def convert(name, content, options):
    text = _check(name, content, options)
    reader=csv.reader(io.StringIO(text,newline=""),delimiter=SEPARATORS[options["separator"]],strict=True)
    line0=options["header"]
    records=[]; preface=[]; header=None; unit_cells=None
    try:
        while True:
            line=reader.line_num+1
            row=next(reader,None)
            if row is None:
                break
            if line<line0:
                require(reader.line_num<line0, "表头落在带引号的跨行记录内，请选择该条记录的起始行。")
                preface.append([line,row])
            elif line==line0:
                header=row
                require(reader.line_num==line, "表头必须在独立的一行。")
            elif options["units"] and unit_cells is None:
                unit_cells=row
                require(reader.line_num==line and any(c.strip() not in ("","1","[1]") for c in row),
                        "单位行应包含明确的单位。不会把第一条数字当成单位行。")
            else:
                require(header and len(row)==len(header),
                        f"原行 {line} 的列数与表头不一致，请核对分隔符、空行或缺失列。")
                require(len(records)<MAX_ROWS,"每份最多 100000 条观测。")
                records.append((line,row))
    except csv.Error as exc:
        raise ChoiceError(f"请检查原行 {reader.line_num} 附近的引号与分隔符。") from exc
    require(header and records, "需要表头及至少一条观测，请检查原行号。")
    headers=_columns(header,unit_cells if unit_cells is not None else [""]*len(header))
    decimals=options['decimal_columns']
    require(all(i<=len(headers) for i in decimals),"小数逗号的列号超出表头范围。")
    simulated=(simulation_marker(text) or simulated_table(name,header,records)
               or simulated_table(name,headers,records))
    output=io.StringIO(newline="")
    writer=csv.writer(output,lineterminator="\r\n")
    row_field = ROW_FIELD + (" · SIMULATED" if simulated else "")
    require(not any(h.strip().startswith(ROW_FIELD) for h in headers),
            "这张表已有原记录行，请直接使用整理过的副本，不要重复转换。")
    writer.writerow([*headers,row_field])
    sample=[]; mappings=[]; changed=0
    physical=2
    for n,raw in records:
        cells=raw.copy()
        for col in decimals:
            token=raw[col-1].strip()
            if not token or PLAIN_INTEGER.fullmatch(token):
                continue
            require(DECIMAL_COMMA.fullmatch(token),
                    f"原行 {n} 第 {col} 列不能按小数逗号解释。请检查列号、检出限或千分位。")
            cells[col-1]=raw[col-1].replace(",",".")
            changed+=1
        writer.writerow([*cells,str(n)])
        mappings.append([n,physical])
        if len(sample)<5:
            sample.append(dict(source=n,prepared=physical,before=raw,after=cells))
        physical+=1+sum(len(re.findall(r"\r\n|\n|\r",c)) for c in cells)
    data=output.getvalue().encode("utf-8-sig")
    require(len(data)<=CSV_LIMIT,"整理后的值表超过 16 MiB，请在副本中按完整实验范围拆分。")
    facts=dict(schema="studio.csv-preparation/1",original_name=name,original_sha256=digest(content),
               values_sha256=digest(data),options=options,original_headers=header,units=unit_cells,
               headers=headers+[row_field],simulated=bool(simulated),changed_decimal_marks=changed,
               n=len(records),rows=mappings)
    preview=dict(facts,preview=sample,preface=[[n, " | ".join(row)[:240]] for n,row in preface],skipped=len(preface),
                 proof=digest(serialized(facts)))
    del preview["rows"]
    return preview, data, facts


def create_copy(root, name, content, options, expected):
    """Reparse the same bytes. A different source or rule set requires a new preview."""
    preview,data,facts=convert(name,content,options)
    require(expected==preview["proof"],"文件或读取规则已变化。请重新查看预览并确认。")
    root=root_path(root)
    store=root/"prepared"
    require(not redirected(store) and store.resolve().parent==root,"整理目录无效。")
    store.mkdir(parents=True,exist_ok=True)
    folder=store/("values_"+secrets.token_hex(8))
    folder.mkdir(exist_ok=False)
    prefix="SIMULATED_" if facts['simulated'] else ""
    fn=prefix+"values_"+preview["proof"][:12]+".csv"
    files={"original.bin":content,"source-map.json":serialized(facts),fn:data}
    for k,blob in files.items():
        require(not redirected(folder) and folder.resolve().parent==store and not redirected(folder/k),
                "整理目录已变化，请重新确认。")
        with (folder/k).open('xb') as f:
            f.write(blob)
    record=dict(source=folder/fn,proof=expected,files={k:digest(v) for k,v in files.items()})
    verify_copy(record)
    return record


def verify_copy(record):
    folder=record["source"].parent
    require(folder.resolve()==folder and not any(redirected(p) for p in (folder,*folder.parents)),
            "整理副本位置异常。")
    for k,h in record["files"].items():
        p=folder/k
        require(not redirected(p) and p.is_file() and file_hash(p)==h,
                "原件快照、整理规则或值表有变化。请用原件重新整理。")


def verify_managed(path, raw):
    """Reconstruct a managed CSV from the frozen input, including after reload.

    Do not use untrusted file names in a map to find other files. Standalone
    files explicitly selected elsewhere are ordinary new inputs.
    """
    try:
        p=Path(path).absolute()
        folder=p.parent
        require(folder.parent.name.casefold()=="prepared" and
                re.fullmatch(r"values_[0-9a-f]{16}",folder.name,re.I) and
                folder.resolve()==folder and not any(redirected(v) for v in (folder,*folder.parents)),
                "整理目录无效。")
        def bounded(name,limit):
            f=folder/name
            require(not redirected(f) and f.is_file() and f.resolve().parent==folder,
                    "整理材料不完整。")
            with f.open("rb") as stream:
                blob=stream.read(limit+1)
            require(len(blob)<=limit,"整理材料大小不符。")
            return blob
        body=bounded("source-map.json",2*CSV_LIMIT)
        data=json.loads(body)
        original=bounded("original.bin",CSV_LIMIT)
        preview,expected,rebuilt=convert(data["original_name"],original,data["options"])
        name=("SIMULATED_" if rebuilt["simulated"] else "")+"values_"+preview["proof"][:12]+".csv"
        same_name = p.name == name or (p.name.casefold() == name.casefold()
                                       and not redirected(p) and p.samefile(folder/name))
        require(same_name and serialized(rebuilt)==body and expected==raw,
                "文件、读取规则或整理值不符。")
        tracked=dict(source=p,proof=preview["proof"],name=rebuilt["original_name"],
                     files={name:digest(raw),"source-map.json":digest(body),"original.bin":digest(original)})
        verify_copy(tracked)
        return tracked
    except (KeyError, ValueError, TypeError, OSError, RuntimeError, RecursionError, ChoiceError) as exc:
        raise SourceError("PREPARED_CHANGED","source",
                          "原件快照、读取规则、原行对照或整理值表发生变化。请核对原件并重新整理。") from exc
