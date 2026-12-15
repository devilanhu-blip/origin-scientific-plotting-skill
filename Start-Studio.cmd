@echo off
setlocal
if defined ORIGIN_STUDIO_PYTHON goto :selected
where py.exe >nul 2>&1
if not errorlevel 1 (
  py.exe -3.12 -I -B -X utf8 -c "import sys;sys.exit(sys.version_info[:2]!=(3,12))" >nul 2>&1
  if not errorlevel 1 goto :launcher
)
where python.exe >nul 2>&1
if errorlevel 1 goto :missing
python.exe -I -B -X utf8 -c "import sys;sys.exit(sys.version_info[:2]!=(3,12))" >nul 2>&1
if errorlevel 1 goto :missing
python.exe -I -B -X utf8 "%~dp0launch.py" --start
goto :finish
:launcher
py.exe -3.12 -I -B -X utf8 "%~dp0launch.py" --start
goto :finish
:selected
if not exist "%ORIGIN_STUDIO_PYTHON%" goto :missing
"%ORIGIN_STUDIO_PYTHON%" -I -B -X utf8 "%~dp0launch.py" --start
goto :finish
:missing
echo CPython 3.12 was not found. Please see docs/start.md and select an existing interpreter.
echo No software was installed or settings changed.
pause
exit /b 2
:finish
if not errorlevel 1 exit /b 0
echo Startup did not finish. See docs/start.md for checks.
pause
exit /b 1
