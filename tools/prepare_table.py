"""Local two-step CSV preparation for the Studio browser and agent workflows."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from studio.import_table import convert, create_copy
from studio.selection import ChoiceError, redirected
from studio.source import CSV_LIMIT


def main():
    parser = argparse.ArgumentParser(description="Preview a value table before creating a new copy.")
    parser.add_argument("file",type=Path)
    parser.add_argument("--encoding",choices=("utf8","gb18030","utf16"),default="utf8")
    parser.add_argument("--separator",choices=("comma","semicolon","tab"),default="comma")
    parser.add_argument("--header",type=int,default=1,help="Physical line of the column names, starting at 1")
    parser.add_argument("--units",action="store_true",help="Use the following physical line as a unit row")
    parser.add_argument("--decimal-columns",nargs="+",type=int,default=[],help="1-based columns using a decimal comma")
    parser.add_argument("--workspace",type=Path)
    parser.add_argument("--confirm",metavar="PREVIEW_PROOF")
    args=parser.parse_args()
    options={n:getattr(args,n) for n in ("encoding","separator","header","units","decimal_columns")}
    try:
        if not args.file.is_file() or redirected(args.file):
            raise ChoiceError("请选择本机普通仪器文本文件。")
        with args.file.open('rb') as f:
            content=f.read(CSV_LIMIT+1)
        if args.confirm is not None:
            if not args.workspace:
                raise ChoiceError("创建副本需要单独指定结果工作区。")
            entry=create_copy(args.workspace,args.file.name,content,options,args.confirm)
            answer=dict(status="CREATED",source=str(entry["source"]),files=entry["files"])
        else:
            answer=dict(status="PREVIEW",**convert(args.file.name,content,options)[0])
        print(json.dumps(answer,ensure_ascii=False,indent=2))
    except (ChoiceError,OSError,ValueError) as exc:
        parser.error(str(exc))


if __name__=="__main__":
    main()
