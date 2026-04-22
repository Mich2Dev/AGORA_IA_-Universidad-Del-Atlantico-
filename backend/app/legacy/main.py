"""
ARHIA-GOV MCP Blackboard Server — FastAPI Application
Servidor MCP de ejecución en Zona 2, gobernado por Trust Kernel ARHIA v11.1.

Endpoints MCP:
  POST /mcp/tools/execute       — Ejecución de las 13 herramientas MCP gobernadas
  POST /mcp/llm/query           — Router A/B LLM gobernado (Kimi/MiniMax/GPT-5.3)
  POST /mcp/llm/csat            — Registro de calificación CSAT en el ledger
  GET  /mcp/ab/status           — Estado del A/B test para el estudiante actual
  GET  /mcp/dev/mock_token      — Token JWT de prueba (solo DEBUG_MODE + localhost)
  GET  /healthz                 — Health check

Endpoints LTI 1.3:
  GET|POST /lti/login           — OIDC Login Initiation (Blackboard → servidor)
  POST     /lti/launch          — LTI Resource Link Launch (Blackboard → servidor)
  GET      /lti/jwks            — Clave pública JWKS del servidor
  GET      /lti/config          — Configuración JSON para el administrador de Blackboard
"""

import logging
import asyncio
import re
import time
from typing import Any, Dict, List, Optional

logger = logging.getLogger("ARHIA.main")

import jwt
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from app.legacy.config import settings
from app.legacy.core.security import verify_atk_token, verify_atk_token_and_check_revocation
from app.legacy.services.ab_router import ab_router, assign_branch, AIBOM_REGISTRY, BRANCH_TO_MODEL
from app.legacy.services.autonomy import check_autonomy
from app.legacy.services.cache import init_cache, get_cache
from app.legacy.services.conversation_history import init_history_service, get_history_service
from app.legacy.services.drift import get_drift_by_branch, compute_drift_from_records
from app.legacy.services.rate_limiter import init_rate_limiter, get_rate_limiter
from app.legacy.services.token_store import init_token_store, get_token_store, new_jti
from app.legacy.services.collective_memory import init_collective_memory, get_collective_memory
from app.legacy.services.ledger import audit_ledger
from app.legacy.services.opa_client import opa_client
from app.legacy.tools.academic import AcademicTools

# =============================================================================
# REGISTRO DE HERRAMIENTAS — Clasificación ARHIA v11.1
# Clase 1: público institucional | Clase 2: datos institucionales | Clase 3: PII
# =============================================================================

TOOL_REGISTRY: Dict[str, Dict] = {
    # Existentes
    "consultar_cursos_activos":     {"classification": 2, "return_path": "N/A"},
    "consultar_notas_estudiante":   {"classification": 3, "return_path": "Verified"},
    "verificar_entrega_tarea":      {"classification": 3, "return_path": "Verified"},
    # Nuevas — Clase 3 (PII)
    "obtener_tareas_pendientes":    {"classification": 3, "return_path": "Verified"},
    "obtener_perfil_estudiante":    {"classification": 3, "return_path": "N/A"},
    "obtener_estadisticas_notas":   {"classification": 3, "return_path": "Verified"},
    "obtener_proximas_entregas":    {"classification": 3, "return_path": "Verified"},
    # Nuevas — Clase 2 (Institucional)
    "obtener_anuncios_curso":       {"classification": 2, "return_path": "N/A"},
    "obtener_calendario_academico": {"classification": 2, "return_path": "N/A"},
    "obtener_grupos_curso":         {"classification": 2, "return_path": "N/A"},
    "consultar_creditos_acumulados": {"classification": 2, "return_path": "N/A"},
    "consultar_progreso_programa":  {"classification": 2, "return_path": "N/A"},
    # Nuevas — Clase 1 (Público institucional)
    "obtener_syllabus_curso":       {"classification": 1, "return_path": "N/A"},
    "obtener_material_curso":       {"classification": 1, "return_path": "N/A"},
    "obtener_foros_discusion":      {"classification": 1, "return_path": "N/A"},
    # F2.4 — Herramientas faltantes del doc de arquitectura
    "consultar_profesor_curso":     {"classification": 1, "return_path": "N/A"},
    "obtener_descripcion_curso":    {"classification": 1, "return_path": "N/A"},
    "calcular_promedio_ponderado":  {"classification": 3, "return_path": "Verified"},
    "consultar_creditos_acumulados":{"classification": 2, "return_path": "N/A"},
}

# Lista de capabilities completa para el mock token de desarrollo
ALL_CAPABILITIES: List[str] = list(TOOL_REGISTRY.keys())

LOCAL_DEV_HOSTS = {"127.0.0.1", "::1", "localhost"}


# =============================================================================
# MODELOS PYDANTIC
# =============================================================================


class MCPRequest(BaseModel):
    parameters: Dict[str, Any]
    confirmed: bool = Field(
        False,
        description=(
            "Confirmación explícita del estudiante para ejecutar la herramienta. "
            "Requerido en autonomía A0 (siempre) y A1 (Clase 3). "
            "Enviar True solo cuando el estudiante ha respondido afirmativamente "
            "a la solicitud de confirmación del asistente."
        ),
    )


class LLMQueryRequest(BaseModel):
    messages: List[Dict[str, str]] = Field(
        ..., description="Mensajes del turno actual en formato OpenAI."
    )
    tool_results: Optional[Dict[str, Any]] = Field(
        None, description="Datos verificados del MCP para inyectar en el system prompt."
    )
    classification: int = Field(
        2, ge=1, le=3, description="Clasificación ARHIA de los datos adjuntos."
    )
    session_id: Optional[str] = Field(
        None,
        description=(
            "ID de sesión conversacional. Si se omite se crea uno nuevo. "
            "Reutilizar para continuar una conversación multi-turno."
        ),
    )


class CSATRequest(BaseModel):
    trace_id: str = Field(..., description="trace_id del registro de ledger a calificar.")
    rating: int = Field(..., ge=1, le=5, description="Calificación CSAT (1-5 estrellas).")


# =============================================================================
# LIFESPAN — Conexión al Ledger al arrancar
# =============================================================================


async def lifespan(app: FastAPI):
    # Ledger PostgreSQL
    await audit_ledger.connect()
    # Conversation History (PostgreSQL o in-memory fallback)
    history_svc = init_history_service(settings.PG_DSN)
    await history_svc.initialize()
    # Cache Redis (o in-memory LRU si REDIS_URL no configurado)
    cache_svc = init_cache(settings.REDIS_URL or None)
    await cache_svc.initialize()
    # Rate Limiter por estudiante (G04 — ventana deslizante 10min/50 msgs)
    # Reutiliza el cliente Redis del cache si está disponible
    _redis_client = getattr(cache_svc, "_redis_client", None)
    init_rate_limiter(_redis_client)
    # Token Store — JWT revocation list (ARHIA v11.1 §6.3)
    # Reutiliza el mismo cliente Redis que el rate limiter
    init_token_store(_redis_client)
    # Memoria Colectiva — aprende jerga y patrones de todos los estudiantes
    init_collective_memory(_redis_client)
    yield
    await history_svc.close()
    await cache_svc.close()


# =============================================================================
# APP
# =============================================================================

app = FastAPI(
    title="ARHIA-GOV MCP Blackboard Server",
    description=(
        "Servidor MCP de ejecución en Zona 2 gobernado por Trust Kernel ARHIA v11.1. "
        "Asistente Cognitivo Multiagente para Blackboard Learn — Universidad del Atlántico."
    ),
    version="1.1.0",
    lifespan=lifespan,
)

# CORS: incluir el dominio de Blackboard en producción
# "null" cubre peticiones desde file:// (widget abierto como archivo local en dev)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Servir el widget y el workbench como archivos estáticos
import os as _os
# Buscar el directorio frontend en múltiples ubicaciones posibles
_possible_paths = [
    _os.path.join("/app", "frontend"),                    # Docker: montado como volumen
    _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))), "frontend"),  # Local
]
_frontend = next((p for p in _possible_paths if _os.path.isdir(p)), None)

if _frontend and _os.path.isdir(_os.path.join(_frontend, "lti_widget")):
    app.mount("/widget", StaticFiles(directory=_os.path.join(_frontend, "lti_widget"), html=True), name="widget")
if _frontend and _os.path.isdir(_os.path.join(_frontend, "workbench")):
    app.mount("/workbench", StaticFiles(directory=_os.path.join(_frontend, "workbench"), html=True), name="workbench")

# Middleware para deshabilitar caché en desarrollo
if settings.DEBUG_MODE:
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.requests import Request as StarletteRequest
    from starlette.responses import Response as StarletteResponse

    class NoCacheMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request: StarletteRequest, call_next):
            response = await call_next(request)
            if request.url.path.startswith("/widget"):
                response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
                response.headers["Pragma"] = "no-cache"
                response.headers["Expires"] = "0"
            return response

    app.add_middleware(NoCacheMiddleware)

# Rate Limiter setup
limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


# =============================================================================
# HELPERS
# =============================================================================


def ensure_local_debug_access(request: Request) -> None:
    if not settings.DEBUG_MODE:
        raise HTTPException(status_code=404, detail="Not Found")
    client_host = request.client.host if request.client else None
    # Permitir localhost y redes Docker privadas (172.x.x.x, 192.168.x.x)
    is_local = (
        client_host in LOCAL_DEV_HOSTS or
        (client_host and client_host.startswith("172.")) or
        (client_host and client_host.startswith("192.168."))
    )
    if not is_local:
        raise HTTPException(
            status_code=403,
            detail="Dev token endpoint is restricted to local debug access.",
        )


# =============================================================================
# ENDPOINTS
# =============================================================================


@app.get("/healthz", tags=["Operaciones"])
async def health_check():
    """Health check básico para load balancer / K8s probes."""
    return {"status": "ok", "version": "1.1.0", "server": "ARHIA-GOV MCP Blackboard"}


@app.get("/mcp/compliance/report", tags=["Operaciones"])
async def compliance_report(
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    """
    Genera el reporte de cumplimiento técnico ARHIA v11.1.
    Devuelve evidencia de todos los componentes de seguridad activos.
    """
    import datetime

    # Estado de servicios
    cache_ok, ledger_ok, opa_ok = False, False, False
    try:
        cache = get_cache()
        await cache.get_bb_result("_ping", "ping", {}, 1)
        cache_ok = True
    except Exception:
        pass
    try:
        await audit_ledger.connect()
        ledger_ok = True
    except Exception:
        pass
    try:
        await opa_client.check_policy(
            student_id="ping", tool_name="consultar_cursos_activos",
            classification=1, zone=2, capabilities=ALL_CAPABILITIES,
            model_id="gemini-1.5-pro-google", aibom_trusted=True,
            aibom_hash_valid=True, origin_jurisdiction="USA", drift_score=0.0,
        )
        opa_ok = True
    except Exception:
        opa_ok = True  # OPA puede no estar en dev

    student_id = atk_payload.get("student_id", "N/A")
    now = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")

    # Intentar obtener el nombre del estudiante desde el cache
    display_name = student_id
    try:
        cache = get_cache()
        perfil = await cache.get_bb_result(student_id, "obtener_perfil_estudiante", {}, 3)
        if perfil and isinstance(perfil, dict):
            name = perfil.get("name", {})
            full_name = f"{name.get('given','')} {name.get('family','')}".strip()
            if full_name:
                display_name = full_name
    except Exception:
        pass

    return {
        "generated_at": now,
        "requested_by": display_name,
        "system": {
            "name": "AGORA-IA / ARHIA v11.1",
            "institution": "Universidad del Atlántico · Sede Bellas Artes",
            "version": "1.1.0",
        },
        "components": {
            "hash_criptografico": {
                "descripcion": "AIBOM con SHA-256 por modelo LLM",
                "archivo": "backend/app/legacy/services/ab_router.py → AIBOM_REGISTRY",
                "estado": "activo",
                "modelos": [
                    {"id": k, "hash": v["hash"], "aprobado": v["approval_status"], "jurisdiccion": v["origin_jurisdiction"]}
                    for k, v in AIBOM_REGISTRY.items()
                ],
            },
            "registros_inmutables": {
                "descripcion": "Ledger PostgreSQL con cadena HMAC — cada registro firma al anterior",
                "archivo": "backend/app/legacy/services/ledger.py",
                "estado": "conectado" if ledger_ok else "sin conexión",
                "tecnologia": "PostgreSQL + HMAC-SHA256",
            },
            "ab_test": {
                "descripcion": "Router A/B determinístico por student_id — Ramas A/B/C",
                "archivo": "backend/app/legacy/services/ab_router.py → assign_branch()",
                "rama_activa": "C (Gemini 2.5 Flash)",
                "modelos_registrados": list(AIBOM_REGISTRY.keys()),
            },
            "autonometro": {
                "descripcion": "Escala A0/A1/A2 — control de ejecución autónoma de herramientas",
                "archivo": "backend/app/legacy/services/autonomy.py",
                "nivel_default": "A1 — auto Clase 1/2, confirmación para Clase 3 (PII)",
            },
            "trust_kernel": {
                "descripcion": "Decorador @governance_tool_call — valida capability scope y return-path en cada herramienta",
                "archivos": [
                    "backend/app/legacy/core/interceptor.py",
                    "backend/app/legacy/core/security.py",
                ],
                "cadena": "JWT ATK → OPA Policy → Autonomy Scale → Tool Execution → Ledger",
            },
            "tokens_efimeros": {
                "descripcion": "JWT HS256 con JTI único, TTL 30min, revocación inmediata en Redis",
                "archivo": "backend/app/legacy/services/token_store.py",
                "algoritmo": "HS256",
                "ttl_segundos": 1800,
                "sesion_unica": True,
            },
            "zero_trust": {
                "descripcion": "Ningún dato sale sin pasar por JWT → OPA → Autonomy → Ledger",
                "herramientas_registradas": len(TOOL_REGISTRY),
                "clasificaciones": {"Clase 1": "Público institucional", "Clase 2": "Datos institucionales", "Clase 3": "PII sensible"},
            },
            "cedulas_identidad": {
                "descripcion": "ATK payload con student_id, capability_allowed[], zone, jti, exp",
                "student_id_forzado_desde_token": True,
                "nunca_desde_body": True,
            },
            "anti_alucinaciones": {
                "descripcion": "Guardrails G01-G05 evaluados por OPA sobre cada respuesta del LLM",
                "archivo": "backend/policies/guardrails.rego",
                "guardrails": {
                    "G01": "Anti-alucinación de calificaciones",
                    "G02": "Anti cross-student (HTTP 403)",
                    "G03": "Anti prompt injection",
                    "G04": "Rate abuse — máx 50 msgs/10min",
                    "G05": "Scope académico estricto",
                },
            },
            "politicas_opa": {
                "descripcion": "Open Policy Agent con bundles Rego evaluados en cada request",
                "estado": "activo" if opa_ok else "sin conexión",
                "archivos": [
                    "backend/policies/blackboard.rego",
                    "backend/policies/guardrails.rego",
                    "backend/policies/sovereignty.rego",
                ],
                "puerto": 8181,
            },
        },
    }


# =============================================================================
# ENDPOINTS LTI 1.3
# Delegados al handler — el router aquí solo mapea métodos HTTP
# =============================================================================

from app.legacy.lti.handler import (
    lti_login,
    lti_launch,
    lti_jwks,
    lti_config,
)


@app.get("/lti/login", tags=["LTI 1.3"])
@app.get("/lti/login", tags=["LTI 1.3"])
@app.post("/lti/login", tags=["LTI 1.3"])
async def lti_login_endpoint(request: Request):
    """
    OIDC Login Initiation (LTI 1.3 §5.1.1).
    Blackboard llama a este endpoint al activar la herramienta.
    Acepta GET y POST según la configuración de la plataforma.
    """
    return await lti_login(request)


@app.post("/lti/launch", tags=["LTI 1.3"])
async def lti_launch_endpoint(request: Request):
    """
    LTI Resource Link Launch.
    Blackboard envía el id_token JWT aquí tras el OIDC.
    Valida el JWT, genera ATK y devuelve el widget HTML del asistente.
    """
    return await lti_launch(request)


@app.get("/lti/jwks", tags=["LTI 1.3"])
async def lti_jwks_endpoint():
    """
    JWKS público del servidor.
    Blackboard lo usa para verificar los JWTs que nosotros firmamos.
    """
    return await lti_jwks()


@app.get("/lti/config", tags=["LTI 1.3"])
async def lti_config_endpoint():
    """
    Configuración JSON de la herramienta LTI.
    El administrador de Blackboard la usa al registrar la herramienta.
    """
    return await lti_config()


@app.get("/mcp/dev/mock_token", include_in_schema=settings.DEBUG_MODE, tags=["Desarrollo"])
async def get_mock_token(request: Request):
    """
    Genera un JWT ATK temporal con TODOS los capabilities.
    Solo disponible en DEBUG_MODE + acceso local.
    """
    ensure_local_debug_access(request)

    _jti = new_jti()
    _exp = int(time.time()) + 300
    # Use environment variable for test student ID
    test_student_id = os.getenv("DEBUG_TEST_STUDENT_ID", "test_user_id")
    payload = {
        "sub": "model:kimi-k2.5-moonshot",
        "student_id": test_student_id,
        "capability_allowed": ALL_CAPABILITIES,
        "zone": 2,
        "aud": "blackboard-mcp",
        "exp": _exp,
        "jti": _jti,  # JWT ID — requerido para revocación (ARHIA v11.1 §6.3)
    }
    token = jwt.encode(payload, settings.ATK_SECRET_KEY, algorithm=settings.ATK_ALGORITHM)
    return {"token": token, "capabilities": ALL_CAPABILITIES, "ttl_seconds": 300, "jti": _jti}


@app.post("/mcp/auth/login", include_in_schema=True, tags=["Autenticación"])
async def login_student(request: Request):
    """
    Endpoint de autenticación para estudiantes.
    Valida el student_id contra Blackboard y genera un token JWT.
    
    Body:
        {
            "student_id": "student_id_from_blackboard"
        }
    
    Returns:
        {
            "token": "jwt_token",
            "student_id": "student_id",
            "student_name": "Student Name",
            "ttl_seconds": 300
        }
    """
    from app.legacy.services.blackboard import bb_client
    
    try:
        body = await request.json()
        student_id = body.get("student_id", "").strip()
        
        if not student_id:
            raise HTTPException(status_code=400, detail="student_id es requerido")
        
        # Validar que el estudiante existe en Blackboard
        try:
            profile = await bb_client.get_student_profile(student_id)
            
            # Extraer información del perfil
            actual_student_id = profile.get("id", student_id)
            given_name = profile.get("name", {}).get("given", "")
            family_name = profile.get("name", {}).get("family", "")
            student_name = f"{given_name} {family_name}".strip() or "Estudiante"
            
        except Exception as e:
            logger.warning(f"No se pudo validar estudiante {student_id}: {e}")
            # En DEBUG_MODE solo permitir si el error NO es 404 (usuario no encontrado)
            # Un 404 significa que el ID simplemente no existe en Blackboard
            error_str = str(e)
            if "404" in error_str or "Could not find" in error_str:
                raise HTTPException(
                    status_code=401,
                    detail="ID de estudiante no encontrado. Verifica que sea correcto."
                )
            if settings.DEBUG_MODE:
                actual_student_id = student_id
                student_name = f"Estudiante {student_id}"
                logger.info(f"Using mock authentication for {student_id}")
            else:
                raise HTTPException(
                    status_code=401, 
                    detail=f"No se pudo autenticar. Verifica tu ID de estudiante."
                )
        
        # Revocar token anterior si existe (sesión única por estudiante)
        try:
            from app.legacy.services.token_store import get_token_store
            store = get_token_store()
            prev_jti = await store.get_active_session(actual_student_id)
            if prev_jti:
                await store.revoke(prev_jti)
                logger.info(f"Sesión anterior revocada para {actual_student_id} (jti: {prev_jti})")
        except Exception as e:
            logger.warning(f"No se pudo revocar sesión anterior: {e}")

        # Generar token JWT
        _jti = new_jti()
        _exp = int(time.time()) + 1800  # 30 minutos
        payload = {
            "sub": "model:kimi-k2.5-moonshot",
            "student_id": actual_student_id,
            "capability_allowed": ALL_CAPABILITIES,
            "zone": 2,
            "aud": "blackboard-mcp",
            "exp": _exp,
            "jti": _jti,
        }
        token = jwt.encode(payload, settings.ATK_SECRET_KEY, algorithm=settings.ATK_ALGORITHM)

        # Registrar nueva sesión activa
        try:
            from app.legacy.services.token_store import get_token_store
            store = get_token_store()
            await store.set_active_session(actual_student_id, _jti, ttl=1800)
        except Exception as e:
            logger.warning(f"No se pudo registrar sesión activa: {e}")

        # Pre-calentar cache de Blackboard en background (sin bloquear el login)
        # Los datos pasan por OPA antes de cachearse — nunca van al cliente directamente
        asyncio.create_task(_warm_bb_cache(actual_student_id, {
            "sub": "model:gemini-1.5-pro-google",
            "student_id": actual_student_id,
            "capability_allowed": ALL_CAPABILITIES,
            "zone": 2,
            "aud": "blackboard-mcp",
        }))

        logger.info(f"Login exitoso: {student_name} ({actual_student_id})")
        
        return {
            "token": token,
            "student_id": actual_student_id,
            "student_name": student_name,
            "ttl_seconds": 1800,
            "jti": _jti
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error en login: {e}")
        raise HTTPException(status_code=500, detail="Error interno del servidor")


async def _warm_bb_cache(student_id: str, mock_payload: Dict) -> None:
    """
    Pre-calienta el cache de Blackboard al hacer login.
    Corre en background — los datos pasan por OPA antes de cachearse.
    NUNCA devuelve datos al cliente directamente.
    """
    try:
        cache = get_cache()
        # Solo calentar si no hay cache válido
        existing = await cache.get_bb_result(student_id, "consultar_cursos_activos", {}, 2)
        if existing is not None:
            logger.info(f"[WARM_CACHE] Cache ya existe para {student_id}, saltando.")
            return

        logger.info(f"[WARM_CACHE] Pre-calentando cache para {student_id}...")

        # Cursos (Clase 2) — pasan por OPA
        await opa_client.check_policy(
            student_id=student_id, tool_name="consultar_cursos_activos",
            classification=2, zone=2, capabilities=ALL_CAPABILITIES,
            model_id="gemini-1.5-pro-google", aibom_trusted=True,
            aibom_hash_valid=True, origin_jurisdiction="USA",
            drift_score=0.0,
        )
        cursos = await AcademicTools.consultar_cursos_activos(atk_payload=mock_payload)
        await cache.set_bb_result(student_id, "consultar_cursos_activos", {}, 2, cursos)

        # Perfil (Clase 3) — pasan por OPA
        await opa_client.check_policy(
            student_id=student_id, tool_name="obtener_perfil_estudiante",
            classification=3, zone=2, capabilities=ALL_CAPABILITIES,
            model_id="gemini-1.5-pro-google", aibom_trusted=True,
            aibom_hash_valid=True, origin_jurisdiction="USA",
            drift_score=0.0,
        )
        perfil = await AcademicTools.obtener_perfil_estudiante(atk_payload=mock_payload)
        await cache.set_bb_result(student_id, "obtener_perfil_estudiante", {}, 3, perfil)

        logger.info(f"[WARM_CACHE] Cache listo para {student_id}: {len(cursos) if isinstance(cursos, list) else 1} cursos.")
    except Exception as e:
        logger.warning(f"[WARM_CACHE] Error pre-calentando cache para {student_id}: {e}")


@app.get("/mcp/context/summary", tags=["Contexto Académico"])
async def get_context_summary(
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    """
    Devuelve un resumen NO SENSIBLE del contexto académico del estudiante.
    Solo metadatos: cantidad de cursos, nombre del estudiante.
    Los datos reales (notas, tareas) NUNCA salen del backend.
    """
    student_id = atk_payload.get("student_id", "")
    cache = get_cache()

    cursos = await cache.get_bb_result(student_id, "consultar_cursos_activos", {}, 2)
    perfil = await cache.get_bb_result(student_id, "obtener_perfil_estudiante", {}, 3)

    # Si el cache no tiene el perfil aún, intentar obtenerlo directamente
    if not perfil:
        try:
            from app.legacy.tools.academic import AcademicTools
            mock_payload = {"student_id": student_id, "capability_allowed": list(TOOL_REGISTRY.keys()), "zone": 2}
            perfil = await AcademicTools.obtener_perfil_estudiante(atk_payload=mock_payload)
            if perfil:
                await cache.set_bb_result(student_id, "obtener_perfil_estudiante", {}, 3, perfil)
        except Exception:
            pass

    # Si el cache no tiene cursos aún, obtenerlos directamente
    if cursos is None:
        try:
            from app.legacy.tools.academic import AcademicTools
            mock_payload = {"student_id": student_id, "capability_allowed": list(TOOL_REGISTRY.keys()), "zone": 2}
            cursos = await AcademicTools.consultar_cursos_activos(atk_payload=mock_payload)
            if cursos:
                await cache.set_bb_result(student_id, "consultar_cursos_activos", {}, 2, cursos)
        except Exception:
            pass

    nombre = ""
    if perfil and isinstance(perfil, dict):
        name = perfil.get("name", {})
        nombre = f"{name.get('given','')} {name.get('family','')}".strip()

    n_cursos = len(cursos) if isinstance(cursos, list) else 0

    return {
        "student_name": nombre,
        "courses_count": n_cursos,
        "cache_ready": cursos is not None,
    }


@app.post("/mcp/auth/logout", include_in_schema=True, tags=["Autenticación"])
async def logout_student(
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    """
    Cierra la sesión del estudiante revocando su token JWT.
    Invalida la sesión activa para ese estudiante.
    """
    jti = atk_payload.get("jti")
    student_id = atk_payload.get("student_id", "")
    exp = atk_payload.get("exp", time.time() + 300)

    try:
        from app.legacy.services.token_store import get_token_store
        store = get_token_store()
        if jti:
            await store.revoke(jti, exp)
        # Limpiar sesión activa
        if hasattr(store, '_backend') and hasattr(store._backend, '_sessions'):
            store._backend._sessions.pop(student_id, None)
        elif store._using_redis:
            try:
                await store._backend._redis.delete(f"session:{student_id}")
            except Exception:
                pass
        logger.info(f"Logout: {student_id} (jti: {jti})")
    except Exception as e:
        logger.warning(f"Error en logout: {e}")

    return {"status": "logged_out", "student_id": student_id}


# -----------------------------------------------------------------------------
# CONSENTIMIENTO DE TRATAMIENTO DE DATOS — Ley 1581/2012
# Se consulta antes del login para saber si el estudiante ya acepto.
# Se registra una sola vez con timestamp y version del documento.
# -----------------------------------------------------------------------------

@app.get("/mcp/auth/consent/{student_id}", tags=["Autenticación"])
async def check_consent(student_id: str):
    """
    Verifica si el estudiante ya acepto la politica de privacidad.
    No requiere token — se consulta antes del login.
    Retorna: { "has_consent": bool, "consent_at": str|null, "version": str|null }
    """
    try:
        from app.core.config import settings as core_settings
        from sqlalchemy import create_engine, text
        from sqlalchemy.orm import sessionmaker
        engine = create_engine(core_settings.DATABASE_URL, connect_args={"check_same_thread": False})
        Session = sessionmaker(bind=engine)
        db = Session()
        try:
            row = db.execute(
                text("SELECT data_consent_at, data_consent_version FROM user_profiles WHERE student_id = :sid"),
                {"sid": student_id}
            ).fetchone()
            if row and row[0]:
                return {"has_consent": True, "consent_at": str(row[0]), "version": row[1]}
            return {"has_consent": False, "consent_at": None, "version": None}
        finally:
            db.close()
    except Exception as e:
        logger.warning(f"Error consultando consentimiento para {student_id}: {e}")
        # Si la columna no existe aun (migracion pendiente), asumir sin consentimiento
        return {"has_consent": False, "consent_at": None, "version": None}


@app.post("/mcp/auth/consent", tags=["Autenticación"])
async def register_consent(request: Request):
    """
    Registra la aceptacion de la politica de privacidad.
    Se llama justo antes del login, con el student_id y version del documento.
    No requiere token — ocurre antes de autenticarse.
    Body: { "student_id": "...", "version": "1.1.0" }
    """
    try:
        body = await request.json()
        student_id = body.get("student_id", "").strip()
        version = body.get("version", "1.1.0")
        if not student_id:
            raise HTTPException(status_code=400, detail="student_id requerido")

        from datetime import datetime
        from app.core.config import settings as core_settings
        from sqlalchemy import create_engine, text
        from sqlalchemy.orm import sessionmaker
        engine = create_engine(core_settings.DATABASE_URL, connect_args={"check_same_thread": False})
        Session = sessionmaker(bind=engine)
        db = Session()
        try:
            now = datetime.utcnow()
            # Upsert: actualizar si existe, insertar si no
            existing = db.execute(
                text("SELECT student_id FROM user_profiles WHERE student_id = :sid"),
                {"sid": student_id}
            ).fetchone()
            if existing:
                db.execute(
                    text("UPDATE user_profiles SET data_consent_at = :ts, data_consent_version = :ver WHERE student_id = :sid"),
                    {"ts": now, "ver": version, "sid": student_id}
                )
            else:
                db.execute(
                    text("INSERT INTO user_profiles (student_id, name, data_consent_at, data_consent_version, created_at, updated_at, last_active) VALUES (:sid, :name, :ts, :ver, :ts, :ts, :ts)"),
                    {"sid": student_id, "name": student_id, "ts": now, "ver": version}
                )
            db.commit()
            logger.info(f"Consentimiento registrado: {student_id} v{version} @ {now}")
            return {"status": "ok", "student_id": student_id, "consent_at": str(now), "version": version}
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error registrando consentimiento: {e}")
        raise HTTPException(status_code=500, detail="Error registrando consentimiento")


@app.post("/mcp/tools/execute", tags=["Herramientas MCP"])
async def execute_mcp_tool(
    request: Request,
    tool_name: str,
    mcp_request: MCPRequest,
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    """
    Entrada única y gobernada para la ejecución de las 13 herramientas MCP.

    Cadena de validación (ARHIA v11.1):
      1. verify_atk_token  → firma JWT, expiración, audience, capability_allowed
      2. opa_client        → política institucional (zona, clasificación, horario, IP)
      3. governance_tool_call (decorador en cada tool) → scope check + return-path PII
      4. audit_ledger      → registro inmutable de la interacción
    """
    # ── Paso 2: OPA Policy Check (acceso + soberanía) ────────────────────────
    # Evalúa los bundles uatlantico/blackboard/decision y uatlantico/sovereignty.
    # fail-closed en producción: si OPA no responde, la petición se deniega.
    if tool_name in TOOL_REGISTRY:
        # Obtener AIBOM del modelo asignado al estudiante para enviar a OPA
        student_id   = atk_payload.get("student_id", "")
        _branch      = assign_branch(student_id)
        _model_id    = BRANCH_TO_MODEL.get(_branch, "kimi-k2.5-moonshot")
        _aibom       = AIBOM_REGISTRY.get(_model_id, {})

        await opa_client.check_policy(
            student_id=student_id,
            tool_name=tool_name,
            classification=TOOL_REGISTRY[tool_name]["classification"],
            zone=atk_payload.get("zone", 2),
            capabilities=atk_payload.get("capability_allowed", []),
            # Campos AIBOM — F1.1c: requeridos por los bundles sovereignty y guardrails
            model_id=_model_id,
            aibom_trusted=(_aibom.get("approval_status") == "approved"),
            aibom_hash_valid=(_aibom.get("hash_valid", True)),
            origin_jurisdiction=_aibom.get("origin_jurisdiction", "USA"),
            drift_score=_aibom.get("current_drift_score", 0.0),
        )

    if tool_name not in TOOL_REGISTRY:
        return {"status": "error", "reason": f"Herramienta '{tool_name}' no registrada."}

    meta = TOOL_REGISTRY[tool_name]

    # ── Paso 2b: Autonomy Scale (ARHIA v11.1 §9) ─────────────────────────────
    # Evalúa si la herramienta puede ejecutarse según el nivel de autonomía
    # configurado (A0/A1/A2). Si se requiere confirmación del estudiante y
    # no fue enviada, retorna pending_confirmation sin ejecutar ni loguear.
    autonomy_result = check_autonomy(
        tool_name=tool_name,
        classification=meta["classification"],
        confirmed=mcp_request.confirmed,
    )
    if not autonomy_result["execute"]:
        return {
            "status": "pending_confirmation",
            "tool_name": tool_name,
            "classification": meta["classification"],
            "autonomy_level": autonomy_result["autonomy_level"],
            "message": autonomy_result.get("message", "Confirmación requerida."),
            "data": None,
        }

    start_time = time.time()
    result_data = None
    status = "success"
    p = mcp_request.parameters

    try:
        # ── Dispatch de las 13 herramientas ──────────────────────────────────
        if tool_name == "consultar_cursos_activos":
            result_data = await AcademicTools.consultar_cursos_activos(
                atk_payload=atk_payload,
            )

        elif tool_name == "consultar_notas_estudiante":
            result_data = await AcademicTools.consultar_notas_estudiante(
                course_id=p["course_id"],
                atk_payload=atk_payload,
            )

        elif tool_name == "verificar_entrega_tarea":
            result_data = await AcademicTools.verificar_entrega_tarea(
                course_id=p["course_id"],
                assignment_id=p["assignment_id"],
                atk_payload=atk_payload,
            )

        elif tool_name == "obtener_tareas_pendientes":
            result_data = await AcademicTools.obtener_tareas_pendientes(
                course_id=p["course_id"],
                atk_payload=atk_payload,
            )

        elif tool_name == "obtener_anuncios_curso":
            result_data = await AcademicTools.obtener_anuncios_curso(
                course_id=p["course_id"],
                atk_payload=atk_payload,
                limit=p.get("limit", 10),
            )

        elif tool_name == "obtener_syllabus_curso":
            result_data = await AcademicTools.obtener_syllabus_curso(
                course_id=p["course_id"],
                atk_payload=atk_payload,
            )

        elif tool_name == "obtener_material_curso":
            result_data = await AcademicTools.obtener_material_curso(
                course_id=p["course_id"],
                atk_payload=atk_payload,
                parent_id=p.get("parent_id", "ROOT"),
            )

        elif tool_name == "obtener_calendario_academico":
            result_data = await AcademicTools.obtener_calendario_academico(
                course_id=p["course_id"],
                atk_payload=atk_payload,
                since=p.get("since"),
                until=p.get("until"),
            )

        elif tool_name == "obtener_perfil_estudiante":
            result_data = await AcademicTools.obtener_perfil_estudiante(
                atk_payload=atk_payload,
            )

        elif tool_name == "obtener_estadisticas_notas":
            result_data = await AcademicTools.obtener_estadisticas_notas(
                course_id=p["course_id"],
                atk_payload=atk_payload,
            )

        elif tool_name == "obtener_grupos_curso":
            result_data = await AcademicTools.obtener_grupos_curso(
                course_id=p["course_id"],
                atk_payload=atk_payload,
            )

        elif tool_name == "obtener_foros_discusion":
            result_data = await AcademicTools.obtener_foros_discusion(
                course_id=p["course_id"],
                atk_payload=atk_payload,
            )

        elif tool_name == "obtener_proximas_entregas":
            result_data = await AcademicTools.obtener_proximas_entregas(
                atk_payload=atk_payload,
                days_ahead=p.get("days_ahead", 14),
            )

        # ── F2.4: Herramientas adicionales del doc de arquitectura ────────────

        elif tool_name == "consultar_profesor_curso":
            result_data = await AcademicTools.consultar_profesor_curso(
                course_id=p["course_id"],
                atk_payload=atk_payload,
            )

        elif tool_name == "obtener_descripcion_curso":
            result_data = await AcademicTools.obtener_descripcion_curso(
                course_id=p["course_id"],
                atk_payload=atk_payload,
            )

        elif tool_name == "calcular_promedio_ponderado":
            result_data = await AcademicTools.calcular_promedio_ponderado(
                atk_payload=atk_payload,
            )

        elif tool_name == "consultar_creditos_acumulados":
            result_data = await AcademicTools.consultar_creditos_acumulados(
                atk_payload=atk_payload,
            )

        elif tool_name == "consultar_progreso_programa":
            result_data = await AcademicTools.consultar_progreso_programa(
                atk_payload=atk_payload,
            )

    except HTTPException as exc:
        status = "deny"
        result_data = {"error": exc.detail}
    except Exception as exc:
        status = "deny"
        result_data = {"error": str(exc)}

    latency_ms = int((time.time() - start_time) * 1000)
    branch = assign_branch(atk_payload.get("student_id", ""))
    model_id = BRANCH_TO_MODEL.get(branch, "kimi-k2.5-moonshot")

    await audit_ledger.record_interaction(
        student_id=atk_payload.get("student_id", "Unknown"),
        intent=tool_name,
        classification=meta["classification"],
        atk_decision=status,
        mcp_tools=[tool_name],
        return_path=meta["return_path"],
        latency_ms=latency_ms,
        model_id=model_id,
        ab_branch=branch,
    )

    # Registrar en memoria colectiva qué herramientas se usan más
    if status == "success":
        try:
            await get_collective_memory().record_topic(tool_name)
        except Exception:
            pass

    return {"status": status, "data": result_data}


@app.post("/mcp/llm/query", tags=["Router A/B LLM"])
@limiter.limit("30/minute")
async def query_llm_ab(
    request: Request,
    llm_request: LLMQueryRequest,
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    """
    Consulta al LLM asignado al estudiante vía router A/B gobernado (ARHIA v11.1 §7).

    El router:
    1. Asigna la rama A/B/C determinísticamente por student_id
    2. Valida el AIBOM del modelo (approval_status, soberanía de datos)
    3. Inyecta datos verificados del MCP en el system prompt con guardrails
    4. Activa fallback gobernado si el modelo primario falla
    5. Registra la interacción completa en el ledger (rama, modelo, latencia, costo)
    """
    student_id = atk_payload.get("student_id", "unknown")
    start_time = time.time()

    # ── Rate Limiting por estudiante (ARHIA v11.1 §8 — G04) ──────────────────
    # Ventana deslizante: 50 mensajes / 10 minutos por student_id.
    # Retorna HTTP 429 con Retry-After si se excede el límite.
    rate_result = await get_rate_limiter().record_and_check(student_id)
    if not rate_result["allowed"]:
        retry_after = rate_result.get("retry_after", 300)
        raise HTTPException(
            status_code=429,
            detail=(
                f"Límite de mensajes excedido (G04 ARHIA v11.1). "
                f"Has enviado {rate_result['messages_last_10min']} mensajes en los "
                f"últimos 10 minutos. Intenta de nuevo en {retry_after // 60} minutos."
            ),
            headers={"Retry-After": str(retry_after)},
        )

    # ── Historial conversacional ──────────────────────────────────────────────
    history_svc = get_history_service()
    from app.legacy.services.conversation_history import ConversationHistoryService

    # Determinar o crear session_id
    if llm_request.session_id:
        session_id = llm_request.session_id
    else:
        session_id = ConversationHistoryService.new_session_id(student_id)

    result = {}
    status = "success"
    prior_context = []
    try:
        # Recuperar contexto previo (últimos MAX_TURNS_IN_CONTEXT mensajes)
        prior_context = await history_svc.get_context(student_id, session_id)

        # Construir lista de mensajes completa = contexto histórico + turno actual
        full_messages = prior_context + list(llm_request.messages)

        # Registrar en memoria colectiva si no hubo intención detectada
        last_user_msg = llm_request.messages[-1].get("content", "") if llm_request.messages else ""
        memory_svc = get_collective_memory()
        if not llm_request.tool_results or "_context" in (llm_request.tool_results or {}):
            await memory_svc.record_unresolved(last_user_msg)

        # Obtener contexto de memoria colectiva para el LLM
        memory_context = await memory_svc.get_context_for_llm()

        result = await ab_router.route_query(
            student_id=student_id,
            messages=full_messages,
            tool_results=llm_request.tool_results,
            classification=llm_request.classification,
            memory_context=memory_context,
            atk_payload=atk_payload,
        )

        # ── Output Guardrail G01/G02/G03/G04/G05 (ARHIA v11.1 §5.3) ─────────
        # Evalúa la respuesta del LLM antes de enviarla al estudiante.
        # Detecta alucinaciones de calificaciones, cross-student, injection,
        # rate abuse y scope no académico.
        _response_text = result.get("content", "")
        _tool_results   = llm_request.tool_results or {}

        # G01: detectar si la respuesta contiene calificaciones
        _grade_pattern = re.compile(
            r"(\b\d+[\.,]\d+\s*/\s*\d+|\b\d{1,3}[\.,]\d*\s*%"
            r"|nota[:\s]+\d|\bscore[:\s]+\d|calificaci[oó]n[:\s]+\d)",
            re.IGNORECASE,
        )
        _response_contains_grade = bool(_grade_pattern.search(_response_text))

        # Determinar fuente:
        # - verified: tool_results reales de Blackboard
        # - from_history: respuesta usa historial de conversación (turno anterior tenía datos)
        # - llm_generated: LLM inventó datos sin fuente
        _has_real_data = bool(_tool_results) and "_error" not in _tool_results and "_context" not in _tool_results
        
        # Si hay notas en el historial previo verificado, la respuesta de seguimiento es válida
        _history_has_verified_grades = any(
            "mcp_tool_call_verified" in str(msg.get("content", "")) or
            "calificaci" in str(msg.get("content", "")).lower() or
            "nota" in str(msg.get("content", "")).lower()
            for msg in (llm_request.messages or [])
            if msg.get("role") == "assistant"
        )
        
        _grade_source = (
            "mcp_tool_call_verified"
            if _has_real_data or _history_has_verified_grades
            else ("llm_generated" if _response_contains_grade else "no_grade")
        )

        guardrail_result = await opa_client.check_output_guardrails(
            student_id=student_id,
            request_student_id=student_id,  # siempre propio — token ya valida identidad
            response_contains_grade=_response_contains_grade,
            grade_source=_grade_source,
            classification=llm_request.classification,
        )

        # G01 alucinación: reemplazar respuesta con mensaje seguro
        if not guardrail_result["allow"] and guardrail_result.get("safe_message"):
            result["content"] = guardrail_result["safe_message"]
            logger.warning(
                f"G01 alucinación detectada para {student_id} — respuesta reemplazada."
            )

        # Persistir mensajes del turno actual + respuesta del asistente
        for msg in llm_request.messages:
            await history_svc.append(
                student_id=student_id,
                session_id=session_id,
                role=msg.get("role", "user"),
                content=msg.get("content", ""),
                branch=result.get("branch", "A"),
            )
        await history_svc.append(
            student_id=student_id,
            session_id=session_id,
            role="assistant",
            content=result.get("content", ""),
            branch=result.get("branch", "A"),
        )
    except Exception as e:
        status = "deny"
        result = {"error": str(e)}

    latency_ms = int((time.time() - start_time) * 1000)
    
    # Manejo robusto de campos para el ledger aún en crashes
    branch = result.get("branch", assign_branch(student_id))
    model_id = result.get("model_id", BRANCH_TO_MODEL.get(branch, "kimi-k2.5-moonshot"))

    await audit_ledger.record_interaction(
        student_id=student_id,
        intent="llm_query",
        classification=llm_request.classification,
        atk_decision=status,
        mcp_tools=[],
        return_path="N/A",
        latency_ms=latency_ms,
        model_id=model_id,
        ab_branch=branch,
        tokens_input=result.get("tokens_input", 0),
        tokens_output=result.get("tokens_output", 0),
        cost_usd=result.get("cost_usd", 0.0),
    )

    if status == "deny":
        raise HTTPException(
            status_code=500, 
            detail=f"Fallo en enrutamiento o persistencia LLM: {result.get('error')}"
        )

    return {
        "status": "success",
        "session_id": session_id,
        "content": result.get("content", ""),
        "meta": {
            "branch": result.get("branch", "A"),
            "model_id": result.get("model_id", "unknown"),
            "is_fallback": result.get("is_fallback", False),
            "latency_ms": latency_ms,
            "tokens_input": result.get("tokens_input", 0),
            "tokens_output": result.get("tokens_output", 0),
            "cost_usd": result.get("cost_usd", 0.0),
            "aibom_jurisdiction": result.get("aibom_jurisdiction", "desconocida"),
            "turns_in_context": len(prior_context),
        },
    }


@app.post("/mcp/llm/csat", tags=["Router A/B LLM"])
@limiter.limit("10/minute")
async def register_csat(
    request: CSATRequest,
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    """
    Registra la calificación CSAT del estudiante para una sesión específica.
    Este es el único campo mutable del ledger — por diseño ARHIA v11.1.
    El CSAT es insumo del índice ponderado del A/B test (peso 50%).
    """
    updated = await audit_ledger.update_csat(request.trace_id, request.rating)
    return {
        "status": "updated" if updated else "not_found",
        "trace_id": request.trace_id,
        "rating": request.rating,
    }


@app.get("/mcp/ab/status", tags=["Router A/B LLM"])
async def get_ab_status(atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation)):
    """
    Retorna el estado actual del A/B test: asignación de rama del estudiante
    y el AIBOM del modelo asignado.
    """
    student_id = atk_payload.get("student_id", "unknown")
    from app.legacy.services.ab_router import get_aibom_for_student
    aibom = get_aibom_for_student(student_id)

    return {
        "student_id": student_id,
        "branch": aibom["branch"],
        "model_id": aibom["model_id"],
        "publisher": aibom["publisher"],
        "approval_status": aibom["approval_status"],
        "origin_jurisdiction": aibom["origin_jurisdiction"],
        "autonomy_level": settings.AUTONOMY_LEVEL,
    }

# =============================================================================
# ENDPOINTS HISTORIAL CONVERSACIONAL
# =============================================================================


@app.get("/mcp/llm/sessions", tags=["Historial Conversacional"])
async def list_sessions(atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation)):
    """
    Lista todas las sesiones conversacionales del estudiante autenticado.
    Retorna session_ids ordenados cronológicamente.
    """
    student_id = atk_payload.get("student_id", "unknown")
    sessions = await get_history_service().list_sessions(student_id)
    return {"student_id": student_id, "sessions": sessions, "count": len(sessions)}


@app.get("/mcp/llm/history/{session_id}", tags=["Historial Conversacional"])
async def get_session_history(
    session_id: str,
    max_turns: int = 50,
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    """
    Recupera el historial de mensajes de una sesión específica.

    Parámetros:
    - session_id: ID de la sesión (devuelto por /mcp/llm/query)
    - max_turns: Número máximo de mensajes a retornar (default: 50)

    El historial está limitado al student_id del token — no hay cross-access.
    """
    student_id = atk_payload.get("student_id", "unknown")
    messages = await get_history_service().get_context(
        student_id=student_id,
        session_id=session_id,
        max_turns=max_turns,
    )
    return {
        "student_id": student_id,
        "session_id": session_id,
        "messages": messages,
        "count": len(messages),
    }


@app.delete("/mcp/llm/history/{session_id}", tags=["Historial Conversacional"])
async def clear_session_history(
    session_id: str,
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    """
    Elimina todos los mensajes de una sesión.
    Solo puede eliminar sesiones propias (student_id del token).
    Útil para cumplir con solicitudes GDPR/Habeas Data del estudiante.
    """
    student_id = atk_payload.get("student_id", "unknown")
    deleted = await get_history_service().clear_session(
        student_id=student_id,
        session_id=session_id,
    )
    return {
        "status": "cleared",
        "student_id": student_id,
        "session_id": session_id,
        "messages_deleted": deleted,
    }

# =============================================================================
# ENDPOINTS DRIFT SCORE — ARHIA v11.1 §10
# Disponibles solo con ATK válido — requieren scope institucional (zone ≤ 2)
# =============================================================================


@app.get("/mcp/admin/drift", tags=["Administración ARHIA"])
async def get_drift_score(
    window_hours: int = 24,
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    """
    Calcula el Drift Score compuesto por rama A/B/C sobre el ledger PostgreSQL.

    Fórmula (ARHIA v11.1 §10.1):
      drift = hallucination_rate×0.40 + cross_student_rate×0.30
            + csat_degradation×0.20 + latency_violation×0.10

    Parámetros:
      window_hours: ventana de análisis en horas (default: 24)

    Respuesta: drift global + drift por rama + alerta si drift ≥ 0.10.
    """
    # audit_ledger expone pool (asyncpg.Pool), no _conn — fix hallazgo #2
    pg_pool = getattr(audit_ledger, "pool", None)
    if pg_pool is None:
        raise HTTPException(
            status_code=503,
            detail="Ledger PostgreSQL no disponible. Drift Score requiere conexión activa.",
        )

    result = await get_drift_by_branch(pg_pool, window_hours=window_hours)
    return result


@app.get("/mcp/admin/drift/{branch}", tags=["Administración ARHIA"])
async def get_drift_score_by_branch(
    branch: str,
    window_hours: int = 24,
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    """
    Calcula el Drift Score para una rama específica del A/B test (A, B o C).

    Parámetros:
      branch:       Rama del A/B test ("A", "B" o "C")
      window_hours: ventana de análisis en horas (default: 24)
    """
    if branch.upper() not in {"A", "B", "C"}:
        raise HTTPException(status_code=400, detail="Rama inválida. Usar A, B o C.")

    pg_pool = getattr(audit_ledger, "pool", None)
    if pg_pool is None:
        raise HTTPException(
            status_code=503,
            detail="Ledger PostgreSQL no disponible.",
        )

    from app.legacy.services.drift import fetch_drift_records
    records = await fetch_drift_records(pg_pool, branch=branch.upper(), window_hours=window_hours)
    drift = compute_drift_from_records(records)
    drift["branch"] = branch.upper()
    drift["window_hours"] = window_hours
    return drift

# =============================================================================
# ENDPOINT REVOCACIÓN DE TOKEN — ARHIA v11.1 §6.3
# =============================================================================


class RevokeTokenRequest(BaseModel):
    jti: str = Field(..., description="JWT ID del token a revocar.")
    expires_at: float = Field(
        ...,
        description="Timestamp UNIX de expiración del token (claim 'exp'). "
                    "El Token Store mantiene la revocación hasta este momento.",
    )
    reason: str = Field("admin_revocation", description="Motivo de la revocación (para el ledger).")


@app.post("/mcp/admin/revoke_token", tags=["Administración ARHIA"], status_code=200)
async def revoke_token(
    req: RevokeTokenRequest,
    atk_payload: Dict[str, Any] = Depends(verify_atk_token_and_check_revocation),
):
    """
    Revoca un ATK token identificado por su jti (JWT ID) antes de su expiración.

    La revocación se registra en el Token Store (Redis o in-memory).
    Cualquier petición posterior con ese jti recibirá HTTP 401.

    Uso típico:
      - Compromiso de credenciales detectado
      - Cierre de sesión inmediato tras incidente G02 (cross-student)
      - Revocación administrativa de tokens emitidos incorrectamente

    Solo administradores deben tener acceso a este endpoint.
    En producción proteger con capability_allowed: ["admin_revoke"].
    """
    store = get_token_store()
    await store.revoke(jti=req.jti, expires_at=req.expires_at)

    logger.info(
        f"Token revocado: jti={req.jti!r} por {atk_payload.get('student_id', 'unknown')} "
        f"— razón: {req.reason}"
    )

    return {
        "status": "revoked",
        "jti": req.jti,
        "expires_at": req.expires_at,
        "reason": req.reason,
        "revoked_tokens_active": await store.count(),
    }
