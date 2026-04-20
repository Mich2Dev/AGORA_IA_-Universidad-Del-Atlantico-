"""
Token Store — JWT Revocation List (ARHIA-GOV v11.1 §6.3)
Permite revocar ATK tokens antes de su expiración natural.

Caso de uso:
  - Compromiso de credenciales de estudiante detectado
  - Cierre de sesión inmediato por incidente de seguridad G02 (cross-student)
  - Revocación administrativa de tokens emitidos incorrectamente

Implementación:
  Backend Redis (preferido): SET jti → "revoked" con TTL = exp - now.
    Al expirar el JWT, la entrada de Redis expira automáticamente → sin acumulación.

  Backend in-memory (fallback): dict jti → expiry_timestamp.
    Se limpia periódicamente en cada consulta.
    No es compartido entre workers — usar Redis en producción.

Flujo de validación:
  1. verify_atk_token extrae el JWT del header Authorization
  2. Valida firma, expiración, audience (mismo que antes)
  3. Extrae el claim "jti" (JWT ID) — debe estar presente para ser revocable
  4. Llama token_store.is_revoked(jti) → si True → HTTP 401 "Token revocado"
  5. Si no revocado → continúa normalmente

Emisión de tokens con jti:
  En el endpoint GET /mcp/dev/mock_token se añade el campo jti automáticamente.
  Tokens emitidos por el ATK service externo también deben incluir jti (UUID v4).

Referencias:
  RFC 7519 §4.1.7 — JWT ID Claim (jti)
  ARHIA-GOV §6.3 — Revocación de ATK
  ARHIA v11.1 §5.1 — Policy Engine fail-closed
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Dict, Optional, Any

logger = logging.getLogger("ARHIA.TokenStore")


# ---------------------------------------------------------------------------
# Backend in-memory (fallback)
# ---------------------------------------------------------------------------

class _InMemoryTokenStore:
    """
    Revocation list in-memory.
    Cada entrada: jti → expiry_timestamp.
    Se limpia en cada consulta para evitar crecimiento ilimitado.
    """

    def __init__(self):
        self._revoked: Dict[str, float] = {}

    def _clean_expired(self, now: float) -> None:
        expired = [jti for jti, exp in self._revoked.items() if exp < now]
        for jti in expired:
            del self._revoked[jti]

    def revoke(self, jti: str, expires_at: float) -> None:
        """Marca el token identificado por jti como revocado."""
        self._revoked[jti] = expires_at
        logger.info(f"[TokenStore/Memory] Token {jti!r} revocado hasta {expires_at}")

    def is_revoked(self, jti: str) -> bool:
        """Retorna True si el token está en la lista de revocación y no expiró."""
        now = time.time()
        self._clean_expired(now)
        return jti in self._revoked

    def count(self) -> int:
        now = time.time()
        self._clean_expired(now)
        return len(self._revoked)


# ---------------------------------------------------------------------------
# Backend Redis
# ---------------------------------------------------------------------------

class _RedisTokenStore:
    """
    Revocation list en Redis.
    Key: revoked:{jti}
    Value: "1" (el hecho de que exista la key es suficiente)
    TTL: tiempo hasta expiración del JWT (segundos restantes)
    """

    def __init__(self, redis_client):
        self._redis = redis_client

    def _key(self, jti: str) -> str:
        return f"revoked:{jti}"

    async def revoke(self, jti: str, expires_at: float) -> None:
        """Registra el token como revocado con TTL hasta su expiración natural."""
        now = time.time()
        ttl = max(1, int(expires_at - now))  # al menos 1 segundo de TTL
        try:
            await self._redis.setex(self._key(jti), ttl, "1")
            logger.info(
                f"[TokenStore/Redis] Token {jti!r} revocado. "
                f"TTL Redis: {ttl}s (exp JWT en {ttl}s)"
            )
        except Exception as exc:
            logger.error(f"[TokenStore/Redis] Error revocando {jti!r}: {exc}")
            raise

    async def is_revoked(self, jti: str) -> bool:
        """Retorna True si la key existe en Redis (token revocado)."""
        try:
            result = await self._redis.exists(self._key(jti))
            return bool(result)
        except Exception as exc:
            logger.error(
                f"[TokenStore/Redis] Error verificando revocación de {jti!r}: {exc}. "
                f"Asumiendo no revocado (fail-open para token store)."
            )
            # fail-open para el store: si Redis falla, no bloqueamos al usuario
            # (el OPA sidecar es la capa de seguridad principal — fail-closed)
            return False

    async def count(self) -> int:
        """Número aproximado de tokens revocados activos (con TTL)."""
        try:
            keys = await self._redis.keys("revoked:*")
            return len(keys)
        except Exception:
            return -1


# ---------------------------------------------------------------------------
# Facade
# ---------------------------------------------------------------------------

class TokenStoreService:
    """
    Facade que abstrae Redis vs in-memory.
    Inicializar en el lifespan de FastAPI.
    """

    def __init__(self):
        self._backend = None
        self._using_redis = False

    def initialize(self, redis_client=None) -> None:
        if redis_client is not None:
            self._backend = _RedisTokenStore(redis_client)
            self._using_redis = True
            logger.info("TokenStore inicializado con backend Redis.")
        else:
            self._backend = _InMemoryTokenStore()
            self._using_redis = False
            logger.warning(
                "TokenStore inicializado con backend in-memory. "
                "Las revocaciones no son compartidas entre workers. "
                "Usar Redis en producción."
            )

    async def revoke(self, jti: str, expires_at: float = None) -> None:
        """Revoca el token identificado por jti."""
        if self._backend is None:
            raise RuntimeError("TokenStoreService no inicializado.")
        exp = expires_at or (time.time() + 300)
        if self._using_redis:
            await self._backend.revoke(jti, exp)
        else:
            self._backend.revoke(jti, exp)

    async def is_revoked(self, jti: str) -> bool:
        """Retorna True si el token está revocado."""
        if self._backend is None:
            return False
        if self._using_redis:
            return await self._backend.is_revoked(jti)
        else:
            return self._backend.is_revoked(jti)

    # ── Sesión única por estudiante ──────────────────────────────────────────

    async def set_active_session(self, student_id: str, jti: str, ttl: int = 300) -> None:
        """Registra el jti activo para un estudiante (sesión única)."""
        if self._backend is None:
            return
        key = f"session:{student_id}"
        if self._using_redis:
            try:
                await self._backend._redis.setex(key, ttl, jti)
            except Exception as e:
                logger.warning(f"No se pudo registrar sesión activa en Redis: {e}")
        else:
            # In-memory: guardar en dict simple
            if not hasattr(self._backend, '_sessions'):
                self._backend._sessions = {}
            self._backend._sessions[student_id] = (jti, time.time() + ttl)

    async def get_active_session(self, student_id: str) -> Optional[str]:
        """Retorna el jti de la sesión activa del estudiante, o None."""
        if self._backend is None:
            return None
        key = f"session:{student_id}"
        if self._using_redis:
            try:
                val = await self._backend._redis.get(key)
                return val.decode() if val else None
            except Exception:
                return None
        else:
            if not hasattr(self._backend, '_sessions'):
                return None
            entry = self._backend._sessions.get(student_id)
            if entry:
                jti, exp = entry
                if time.time() < exp:
                    return jti
                del self._backend._sessions[student_id]
            return None

    async def count(self) -> int:
        """Número de tokens revocados activos."""
        if self._backend is None:
            return 0
        if self._using_redis:
            return await self._backend.count()
        else:
            return self._backend.count()


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_token_store_instance: Optional[TokenStoreService] = None


def init_token_store(redis_client=None) -> TokenStoreService:
    global _token_store_instance
    _token_store_instance = TokenStoreService()
    _token_store_instance.initialize(redis_client)
    return _token_store_instance


def get_token_store() -> TokenStoreService:
    if _token_store_instance is None:
        raise RuntimeError(
            "TokenStoreService no inicializado. "
            "Llamar init_token_store() en el lifespan de la aplicación."
        )
    return _token_store_instance


# ---------------------------------------------------------------------------
# Helper: genera un jti seguro para usar en mock_token
# ---------------------------------------------------------------------------

def new_jti() -> str:
    """Genera un JWT ID único (UUID v4)."""
    return str(uuid.uuid4())
