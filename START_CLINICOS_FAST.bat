@echo off
setlocal
set "ROOT=%~dp0"

title ClinicOS AI Launcher

echo ========================================
echo       ClinicOS AI - Fast Launcher
echo ========================================
echo.

if not exist "%ROOT%.venv\Scripts\python.exe" (
  echo ERROR: Python virtual environment not found.
  echo Expected: %ROOT%.venv\Scripts\python.exe
  echo Run the one-time setup first.
  pause
  exit /b 1
)

if not exist "%ROOT%backend\app\main.py" (
  echo ERROR: Backend folder not found. Keep this BAT file in the project root.
  pause
  exit /b 1
)

if not exist "%ROOT%frontend\package.json" (
  echo ERROR: Frontend folder not found. Keep this BAT file in the project root.
  pause
  exit /b 1
)

if not exist "%ROOT%frontend\node_modules" (
  echo ERROR: Frontend dependencies are missing.
  echo Run: cd frontend ^&^& npm install
  pause
  exit /b 1
)

rem Start FastAPI only. No pip install, migration, seed, or ML training on normal startup.
netstat -ano | findstr /R /C:":8000 .*LISTENING" >nul
if errorlevel 1 (
  echo Starting FastAPI on http://127.0.0.1:8000 ...
  start "ClinicOS Backend - FastAPI" cmd /k "cd /d ""%ROOT%backend"" ^&^& ""%ROOT%.venv\Scripts\python.exe"" -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
) else (
  echo Backend already appears to be listening on port 8000.
)

rem Start Vite only. Frontend dependencies must already be installed.
netstat -ano | findstr /R /C:":5173 .*LISTENING" >nul
if errorlevel 1 (
  echo Starting React/Vite on http://localhost:5173 ...
  start "ClinicOS Frontend - Vite" cmd /k "cd /d ""%ROOT%frontend"" ^&^& npm run dev -- --host 127.0.0.1"
) else (
  echo Frontend already appears to be listening on port 5173.
)

echo.
echo ClinicOS services are launching. Their terminal windows show startup errors.
echo Open http://localhost:5173 after Vite is ready.
timeout /t 3 /nobreak >nul
start "" "http://localhost:5173"
exit /b 0
