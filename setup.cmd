@echo off
rem HandPaint setup on Windows. Needs Python 3.11 (python.org installer, with the py launcher).
rem Blender 4.2 as a Python module (bpy, about 350 MB) and numpy, Pillow, scipy, jsonschema go into ONE
rem shared environment outside this folder:  %LOCALAPPDATA%\HandPaint\venv-py311-bpy42  (or HP_VENV).
rem A new HandPaint version reuses it: this script only checks it and installs what is missing.
rem The first time, it also finds the .venv of an older HandPaint folder and moves it there.
rem Everything is also written to setup_log.txt.
setlocal EnableDelayedExpansion
cd /d "%~dp0"
set "LOG=%~dp0setup_log.txt"
set "PYTHONPATH=%~dp0"
set "PYTHONUTF8=1"
if defined HP_VENV (set "VENV=%HP_VENV%") else (set "VENV=%LOCALAPPDATA%\HandPaint\venv-py311-bpy42")
set "VPY=!VENV!\Scripts\python.exe"
echo HandPaint setup, %DATE% %TIME% > "%LOG%"
echo venv: !VENV! >> "%LOG%"
echo.
echo  HandPaint setup
echo  Thu muc:      %CD%
echo  Moi truong:   !VENV!
echo  Nhat ky:      %LOG%
echo  Neu cua so dung im lau: bam Enter mot lan (Windows tam dung khi ban bam chuot vao cua so).
echo.

echo [1/5] Tim moi truong da cai ...
if exist "!VPY!" (
  echo   Da co, dung lai. Khong can tai Blender lai.
  goto :packages
)
echo   Chua co.

echo [2/5] Tim Python 3.11 ...
where py >> "%LOG%" 2>&1
if errorlevel 1 (
  echo   Khong thay lenh "py". Cai Python 3.11 tu python.org, nho tick "py launcher", roi chay lai setup.cmd.
  goto :fail
)
py -3.11 --version
if errorlevel 1 (
  echo   May chua co Python 3.11. Cac ban Python dang co:
  py -0p
  echo   Cai Python 3.11 tu python.org ^(bpy 4.2 chi chay tren 3.11^), roi chay lai setup.cmd.
  goto :fail
)

echo [3/5] Tim moi truong cua ban HandPaint cu de dung lai ...
set "OLD="
for /f "usebackq delims=" %%v in (`py -3.11 -m handpaint.envcheck --find-old 2^>nul`) do set "OLD=%%v"
if defined OLD (
  echo   Thay: !OLD!
  choice /c YN /t 20 /d Y /m "  Chuyen moi truong nay sang cho dung chung (Y) hay tai moi (N)? Tu chon Y sau 20 giay"
  if errorlevel 2 set "OLD="
)
if defined OLD (
  for %%p in ("!VENV!\..") do if not exist "%%~fp" mkdir "%%~fp"
  move "!OLD!" "!VENV!" >> "%LOG%" 2>&1
  if not exist "!VPY!" robocopy "!OLD!" "!VENV!" /E /MOVE /NFL /NDL /NJH /NJS /NP >> "%LOG%" 2>&1
  if exist "!VPY!" (echo   Da chuyen xong.) else (echo   Khong chuyen duoc, se tao moi.)
) else (
  echo   Khong co ban cu dung duoc.
)
if not exist "!VPY!" (
  echo   Tao moi truong moi ...
  for %%p in ("!VENV!\..") do if not exist "%%~fp" mkdir "%%~fp"
  py -3.11 -m venv "!VENV!" >> "%LOG%" 2>&1
  if not exist "!VPY!" (
    echo   Khong tao duoc moi truong. Xem setup_log.txt.
    goto :fail
  )
)

:packages
echo [4/5] Kiem tra cac goi ...
set "MISSING="
for /f "usebackq delims=" %%m in (`call "!VPY!" -m handpaint.envcheck --missing 2^>nul`) do set "MISSING=!MISSING! %%m"
if not defined MISSING (
  echo   Du goi, khong can tai gi.
  goto :verify
)
echo   Con thieu:!MISSING!
echo   Dang tai va cai. Blender khoang 350 MB, mat vai phut ...
"!VPY!" -m pip install --upgrade pip --log "%LOG%"
if errorlevel 1 goto :pipfail
"!VPY!" -m pip install !MISSING! --progress-bar on --log "%LOG%"
if errorlevel 1 goto :pipfail

:verify
echo [5/5] Kiem tra Blender ...
"!VPY!" -m handpaint.envcheck --deep
if errorlevel 1 (
  echo   Moi truong chua chay duoc. Gui file setup_log.txt cho Claude.
  "!VPY!" -m handpaint.envcheck --deep --json >> "%LOG%" 2>&1
  goto :fail
)
echo.
echo  Cai dat xong. Bam dup "Mo HandPaint.cmd" de mo trinh sua.
echo  Lan sau cai ban HandPaint moi: chi can chay setup.cmd, khong phai tai lai Blender.
pause
exit /b 0

:pipfail
echo   pip bao loi khi tai hoac cai goi. Kiem tra mang, roi chay lai setup.cmd ^(phan da tai se khong tai lai^).
echo   Neu van loi, gui file setup_log.txt cho Claude.
:fail
echo.
pause
exit /b 1
