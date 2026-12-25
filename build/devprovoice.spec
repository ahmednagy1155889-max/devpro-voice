# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: portable onedir build with model, assets and icon."""
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent
datas = [(str(ROOT / "assets"), "assets")]
models = ROOT / "models"
if models.is_dir():
    datas.append((str(models), "models"))

hidden = [
    "sounddevice", "_sounddevice_data", "pystray._win32", "comtypes",
    "pyttsx3.drivers", "pyttsx3.drivers.sapi5", "PIL.ImageGrab", "vosk",
    "arabic_reshaper", "bidi", "bidi.algorithm", "tkinter", "tkinter.filedialog",
    "tkinter.messagebox",
]

a = Analysis(
    [str(ROOT / "run.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=["numpy", "scipy", "matplotlib", "pandas", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DevProVoice",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "assets" / "icon.ico"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="DevProVoice",
)
