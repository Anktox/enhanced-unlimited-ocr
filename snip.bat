@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
start "" "%SCRIPT_DIR%.venv\Scripts\pythonw.exe" "%SCRIPT_DIR%snip_ocr.py"
