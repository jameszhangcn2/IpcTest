# -*- mode: python ; coding: utf-8 -*-
block_cipher = None
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

hiddenimports = [
    "pytest",
    "pytest.main",
    "pytest.fixtures",
    "pytest.hookspec",
    "yaml",
    "cv2",
    "numpy",
    "openpyxl",
    "win32com",
    "watchdog",
    "watchdog.observers",
    "watchdog.events",
    "serial",
    "skimage",
] + collect_submodules("skimage") + collect_submodules("serial")

a = Analysis(
    ["main_window.py"],
    pathex=[],
    binaries=[],
    datas=[
        ("conftest.py", "."),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AutoTestGUI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="AutoTestGUI",
)
