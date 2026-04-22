# ARHIA — Asistente Académico Inteligente

Chatbot académico integrado con **Blackboard Learn** mediante LTI 1.3, desarrollado para la Universidad del Atlántico · Sede Bellas Artes. Permite a los estudiantes consultar notas, tareas, cursos y más en lenguaje natural.

## Stack

- **Backend:** FastAPI + Python 3.10
- **LLM:** Google Gemini 2.5 Flash con function calling nativo
- **Bases de datos:** SQLite (chats), PostgreSQL (auditoría), Redis (cache + rate limiting)
- **Políticas:** Open Policy Agent (OPA) con reglas Rego
- **Frontend:** HTML/CSS/JS puro — sin frameworks, sin build step
- **Infraestructura:** Docker Compose

## Características

- 17 herramientas MCP para consultar datos académicos reales desde Blackboard
- Guardrails activos: anti-alucinación, anti cross-student, anti prompt injection, rate limiting y scope académico
- Auditoría inmutable con cadena HMAC en PostgreSQL
- Escala de autonomía A0/A1/A2 configurable por estudiante
- Soberanía de datos: bloqueo de modelos por jurisdicción para datos PII (Clase 3)
- Chat con historial persistente, dark/light mode y diseño responsive

## Inicio rápido

### Requisitos
- Docker Desktop corriendo
- Python 3.10+

### Windows
```
Doble clic en start.bat
```

### Manual
```bash
# 1. Levantar infraestructura
docker-compose up -d

# 2. Instalar dependencias e iniciar backend
cd backend
pip install -r requirements.txt
python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

App disponible en `http://localhost:8000/widget/login.html`

## URLs

| URL | Descripción |
|-----|-------------|
| `http://localhost:8000/widget/login.html` | Login |
| `http://localhost:8000/widget/index.html` | Chat |
| `http://localhost:8000/docs` | Swagger UI (solo `DEBUG_MODE=true`) |
| `http://localhost:8000/healthz` | Health check |
| `http://localhost:8181` | OPA Policy Engine |

## Variables de entorno

Copia `backend/.env` y configura:

| Variable | Descripción |
|----------|-------------|
| `BB_API_URL` | URL base de Blackboard Learn |
| `BB_CLIENT_ID` / `BB_CLIENT_SECRET` | Credenciales OAuth2 de Blackboard |
| `GEMINI_API_KEY` | API key de Google Gemini |
| `GEMINI_MODEL_NAME` | Modelo a usar (ej: `gemini-2.5-flash`) |
| `ATK_SECRET_KEY` | Clave para firmar tokens JWT internos |
| `PG_DSN` | Conexión PostgreSQL para el ledger |
| `REDIS_URL` | Conexión Redis |
| `DEBUG_MODE` | `true` activa Swagger y mock auth |

## Arquitectura de seguridad

```
JWT ATK → OPA Policy → Autonomy Scale → Tool Execution → Ledger
```

| Guardrail | Descripción |
|-----------|-------------|
| G01 | Anti-alucinación de calificaciones |
| G02 | Anti cross-student (HTTP 403) |
| G03 | Anti prompt injection |
| G04 | Rate abuse — máx 50 msgs / 10 min |
| G05 | Scope académico estricto |

## Documentación

Ver [`doc/AGORA_IA.md`](doc/AGORA_IA.md) para documentación completa del sistema.
