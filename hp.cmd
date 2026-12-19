@echo off
rem HandPaint CLI launcher (Windows). Run setup.cmd once first.
rem Python used, first found: HP_PYTHON, HP_VENV, the shared environment
rem %LOCALAPPDATA%\HandPaint\venv-py311-bpy42, then an older .venv inside this folder.
setlocal
set "HERE=%~dp0"
if defined HP_PYTHON (set "PY=%HP_PYTHON%" & goto :run)
if defined HP_VENV (set "PY=%HP_VENV%\Scripts\python.exe" & goto :run)
set "PY=%LOCALAPPDATA%\HandPaint\venv-py311-bpy42\Scripts\python.exe"
if exist "%PY%" goto :run
set "PY=%HERE%.venv\Scripts\python.exe"
:run
if not exist "%PY%" (
  echo HandPaint is not set up yet. Run setup.cmd first.
  exit /b 1
)
set "PYTHONPATH=%HERE%;%PYTHONPATH%"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
"%PY%" -m handpaint.cli %*
