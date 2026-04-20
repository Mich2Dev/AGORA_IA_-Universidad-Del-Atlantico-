@echo off
echo Iniciando AGORA-IA...

echo [1/2] Levantando Docker (Postgres, Redis, OPA)...
docker-compose up -d
if %errorlevel% neq 0 (
    echo ERROR: Docker no pudo iniciar. Asegurate de que Docker Desktop este corriendo.
    pause
    exit /b 1
)

echo [2/2] Iniciando backend...
cd backend
start /min "AGORA-IA Backend" cmd /k "python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload"
cd ..

timeout /t 4 /nobreak >nul

echo.
echo ✓ Proyecto corriendo!
echo   App:  http://localhost:8000/widget/login.html
echo   Docs: http://localhost:8000/docs
echo.
start http://localhost:8000/widget/login.html
