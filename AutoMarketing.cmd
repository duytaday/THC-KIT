@echo off
setlocal
set "PYTHONUTF8=1"
if defined CUTROOM_PYTHON goto run
if exist "%~dp0runtime\python.exe" set "CUTROOM_PYTHON=%~dp0runtime\python.exe"
if not defined CUTROOM_PYTHON if defined THC_PYTHON set "CUTROOM_PYTHON=%THC_PYTHON%"
set "AMOS_MANAGED_PYTHON=%~dp0..\talking-head-support\runtimes\python312-base\python.exe"
if not defined CUTROOM_PYTHON if exist "%AMOS_MANAGED_PYTHON%" set "CUTROOM_PYTHON=%AMOS_MANAGED_PYTHON%"
if defined CUTROOM_PYTHON goto run
py -3 -B "%~dp0app\cli.py" automarketing %*
exit /b %errorlevel%

:run
"%CUTROOM_PYTHON%" -B "%~dp0app\cli.py" automarketing %*
exit /b %errorlevel%
