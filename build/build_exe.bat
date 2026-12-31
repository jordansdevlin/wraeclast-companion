@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0.."
echo ============================================================================
echo  Building Wraeclast-Companion.exe (one-file Windows bundle)
echo ============================================================================

if not defined PYTHON_EXE set "PYTHON_EXE=python"
"%PYTHON_EXE%" --version || (
    echo [ERROR] Python not found. Set PYTHON_EXE or install Python 3.11-3.15.
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating build virtual environment in .venv ...
    "%PYTHON_EXE%" -m venv .venv || exit /b 1
)

echo [2/4] Installing runtime dependencies and PyInstaller ...
".venv\Scripts\python.exe" -m pip install --upgrade pip || exit /b 1
".venv\Scripts\python.exe" -m pip install -r requirements.txt "pyinstaller>=6.22.0" || exit /b 1

echo [3/4] Running PyInstaller one-file build ...
".venv\Scripts\pyinstaller.exe" --clean --noconfirm build\Wraeclast-Companion.spec || exit /b 1

echo [4/4] Build complete!
dir "dist\Wraeclast-Companion.exe"
certutil -hashfile "dist\Wraeclast-Companion.exe" SHA256
echo.
echo Output: %CD%\dist\Wraeclast-Companion.exe
endlocal
