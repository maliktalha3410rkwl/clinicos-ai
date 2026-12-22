@echo off
setlocal EnableExtensions
set "ROOT=%~dp0"
set "PY=%ROOT%.venv\Scripts\python.exe"
set "DB=%ROOT%backend\clinicos.db"

title ClinicOS AI - Reset Compact Demo Data
if not exist "%PY%" (
  echo ERROR: Project virtual environment not found: %PY%
  pause
  exit /b 1
)
if not exist "%ROOT%backend\scripts\seed.py" (
  echo ERROR: backend\scripts\seed.py not found. Keep this file in the project root.
  pause
  exit /b 1
)
echo.
echo This reset is intended for a LOCAL DEVELOPMENT database.
echo It removes recognized synthetic demo patients, demo doctors and linked demo records,
echo and deactivates excess legacy demo accounts. It does not reset the whole database.
echo.
if exist "%DB%" (
  for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "STAMP=%%i"
  copy "%DB%" "%DB%.backup-%STAMP%" >nul
  if errorlevel 1 (
    echo ERROR: Could not create a database backup. Reset cancelled.
    pause
    exit /b 1
  )
  echo Database backup created: %DB%.backup-%STAMP%
) else (
  echo SQLite database file not found at backend\clinicos.db.
  echo Confirm that DATABASE_URL in your .env points to the expected development database.
  choice /C YN /M "Continue without this automatic backup"
  if errorlevel 2 exit /b 1
)
echo.
choice /C YN /M "Continue with compact demo reset (2 doctors, 2 patients)"
if errorlevel 2 exit /b 0
pushd "%ROOT%backend"
"%PY%" -m alembic upgrade head
if errorlevel 1 (
  echo ERROR: Database migration failed. Reset stopped.
  popd
  pause
  exit /b 1
)
"%PY%" scripts\seed.py --reset-demo
if errorlevel 1 (
  echo ERROR: Demo reset failed. Review the error above and restore the backup if needed.
  popd
  pause
  exit /b 1
)
popd
echo.
echo Compact ClinicOS demo data is ready: 2 doctors and 2 patients.
pause
