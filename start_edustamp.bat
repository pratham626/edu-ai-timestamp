@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ============================================================
echo   EduStamp AI - 100%% Local Educational Timestamp Generator
echo ============================================================

if not exist ".env" (
    if exist ".env.example" (
        copy ".env.example" ".env" >nul
        echo [INFO] Created .env from .env.example
    )
)

if not exist "backend\.venv\Scripts\python.exe" (
    echo [SETUP] Creating Python virtual environment...
    python -m venv backend\.venv
    backend\.venv\Scripts\python.exe -m pip install --upgrade pip
    backend\.venv\Scripts\pip.exe install -r backend\requirements.txt
)

if not exist "frontend\node_modules" (
    echo [SETUP] Installing frontend dependencies...
    pushd frontend
    call npm install
    popd
)

echo [DB] Applying database migrations...
pushd backend
.\.venv\Scripts\alembic.exe upgrade head
popd

echo [START] Launching FastAPI Backend on http://127.0.0.1:8000 ...
start "EduStamp AI Backend" cmd /k "cd /d "%~dp0backend" && .venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000"

echo [START] Launching React Frontend on http://localhost:5173 ...
start "EduStamp AI Frontend" cmd /k "cd /d "%~dp0frontend" && npm run dev -- --port 5173"

timeout /t 4 /nobreak >nul
start "" "http://localhost:5173/"
echo [READY] EduStamp AI is running at http://localhost:5173/
