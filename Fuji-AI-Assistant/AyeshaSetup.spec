# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for AyeshaSetup.exe (bootstrap installer).

Build on WINDOWS:  pyinstaller AyeshaSetup.spec
Output:            dist/AyeshaSetup.exe
Ship AyeshaSetup.exe NEXT TO the project folder (main.py, requirements.txt,
assets/, ...) — the bootstrap sets up that folder and launches Ayesha.
It cannot be built on Linux for Windows; build/test on the Windows PC.
"""

a = Analysis(
    ['bootstrap.py'],
    pathex=[],
    binaries=[],
    datas=[('requirements.txt', '.'), ('requirements-optional.txt', '.')],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=['matplotlib', 'scipy', 'pytest', 'tkinter'],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.zipfiles, a.datas, [],
    name='AyeshaSetup',
    debug=False,
    strip=False,
    upx=True,
    console=True,   # Bengali progress messages must be visible
    icon='ayesha.ico',
)
