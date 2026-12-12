@echo off
setlocal EnableDelayedExpansion
set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"

echo ============================================
echo   Enhanced Unlimited OCR - Smart Setup
echo ============================================
echo.

where nvidia-smi >nul 2>nul
if errorlevel 1 (
    echo ERROR: No NVIDIA GPU / driver detected ^(nvidia-smi not found^).
    echo Unlimited-OCR-2 requires an NVIDIA GPU with CUDA support.
    pause
    exit /b 1
)

for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "$gpu = (& nvidia-smi --query-gpu=name,memory.total --format=csv,noheader | Select-Object -First 1).Trim(); $out = (& nvidia-smi | Out-String); if ($out -match 'CUDA (?:UMD )?Version:\s*(\d+)\.(\d+)') { $maj = [int]$matches[1]; $min = [int]$matches[2]; $ver = $maj * 10 + $min; if ($ver -ge 130) { $tag = 'cu130' } elseif ($ver -ge 128) { $tag = 'cu128' } elseif ($ver -ge 126) { $tag = 'cu126' } else { $tag = 'cu124' }; Write-Output ($gpu + '|' + $maj + '.' + $min + '|' + $tag) } else { Write-Output ($gpu + '|unknown|cu128') }"`) do (
    for /f "tokens=1,2,3 delims=|" %%a in ("%%i") do (
        set "GPU_NAME=%%a"
        set "CUDA_VER=%%b"
        set "CUDA_TAG=%%c"
    )
)

set "TORCH_INDEX=https://download.pytorch.org/whl/%CUDA_TAG%"
echo Detected GPU : %GPU_NAME%
echo Driver CUDA  : %CUDA_VER%  ^(using PyTorch %CUDA_TAG%^)
echo.

where uv >nul 2>nul
if %errorlevel%==0 (
    echo [1/3] Creating Python 3.10 environment with uv...
    if not exist ".venv" (
        uv venv .venv --python 3.10
        if errorlevel 1 goto :fail
    )
    echo [2/3] Installing PyTorch ^(%CUDA_TAG%^)...
    uv pip install torch==2.13.0 torchvision --index-url %TORCH_INDEX%
    if errorlevel 1 (
        echo Falling back to latest compatible PyTorch for %CUDA_TAG%...
        uv pip install torch torchvision --index-url %TORCH_INDEX%
        if errorlevel 1 goto :fail
    )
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
    echo [2/3] Installing PyTorch ^(%CUDA_TAG%^)...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install torch==2.13.0 torchvision --index-url %TORCH_INDEX%
    if errorlevel 1 (
        echo Falling back to latest compatible PyTorch for %CUDA_TAG%...
        ".venv\Scripts\python.exe" -m pip install torch torchvision --index-url %TORCH_INDEX%
        if errorlevel 1 goto :fail
    )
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
