#!/bin/bash
# Build Ayesha executable with PyInstaller (entry: main.py, spec: build_app.spec).
# Prerequisite: pip install -r requirements.txt && pip install pyinstaller
set -e
command -v python3 >/dev/null || { echo "Python3 not found."; exit 1; }
python3 -m PyInstaller --version >/dev/null 2>&1 || {
    echo "PyInstaller not found. Run: pip install pyinstaller"; exit 1; }
python3 -m PyInstaller --clean build_app.spec
echo "Build successful: dist/Bangla_AI_Assistant"
echo "Note: Ollama must be installed separately on the target PC."
