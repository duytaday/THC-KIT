@echo off
setlocal
set "PYTHONUTF8=1"
if not defined CUTROOM_QC_SKILL if exist "%~dp0third_party\ffmpeg-skill\scripts\check.py" set "CUTROOM_QC_SKILL=%~dp0third_party\ffmpeg-skill"
if exist "%~dp0bin\ffmpeg.exe" set "PATH=%~dp0bin;%PATH%"
if exist "%~dp0runtime\python.exe" goto portable
if defined THC_PYTHON goto custom
py -3 -B "%~dp0app\cli.py" %*
exit /b %errorlevel%

:portable
"%~dp0runtime\python.exe" -B "%~dp0app\cli.py" %*
exit /b %errorlevel%

:custom
"%THC_PYTHON%" -B -c "import runpy,sys;from pathlib import Path;sys.path.insert(0,str(Path(sys.argv[1]).parent));sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')" "%~dp0app\cli.py" %*
exit /b %errorlevel%
