@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"

echo ============================================
echo   Enhanced Unlimited OCR - One-Click Setup
echo ============================================
echo.

where uv >nul 2>nul
if %errorlevel%==0 (
    echo [1/3] Creating Python 3.10 environment with uv...
    if not exist ".venv" (
        uv venv .venv --python 3.10
        if errorlevel 1 goto :fail
    )
    echo [2/3] Installing PyTorch CUDA 13.0...
    uv pip install torch==2.13.0 torchvision --index-url https://download.pytorch.org/whl/cu130
    if errorlevel 1 goto :fail
    echo [3/3] Installing dependencies...
    uv pip install -r requirements.txt
    if errorlevel 1 goto :fail
) else (
    echo uv not found, using standard Python venv + pip...
    py -3.10 --version >nul 2>nul
    if %errorlevel%==0 (
        set "PY_CMD=py -3.10"
    ) else (
        python --version >nul 2>nul
        if errorlevel 1 (
            echo ERROR: Python 3.10 is required. Install Python 3.10 or uv and re-run setup.bat.
            goto :fail
        )
        set "PY_CMD=python"
    )
    echo [1/3] Creating virtual environment...
    if not exist ".venv" (
        %PY_CMD% -m venv .venv
        if errorlevel 1 goto :fail
    )
    echo [2/3] Installing PyTorch CUDA 13.0...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install torch==2.13.0 torchvision --index-url https://download.pytorch.org/whl/cu130
    if errorlevel 1 goto :fail
    echo [3/3] Installing dependencies...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto :fail
)

echo.
echo ============================================
echo   Setup complete!
echo   Double-click "Snip OCR.vbs" to launch.
echo ============================================
pause
exit /b 0

:fail
echo.
echo Setup failed. Check the error messages above.
pause
exit /b 1
