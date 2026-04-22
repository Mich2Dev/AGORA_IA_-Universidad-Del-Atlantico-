"""
Endpoints de autenticacion MCP — ARHIA v11.1
NOTA: Este router es el que usa el frontend y las herramientas MCP.
      /api/v1/auth/ es un sistema paralelo para chats/perfiles — coexisten intencionalmente.
  POST /mcp/auth/login
  POST /mcp/auth/logout
  GET  /mcp/auth/consent/{student_id}
  POST /mcp/auth/consent
  GET  /mcp/dev/mock_token  (solo DEBUG_MODE + localhost)
"""
import logging
import os
import time
import asyncio

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request

from app.legacy.config import settings
from app.legacy.core.security import verify_atk_token_and_check_revocation
from app.legacy.services.token_store import get_token_store, new_jti
from app.legacy.routers._models import ALL_CAPABILITIES, LOCAL_DEV_HOSTS

logger = logging.getLogger("ARHIA.auth")

router = APIRouter(tags=["Autenticacion"])


def _ensure_local_debug_access(request: Request) -> None:
    if not settings.DEBUG_MODE:
        raise HTTPException(status_code=404, detail="Not Found")
    client_host = request.client.host if request.client else None
    is_local = (
        client_host in LOCAL_DEV_HOSTS
        or (client_host and client_host.startswith("172."))
        or (client_host and client_host.startswith("192.168."))
    )
    if not is_local:
        raise HTTPException(status_code=403, detail="Dev token endpoint is restricted to local debug access.")


@router.get("/mcp/dev/mock_token", include_in_schema=settings.DEBUG_MODE)
async def get_mock_token(request: Request):
    """Token JWT de prueba — solo DEBUG_MODE + acceso local."""
    _ensure_local_debug_access(request)
    _jti = new_jti()
    _exp = int(time.time()) + 300
    test_student_id = os.getenv("DEBUG_TEST_STUDENT_ID", "test_user_id")
    payload = {
        "sub": "model:kimi-k2.5-moonshot",
        "student_id": test_student_id,
        "capability_allowed": ALL_CAPABILITIES,
        "zone": 2,
        "aud": "blackboard-mcp",
        "exp": _exp,
        "jti": _jti,
    }
    token = jwt.encode(payload, settings.ATK_SECRET_KEY, algorithm=settings.ATK_ALGORITHM)
    return {"token": token, "capabilities": ALL_CAPABILITIES, "ttl_seconds": 300, "jti": _jti}


@router.post("/mcp/auth/login")
async def login_student(request: Request):
    """Autentica al estudiante contra Blackboard y genera un JWT ATK."""
    from app.legacy.services.blackboard import bb_client

    try:
        body = await request.json()
        student_id = body.get("student_id", "").strip()
        if not student_id:
            raise HTTPException(status_code=400, detail="student_id es requerido")

        try:
            profile = await bb_client.get_student_profile(student_id)
            actual_student_id = profile.get("id", student_id)
            given_name = profile.get("name", {}).get("given", "")
            family_name = profile.get("name", {}).get("family", "")
            student_name = f"{given_name} {family_name}".strip() or "Estudiante"
        except Exception as e:
            error_str = str(e)
            if "404" in error_str or "Could not find" in error_str:
                raise HTTPException(status_code=401, detail="ID de estudiante no encontrado. Verifica que sea correcto.")
            if settings.DEBUG_MODE:
                actual_student_id = student_id
                student_name = f"Estudiante {student_id}"
                logger.info(f"Mock auth para {student_id}")
            else:
                raise HTTPException(status_code=401, detail="No se pudo autenticar. Verifica tu ID de estudiante.")

        # Revocar sesion anterior (sesion unica por estudiante)
        try:
            store = get_token_store()
            prev_jti = await store.get_active_session(actual_student_id)
            if prev_jti:
                await store.revoke(prev_jti)
        except Exception as e:
            logger.warning(f"No se pudo revocar sesion anterior: {e}")

        _jti = new_jti()
        _exp = int(time.time()) + 1800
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

        try:
            store = get_token_store()
            await store.set_active_session(actual_student_id, _jti, ttl=1800)
        except Exception as e:
            logger.warning(f"No se pudo registrar sesion activa: {e}")

        # Pre-calentar cache en background
        asyncio.create_task(_warm_bb_cache(actual_student_id, {
            "sub": "model:gemini-1.5-pro-google",
            "student_id": actual_student_id,
            "capability_allowed": ALL_CAPABILITIES,
            "zone": 2,
            "aud": "blackboard-mcp",
        }))

        logger.info(f"Login exitoso: {student_name} ({actual_student_id})")
        return {"token": token, "student_id": actual_student_id, "student_name": student_name, "ttl_seconds": 1800, "jti": _jti}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error en login: {e}")
        raise HTTPException(status_code=500, detail="Error interno del servidor")


async def _warm_bb_cache(student_id: str, mock_payload: dict) -> None:
    """Pre-calienta el cache de Blackboard al hacer login."""
    from app.legacy.services.cache import get_cache
    from app.legacy.services.opa_client import opa_client
    from app.legacy.tools.academic import AcademicTools

    try:
        cache = get_cache()
        existing = await cache.get_bb_result(student_id, "consultar_cursos_activos", {}, 2)
        if existing is not None:
            return

        await opa_client.check_policy(
            student_id=student_id, tool_name="consultar_cursos_activos",
            classification=2, zone=2, capabilities=ALL_CAPABILITIES,
            model_id="gemini-1.5-pro-google", aibom_trusted=True,
            aibom_hash_valid=True, origin_jurisdiction="USA", drift_score=0.0,
        )
        cursos = await AcademicTools.consultar_cursos_activos(atk_payload=mock_payload)
        await cache.set_bb_result(student_id, "consultar_cursos_activos", {}, 2, cursos)

        await opa_client.check_policy(
            student_id=student_id, tool_name="obtener_perfil_estudiante",
            classification=3, zone=2, capabilities=ALL_CAPABILITIES,
            model_id="gemini-1.5-pro-google", aibom_trusted=True,
            aibom_hash_valid=True, origin_jurisdiction="USA", drift_score=0.0,
        )
        perfil = await AcademicTools.obtener_perfil_estudiante(atk_payload=mock_payload)
        await cache.set_bb_result(student_id, "obtener_perfil_estudiante", {}, 3, perfil)
    except Exception as e:
        logger.warning(f"[WARM_CACHE] Error para {student_id}: {e}")


@router.post("/mcp/auth/logout")
async def logout_student(atk_payload: dict = Depends(verify_atk_token_and_check_revocation)):
    """Revoca el token JWT del estudiante."""
    jti = atk_payload.get("jti")
    student_id = atk_payload.get("student_id", "")
    exp = atk_payload.get("exp", time.time() + 300)

    try:
        store = get_token_store()
        if jti:
            await store.revoke(jti, exp)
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


@router.get("/mcp/auth/consent/{student_id}")
async def check_consent(student_id: str):
    """Verifica si el estudiante acepto la politica de privacidad. No requiere token."""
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
        return {"has_consent": False, "consent_at": None, "version": None}


@router.post("/mcp/auth/consent")
async def register_consent(request: Request):
    """Registra la aceptacion de la politica de privacidad. No requiere token."""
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
            return {"status": "ok", "student_id": student_id, "consent_at": str(now), "version": version}
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error registrando consentimiento: {e}")
        raise HTTPException(status_code=500, detail="Error registrando consentimiento")
