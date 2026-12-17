@echo off
rem HandPaint CLI launcher (Windows). Run setup.cmd once first.
setlocal
set "HERE=%~dp0"
if defined HP_PYTHON (set "PY=%HP_PYTHON%") else (set "PY=%HERE%.venv\Scripts\python.exe")
if not exist "%PY%" (
  echo HandPaint is not set up yet. Run setup.cmd first.
  exit /b 1
)
set "PYTHONPATH=%HERE%;%PYTHONPATH%"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
"%PY%" -m handpaint.cli %*
