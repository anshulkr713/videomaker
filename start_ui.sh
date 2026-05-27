#!/bin/bash

echo "==================================================="
echo "Cleaning up existing processes on ports 8000 and 5173"
echo "==================================================="

# Find and kill processes on port 8000
PID_8000=$(netstat -ano | grep ":8000 " | awk '{print $5}' | head -n 1)
if [ ! -z "$PID_8000" ]; then
    echo "Killing PID $PID_8000 (Port 8000)"
    taskkill //F //PID $PID_8000 >/dev/null 2>&1
fi

# Find and kill processes on port 5173
PID_5173=$(netstat -ano | grep ":5173 " | awk '{print $5}' | head -n 1)
if [ ! -z "$PID_5173" ]; then
    echo "Killing PID $PID_5173 (Port 5173)"
    taskkill //F //PID $PID_5173 >/dev/null 2>&1
fi

sleep 2

echo ""
echo "==================================================="
echo "Starting FastAPI Backend (Port 8000)"
echo "==================================================="
start "Backend" bash -c "source .venv/Scripts/activate && python -m uvicorn tools.editor_server:app --port 8000"

echo ""
echo "==================================================="
echo "Starting React Frontend (Port 5173)"
echo "==================================================="
start "Frontend" bash -c "cd frontend && npm run dev"

echo ""
echo "All services started in new windows!"
echo "Frontend UI will be available at: http://localhost:5173"
echo "Backend API is running at:        http://localhost:8000"
