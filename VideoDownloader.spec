# -*- mode: python ; coding: utf-8 -*-

import os
from PyInstaller.utils.hooks import collect_all, collect_submodules

spec_root = os.path.abspath(SPECPATH)

all_datas = [
    (os.path.join(spec_root, "ui"), "ui"),
    (os.path.join(spec_root, "app.ico"), "."),
]
all_binaries = []
all_hiddenimports = [
    "app_paths",
    "app_controller",
    "app_state",
    "bridge_server",
    "config_manager",
    "configuration",
    "download_engine",
    "headless_ui",
    "logging_setup",
    "media_context",
    "runtime_utils",
    "startup_metrics",
    "adaptive_download",
    "clr",
    "bottle",
    "PIL.Image",
    "psutil",
    "requests",
    "webview.platforms.edgechromium",
    "webview.platforms.winforms",
]

for pkg in ("webview", "pythonnet", "clr_loader"):
    datas, binaries, hiddenimports = collect_all(pkg)
    all_datas.extend(datas)
    all_binaries.extend(binaries)
    all_hiddenimports.extend(hiddenimports)

for pkg in ("engine_modules", "download_runtime"):
    all_hiddenimports.extend(collect_submodules(pkg))

all_hiddenimports = sorted(set(all_hiddenimports))

a = Analysis(
    [os.path.join(spec_root, "run_gui.py")],
    pathex=[spec_root],
    binaries=all_binaries,
    datas=all_datas,
    hiddenimports=all_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="VideoDownloader",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(spec_root, "app.ico"),
    version=os.path.join(spec_root, "version_info.txt"),
)
