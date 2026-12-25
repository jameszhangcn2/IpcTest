# build.spec
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None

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
    ["main_window.py"],   # 你的GUI入口脚本
    pathex=[],
    binaries=[],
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
    upx=False,
    console=True,          # 建议开发打包打开控制台，方便看报错；正式发布可以改为False（无黑框）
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
    upx=False,
    upx_exclude=[],
    name="AutoTestGUI",
)


import shutil
from pathlib import Path

def copy_folder(src: Path, dst: Path):
    if not src.exists():
        print(f"[WARN] 源目录不存在，跳过：{src}")
        return
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    print(f"[OK] copied folder: {src} -> {dst}")

def copy_file(src: Path, dst: Path):
    if not src.exists():
        print(f"[WARN] 源文件不存在，跳过：{src}")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    print(f"[OK] copied file: {src} -> {dst}")


out_root = Path("dist") / "AutoTestGUI"

# 文件夹列表
folders = ["config", "canoe", "testcases", "utils", "captures", "i18n"]
for name in folders:
    copy_folder(Path(name), out_root / name)

# 单独文件
copy_file(Path("conftest.py"), out_root / "conftest.py")
