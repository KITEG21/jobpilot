@echo off
setlocal
cd /d "%~dp0"

where uv >nul 2>nul
if errorlevel 1 (
    echo Error: uv is not installed or is not on PATH.
    pause
    exit /b 1
)

where pnpm >nul 2>nul
if errorlevel 1 (
    echo Error: pnpm is not installed or is not on PATH.
    pause
    exit /b 1
)

if not exist "backend\.env" copy "backend\.env.example" "backend\.env" >nul

start "JobPilot - Backend" /D "%~dp0backend" cmd /k "uv run fastapi dev app/main.py"
start "JobPilot - Frontend" /D "%~dp0frontend" cmd /k "pnpm install --frozen-lockfile && pnpm dev"
