"""
Cache Service — ARHIA v11.1
Capa de caché para resultados de la Blackboard REST API.

Estrategia por clasificación de datos:
  Clase 1 (público): TTL 3600s (1h) — syllabus, materiales, foros
  Clase 2 (institucional): TTL  300s (5min) — cursos, anuncios, calendario
  Clase 3 (PII): TTL    60s (1min) — notas, tareas (corto por sensibilidad)

Backend: Redis (si REDIS_URL configurado) o in-memory LRU (fallback).
La clave de caché incluye siempre student_id para aislamiento de datos.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections import OrderedDict
from typing import Any, Optional

logger = logging.getLogger("ARHIA.Cache")

# TTL por clasificación ARHIA
_TTL_BY_CLASS: dict[int, int] = {
    1: 3600,  # Clase 1: público institucional
    2: 300,   # Clase 2: datos institucionales
    3: 60,    # Clase 3: PII
}

_DEFAULT_TTL = 300

# In-memory LRU fallback
_MAX_MEMORY_ENTRIES = 1024


# ---------------------------------------------------------------------------
# In-Memory LRU cache (fallback when Redis is unavailable)
# ---------------------------------------------------------------------------

class _MemoryCache:
    """Thread-safe LRU cache con TTL. Límite de _MAX_MEMORY_ENTRIES entradas."""

    def __init__(self, max_size: int = _MAX_MEMORY_ENTRIES):
        self._store: OrderedDict[str, tuple[Any, float]] = OrderedDict()
        self._max_size = max_size
        self._lock = asyncio.Lock()

    async def get(self, key: str) -> Optional[Any]:
        async with self._lock:
            if key not in self._store:
                return None
            value, expires_at = self._store[key]
            if time.monotonic() > expires_at:
                del self._store[key]
                return None
            # LRU: mover al final
            self._store.move_to_end(key)
            return value

    async def set(self, key: str, value: Any, ttl: int) -> None:
        async with self._lock:
            expires_at = time.monotonic() + ttl
            if key in self._store:
                self._store.move_to_end(key)
            self._store[key] = (value, expires_at)
            if len(self._store) > self._max_size:
                self._store.popitem(last=False)  # evict oldest

    async def delete(self, key: str) -> None:
        async with self._lock:
            self._store.pop(key, None)

    async def clear_prefix(self, prefix: str) -> int:
        async with self._lock:
            to_delete = [k for k in self._store if k.startswith(prefix)]
            for k in to_delete:
                del self._store[k]
            return len(to_delete)

    def stats(self) -> dict:
        return {"backend": "memory", "entries": len(self._store), "max_size": self._max_size}


# ---------------------------------------------------------------------------
# Redis-backed cache
# ---------------------------------------------------------------------------

class _RedisCache:
    def __init__(self, redis_url: str):
        self._url = redis_url
        self._client: Any = None  # redis.asyncio.Redis

    async def initialize(self) -> None:
        try:
            import redis.asyncio as aioredis  # type: ignore
            self._client = await aioredis.from_url(
                self._url, encoding="utf-8", decode_responses=True
            )
            await self._client.ping()
            logger.info("CacheService: Redis connected at %s", self._url)
        except Exception as exc:
            logger.error("CacheService: Redis init failed — %s. Falling back to memory.", exc)
            self._client = None

    @property
    def available(self) -> bool:
        return self._client is not None

    async def get(self, key: str) -> Optional[Any]:
        if not self._client:
            return None
        try:
            raw = await self._client.get(key)
            if raw is None:
                return None
            return json.loads(raw)
        except Exception as exc:
            logger.warning("Cache GET error for %s: %s", key, exc)
            return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        if not self._client:
            return
        try:
            await self._client.setex(key, ttl, json.dumps(value, default=str))
        except Exception as exc:
            logger.warning("Cache SET error for %s: %s", key, exc)

    async def delete(self, key: str) -> None:
        if not self._client:
            return
        try:
            await self._client.delete(key)
        except Exception as exc:
            logger.warning("Cache DEL error for %s: %s", key, exc)

    async def clear_prefix(self, prefix: str) -> int:
        if not self._client:
            return 0
        try:
            keys = await self._client.keys(f"{prefix}*")
            if keys:
                await self._client.delete(*keys)
            return len(keys)
        except Exception as exc:
            logger.warning("Cache CLEAR_PREFIX error for %s*: %s", prefix, exc)
            return 0

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()

    def stats(self) -> dict:
        return {"backend": "redis", "url": self._url, "available": self.available}


# ---------------------------------------------------------------------------
# Unified CacheService facade
# ---------------------------------------------------------------------------

class CacheService:
    """
    Unified cache facade.
    - Si REDIS_URL está configurado: usa Redis con fallback a memory.
    - Si no: usa solo memory LRU.

    API pública:
        await cache.get_bb_result(student_id, endpoint, params, classification)
        await cache.set_bb_result(student_id, endpoint, params, classification, data)
        await cache.invalidate_student(student_id)
    """

    def __init__(self, redis_url: Optional[str] = None):
        self._redis_url = redis_url
        self._redis: Optional[_RedisCache] = None
        self._memory = _MemoryCache()

    async def initialize(self) -> None:
        if self._redis_url:
            self._redis = _RedisCache(self._redis_url)
            await self._redis.initialize()

    async def close(self) -> None:
        if self._redis:
            await self._redis.close()

    # ------------------------------------------------------------------
    # Key generation
    # ------------------------------------------------------------------
    @staticmethod
    def _make_key(student_id: str, endpoint: str, params: dict) -> str:
        """
        Clave de caché que incluye student_id para aislamiento PII.
        Hash SHA-256 de endpoint + params JSON canónico.
        """
        params_str = json.dumps(params, sort_keys=True, default=str)
        content_hash = hashlib.sha256(f"{endpoint}:{params_str}".encode()).hexdigest()[:16]
        return f"bb:{student_id}:{content_hash}"

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    async def get_bb_result(
        self,
        student_id: str,
        endpoint: str,
        params: dict,
        classification: int = 2,
    ) -> Optional[Any]:
        """Recupera resultado cacheado. None si no existe o expiró."""
        key = self._make_key(student_id, endpoint, params)

        # Try Redis first
        if self._redis and self._redis.available:
            val = await self._redis.get(key)
            if val is not None:
                logger.debug("Cache HIT [redis]: %s", key)
                return val
        else:
            val = await self._memory.get(key)
            if val is not None:
                logger.debug("Cache HIT [memory]: %s", key)
                return val

        logger.debug("Cache MISS: %s", key)
        return None

    async def set_bb_result(
        self,
        student_id: str,
        endpoint: str,
        params: dict,
        classification: int = 2,
        data: Any = None,
    ) -> None:
        """Persiste resultado en caché con TTL según clasificación ARHIA."""
        ttl = _TTL_BY_CLASS.get(classification, _DEFAULT_TTL)
        key = self._make_key(student_id, endpoint, params)

        if self._redis and self._redis.available:
            await self._redis.set(key, data, ttl)
            # También en memory como L1
            await self._memory.set(key, data, ttl)
        else:
            await self._memory.set(key, data, ttl)

        logger.debug("Cache SET [ttl=%ds, class=%d]: %s", ttl, classification, key)

    async def invalidate_student(self, student_id: str) -> int:
        """Invalida TODA la caché de un estudiante (útil post-entrega o examen)."""
        prefix = f"bb:{student_id}:"
        deleted_redis = 0
        deleted_mem = 0

        if self._redis and self._redis.available:
            deleted_redis = await self._redis.clear_prefix(prefix)

        deleted_mem = await self._memory.clear_prefix(prefix)
        total = deleted_redis + deleted_mem
        logger.info("Cache invalidated %d entries for student %s", total, student_id)
        return total

    def stats(self) -> dict:
        s = {"memory": self._memory.stats()}
        if self._redis:
            s["redis"] = self._redis.stats()
        return s


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------
_cache_service: Optional[CacheService] = None


def get_cache() -> CacheService:
    global _cache_service
    if _cache_service is None:
        _cache_service = CacheService()
    return _cache_service


def init_cache(redis_url: Optional[str]) -> CacheService:
    global _cache_service
    _cache_service = CacheService(redis_url=redis_url)
    return _cache_service
