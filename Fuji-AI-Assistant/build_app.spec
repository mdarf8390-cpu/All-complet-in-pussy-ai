# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Ayesha — entry point is main.py (the only one).

Build (Windows):  pyinstaller build_app.spec
Output:           dist/Ayesha.exe
Note: Ollama must still be installed separately on the target PC;
the .exe does not bundle the LLM.
"""

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('assets', 'assets'),
        ('ui/vrm_avatar/viewer.html', 'ui/vrm_avatar'),
        ('ayesha_settings.json', '.'),
        ('ayesha.ico', '.'),
        ('remote/static', 'remote/static'),
    ],
    hiddenimports=[
        'customtkinter',
        'PIL', 'PIL.Image', 'PIL.ImageDraw', 'PIL.ImageFont', 'PIL.ImageTk',
        'edge_tts', 'remote.server', 'remote.wol',
        'speech_recognition',
        'pyaudio',
        'pyttsx3', 'pyttsx3.drivers', 'pyttsx3.drivers.sapi5',
        'requests',
        'psutil',
        'pyautogui', 'pyperclip', 'pygetwindow',
        'faster_whisper', 'pytesseract', 'webview',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'scipy', 'pytest'],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='Ayesha',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='ayesha.ico',
)
