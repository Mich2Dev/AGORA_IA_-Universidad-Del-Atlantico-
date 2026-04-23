#!/bin/bash
# =============================================================================
# Script de despliegue AGORA-IA — ARHIA v11.1
# Uso: ./deploy.sh
#
# Que hace:
#   1. Actualiza el codigo desde GitHub
#   2. Levanta los servicios Docker (PostgreSQL, Redis, OPA)
#   3. Instala dependencias Python
#   4. Corre las migraciones Alembic
#   5. Reinicia el backend
# =============================================================================

set -e  # Detener si cualquier comando falla

echo "======================================"
echo "  AGORA-IA Deploy — ARHIA v11.1"
echo "======================================"

# 1. Actualizar codigo
echo "[1/5] Actualizando codigo..."
git pull origin main

# 2. Levantar Docker
echo "[2/5] Levantando servicios Docker..."
docker-compose up -d postgres_app postgres redis opa
echo "Esperando que PostgreSQL este listo..."
sleep 5

# 3. Instalar dependencias
echo "[3/5] Instalando dependencias Python..."
cd backend
pip install -r requirements.txt --quiet

# 4. Correr migraciones
echo "[4/5] Corriendo migraciones Alembic..."
python -m alembic upgrade head

# 5. Reiniciar backend
echo "[5/5] Reiniciando backend..."
if systemctl is-active --quiet arhia 2>/dev/null; then
    sudo systemctl restart arhia
    echo "Servicio arhia reiniciado."
else
    # Si no hay servicio systemd, matar el proceso anterior y arrancar nuevo
    pkill -f "uvicorn main:app" 2>/dev/null || true
    nohup python -m uvicorn main:app --host 0.0.0.0 --port 8000 > /var/log/arhia.log 2>&1 &
    echo "Backend arrancado en puerto 8000."
fi

echo ""
echo "======================================"
echo "  Deploy completado exitosamente"
echo "  URL: http://$(curl -s ifconfig.me):8000/widget/login.html"
echo "======================================"
