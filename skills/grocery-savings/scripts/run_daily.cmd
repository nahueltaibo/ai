@echo off
rem Windows counterpart of install_daily.sh: Task Scheduler runs this once a day.
set "GH=%GROCERY_HOME%"
if "%GH%"=="" set "GH=%USERPROFILE%\Grocery"
set "PY=python"
where py >nul 2>&1 && set "PY=py -3"
%PY% "%~dp0gs.py" deals check --email >> "%GH%\deals.log" 2>&1
