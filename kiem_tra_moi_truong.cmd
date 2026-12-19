@echo off
rem Check the HandPaint environment without installing anything: Python 3.11, bpy 4.2.0, numpy,
rem Pillow, scipy, jsonschema, and that Blender loads. Run setup.cmd to install what is missing.
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%~dp0"
set "PYTHONUTF8=1"
call hp.cmd doctor >nul
if errorlevel 1 (
  echo.
  echo  Chay setup.cmd de cai phan con thieu.
)
echo.
pause
