"""
Rate Limiter por Estudiante — ARHIA-GOV v11.1 §8 (Guardrail G04)
Ventana deslizante de 10 minutos / 50 mensajes por student_id.

Implementación:
  - Backend Redis (preferido en producción): sorted set por student_id.
    Cada mensaje se registra como un timestamp en el sorted set.
    La ventana se limpia removiendo entradas anteriores a now - 10min.
    Complejidad: O(log N) por operación.

  - Backend in-memory (fallback sin Redis): deque por student_id.
    Menos preciso en entornos con múltiples workers (sin estado compartido),
    pero correcto para desarrollo y para workers únicos.

Referencias:
  ARHIA-GOV §8 — Guardrails como Reglas ATK
  guardrails.rego — G04 rate_limit_exceeded (RATE_LIMIT_THRESHOLD = 50)
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from typing import Dict, Optional

logger = logging.getLogger("ARHIA.RateLimiter")

# ---------------------------------------------------------------------------
# Constantes (deben coincidir con guardrails.rego)
# ---------------------------------------------------------------------------

WINDOW_SECONDS = 600   # 10 minutos
MAX_MESSAGES   = 50    # mensajes en la ventana
COOLDOWN_SECONDS = 300 # 5 min de cooldown cuando se excede (G04)


# ---------------------------------------------------------------------------
# Backend in-memory (fallback)
# ---------------------------------------------------------------------------

class _InMemoryRateLimiter:
    """
    Implementación in-memory con deque de timestamps.
    Nota: no es compartida entre workers — usar solo para desarrollo
    o cuando Redis no está disponible y hay un único worker.
    """

    def __init__(self):
        # student_id -> deque de timestamps (float, epoch seconds)
        self._windows: Dict[str, deque] = defaultdict(deque)

    def _clean_window(self, student_id: str, now: float) -> None:
        """Elimina entradas fuera de la ventana deslizante."""
        cutoff = now - WINDOW_SECONDS
        window = self._windows[student_id]
        while window and window[0] < cutoff:
            window.popleft()

    def record_and_check(self, student_id: str) -> Dict:
        """
        Registra un mensaje y verifica si se excedió el límite.

        Returns:
            {"allowed": True, "messages_last_10min": int}
            {"allowed": False, "messages_last_10min": int, "retry_after": int}
        """
        now = time.time()
        self._clean_window(student_id, now)
        window = self._windows[student_id]

        count_before = len(window)
        if count_before >= MAX_MESSAGES:
            logger.warning(
                f"[RateLimit/Memory] G04 — {student_id} superó {MAX_MESSAGES} "
                f"mensajes en {WINDOW_SECONDS}s (actual: {count_before})"
            )
            return {
                "allowed": False,
                "messages_last_10min": count_before,
                "retry_after": COOLDOWN_SECONDS,
            }

        window.append(now)
        logger.debug(
            f"[RateLimit/Memory] {student_id} — {count_before + 1}/{MAX_MESSAGES} en ventana"
        )
        return {"allowed": True, "messages_last_10min": count_before + 1}

    def get_count(self, student_id: str) -> int:
        """Retorna el número de mensajes en la ventana actual sin registrar."""
        now = time.time()
        self._clean_window(student_id, now)
        return len(self._windows[student_id])


# ---------------------------------------------------------------------------
# Backend Redis
# ---------------------------------------------------------------------------

class _RedisRateLimiter:
    """
    Implementación Redis con sorted set.
    Key: rate:{student_id}
    Members: timestamps como score (float epoch seconds).
    TTL del key: WINDOW_SECONDS + 60s de margen.
    """

    def __init__(self, redis_client):
        self._redis = redis_client

    def _key(self, student_id: str) -> str:
        return f"rate:{student_id}"

    async def record_and_check(self, student_id: str) -> Dict:
        """
        Registra el mensaje con pipeline atómico:
          1. ZREMRANGEBYSCORE — limpiar fuera de ventana
          2. ZCARD — contar mensajes actuales
          3. ZADD — agregar timestamp actual (solo si no excede)
          4. EXPIRE — renovar TTL

        Returns:
            {"allowed": True, "messages_last_10min": int}
            {"allowed": False, "messages_last_10min": int, "retry_after": int}
        """
        now = time.time()
        cutoff = now - WINDOW_SECONDS
        key = self._key(student_id)

        try:
            pipe = self._redis.pipeline()
            pipe.zremrangebyscore(key, "-inf", cutoff)
            pipe.zcard(key)
            results = await pipe.execute()

            count_before = results[1]  # después de limpiar, antes de añadir

            if count_before >= MAX_MESSAGES:
                logger.warning(
                    f"[RateLimit/Redis] G04 — {student_id} superó {MAX_MESSAGES} "
                    f"mensajes en {WINDOW_SECONDS}s (actual: {count_before})"
                )
                return {
                    "allowed": False,
                    "messages_last_10min": count_before,
                    "retry_after": COOLDOWN_SECONDS,
                }

            # Registrar el mensaje nuevo
            pipe2 = self._redis.pipeline()
            pipe2.zadd(key, {str(now): now})
            pipe2.expire(key, WINDOW_SECONDS + 60)
            await pipe2.execute()

            logger.debug(
                f"[RateLimit/Redis] {student_id} — {count_before + 1}/{MAX_MESSAGES} en ventana"
            )
            return {"allowed": True, "messages_last_10min": count_before + 1}

        except Exception as exc:
            # fail-open para rate limiter: si Redis falla, permitir la petición
            # pero loguear el error para investigación
            logger.error(
                f"[RateLimit/Redis] Error consultando Redis para {student_id}: {exc}. "
                f"Permitiendo petición (fail-open)."
            )
            return {"allowed": True, "messages_last_10min": 0}

    async def get_count(self, student_id: str) -> int:
        """Retorna el número de mensajes en la ventana actual sin registrar."""
        now = time.time()
        cutoff = now - WINDOW_SECONDS
        key = self._key(student_id)
        try:
            await self._redis.zremrangebyscore(key, "-inf", cutoff)
            return await self._redis.zcard(key)
        except Exception:
            return 0


# ---------------------------------------------------------------------------
# Facade — selecciona backend automáticamente
# ---------------------------------------------------------------------------

class RateLimiterService:
    """
    Facade que usa Redis si está disponible, in-memory como fallback.
    Se inicializa en el lifespan de FastAPI junto con el cache.
    """

    def __init__(self):
        self._backend: Optional[_InMemoryRateLimiter | _RedisRateLimiter] = None
        self._using_redis = False

    def initialize(self, redis_client=None) -> None:
        """
        Inicializa el backend.
        Llamar desde el lifespan de FastAPI después de conectar Redis.
        """
        if redis_client is not None:
            self._backend = _RedisRateLimiter(redis_client)
            self._using_redis = True
            logger.info("RateLimiter inicializado con backend Redis.")
        else:
            self._backend = _InMemoryRateLimiter()
            self._using_redis = False
            logger.warning(
                "RateLimiter inicializado con backend in-memory. "
                "No es compartido entre workers — usar Redis en producción."
            )

    async def record_and_check(self, student_id: str) -> Dict:
        """
        Registra un mensaje del estudiante y verifica el límite.
        Retorna dict con 'allowed', 'messages_last_10min', y opcionalmente 'retry_after'.
        """
        if self._backend is None:
            logger.error("RateLimiterService no inicializado. Llamar initialize() primero.")
            return {"allowed": True, "messages_last_10min": 0}

        if self._using_redis:
            return await self._backend.record_and_check(student_id)
        else:
            # In-memory es síncrono — wrappear para mantener interfaz async
            return self._backend.record_and_check(student_id)

    async def get_count(self, student_id: str) -> int:
        """Retorna el número de mensajes en la ventana actual sin registrar nuevo."""
        if self._backend is None:
            return 0
        if self._using_redis:
            return await self._backend.get_count(student_id)
        else:
            return self._backend.get_count(student_id)


# ---------------------------------------------------------------------------
# Singleton del módulo
# ---------------------------------------------------------------------------

_rate_limiter_instance: Optional[RateLimiterService] = None


def init_rate_limiter(redis_client=None) -> RateLimiterService:
    """Inicializa y retorna el singleton del rate limiter."""
    global _rate_limiter_instance
    _rate_limiter_instance = RateLimiterService()
    _rate_limiter_instance.initialize(redis_client)
    return _rate_limiter_instance


def get_rate_limiter() -> RateLimiterService:
    """Retorna el singleton inicializado. Levanta RuntimeError si no fue inicializado."""
    if _rate_limiter_instance is None:
        raise RuntimeError(
            "RateLimiterService no inicializado. "
            "Llamar init_rate_limiter() en el lifespan de la aplicación."
        )
    return _rate_limiter_instance
