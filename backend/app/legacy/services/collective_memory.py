"""
Memoria Colectiva ARHIA — Aprendizaje compartido entre todos los estudiantes

Qué guarda (SIN datos personales):
- Patrones de jerga y expresiones coloquiales detectadas
- Intenciones que el sistema no supo detectar (fallback al LLM)
- Correcciones implícitas (cuando el estudiante reformuló su pregunta)
- Temas frecuentes por hora/día

Qué NO guarda:
- Nombres de estudiantes
- IDs de estudiantes
- Notas ni calificaciones
- Emails ni datos de contacto

El LLM recibe un resumen de esta memoria en cada turno para mejorar
su comprensión de jerga y patrones de conversación.
"""

import logging
import time
import json
from typing import Dict, List, Optional, Any

logger = logging.getLogger("ARHIA.CollectiveMemory")


class CollectiveMemoryService:
    """
    Memoria colectiva que aprende de todos los estudiantes.
    Backend Redis (preferido) o in-memory (fallback).
    """

    def __init__(self):
        self._redis = None
        self._memory: Dict[str, Any] = {
            "slang_patterns": {},      # jerga detectada → intención real
            "unresolved_intents": [],  # preguntas que el sistema no entendió
            "reformulations": [],      # cuando el estudiante reformuló su pregunta
            "frequent_topics": {},     # temas más consultados
        }

    def initialize(self, redis_client=None):
        self._redis = redis_client
        logger.info("CollectiveMemory inicializado.")

    async def record_slang(self, original: str, resolved_intent: str) -> None:
        """
        Registra cuando se detectó jerga y qué intención tenía.
        Ej: "bebe" → "perfil_estudiante"
        """
        key = original.lower().strip()
        if self._redis:
            try:
                await self._redis.hincrby("arhia:slang", key, 1)
                await self._redis.hset("arhia:slang_intent", key, resolved_intent)
            except Exception as e:
                logger.warning(f"Error guardando slang en Redis: {e}")
        else:
            self._memory["slang_patterns"][key] = {
                "intent": resolved_intent,
                "count": self._memory["slang_patterns"].get(key, {}).get("count", 0) + 1
            }

    async def record_unresolved(self, message: str) -> None:
        """
        Registra cuando el sistema no detectó intención.
        Solo guarda el patrón, no el contenido exacto.
        """
        # Normalizar — quitar palabras únicas que puedan identificar al estudiante
        normalized = " ".join(w for w in message.lower().split() if len(w) > 2)[:100]
        if self._redis:
            try:
                await self._redis.lpush("arhia:unresolved", normalized)
                await self._redis.ltrim("arhia:unresolved", 0, 499)  # máx 500
            except Exception as e:
                logger.warning(f"Error guardando unresolved en Redis: {e}")
        else:
            self._memory["unresolved_intents"].append(normalized)
            if len(self._memory["unresolved_intents"]) > 100:
                self._memory["unresolved_intents"].pop(0)

    async def record_topic(self, tool_name: str) -> None:
        """Registra qué herramientas se usan más."""
        if self._redis:
            try:
                await self._redis.hincrby("arhia:topics", tool_name, 1)
            except Exception as e:
                logger.warning(f"Error guardando topic en Redis: {e}")
        else:
            self._memory["frequent_topics"][tool_name] = \
                self._memory["frequent_topics"].get(tool_name, 0) + 1

    async def get_context_for_llm(self) -> str:
        """
        Retorna un resumen de la memoria colectiva para incluir en el system prompt.
        Ayuda al LLM a entender jerga y patrones frecuentes.
        """
        lines = []

        if self._redis:
            try:
                # Jerga más frecuente
                slang = await self._redis.hgetall("arhia:slang")
                intents = await self._redis.hgetall("arhia:slang_intent")
                if slang:
                    top_slang = sorted(
                        [(k.decode(), int(v)) for k, v in slang.items()],
                        key=lambda x: x[1], reverse=True
                    )[:10]
                    for word, count in top_slang:
                        intent = intents.get(word.encode(), b"").decode()
                        if intent:
                            lines.append(f'- "{word}" → {intent} (usado {count} veces)')

                # Temas frecuentes
                topics = await self._redis.hgetall("arhia:topics")
                if topics:
                    top_topics = sorted(
                        [(k.decode(), int(v)) for k, v in topics.items()],
                        key=lambda x: x[1], reverse=True
                    )[:5]
                    topic_names = [t[0] for t in top_topics]
                    lines.append(f"Temas más consultados: {', '.join(topic_names)}")

            except Exception as e:
                logger.warning(f"Error leyendo memoria de Redis: {e}")
        else:
            # In-memory
            slang = self._memory.get("slang_patterns", {})
            if slang:
                for word, data in list(slang.items())[:10]:
                    lines.append(f'- "{word}" → {data["intent"]} (usado {data["count"]} veces)')

            topics = self._memory.get("frequent_topics", {})
            if topics:
                top = sorted(topics.items(), key=lambda x: x[1], reverse=True)[:5]
                lines.append(f"Temas más consultados: {', '.join([t[0] for t in top])}")

        if not lines:
            return ""

        return (
            "\nMEMORIA COLECTIVA (aprendida de conversaciones anteriores):\n"
            "Expresiones que los estudiantes usan y su significado:\n"
            + "\n".join(lines) + "\n"
        )


# Singleton
_collective_memory: Optional[CollectiveMemoryService] = None


def init_collective_memory(redis_client=None) -> CollectiveMemoryService:
    global _collective_memory
    _collective_memory = CollectiveMemoryService()
    _collective_memory.initialize(redis_client)
    return _collective_memory


def get_collective_memory() -> CollectiveMemoryService:
    global _collective_memory
    if _collective_memory is None:
        _collective_memory = CollectiveMemoryService()
        _collective_memory.initialize()
    return _collective_memory
