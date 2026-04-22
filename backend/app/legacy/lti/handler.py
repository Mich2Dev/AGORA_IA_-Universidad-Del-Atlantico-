"""
LTI 1.3 Handler — ARHIA-GOV MCP Blackboard
Implementa el flujo completo de autenticación OpenID Connect (OIDC) para LTI 1.3.

Flujo:
  1. Blackboard → GET/POST /lti/login    (OIDC initiation)
  2. Servidor → Redirect a Blackboard OIDC Auth URL con state + nonce
  3. Blackboard → POST /lti/launch       (id_token JWT firmado por Blackboard)
  4. Servidor → valida JWT, extrae student_id/course_id, genera ATK, devuelve widget HTML
  5. GET /lti/jwks                        (nuestra clave pública para Blackboard)
  6. GET /lti/config                      (XML/JSON de configuración para el admin LMS)

Referencia:
  IMS Global LTI 1.3 Core Specification
  https://www.imsglobal.org/spec/lti/v1p3
  Blackboard LTI Advantage Docs:
  https://docs.anthology.com/docs/developer/lti/getting-started
"""

import json
import logging
import secrets
import time
from typing import Any, Dict
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.legacy.config import settings

logger = logging.getLogger("ARHIA.LTI")

# =============================================================================
# Estado en memoria para el flujo OIDC (state → nonce, TTL 5 min)
# En producción: reemplazar por Redis con TTL automático.
# =============================================================================
_state_store: Dict[str, Dict] = {}
_STATE_TTL_SECONDS = 300

# Claims LTI 1.3 estándar (IMS Global URNs)
_CLAIM_CONTEXT   = "https://purl.imsglobal.org/spec/lti/claim/context"
_CLAIM_ROLES     = "https://purl.imsglobal.org/spec/lti/claim/roles"
_CLAIM_CUSTOM    = "https://purl.imsglobal.org/spec/lti/claim/custom"
_CLAIM_RESOURCE  = "https://purl.imsglobal.org/spec/lti/claim/resource_link"
_CLAIM_MSG_TYPE  = "https://purl.imsglobal.org/spec/lti/claim/message_type"
_CLAIM_LTI_VER   = "https://purl.imsglobal.org/spec/lti/claim/version"
_CLAIM_DEPLOY_ID = "https://purl.imsglobal.org/spec/lti/claim/deployment_id"

_ROLE_STUDENT    = "http://purl.imsglobal.org/vocab/lis/v2/membership#Learner"
_ROLE_INSTRUCTOR = "http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor"

# Capabilities que se conceden a cualquier estudiante que lance via LTI
from app.legacy.routers._models import ALL_CAPABILITIES


# =============================================================================
# ENDPOINT 1 — OIDC Login Initiation
# Blackboard llama a esto al hacer clic en la herramienta
# =============================================================================

async def lti_login(request: Request):
    """
    OIDC Login Initiation (LTI 1.3 §5.1.1).
    Acepta GET y POST. Genera state + nonce, los almacena y redirige
    al endpoint OIDC de Blackboard.
    """
    if request.method == "POST":
        params = await request.form()
    else:
        params = request.query_params

    iss              = params.get("iss", "")
    login_hint       = params.get("login_hint", "")
    target_link_uri  = params.get("target_link_uri", f"{settings.LTI_TOOL_BASE_URL}/lti/launch")
    lti_message_hint = params.get("lti_message_hint", "")

    if not iss or not login_hint:
        raise HTTPException(status_code=400, detail="LTI login: faltan parámetros iss/login_hint.")

    # Limpiar estados vencidos
    _purge_expired_states()

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    _state_store[state] = {
        "nonce": nonce,
        "iss": iss,
        "created": time.time(),
    }

    auth_params: Dict[str, str] = {
        "scope":         "openid",
        "response_type": "id_token",
        "client_id":     settings.LTI_CLIENT_ID,
        "redirect_uri":  target_link_uri,
        "login_hint":    login_hint,
        "state":         state,
        "nonce":         nonce,
        "response_mode": "form_post",
        "prompt":        "none",
    }
    if lti_message_hint:
        auth_params["lti_message_hint"] = lti_message_hint

    redirect_url = f"{settings.LTI_PLATFORM_OIDC_AUTH_URL}?{urlencode(auth_params)}"
    logger.info(f"LTI login initiation: iss={iss}, state={state[:8]}…")
    return RedirectResponse(redirect_url, status_code=302)


# =============================================================================
# ENDPOINT 2 — LTI Launch (POST con id_token)
# Blackboard devuelve el JWT firmado aquí después del OIDC
# =============================================================================

async def lti_launch(request: Request):
    """
    LTI 1.3 Resource Link Launch (LTI 1.3 §5.1.2).
    Valida el id_token JWT de Blackboard, extrae la identidad del estudiante,
    genera un ATK token y devuelve el widget HTML del asistente.
    """
    form    = await request.form()
    id_token = form.get("id_token", "")
    state    = form.get("state", "")

    if not id_token or not state:
        raise HTTPException(status_code=400, detail="LTI launch: faltan id_token o state.")

    # 1. Validar state y nonce
    stored = _state_store.pop(state, None)
    if not stored:
        raise HTTPException(status_code=403, detail="LTI launch: state inválido o expirado.")
    if time.time() - stored["created"] > _STATE_TTL_SECONDS:
        raise HTTPException(status_code=403, detail="LTI launch: state expirado.")

    # 2. Obtener la clave pública de Blackboard desde JWKS y validar JWT
    try:
        lti_payload = await _validate_lti_jwt(id_token, stored["nonce"])
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(f"LTI JWT validation failed: {exc}")
        raise HTTPException(status_code=403, detail=f"LTI JWT inválido: {exc}")

    # 3. Extraer identidad del estudiante
    identity = _extract_identity(lti_payload)
    logger.info(
        f"LTI launch: student={identity['student_id']}, "
        f"course={identity['course_id']}, role={identity['role']}"
    )

    # 4. Generar ATK token para este estudiante (TTL 1 hora)
    atk_token = _generate_atk(identity)

    # 5. Devolver el widget HTML con el ATK embebido
    html = _render_widget_html(atk_token, identity)
    return HTMLResponse(content=html, status_code=200)


# =============================================================================
# ENDPOINT 3 — JWKS público (nuestra clave pública para Blackboard)
# =============================================================================

async def lti_jwks():
    """
    Publica la clave pública RSA del servidor en formato JWKS.
    Blackboard la usa para verificar JWTs que nosotros firmemos
    (Deep Linking, Assignment & Grade Services, etc.).
    Si no hay clave configurada devuelve un JWKS vacío (configuración mínima).
    """
    if not settings.LTI_PRIVATE_KEY_PEM:
        logger.warning("LTI_PRIVATE_KEY_PEM no configurada. JWKS vacío.")
        return JSONResponse({"keys": []})

    try:
        from jwt.algorithms import RSAAlgorithm
        import json as _json

        public_jwk = _json.loads(
            RSAAlgorithm.to_jwk(
                RSAAlgorithm(RSAAlgorithm.SHA256).prepare_key(
                    settings.LTI_PRIVATE_KEY_PEM
                ).public_key()
            )
        )
        public_jwk.update({"kid": settings.LTI_KEY_ID, "use": "sig", "alg": "RS256"})
        return JSONResponse({"keys": [public_jwk]})
    except Exception as exc:
        logger.error(f"Error generando JWKS: {exc}")
        return JSONResponse({"keys": []})


# =============================================================================
# ENDPOINT 4 — Configuración de la herramienta (para el admin de Blackboard)
# =============================================================================

async def lti_config():
    """
    Devuelve la configuración JSON de la herramienta LTI 1.3.
    El administrador de Blackboard la usa al registrar la herramienta en
    Admin > LTI Tool Providers > Register LTI 1.3/Advantage Tool.
    """
    base = settings.LTI_TOOL_BASE_URL
    config = {
        "title": "ARHIA Asistente Académico",
        "description": "Asistente Cognitivo Multiagente con acceso real a Blackboard Learn.",
        "oidc_initiation_url": f"{base}/lti/login",
        "target_link_uri": f"{base}/lti/launch",
        "public_jwk_url": f"{base}/lti/jwks",
        "scopes": [
            "https://purl.imsglobal.org/spec/lti-ags/scope/lineitem",
            "https://purl.imsglobal.org/spec/lti-ags/scope/result.readonly",
            "https://purl.imsglobal.org/spec/lti-nrps/scope/contextmembership.readonly",
        ],
        "extensions": [
            {
                "platform": "blackboard.com",
                "settings": {
                    "platform": "blackboard.com",
                    "placements": [
                        {
                            "text": "ARHIA Asistente",
                            "placement": "course_navigation",
                            "message_type": "LtiResourceLinkRequest",
                            "target_link_uri": f"{base}/lti/launch",
                        }
                    ],
                },
            }
        ],
        "custom_fields": {
            "bb_user_id":    "$User.id",
            "bb_course_id":  "$CourseOffering.sourcedId",
            "student_code":  "$Person.sourcedId",
        },
    }
    return JSONResponse(config)


# =============================================================================
# HELPERS INTERNOS
# =============================================================================

async def _validate_lti_jwt(id_token: str, expected_nonce: str) -> Dict[str, Any]:
    """
    Descarga el JWKS de Blackboard, selecciona la clave correcta por `kid`
    y valida la firma + claims del id_token.
    """
    # Obtener header sin validar para extraer kid
    unverified_header = jwt.get_unverified_header(id_token)
    kid = unverified_header.get("kid")

    # Descargar JWKS de Blackboard
    async with httpx.AsyncClient(timeout=10.0, verify=True) as client:
        resp = await client.get(settings.LTI_PLATFORM_JWKS_URL)
    if resp.status_code != 200:
        raise HTTPException(503, f"No se pudo obtener JWKS de Blackboard: {resp.status_code}")

    jwks = resp.json()
    signing_key = _find_jwk(jwks, kid)
    if not signing_key:
        raise HTTPException(403, f"kid={kid} no encontrado en JWKS de Blackboard.")

    # Validar JWT
    payload = jwt.decode(
        id_token,
        signing_key,
        algorithms=["RS256"],
        audience=settings.LTI_CLIENT_ID,
        issuer=settings.LTI_PLATFORM_ISSUER,
        options={"verify_exp": True},
    )

    # Validar nonce
    if payload.get("nonce") != expected_nonce:
        raise HTTPException(403, "Nonce mismatch: posible replay attack.")

    # Validar version LTI
    if payload.get(_CLAIM_LTI_VER) != "1.3.0":
        raise HTTPException(400, f"LTI version no soportada: {payload.get(_CLAIM_LTI_VER)}")

    # Validar deployment_id
    if payload.get(_CLAIM_DEPLOY_ID) != settings.LTI_DEPLOYMENT_ID:
        logger.warning(
            f"deployment_id mismatch: esperado={settings.LTI_DEPLOYMENT_ID}, "
            f"recibido={payload.get(_CLAIM_DEPLOY_ID)}"
        )

    return payload


def _find_jwk(jwks: Dict, kid: str) -> Any:
    """
    Encuentra y convierte la clave JWK correcta a formato que PyJWT entiende.
    """
    from jwt.algorithms import RSAAlgorithm

    keys = jwks.get("keys", [])
    for key_data in keys:
        if key_data.get("kid") == kid or not kid:
            try:
                return RSAAlgorithm.from_jwk(json.dumps(key_data))
            except Exception as exc:
                logger.error(f"Error convirtiendo JWK: {exc}")
                continue
    return None


def _extract_identity(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extrae la identidad del estudiante y el contexto del curso
    desde los claims estándar LTI 1.3.
    """
    context  = payload.get(_CLAIM_CONTEXT, {})
    custom   = payload.get(_CLAIM_CUSTOM, {})
    roles    = payload.get(_CLAIM_ROLES, [])
    resource = payload.get(_CLAIM_RESOURCE, {})

    # student_id: preferimos el campo custom configurado en Blackboard,
    # si no, usamos el `sub` del JWT (UUID de Blackboard).
    bb_user_uuid = payload.get("sub", "")
    student_id   = custom.get("student_id") or custom.get("bb_user_id") or f"bb_{bb_user_uuid[:12]}"
    student_code = custom.get("student_code", student_id)

    # Rol: Instructor o Estudiante
    role = "instructor" if _ROLE_INSTRUCTOR in roles else "student"

    return {
        "student_id":   student_id,
        "student_code": student_code,
        "bb_user_uuid": bb_user_uuid,
        "name":         payload.get("name", "Estudiante"),
        "given_name":   payload.get("given_name", ""),
        "email":        payload.get("email", ""),
        "course_id":    context.get("id", ""),
        "course_name":  context.get("title", "Curso"),
        "resource_id":  resource.get("id", ""),
        "role":         role,
    }


def _generate_atk(identity: Dict[str, Any]) -> str:
    """
    Genera el ATK JWT para el estudiante lanzado vía LTI.
    TTL: 1 hora (renovable si el widget implementa refresh).
    """
    # Los instructores reciben capabilities reducidas (sin datos PII de otros)
    capabilities = ALL_CAPABILITIES if identity["role"] == "student" else [
        "consultar_cursos_activos",
        "obtener_anuncios_curso",
        "obtener_syllabus_curso",
        "obtener_material_curso",
        "obtener_calendario_academico",
        "obtener_foros_discusion",
    ]

    atk_payload = {
        "sub":                f"model:kimi-k2.5-moonshot",
        "student_id":         identity["student_id"],
        "bb_user_uuid":       identity["bb_user_uuid"],
        "name":               identity["name"],
        "email":              identity["email"],
        "current_course_id":  identity["course_id"],
        "role":               identity["role"],
        "capability_allowed": capabilities,
        "zone":               2,
        "aud":                "blackboard-mcp",
        "iat":                int(time.time()),
        "exp":                int(time.time()) + 3600,
    }
    return jwt.encode(atk_payload, settings.ATK_SECRET_KEY, algorithm=settings.ATK_ALGORITHM)


def _purge_expired_states():
    """Limpia estados OIDC vencidos del store en memoria."""
    now = time.time()
    expired = [s for s, v in _state_store.items() if now - v["created"] > _STATE_TTL_SECONDS]
    for s in expired:
        _state_store.pop(s, None)


def _render_widget_html(atk_token: str, identity: Dict[str, Any]) -> str:
    """
    Genera el HTML del widget de chat. El template vive en lti_widget/index.html.
    Si no se encuentra, devuelve una página de error amigable.
    """
    import os

    widget_path = os.path.join(
        os.path.dirname(__file__), "..", "..", "..", "lti_widget", "index.html"
    )
    widget_path = os.path.abspath(widget_path)

    if not os.path.exists(widget_path):
        # Fallback mínimo mientras no existe el widget
        return _minimal_widget_html(atk_token, identity)

    with open(widget_path, encoding="utf-8") as f:
        html = f.read()

    # Inyectar datos de sesión en el HTML
    session_data = json.dumps({
        "atk_token":   atk_token,
        "student_id":  identity["student_id"],
        "name":        identity["name"],
        "course_id":   identity["course_id"],
        "course_name": identity["course_name"],
        "role":        identity["role"],
        "mcp_base":    settings.LTI_TOOL_BASE_URL,
    })
    return html.replace("__ARHIA_SESSION__", session_data)


def _minimal_widget_html(atk_token: str, identity: Dict[str, Any]) -> str:
    """Widget mínimo de fallback cuando no se encuentra lti_widget/index.html."""
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <title>ARHIA — Asistente Académico</title>
  <style>body{{font-family:sans-serif;padding:20px;color:#333}}</style>
</head>
<body>
  <h2>ARHIA inicializado correctamente</h2>
  <p>Bienvenido/a, <strong>{identity['name']}</strong></p>
  <p>Curso: <strong>{identity['course_name']}</strong></p>
  <p><em>Widget de chat no encontrado. Coloca lti_widget/index.html en la raíz del proyecto.</em></p>
  <script>
    window.__ARHIA_SESSION__ = {json.dumps({"atk_token": atk_token, "student_id": identity["student_id"]})};
  </script>
</body>
</html>"""
