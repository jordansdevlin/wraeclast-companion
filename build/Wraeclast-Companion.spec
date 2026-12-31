# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller one-file spec for Wraeclast-Companion.exe.

Run from the repository root:
    pyinstaller --clean --noconfirm build/Wraeclast-Companion.spec
"""
from pathlib import Path

ROOT = Path(SPECPATH).parent

a = Analysis(
    [str(ROOT / "poe2_overlay.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "lang"), "lang"),
        (str(ROOT / "skill_guide_data.json"), "."),
        (str(ROOT / "assets" / "app_icon.ico"), "assets"),
    ],
    hiddenimports=[
        "poe2_features",
        "arabic_reshaper",
        "bidi",
        "bidi.algorithm",
        "pyperclip",
        "keyboard",
        "requests",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "PIL",
        "Pillow",
        "pytest",
        "numpy",
        "pandas",
        "matplotlib",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Wraeclast-Companion",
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
    icon=str(ROOT / "assets" / "app_icon.ico"),
    version=str(ROOT / "build" / "version_info.txt"),
)
