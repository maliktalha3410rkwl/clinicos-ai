@echo off
setlocal EnableExtensions
set "ROOT=%~dp0"
set "PY=%ROOT%.venv\Scripts\python.exe"
title ClinicOS AI - FastAPI Backend

echo.
echo ================================================
echo          CLINICOS AI - FASTAPI BACKEND
echo ================================================
echo Project root: "%ROOT%"
echo.
if not exist "%PY%" (
    echo ERROR: Project Python was not found: "%PY%"
    echo Run START_CLINICOS.bat first so it can create the virtual environment.
    pause
    exit /b 1
)
if not exist "%ROOT%backend\app\main.py" (
    echo ERROR: backend\app\main.py was not found.
    pause
    exit /b 1
)
cd /d "%ROOT%backend"
if errorlevel 1 (
    echo ERROR: Could not change directory to backend.
    pause
    exit /b 1
)
echo Starting API at http://127.0.0.1:8000
echo Documentation: http://127.0.0.1:8000/docs
echo Health: http://127.0.0.1:8000/health
echo.
"%PY%" -u -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
set "RC=%ERRORLEVEL%"
echo.
echo FastAPI stopped with exit code %RC%.
echo Copy the error above if the server failed to start.
pause
exit /b %RC%
