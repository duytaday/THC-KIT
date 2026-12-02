@echo off
setlocal
set "THC_ROOT=%~dp0"
set "THC_CLI=%THC_ROOT%app\cli.py"
if defined CUTROOM_PYTHON goto configured
if exist "%THC_ROOT%runtime\python.exe" goto bundled
if /i "%~1"=="whisper" goto whisper_python
if /i "%~1"=="horizon" goto horizon_python
if /i not "%~1"=="earshot" goto system_python
if defined CUTROOM_EARSHOT_PYTHON (
    set "CUTROOM_PYTHON=%CUTROOM_EARSHOT_PYTHON%"
    goto configured
)
set "THC_SKILL_HOME=%CODEX_HOME%"
if not defined THC_SKILL_HOME set "THC_SKILL_HOME=%USERPROFILE%\.codex"
if exist "%THC_SKILL_HOME%\tools\earshot\venv\Scripts\python.exe" (
    set "CUTROOM_PYTHON=%THC_SKILL_HOME%\tools\earshot\venv\Scripts\python.exe"
    goto configured
)
goto system_python
:whisper_python
if defined CUTROOM_OPENAI_WHISPER_PYTHON (
    set "CUTROOM_PYTHON=%CUTROOM_OPENAI_WHISPER_PYTHON%"
    goto configured
)
set "THC_SKILL_HOME=%CODEX_HOME%"
if not defined THC_SKILL_HOME set "THC_SKILL_HOME=%USERPROFILE%\.codex"
if exist "%THC_SKILL_HOME%\tools\openai-whisper\venv\Scripts\python.exe" (
    set "CUTROOM_PYTHON=%THC_SKILL_HOME%\tools\openai-whisper\venv\Scripts\python.exe"
    goto configured
)
goto system_python
:horizon_python
if defined CUTROOM_HORIZON_PYTHON (
    set "CUTROOM_PYTHON=%CUTROOM_HORIZON_PYTHON%"
    goto configured
)
set "THC_SKILL_HOME=%CODEX_HOME%"
if not defined THC_SKILL_HOME set "THC_SKILL_HOME=%USERPROFILE%\.codex"
if exist "%THC_SKILL_HOME%\tools\horizon\venv\Scripts\python.exe" (
    set "CUTROOM_PYTHON=%THC_SKILL_HOME%\tools\horizon\venv\Scripts\python.exe"
    goto configured
)
:system_python
where py.exe >nul 2>nul
if errorlevel 1 goto missing
py.exe -3.12 -X utf8 -B "%THC_CLI%" %*
exit /b %errorlevel%

:configured
"%CUTROOM_PYTHON%" -X utf8 -B "%THC_CLI%" %*
exit /b %errorlevel%

:bundled
"%THC_ROOT%runtime\python.exe" -X utf8 -B "%THC_CLI%" %*
exit /b %errorlevel%

:missing
>&2 echo THC needs Python 3.12. Set CUTROOM_PYTHON to its absolute path or install the Python launcher.
exit /b 2
