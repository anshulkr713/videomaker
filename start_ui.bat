@echo off
echo ===================================================
echo Cleaning up existing processes on ports 8000 and 5173
echo ===================================================

FOR /F "tokens=5" %%T IN ('netstat -a -n -o ^| findstr :8000') DO (
    if not "%%T"=="0" (
        echo Killing PID %%T ^(Port 8000^)
        TaskKill.exe /F /PID %%T >nul 2>&1
    )
)

FOR /F "tokens=5" %%T IN ('netstat -a -n -o ^| findstr :5173') DO (
    if not "%%T"=="0" (
        echo Killing PID %%T ^(Port 5173^)
        TaskKill.exe /F /PID %%T >nul 2>&1
    )
)

:: Give the system a second to release the ports
timeout /t 2 >nul

echo.
echo ===================================================
echo Starting FastAPI Backend ^(Port 8000^)
echo ===================================================
start "Backend (FastAPI)" cmd /k "call .venv\Scripts\activate.bat && python -m uvicorn tools.editor_server:app --port 8000"

echo.
echo ===================================================
echo Starting React Frontend ^(Port 5173^)
echo ===================================================
start "Frontend (Vite)" cmd /k "cd frontend && npm run dev"

echo.
echo All services started in new windows! 
echo.
echo Frontend UI will be available at: http://localhost:5173
echo Backend API is running at:        http://localhost:8000
echo.
pause
