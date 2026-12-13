# XLSX 工作表与选区 · Workbook areas

[Studio](studio.md) · [实验室风格](appearance.md) · [85 mm PDF](pdf-width.md)

连续变化法使用同一工作簿的两张表。先选读数区域，再选配方区域。若两张原表分别存为 CSV，可用[本地转换与双表说明](continuous.md)生成字面值工作簿。

## 试一张表

从项目根目录运行 `python -I -B -X utf8 launch.py`，点 **Excel 示例**。只在本机生成一个模拟工作簿，包含三张表。选择其中一张，核对含表头的实际数据区域，点击 **读取选区并核对坐标**。

| 工作表 | 建议选区 | 核对内容 |
|---|---|---|
| 升降温 | `C4:F14` | 首条数据在第 5 行。D 为温度、E 为电压、F 为半宽。两段分别为 5–9 和 10–14 行。 |
| 标准曲线 | `C4:F14` | D 为角色，E 为浓度，F 为吸光度。仅 6、7、9、11、12、13、14 行纳入线性拟合。 |
| 传感器 | `C4:G16` | D 为时间，E、F、G 为三条响应。12 行，共 36 点。 |

原表说明在区域外。**核对原表** 显示列字母、表头位置和原行号。**更改选区** 会重新核对原件并作废旧确认。浏览器选入文件后刷新，需要重新选择原件。

要在自己的工作簿上操作，请选择 **选择 CSV 或 Excel**，也可以直接在项目根目录传入完整路径。先核实表头、单位、是否含隐藏记录或公式。用户资料只随本次任务保留在本机。整个工作簿会以原字节保存为 `input_snapshot.xlsx`，包括未选择的其他工作表。含敏感内容时，请先制作已授权的最小副本。

## Reproduce from an agent

Generate the same three-sheet simulated workbook with the Python 3.12 standard library. The command creates a new file in the current directory and refuses to overwrite an existing one.

```powershell
python -I -B -X utf8 studio/workbook_demo.py
python -I -B -X utf8 launch.py SIMULATED_studio.xlsx --sheet "升降温" --cell-range C4:F14
```

The picker only preselects scientific fields for its own built-in examples. For any other workbook, explicitly select X, Y and the relevant analysis. Add `--native` after checking the [native setup](dependencies.md) if an editable project is required.

```python
from studio.agent_entry import prepare

info = prepare("SIMULATED_studio.xlsx", {})
assert info["status"] == "NEEDS_CONFIRMATION"
request = {
    "sheet": "传感器", "cell_range": "C4:G16", "data_kind": "SIMULATED",
    "expected_sha256": info["source"]["sha256"],
    "x": "时间 [s]", "y": ["通道 C [mV]", "通道 A [mV]"],
    "y_quantity": "电压", "labels": ["丙", "甲"]
}
receipt = prepare("SIMULATED_studio.xlsx", request)
assert receipt["status"] == "PLAN_READY"
data = receipt["plan"]["data_analysis"]
assert data["rows"][0]["cell_refs"] == ["C5", "D5", "E5", "F5", "G5"]
print(data["sheet"], data["range_sha256"])
```

Use the sheet's exact name and one A1-style rectangle. Column indices in the plan start at one within the rectangle. `excel_column` and `header_cell` identify the worksheet coordinates. The values of `source_row` and the segment boundaries are actual Excel row numbers. Preserve the selected range hash and the complete input hash when replaying a decision.

## Supported data

Studio reads a bounded subset of ordinary SpreadsheetML workbooks. It never launches Excel. Use a visible sheet and literal numeric data in one rectangle. The first row of the rectangle must contain unique, nonempty, single-line headers. A displayed format is not a unit conversion.

- Formulas inside the selected range, cached results, merged cells intersecting the range, hidden rows or columns, ambiguous formats such as dates and percentages, and error cells are rejected. A formula outside the chosen range is not evaluated.
- Macros, external data connections, password-protected files, legacy XLS and binary workbooks are outside this profile. Do not rename a file to change its format.
- The file limit is 16 MiB, with at most 64 sheets, 512 parts, 16 MiB per expanded part and 48 MiB total expanded content. One sheet may contain at most 250,000 stored cells. The selected area must fit 128 columns, 100,000 observations and 250,000 cells including the header.
- If an instrument workbook relies on formulas or formatting, keep the original unchanged. Make a separate values-only table with explicit units and document the transformation before using it. No unsupported interpretation is applied on your behalf.

Validation covered simulated workbooks produced by an independent writer and by standard-library OOXML fixtures. Excel and WPS desktop round trips remain unverified.
