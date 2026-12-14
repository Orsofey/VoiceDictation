@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe exit /b 1
.venv\Scripts\python.exe -m PyInstaller --noconfirm --windowed --onedir --noupx --name VoiceDictation --icon icon.png --add-data "icon.png;." --collect-data customtkinter --collect-data faster_whisper --collect-all ctranslate2 --collect-binaries onnxruntime --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 --hidden-import pystray._win32 --exclude-module scipy --exclude-module pytest --specpath . --log-level WARN main.py
if errorlevel 1 exit /b 1
move /Y VoiceDictation.spec build\ >nul
