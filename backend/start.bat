@echo off
:: InboxPilot Backend - start.bat
:: First-time setup + run: finds Python, creates the venv, installs deps, seeds, runs the API.
setlocal enabledelayedexpansion
cd /d "%~dp0"

:: Stop a stale server on port 5000 first. Otherwise a second copy can keep
:: serving old values from .env (for example an outdated Google client secret).
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /r /c:":5000 " ^| findstr /i "LISTENING"') do (
    echo Stopping previous InboxPilot server ^(PID %%P^)...
    taskkill /PID %%P /T /F >nul 2>&1
)

call :find_python
if not defined PYTHON (
    echo ERROR: Python 3.11+ was not found.
    echo Install it from https://python.org and make sure "py" or "python" is on PATH.
    pause
    exit /b 1
)

call :ensure_venv
if errorlevel 1 exit /b 1

call :ensure_deps
if errorlevel 1 exit /b 1

if not exist ".env" (
    echo Creating .env from .env.example...
    copy ".env.example" ".env" >nul
)

set "DEMO_MODE=false"
set "DEMO_EMAIL=admin@inboxpilot.demo"
for /f "tokens=1,* delims==" %%A in ('findstr /b /i "DEMO_MODE=" .env') do set "DEMO_MODE=%%B"
for /f "tokens=1,* delims==" %%A in ('findstr /b /i "DEMO_EMAIL=" .env') do set "DEMO_EMAIL=%%B"

if /i "%DEMO_MODE%"=="true" (
    echo Applying database migrations...
    ".venv\Scripts\python.exe" -m flask --app wsgi db upgrade
    if errorlevel 1 (
        echo ERROR: database migration failed.
        pause
        exit /b 1
    )
    echo Seeding demo account...
    ".venv\Scripts\python.exe" -m flask --app wsgi seed-demo
    if errorlevel 1 (
        echo ERROR: demo seeding failed. Set DEMO_PASSWORD in .env.
        pause
        exit /b 1
    )
    echo Demo email: %DEMO_EMAIL%
    echo Demo password is in .env ^(DEMO_PASSWORD^).
    goto :demo_ready
)

echo Applying database migrations...
".venv\Scripts\python.exe" -m flask --app wsgi db upgrade
if errorlevel 1 (
    echo ERROR: database migration failed.
    pause
    exit /b 1
)

echo Seeding demo data...
".venv\Scripts\python.exe" -m flask --app wsgi seed --email demo@example.com

:demo_ready
echo.
echo Starting API on http://localhost:5000
echo Open http://localhost:5000/ in your browser.
echo Press Ctrl+C to stop.
echo ========================================
".venv\Scripts\python.exe" -m flask --app wsgi run --debug --host 0.0.0.0 --port 5000
endlocal
exit /b 0

:find_python
set "PYTHON="
where py >nul 2>&1
if not errorlevel 1 (
    for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do set "PYTHON=%%P"
)
if not defined PYTHON (
    where python >nul 2>&1
    if not errorlevel 1 set "PYTHON=python"
)
exit /b 0

:ensure_venv
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys" >nul 2>&1
    if not errorlevel 1 exit /b 0
    echo Existing virtual environment is broken. Rebuilding...
    rmdir /s /q ".venv" >nul 2>&1
)
echo Creating virtual environment...
"%PYTHON%" -m venv ".venv"
if errorlevel 1 (
    echo ERROR: could not create the virtual environment.
    pause
    exit /b 1
)
exit /b 0

:ensure_deps
".venv\Scripts\python.exe" -c "import flask, flask_sqlalchemy, flask_jwt_extended" >nul 2>&1
if not errorlevel 1 exit /b 0
echo Installing dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: dependency installation failed.
    pause
    exit /b 1
)
exit /b 0
