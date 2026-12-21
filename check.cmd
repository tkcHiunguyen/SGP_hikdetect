@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if /i "%~1"=="audit" goto audit
if not "%~1"=="" (echo Usage: check.cmd [audit] & exit /b 2)
call npm.cmd --prefix frontend run check:code || exit /b 1
.venv\Scripts\ruff.exe check . || exit /b 1
.venv\Scripts\lint-imports.exe --no-logo --no-cache --config pyproject.toml
exit /b %errorlevel%

:audit
call npm.cmd --prefix frontend run audit
set "npm_result=%errorlevel%"
.venv\Scripts\python.exe -m pip_audit --local --progress-spinner off || exit /b 1
exit /b %npm_result%
