"""Combine two local UTF-8 CSV files into a new literal XLSX or save the SIMULATED example."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio.source import inspect_csv
from studio.workbook_demo import _workbook,job_workbook
from studio.xlsx_loader import inspect_xlsx


def _table(snapshot, name, simulated):
    source=snapshot.source
    row_title="CSV 原行"
    while row_title in source["headers"]:
        row_title="_"+row_title
    header=[*source["headers"],row_title]
    rows=[header]+[[*cells,str(line)] for line,cells in snapshot.records]
    if not snapshot.records or any(len(c)>32767 for row in rows for c in row):
        raise ValueError("每张表至少需一条记录，单元格不可超过 32767 个字符。")
    # All source tokens are literal strings. Preserve 01, 1, decimal text and leading zeros.
    caption=("SIMULATED · 模拟数据 · " if simulated else "")+name+" / CSV SHA-256 "+source["sha256"]
    return name,rows,set(range(len(header))),caption


def combine(readings,recipes):
    if readings.samefile(recipes):
        raise ValueError("读数与配方应选择两个不同的 CSV 文件。")
    if any(p.suffix.casefold()!=".csv" for p in (readings,recipes)):
        raise ValueError("输入格式须为两份 UTF-8 CSV。")
    parts=[inspect_csv(path) for path in (readings,recipes)]
    simulated=any(t.source["simulated"] for t in parts)
    tables=[_table(t,name,simulated) for t,name in zip(parts,("读数","配方"),strict=True)]
    raw,ranges=_workbook(tables)
    # Exercise the same bounded reader used on reopening. Refuse an altered header or cell.
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/"tables.xlsx"
        path.write_bytes(raw)
        for name,rows,_,_ in tables:
            verified=inspect_xlsx(path,name,ranges[name])
            if (verified.source["headers"]!=rows[0] or [v for _,v in verified.records]!=rows[1:]
                    or (simulated and not verified.source["simulated"])):
                raise ValueError("工作簿与原表不一致，已停止写入。")
    for snapshot,source in zip(parts,(readings,recipes),strict=True):
        if hashlib.sha256(source.read_bytes()).hexdigest()!=snapshot.source["sha256"]:
            raise ValueError("转换中原表改变，请重新核对两份原件。")
    return raw,ranges


def main(argv=None):
    parser=argparse.ArgumentParser(description="新建双表快照，原始 CSV 保留在本地，不执行任何公式。")
    parser.add_argument("output",type=Path,help="尚不存在的 .xlsx 文件")
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--example",action="store_true",help="生成已标明 SIMULATED 的配套示例")
    mode.add_argument("--csv",nargs=2,type=Path,metavar=("READINGS","RECIPES"),help="读数表和配方表")
    opts=parser.parse_args(argv)
    if opts.output.suffix.casefold()!=".xlsx":
        parser.error("输出文件须为 .xlsx")
    try:
        raw,areas=job_workbook() if opts.example else combine(*opts.csv)
        with opts.output.open("xb") as out:
            out.write(raw)
    except FileExistsError:
        parser.error("目标已存在，未覆盖。请另取文件名。")
    except (ValueError,OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(dict(name=opts.output.name,sha256=hashlib.sha256(raw).hexdigest(),ranges=areas,
                          note="请以新工作簿为输入。源 CSV 修改后必须重新生成。"),ensure_ascii=False))


if __name__=="__main__":
    main()
