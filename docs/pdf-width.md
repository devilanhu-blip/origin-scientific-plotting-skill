# 85 mm PDF · 单栏版式测试

[操作指南](studio.md) · [环境与依赖](dependencies.md) · [样式版本](appearance.md)

选择 **图件格式**，启用 PDF 或 PNG + PDF，再把 **PDF 页宽** 改为 **85 mm · 单栏测试**。这里量的是含留白的整页可见宽度，不是坐标框宽度。它不指定 PNG 的物理尺寸，也不代表符合某一本期刊的投稿规范。

已有受支持的 Origin 与 Python 环境时，给需要此功能的项目环境增加可选依赖。普通预览和默认页宽均无需 PDF 包。

```powershell
python -I -m pip install --only-binary=:all: --require-hashes -r requirements-layout.txt
python -I -B -X utf8 launch.py --native
```

预览在浏览器中显示数据与样式。实际排版在 Origin 中完成，刻度和标签的字号会先按目标宽度调整。原生输出后，程序将页面上的矢量图和文字整体等比缩放，再重开成品 PDF 量尺寸。以下图片是同一次运行的原生 PNG，在网页中显示的宽度不是毫米量尺。

![Three simulated series with an outside legend and larger native labels](gallery/SIMULATED-column-layout.png)

## Evidence for each native run

| File | What to inspect |
| --- | --- |
| `delivery/project.opju` | Editable original project. It retains native page settings and the enlarged text. |
| `origin-original.pdf` | Unmodified PDF exported by Origin. Use this as the source for comparison. |
| `delivery/graph.pdf` | The scaled vector PDF. The visible page width must be 84.90–85.10 mm. |
| `layout.json` | Original and final digests, scale, width, height, text sizes, approximate ink margins, glyph and path counts. |
| `graph.png` | Native export for visual checks. Only included in `delivery/` when PNG is selected. |

The profile checks a single unrotated page with coincident media and crop boxes. It measures the effective text size from embedded Origin vector glyphs and transformation matrices. The minimum accepted size is 7 pt. Type 3 glyph paths may not be searchable or editable as ordinary PDF text. Uniform scaling preserves the proportions of symbols, line widths and labels, so point sizes in the source project differ from physical sizes on paper.

## Limitations

- This profile handles the tested native export structure. It rejects missing font information, raster content, unexpected page geometry and unsupported text patterns. A long legend or title may need a shorter display label or the original page size.
- Numeric checks cannot determine whether two observations or labels are visually distinct. Review the original PDF, final PDF and PNG at their intended use size. Look for clipped labels, overlapping ticks, hidden caps and ambiguous series.
- If a publisher rescales the final PDF during placement, check the placed width and effective type size again.
- Use `page="85mm"` with `formats=["pdf"]` or `formats=["png", "pdf"]` in a planning request. Omit `page` for the default. The page target is a property of the delivery. Switching a lab preset does not set a paper width.
