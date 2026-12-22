@echo off
setlocal
set "ROOT=%~dp0"
set "PY=%ROOT%.venv\Scripts\python.exe"

title ClinicOS AI - Add Demo Data
if not exist "%PY%" (
  echo ERROR: Project virtual environment not found: %PY%
  echo Complete the one-time Python setup first.
  pause
  exit /b 1
)
if not exist "%ROOT%backend\scripts\seed.py" (
  echo ERROR: backend\scripts\seed.py not found. Keep this file in the project root.
  pause
  exit /b 1
)
pushd "%ROOT%backend"
"%PY%" scripts\seed.py
if errorlevel 1 (
  echo Demo data seeding failed. Review the error above.
  popd
  pause
  exit /b 1
)
popd
echo.
echo Demo data is ready. Existing demo records and passwords were not reset.
pause
