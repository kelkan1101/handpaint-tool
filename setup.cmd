@echo off
rem One-time setup on Windows: needs Python 3.11 (python.org installer, with the py launcher).
rem Installs Blender 4.2 as a Python module (official bpy wheel on PyPI) and numpy, Pillow, scipy,
rem jsonschema into .venv next to this file. About 400 MB. Everything is also written to setup_log.txt.
setlocal
cd /d "%~dp0"
set "LOG=%~dp0setup_log.txt"
echo HandPaint setup, %DATE% %TIME% > "%LOG%"
echo.
echo  HandPaint setup
echo  Thu muc: %CD%
echo  Nhat ky: %LOG%
echo  Neu cua so dung im lau: bam Enter mot lan (Windows tam dung khi ban bam chuot vao cua so).
echo.

echo [1/5] Tim Python 3.11 ...
where py >> "%LOG%" 2>&1
if errorlevel 1 (
  echo   Khong thay lenh "py". Cai Python 3.11 tu python.org, nho tick "py launcher", roi chay lai setup.cmd.
  echo   no py launcher >> "%LOG%"
  goto :fail
)
py -0p >> "%LOG%" 2>&1
py -3.11 --version
if errorlevel 1 (
  echo   May chua co Python 3.11. Cac ban Python dang co:
  py -0p
  echo   Cai Python 3.11 tu python.org ^(bpy 4.2 chi chay tren 3.11^), roi chay lai setup.cmd.
  goto :fail
)

echo [2/5] Tao moi truong .venv ...
if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv >> "%LOG%" 2>&1
  if errorlevel 1 (
    echo   Khong tao duoc .venv. Xem setup_log.txt.
    goto :fail
  )
)
echo   Xong.

echo [3/5] Cap nhat pip ...
.venv\Scripts\python.exe -m pip install --upgrade pip --log "%LOG%"
if errorlevel 1 goto :pipfail

echo [4/5] Tai va cai Blender 4.2 ^(bpy, khoang 350 MB^) va cac goi phu. Mat vai phut, co thanh tien do ben duoi ...
.venv\Scripts\python.exe -m pip install "bpy==4.2.0" numpy pillow scipy jsonschema --progress-bar on --log "%LOG%"
if errorlevel 1 goto :pipfail

echo [5/5] Kiem tra Blender ...
.venv\Scripts\python.exe -c "import bpy; print('  Blender', bpy.app.version_string, 'OK')" >> "%LOG%" 2>&1
.venv\Scripts\python.exe -c "import bpy; print('  Blender', bpy.app.version_string, 'OK')"
if errorlevel 1 (
  echo   Cai xong nhung chua nap duoc Blender. Gui file setup_log.txt cho Claude.
  goto :fail
)
echo.
echo  Cai dat xong. Bam dup "Mo HandPaint.cmd" de mo trinh sua.
pause
exit /b 0

:pipfail
echo   pip bao loi khi tai hoac cai goi. Kiem tra mang, roi chay lai setup.cmd ^(phan da tai se khong tai lai^).
echo   Neu van loi, gui file setup_log.txt cho Claude.
:fail
echo.
pause
exit /b 1
