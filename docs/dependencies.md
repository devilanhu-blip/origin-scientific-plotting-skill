# Dependencies and tested environments

Studio preview and plan saving use Python 3.12 and the local browser. The original error-bar CLI also uses Pillow. Native Origin export has separate requirements below. Dependency installation and CI provisioning can require a download.

| Component | Public Alpha support | Environment checked |
| --- | --- | --- |
| Operating system | Windows x86-64, ordinary local disk paths | Windows 11 x64, build 26300 |
| Interpreter | CPython 3.12.x x64, selected by the caller | CPython 3.12.15 x64 on the development machine. Other patch releases and Windows builds have no independent trial on record. |
| PNG renderer | Pillow 12.3.0, CPython 3.12 Windows x86-64 wheel | Official wheel SHA-256 `a2b55dd6b2a4c4b7d87ffa56bdb33fdc5fdb9a462173861a7bc097f17d91cb09` |
| Labels | Local regular and bold font files covering the characters in the figure | Microsoft YaHei regular/bold on the development machine. Hosted CI is configured to use Noto Sans CJK SC 2.004. |
| Optional Origin worker | Licensed local Origin 2026b, file version 10.3.5.243, API `@V = 10.350243`, registered Origin.Application COM server | One x64 Windows workstation, Microsoft YaHei, originpro 1.1.15, OriginExt 1.2.5, NumPy 2.5.3 and pandas 3.0.6 |

### Obtaining the runtime

1. Use a 64-bit CPython 3.12 installation from a trusted distributor. The Python 3.12.15 security release provides source. Python 3.12.10 was the last 3.12 release with python.org Windows installers. The recorded 3.12.15 test identifies a patch level, not a Windows installer available from that release page. [Python 3.12.15 release](https://www.python.org/downloads/release/python-31215/) · [Python 3.12.10 release](https://www.python.org/downloads/release/python-31210/)
2. Follow the [installation instructions](../README.md) in a project-local environment. The dependency lock identifies the Pillow version and wheel hash. For a disconnected computer, obtain the named wheel from the official release on another computer and transfer it in accordance with local policy. The `cp312-cp312-win_amd64` tags select the required Python ABI and platform. [Pillow 12.3.0 release files](https://pypi.org/project/pillow/12.3.0/#files)
3. The default Chinese labels use `msyh.ttc` and `msyhbd.ttc` from Windows Fonts. Alternatively, select regular and bold fonts with Chinese coverage using the local configuration fields `font_regular` and `font_bold`. An openly licensed pair is the SC Regular and Bold OTF from the Noto Sans CJK 2.004 release. Run `doctor` using the same interpreter and config as the draft. Verify the glyphs in the resulting PNG for your own labels. [Microsoft YaHei](https://learn.microsoft.com/en-us/typography/font-list/microsoft-yahei) · [Noto Sans CJK 2.004](https://github.com/notofonts/noto-cjk/releases/tag/Sans2.004)

### Workbook and layout options

The bounded XLSX reader and versioned style library use the Python standard library. For the optional 85 mm profile only, install the pinned [pypdf wheel](../requirements-layout.txt) in the same Python environment as the native worker. The default page, standard-library previews and workbook inspection do not use it. [Layout and measurements](pdf-width.md)

### Optional Windows automation

Obtain and activate your own supported Origin installation. Install the Python dependencies in [requirements-native.txt](../requirements-native.txt) in a dedicated environment using the [README instructions](../README.md). The listed versions pin direct dependencies. The application is a separate product. The public connector reads the registered server location, verifies the executable version and checks the in-process API version. Native titles require Microsoft YaHei on the tested machine. The automation profile needs a fresh, empty session. Close your own projects after saving them before starting it.

See [OriginLab's external Python overview](https://docs.originlab.com/externalpython/), [originpro](https://pypi.org/project/originpro/1.1.15/), [OriginExt](https://pypi.org/project/originext/1.2.5/), [validation](validation.md) and [third-party notices](../THIRD_PARTY_NOTICES.md).
