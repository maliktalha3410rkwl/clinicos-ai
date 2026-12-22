@echo off
setlocal EnableExtensions

rem ClinicOS AI launcher. Keep this file in the project root beside .env, backend and frontend.
set "ROOT=%~dp0"
set "PY=%ROOT%.venv\Scripts\python.exe"
set "API_URL=http://127.0.0.1:8000/health"
set "API_READY=0"

 title ClinicOS AI - One Click Launcher
 echo.
 echo ============================================================
 echo                 CLINICOS AI - STARTUP
 echo ============================================================
 echo Project: "%ROOT%"
 echo.

if not exist "%ROOT%backend\app\main.py" (
    echo ERROR: backend\app\main.py was not found.
    echo Make sure START_CLINICOS.bat is in the main clinicos_ai folder.
    goto :failed
)
if not exist "%ROOT%frontend\package.json" (
    echo ERROR: frontend\package.json was not found.
    goto :failed
)

if not exist "%ROOT%.env" (
    echo .env was not found. Creating it from .env.example...
    if exist "%ROOT%.env.example" (
        copy "%ROOT%.env.example" "%ROOT%.env" >nul
        echo A new .env file was created.
        echo Edit SECRET_KEY, FIELD_ENCRYPTION_KEY and BOOTSTRAP_ADMIN_PASSWORD,
        echo save the file, then double-click START_CLINICOS.bat again.
        start "ClinicOS Environment" notepad.exe "%ROOT%.env"
        goto :failed
    ) else (
        echo ERROR: Neither .env nor .env.example exists in the project root.
        goto :failed
    )
)

rem Use the project venv if it exists. Otherwise create it with Python 3.12.
if not exist "%PY%" (
    where py >nul 2>&1
    if errorlevel 1 (
        echo ERROR: Python Launcher 'py' was not found.
        echo Install Python 3.12, then run this launcher again.
        goto :failed
    )
    py -3.12 --version >nul 2>&1
    if errorlevel 1 (
        echo ERROR: Python 3.12 was not found.
        echo Install Python 3.12, then run this launcher again.
        goto :failed
    )
    echo [1/7] Creating the project virtual environment...
    py -3.12 -m venv "%ROOT%.venv"
    if errorlevel 1 goto :failed
)

if not exist "%PY%" (
    echo ERROR: Virtual environment Python was not created at:
    echo "%PY%"
    goto :failed
)

"%PY%" --version
if errorlevel 1 goto :failed

rem Install requirements only when a core dependency is unavailable.
echo.
echo [2/7] Checking backend dependencies...
"%PY%" -c "import fastapi, uvicorn, sqlalchemy, alembic, pydantic, email_validator, dotenv, aiosqlite, jwt, passlib, bcrypt, multipart, httpx, sklearn, numpy, pandas, joblib, shap, cryptography" >nul 2>&1
if errorlevel 1 (
    echo Backend packages are missing. Installing requirements now...
    "%PY%" -m pip install -r "%ROOT%backend\requirements.txt"
    if errorlevel 1 goto :failed
)

rem Keep Passlib and bcrypt versions compatible.
for /f "delims=" %%V in ('"%PY%" -c "import bcrypt; print(getattr(bcrypt, '__version__', ''))" 2^>nul') do set "BCRYPT_VERSION=%%V"
if not "%BCRYPT_VERSION%"=="4.0.1" (
    echo Aligning bcrypt to 4.0.1 for Passlib compatibility...
    "%PY%" -m pip install --disable-pip-version-check --force-reinstall bcrypt==4.0.1
    if errorlevel 1 goto :failed
)

where npm.cmd >nul 2>&1
if errorlevel 1 (
    echo ERROR: npm.cmd was not found. Install Node.js 20 or newer and reopen this launcher.
    goto :failed
)

if not exist "%ROOT%frontend\node_modules\vite\bin\vite.js" (
    echo.
    echo [3/7] Installing frontend dependencies. This requires internet on first run...
    pushd "%ROOT%frontend"
    call npm.cmd install
    if errorlevel 1 (
        popd
        goto :failed
    )
    popd
) else (
    echo [3/7] Frontend dependencies already exist.
)

rem All database commands run with backend as the working directory so SQLite paths resolve correctly.
echo.
echo [4/7] Applying database migrations...
pushd "%ROOT%backend"
"%PY%" -m alembic upgrade head
if errorlevel 1 (
    popd
    goto :failed
)

if not exist "%ROOT%backend\model_artifacts\no_show_model.joblib" goto :train_models
if not exist "%ROOT%backend\model_artifacts\readmission_model.joblib" goto :train_models
goto :seed_data

:train_models
echo [5/7] Training missing ML model files...
"%PY%" -m app.ml.train_model
if errorlevel 1 (
    popd
    goto :failed
)

:seed_data
echo [6/7] Checking demo users and synthetic data...
"%PY%" scripts\seed.py
if errorlevel 1 (
    popd
    goto :failed
)

rem Catch import-time problems before creating the backend window.
echo.
echo [7/7] Checking that FastAPI can import successfully...
"%PY%" -c "from app.main import app; print('ClinicOS API import OK:', app.title)"
if errorlevel 1 (
    popd
    echo.
    echo The FastAPI application could not be imported. The traceback above is the cause.
    goto :failed
)
popd

rem If an API is already healthy, do not launch a second copy on port 8000.
call :check_health
if not errorlevel 1 (
    echo An API is already responding on 127.0.0.1:8000. Reusing it.
    goto :start_frontend
)

echo.
echo Starting FastAPI in its own visible terminal window...
start "ClinicOS Backend - FastAPI" "%ComSpec%" /k call "%ROOT%RUN_BACKEND.bat"

echo Waiting for the backend health check...
for /L %%I in (1,1,30) do (
    call :check_health
    if not errorlevel 1 goto :api_ready
    timeout /t 2 /nobreak >nul
)

echo.
echo ERROR: FastAPI did not become healthy within 60 seconds.
echo Read the separate 'ClinicOS Backend - FastAPI' window for the actual traceback.
echo Do not troubleshoot the React frontend until this API health check succeeds.
goto :failed

:api_ready
echo Backend health check passed.
goto :start_frontend

:start_frontend
echo.
echo Starting React/Vite in its own visible terminal window...
start "ClinicOS Frontend - Vite" "%ComSpec%" /k call "%ROOT%RUN_FRONTEND.bat"
timeout /t 3 /nobreak >nul
start "" "http://localhost:5173"
echo.
echo ClinicOS AI started successfully.
echo Frontend: http://localhost:5173
echo API docs: http://127.0.0.1:8000/docs
echo Health:   http://127.0.0.1:8000/health
echo Keep both server windows open while using the application.
echo.
pause
exit /b 0

:check_health
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-RestMethod -Uri '%API_URL%' -TimeoutSec 3; if ($r.status -eq 'ok') { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>&1
exit /b %errorlevel%

:failed
echo.
echo ============================================================
echo STARTUP DID NOT COMPLETE.
echo Read the error above. If the backend window opened, keep it open
 echo and copy its traceback so the exact failure can be fixed.
echo ============================================================
pause
exit /b 1
