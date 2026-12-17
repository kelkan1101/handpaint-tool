@echo off
rem Run the HandPaint test suite (about 1 minute). Add --slow to also import a mesh from scratch.
cd /d "%~dp0"
call hp.cmd selftest %*
echo.
pause
