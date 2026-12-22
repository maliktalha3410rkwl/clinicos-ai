@echo off
setlocal EnableExtensions
set "ROOT=%~dp0"
title ClinicOS AI - React Frontend

echo.
echo ================================================
echo           CLINICOS AI - FRONTEND
echo ================================================
if not exist "%ROOT%frontend\package.json" (
    echo ERROR: frontend\package.json was not found.
    pause
    exit /b 1
)
where npm.cmd >nul 2>&1
if errorlevel 1 (
    echo ERROR: npm.cmd was not found. Install Node.js 20 or newer.
    pause
    exit /b 1
)
cd /d "%ROOT%frontend"
if errorlevel 1 (
    echo ERROR: Could not change directory to frontend.
    pause
    exit /b 1
)
if not exist "node_modules\vite\bin\vite.js" (
    echo Frontend packages are not installed. Running npm install...
    call npm.cmd install
    if errorlevel 1 (
        echo ERROR: npm install failed.
        pause
        exit /b 1
    )
)
echo Starting Vite at http://localhost:5173
echo.
call npm.cmd run dev -- --host 127.0.0.1
set "RC=%ERRORLEVEL%"
echo.
echo Frontend stopped with exit code %RC%.
pause
exit /b %RC%
