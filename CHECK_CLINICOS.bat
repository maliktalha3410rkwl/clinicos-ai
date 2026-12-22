@echo off
setlocal EnableExtensions
set "ROOT=%~dp0"
set "PY=%ROOT%.venv\Scripts\python.exe"
title ClinicOS AI - Diagnostics

echo ClinicOS AI diagnostics
echo ======================
echo Root: "%ROOT%"
echo.
if exist "%ROOT%.env" (echo [OK] .env found) else (echo [MISSING] .env)
if exist "%PY%" (echo [OK] virtual environment Python found) else (echo [MISSING] .venv - run START_CLINICOS.bat)
if exist "%ROOT%backend\app\main.py" (echo [OK] FastAPI entry point found) else (echo [MISSING] backend\app\main.py)
if exist "%ROOT%frontend\package.json" (echo [OK] frontend package.json found) else (echo [MISSING] frontend\package.json)
if exist "%ROOT%frontend\node_modules\vite\bin\vite.js" (echo [OK] Vite installed) else (echo [MISSING] frontend dependencies - run npm install)
if exist "%ROOT%backend\clinicos.db" (echo [OK] backend database file found) else (echo [INFO] backend database file not found yet)
echo.
if exist "%PY%" (
  "%PY%" --version
  pushd "%ROOT%backend"
  "%PY%" -c "import fastapi, uvicorn, sqlalchemy, alembic, multipart; print('[OK] Core backend imports')"
  if errorlevel 1 echo [ERROR] Backend dependency import failed.
  "%PY%" -c "from app.main import app; print('[OK] FastAPI app import:', app.title)"
  if errorlevel 1 echo [ERROR] FastAPI app import failed. See traceback above.
  popd
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 3; Write-Host '[OK] API health:' $r.status } catch { Write-Host '[NOT RUNNING] API health endpoint did not respond.' }"
echo.
pause
