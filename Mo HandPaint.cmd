@echo off
rem Double-click to open the HandPaint editor in your browser (http://127.0.0.1:8765).
rem Imported projects go to %USERPROFILE%\HandPaint. Close this window to stop the editor.
call "%~dp0hp.cmd" serve --open
pause
