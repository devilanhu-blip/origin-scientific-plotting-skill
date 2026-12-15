"""Read-only metadata checks for an explicit doctor request.

No probing takes place when this module is imported. Only a fixed vocabulary,
version numbers and booleans are returned to the caller.
"""
from importlib import metadata
from importlib.util import find_spec
from pathlib import Path
import re
import sys
import sysconfig


TESTED_BUILD = "10.3.5.243"
TESTED_PACKAGES = {
    "originpro": "1.1.15",
    "OriginExt": "1.2.5",
    "numpy": "2.5.3",
    "pandas": "3.0.6",
    "pypdf": "6.20.0",
}
OFFLINE_FILES = (
    "agent_entry.py", "plan.py", "source.py", "selection.py", "web.py", "index.html",
    "drafts.py", "versions.py", "picker.js", "picker.css",
    "artifacts.py", "page_layout.py", "xlsx_loader.py", "style_presets.py", "half_width.py",
    "calibration.py", "workbook_demo.py", "review.py", "traces.py", "samples.js",
    "arrhenius.py", "kinetics.js", "continuous.py", "continuous.js", "checks.js", "scientific_checks.py",
    "choices.py", "composition.js", "composition.css", "quick_look.py", "preferences.py",
    "history.py", "style_exchange.py", "result_index.py", "workspace.py",
    "workspace_api.py", "workspace.js", "workspace.css",
    "partitions.py", "replicates.py", "study.js", "study.css",
    "inverse.py", "inverse.js", "inverse.css",
)
NATIVE_FILES = ("native.py", "native_fit.py", "native_errors.py", "guard.py", "guard_windows.py",
                "native_kinetics.py", "native_job.py", "native_replicates.py", "native_inverse.py")
VERSION = re.compile(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,3}(?:(?:a|b|rc|\.post|\.dev)[0-9]{1,4})?")


def _numbers(values, size):
    if not isinstance(values, tuple) or len(values) != size:
        return None
    if any(type(v) is not int or not 0 <= v <= 65535 for v in values):
        return None
    return ".".join(map(str, values))


def _platform():
    system = {"win32": "Windows", "linux": "Linux", "darwin": "macOS"}.get(sys.platform, "Other")
    version = None
    if system == "Windows":
        try:
            info = sys.getwindowsversion()
            version = _numbers((info.major, info.minor, info.build), 3)
        except Exception:
            pass
    try:
        tag = sysconfig.get_platform()
        arch = {"win-amd64": "x64", "win-arm64": "arm64", "win32": "x86",
                "linux-x86_64": "x64", "linux-aarch64": "arm64"}.get(tag, "unknown")
    except Exception:
        arch = "unknown"
    return dict(system=system, version=version, architecture=arch)


def _interpreter():
    implementation = {"cpython": "CPython", "pypy": "PyPy"}.get(sys.implementation.name, "Other")
    return dict(implementation=implementation, version=_numbers(sys.version_info[:3], 3),
                bits=64 if sys.maxsize > 2**32 else 32)


def _dependency(name, expected):
    """Look up top-level specs and distribution metadata, never import the dependency."""
    result = dict(version=None, tested_version=expected, discoverable=None, status="UNKNOWN")
    try:
        result["discoverable"] = find_spec(name) is not None
        version = metadata.version(name)
        if isinstance(version, str) and VERSION.fullmatch(version):
            result["version"] = version
            result["status"] = "TESTED" if version == expected else "UNVERIFIED"
        if not result["discoverable"]:
            result["status"] = "MISSING"
    except metadata.PackageNotFoundError:
        result["status"] = "UNKNOWN" if result["discoverable"] else "MISSING"
    except Exception:
        # Errors may contain private paths, registry values or arbitrary metadata.
        result["status"] = "UNKNOWN"
    return result


def _origin(windows):
    result = dict(registration="NOT_APPLICABLE", file_version=None, tested_version=TESTED_BUILD,
                  build_status="NOT_APPLICABLE", existing_session=None)
    if not windows:
        return result
    result.update(registration="UNKNOWN", build_status="UNKNOWN")
    try:
        from .guard import registered_program
        from .guard_windows import file_version, _ProcessTable
    except Exception:
        return result
    try:
        program = registered_program()
    except FileNotFoundError:
        result["registration"] = "MISSING"
    except Exception:
        pass
    else:
        result["registration"] = "REGISTERED"
        try:
            number = _numbers(file_version(program), 4)
            if number is not None:
                result["file_version"] = number
                result["build_status"] = "TESTED" if number == TESTED_BUILD else "UNVERIFIED"
        except Exception:
            pass
    try:
        observed = _ProcessTable().snapshot()
        if isinstance(observed, list):
            result["existing_session"] = bool(observed)
    except Exception:
        pass
    return result


def _components(names):
    try:
        root = Path(__file__).resolve().parent
        return all((root / name).is_file() and (root / name).stat().st_size > 0 for name in names)
    except Exception:
        return False


def _issue(code, reason, action):
    return dict(code=code, reason=reason, action=action)


def _package_issue(name, item):
    status = item["status"]
    problem = {"MISSING": "未发现", "UNKNOWN": "无法核对版本", "UNVERIFIED": "版本未经验证"}[status]
    return _issue(f"{name.upper()}_{status}", f"{name} {problem}。",
                  f"请在当前解释器的独立环境中核对受测版本 {name} {item['tested_version']}。")


def doctor():
    """Return metadata only. No license check, application activation or file export."""
    python = _interpreter()
    platform = _platform()
    windows = platform["system"] == "Windows"
    dependencies = {name: _dependency(name, version) for name, version in TESTED_PACKAGES.items()}
    origin = _origin(windows)

    offline = []
    if python["implementation"] != "CPython" or not (python["version"] or "").startswith("3.12."):
        offline.append(_issue("PYTHON_UNVERIFIED", "当前解释器不在受测的 CPython 3.12 系列内。",
                              "请使用 CPython 3.12 重新检查。"))
    if not _components(OFFLINE_FILES):
        offline.append(_issue("OFFLINE_COMPONENTS", "无法确认离线入口文件完整。",
                              "请重新核对解压后的完整发行包。"))

    blockers = list(offline)
    if not _components(NATIVE_FILES):
        blockers.append(_issue("NATIVE_COMPONENTS", "无法确认原生连接层文件完整。",
                               "请使用包含原生连接层的完整发行包。"))
    if not windows or platform["architecture"] != "x64" or python["bits"] != 64:
        blockers.append(_issue("NATIVE_PLATFORM", "原生连接层需要 Windows x64 和 64 位 CPython 3.12。",
                               "请切换到受测平台，或使用离线预览。"))
    if windows and platform["version"] is None:
        blockers.append(_issue("WINDOWS_VERSION_UNKNOWN", "无法核实 Windows 版本。",
                               "请核对系统版本后再检查原生环境。"))
    for name, dependency in dependencies.items():
        if name != "pypdf" and dependency["status"] != "TESTED":
            blockers.append(_package_issue(name, dependency))
    if windows:
        if origin["registration"] == "MISSING":
            blockers.append(_issue("ORIGIN_MISSING", "未发现 Origin.Application 注册记录。",
                                   "请核对本机 Origin 的安装和官方程序注册。"))
        elif origin["registration"] != "REGISTERED":
            blockers.append(_issue("REGISTRATION_UNKNOWN", "无法核实本机注册的 Origin 程序。",
                                   "请确认注册程序可读并重新检查。"))
        elif origin["build_status"] != "TESTED":
            blockers.append(_issue("BUILD_" + origin["build_status"],
                                   "文件构建未经验证。" if origin["file_version"] else "无法核实文件构建。",
                                   f"请核对受测 Origin 2026b 文件版本 {TESTED_BUILD}。"))
        if origin["existing_session"] is True:
            blockers.append(_issue("SESSION_BUSY", "检测到已有 Origin 会话。",
                                   "请先自行保存并关闭已有工程，再重新检查。"))
        elif origin["existing_session"] is None:
            blockers.append(_issue("SESSION_UNKNOWN", "无法判定是否存在 Origin 会话。",
                                   "请核对进程查询权限并重新检查。"))

    layout = list(blockers)
    if dependencies["pypdf"]["status"] != "TESTED":
        layout.append(_package_issue("pypdf", dependencies["pypdf"]))
    return dict(
        schema="studio.doctor/1", native_execution="NOT_EXECUTED", license_checked=False,
        python=python, platform=platform, dependencies=dependencies, origin=origin,
        offline=dict(status="BLOCKED" if offline else "AVAILABLE", blockers=offline),
        native=dict(status="BLOCKED" if blockers else "PRECHECK_OK", blockers=blockers,
                    warnings=["仅核对元数据与会话状态。许可、执行权限、绘图结果和可编辑性需另行核验。"]),
        layout_85mm=dict(status="BLOCKED" if layout else "PRECHECK_OK", blockers=layout),
        layout_16_9=dict(status="BLOCKED" if layout else "PRECHECK_OK", blockers=list(layout)),
    )
