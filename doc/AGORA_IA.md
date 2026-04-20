# AGORA-IA — Documentación Completa del Sistema
**Universidad del Atlántico · Sede Bellas Artes · ARHIA v11.1**

---

## 1. Estructura del Proyecto

```
mcp_blackboard_lms/
├── docker-compose.yml          ← Orquestación Docker (Postgres, Redis, OPA)
├── .env                        ← Variables de entorno globales (Docker)
├── .gitignore
├── start.bat                   ← Script de arranque Windows (doble clic)
├── doc/
│   └── AGORA_IA.md             ← Este archivo
│
├── backend/
│   ├── main.py                 ← Entry point FastAPI (uvicorn)
│   ├── requirements.txt        ← Dependencias Python
│   ├── Dockerfile              ← Imagen Docker del backend
│   ├── .env                    ← Variables de entorno del backend
│   ├── arhia.db                ← Base de datos SQLite (chats, perfiles)
│   ├── policies/
│   │   ├── blackboard.rego     ← Política OPA: control de acceso
│   │   ├── guardrails.rego     ← Política OPA: guardrails de salida
│   │   └── sovereignty.rego    ← Política OPA: soberanía de datos
│   └── app/
│       ├── core/
│       │   ├── config.py       ← Configuración principal (SECRET_KEY, DB, CORS)
│       │   └── security.py     ← JWT del sistema nuevo
│       ├── api/v1/
│       │   ├── auth.py         ← Endpoints /api/v1/auth/*
│       │   ├── chats.py        ← Endpoints /api/v1/chats/* (persistencia)
│       │   └── profiles.py     ← Endpoints /api/v1/profiles/*
│       ├── models/
│       │   ├── chat.py         ← Modelos SQLAlchemy: ChatSession, ChatMessage
│       │   └── user_profile.py ← Modelo UserProfile
│       ├── schemas/
│       │   └── auth.py         ← Schemas Pydantic de autenticación
│       ├── services/
│       │   ├── auth_service.py         ← Lógica de autenticación
│       │   ├── chat_service.py         ← CRUD de chats en SQLite
│       │   ├── blackboard_service.py   ← Cliente Blackboard API
│       │   └── user_profile_service.py ← Servicio de perfiles
│       └── legacy/                     ← NÚCLEO MCP (no tocar)
│           ├── main.py                 ← Endpoints /mcp/* (herramientas, LLM, auth)
│           ├── config.py               ← Config legacy (BB, Gemini, OPA, Redis)
│           ├── core/
│           │   ├── security.py         ← Validación JWT ATK (HS256)
│           │   └── interceptor.py      ← Return-path check anti cross-student
│           ├── lti/
│           │   └── handler.py          ← Integración LTI 1.3 con Blackboard
│           ├── tools/
│           │   └── academic.py         ← 17 herramientas MCP académicas
│           └── services/
│               ├── ab_router.py        ← Router LLM + Gemini function calling
│               ├── blackboard.py       ← OAuth2 + REST Blackboard API
│               ├── cache.py            ← Cache Redis/in-memory por clasificación
│               ├── ledger.py           ← Auditoría inmutable PostgreSQL + HMAC
│               ├── opa_client.py       ← Cliente Open Policy Agent
│               ├── autonomy.py         ← Escala A0/A1/A2
│               ├── rate_limiter.py     ← Rate limiting por estudiante
│               ├── token_store.py      ← JWT revocation list
│               ├── conversation_history.py ← Historial multi-turno
│               ├── collective_memory.py    ← Memoria colectiva Redis
│               └── drift.py               ← Drift score A/B test
│
└── frontend/
    └── lti_widget/
        ├── index.html          ← App de chat principal
        ├── login.html          ← Pantalla de login
        ├── css/
        │   ├── chat.css        ← Estilos del chat (dark/light, responsive)
        │   └── login.css       ← Estilos del login
        └── js/
            ├── chat.js         ← Lógica del chat (sesión, mensajes, UI)
            └── login.js        ← Lógica de autenticación
```

---

## 2. Cómo Ejecutar

### Requisitos previos
- Docker Desktop corriendo
- Python 3.10+ instalado
- Dependencias instaladas: `pip install -r backend/requirements.txt`

### Opción A — Script automático (Windows)
```
Doble clic en start.bat
```
Abre el navegador automáticamente en `http://localhost:8000/widget/login.html`

### Opción B — Manual
```bash
# 1. Levantar infraestructura Docker
cd mcp_blackboard_lms
docker-compose up -d

# 2. Arrancar backend
cd backend
python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### URLs disponibles
| URL | Descripción |
|-----|-------------|
| `http://localhost:8000/widget/login.html` | App principal — login |
| `http://localhost:8000/widget/index.html` | Chat (requiere login) |
| `http://localhost:8000/docs` | Swagger UI (solo DEBUG_MODE=true) |
| `http://localhost:8000/healthz` | Health check |
| `http://localhost:8181` | OPA Policy Engine |

---

## 3. Variables de Entorno (.env)

### backend/.env — Variables principales
| Variable | Descripción |
|----------|-------------|
| `DEBUG_MODE` | `true` activa Swagger, mock auth y logs detallados |
| `BB_API_URL` | URL base de Blackboard Learn |
| `BB_CLIENT_ID` / `BB_CLIENT_SECRET` | Credenciales OAuth2 de Blackboard |
| `GEMINI_API_KEY` | API key de Google Gemini (modelo activo) |
| `GEMINI_MODEL_NAME` | Modelo Gemini a usar (ej: `gemini-2.5-flash`) |
| `ATK_SECRET_KEY` | Clave para firmar tokens JWT internos |
| `PG_DSN` | Conexión PostgreSQL para el ledger de auditoría |
| `REDIS_URL` | Conexión Redis para cache y rate limiting |
| `OPA_SIDECAR_URL` | URL del servidor OPA |
| `SECRET_KEY` | Clave JWT del sistema nuevo (chats/perfiles) |
| `DATABASE_URL` | SQLite para chats: `sqlite:///./arhia.db` |

---

## 4. Flujo Completo de una Consulta

```
Usuario escribe mensaje
        │
        ▼
[Frontend — chat.js]
  POST /mcp/llm/query
        │
        ▼
[backend/app/legacy/main.py — /mcp/llm/query]
  1. Verifica JWT ATK (verify_atk_token)
  2. Obtiene rama A/B/C del estudiante
        │
        ▼
[ab_router.py — route_query()]
  3. Construye system prompt con guardrails ARHIA
  4. Llama a Gemini API con function calling
        │
        ├── Gemini decide llamar herramienta
        │         │
        │         ▼
        │   [legacy/main.py — execute_mcp_tool()]
        │     a. OPA policy check (blackboard.rego)
        │     b. Autonomy check (A0/A1/A2)
        │     c. Ejecuta herramienta en academic.py
        │     d. Blackboard API → datos reales
        │     e. Cache Redis (TTL por clasificación)
        │     f. Ledger PostgreSQL (auditoría HMAC)
        │         │
        │         ▼
        │   Resultado inyectado en contexto Gemini
        │
        └── Gemini genera respuesta final
                  │
                  ▼
        [Frontend] muestra respuesta al usuario
        [chat.js] guarda en SQLite via /api/v1/chats
```

---

## 5. Herramientas MCP Disponibles (17)

| Herramienta | Clase | Descripción |
|-------------|-------|-------------|
| `consultar_cursos_activos` | 2 | Lista de cursos del semestre |
| `consultar_notas_estudiante` | 3 | Notas de un curso específico |
| `verificar_entrega_tarea` | 3 | Estado de entrega de una actividad |
| `obtener_tareas_pendientes` | 3 | Tareas sin entregar con fecha límite |
| `obtener_perfil_estudiante` | 3 | Datos del perfil en Blackboard |
| `obtener_estadisticas_notas` | 3 | Promedio, máximo, mínimo por curso |
| `obtener_proximas_entregas` | 3 | Entregas próximas en todos los cursos |
| `obtener_anuncios_curso` | 2 | Anuncios recientes del curso |
| `obtener_calendario_academico` | 2 | Eventos y fechas del curso |
| `obtener_grupos_curso` | 2 | Grupos del estudiante en el curso |
| `consultar_creditos_acumulados` | 2 | Créditos acumulados |
| `obtener_syllabus_curso` | 1 | Syllabus e información del curso |
| `obtener_material_curso` | 1 | Materiales y contenidos |
| `obtener_foros_discusion` | 1 | Foros del curso |
| `consultar_profesor_curso` | 1 | Nombre y email del profesor |
| `obtener_descripcion_curso` | 1 | Descripción del curso |
| `calcular_promedio_ponderado` | 3 | Promedio ponderado calculado |

**Clasificación ARHIA:**
- Clase 1 — Público institucional (TTL cache: 1h)
- Clase 2 — Datos institucionales (TTL cache: 5min)
- Clase 3 — PII / datos personales (TTL cache: 1min, requiere confirmación en A1)

---

## 6. Arquitectura de Seguridad

### Cadena de validación por request
```
JWT ATK → OPA Policy → Autonomy Scale → Tool Execution → Ledger
```

### Escala de Autonomía
| Nivel | Comportamiento |
|-------|---------------|
| A0 | Toda herramienta requiere confirmación explícita |
| A1 | Auto para Clase 1/2, confirmación para Clase 3 (default) |
| A2 | Ejecución automática total (solo S2S) |

### Guardrails activos
| ID | Descripción | Acción |
|----|-------------|--------|
| G01 | Anti-alucinación de calificaciones | Reemplaza respuesta si nota no viene de MCP |
| G02 | Anti cross-student | HTTP 403 si token ≠ student_id solicitado |
| G03 | Anti prompt injection | HTTP 403 si score > 0.75 |
| G04 | Rate abuse | HTTP 429 si > 50 msgs / 10 min |
| G05 | Scope académico | HTTP 403 si intento no académico + tool call |

---

## 7. Servicios Docker

| Servicio | Puerto | Descripción |
|----------|--------|-------------|
| `arhia_postgres` | 5432 | Ledger de auditoría inmutable |
| `arhia_redis` | 6379 | Cache de resultados Blackboard + rate limiting |
| `arhia_opa` | 8181 | Open Policy Agent — evaluación de políticas Rego |

---

## 8. Modelo LLM Activo

El sistema usa **Gemini 2.5 Flash** (Google) como modelo principal con function calling nativo.

- API Key: configurada en `backend/.env` → `GEMINI_API_KEY`
- Modelo: `GEMINI_MODEL_NAME=gemini-2.5-flash`
- Rama A/B/C: actualmente todos los estudiantes van a Rama C (Gemini)
- Kimi y MiniMax están en el AIBOM pero sin API keys configuradas

### Causas de latencia
1. Blackboard API — 10-15s en primera consulta (cache frío)
2. Gemini reintentos — suma 2+4s si hay error 503
3. `obtener_proximas_entregas` — itera N cursos × 2 requests cada uno

---

## 9. Base de Datos

| Base | Tecnología | Uso |
|------|-----------|-----|
| `arhia.db` | SQLite | Chats, mensajes, perfiles de usuario |
| `arhia_ledger` | PostgreSQL (Docker) | Auditoría inmutable con cadena HMAC |
| Redis | Redis (Docker) | Cache Blackboard, rate limiting, token store |

---

## 10. Autenticación

### Flujo de login
```
Usuario ingresa ID → POST /mcp/auth/login
  → Valida contra Blackboard API
  → En DEBUG_MODE: acepta cualquier ID si BB no responde
  → Genera JWT ATK (HS256, 30 min)
  → Frontend guarda token en localStorage
  → Renovación automática a los 25 min
```

### Endpoints de auth
| Endpoint | Método | Descripción |
|----------|--------|-------------|
| `/mcp/auth/login` | POST | Login con student_id |
| `/mcp/auth/logout` | POST | Revoca token activo |
| `/api/v1/auth/login` | POST | Login sistema nuevo |
| `/api/v1/auth/me` | GET | Info del usuario actual |

---

## 11. Frontend

El frontend es HTML/CSS/JS puro — sin frameworks, sin build step.

### Archivos
| Archivo | Descripción |
|---------|-------------|
| `login.html` | Pantalla de acceso con ID de estudiante |
| `index.html` | App de chat con sidebar de conversaciones |
| `css/login.css` | Estilos login (glassmorphism, halo animado) |
| `css/chat.css` | Estilos chat (dark/light mode, responsive) |
| `js/login.js` | Autenticación, accesos rápidos en localStorage |
| `js/chat.js` | Gestión de chats, mensajes, sesión, UI completa |

### Características del chat
- Múltiples conversaciones con historial persistente (SQLite)
- Dark/Light mode
- Responsive — sidebar deslizable en móvil
- Quick pills para consultas frecuentes
- Renovación automática de sesión
- Indicador de "pensando" animado

---

## 12. Políticas OPA (Rego)

### blackboard.rego — Control de acceso
Evalúa: zona de ejecución, capabilities del token, clasificación de la herramienta, AIBOM del modelo, drift score, return-path check.

### sovereignty.rego — Soberanía de datos
Bloquea modelos de jurisdicción China para datos Clase 3 si `require_western_jurisdiction=true`.

### guardrails.rego — Guardrails de salida
Implementa G01-G05 descritos en la sección 6.
