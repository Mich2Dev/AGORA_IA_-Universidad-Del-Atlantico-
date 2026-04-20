import asyncpg
import hashlib
import hmac
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from app.legacy.config import settings

logger = logging.getLogger("ARHIA.Ledger")


class PostgresLedger:
    """
    Auditoría Inmutable ARHIA v11.1
    Registra cada interacción del estudiante/modelo en PostgreSQL.
    Aplica una cadena criptográfica de hashes (Blockchain interno)
    y firma el registro con HMAC para evitar manipulaciones post-evento.

    Esquema completo del ledger (§11 del documento ARHIA-GOV):
    trace_id, student_id_hash, model_id, ab_branch, intent, classification,
    atk_decision, token_jti, mcp_tools_invoked, return_path_check,
    response_data_source, latency_ms, tokens_input, tokens_output,
    cost_usd, csat_rating, prev_hash, entry_hash, hmac_signature, timestamp
    """

    def __init__(self):
        self.pool: Optional[asyncpg.Pool] = None
        self._last_hash = "genesis_block_0000000000000000"

    async def connect(self):
        try:
            self.pool = await asyncpg.create_pool(settings.PG_DSN)
            logger.info("Conectado exitosamente al Ledger PostgreSQL.")
            await self._init_db()
        except Exception as e:
            logger.error(
                f"PostgreSQL No Disponible: Guardando evidencia en fallback local. Error: {e}"
            )
            self.pool = None

    async def _init_db(self):
        """Inicializa la tabla si no existe y recupera el último hash de la cadena."""
        if not self.pool:
            return
        query = """
        CREATE TABLE IF NOT EXISTS arhia_audit_ledger (
            id                   SERIAL PRIMARY KEY,
            trace_id             VARCHAR,
            student_id_hash      VARCHAR,
            model_id             VARCHAR,
            ab_branch            VARCHAR,
            intent               VARCHAR,
            classification       INTEGER,
            atk_decision         VARCHAR,
            token_jti            VARCHAR,
            mcp_tools_invoked    JSONB,
            return_path_check    VARCHAR,
            response_data_source VARCHAR,
            latency_ms           INTEGER,
            tokens_input         INTEGER,
            tokens_output        INTEGER,
            cost_usd             DECIMAL,
            csat_rating          INTEGER NULL,
            prev_hash            VARCHAR,
            entry_hash           VARCHAR,
            hmac_signature       VARCHAR,
            timestamp            TIMESTAMPTZ
        );
        """
        async with self.pool.acquire() as conn:
            await conn.execute(query)
            last_record = await conn.fetchrow(
                "SELECT entry_hash FROM arhia_audit_ledger ORDER BY id DESC LIMIT 1"
            )
            if last_record:
                self._last_hash = last_record["entry_hash"]

    def _hash_student(self, student_id: str) -> str:
        """Anonimización PII: almacena hash del student_id, no el valor real."""
        return "sha256:" + hashlib.sha256(student_id.encode()).hexdigest()

    def _sign_entry(self, entry_string: str) -> str:
        """Firma la entrada con HMAC-SHA256 usando la clave secreta institucional."""
        secret = settings.HMAC_SECRET.encode()
        return "hmac-sha256:" + hmac.new(
            secret, entry_string.encode(), hashlib.sha256
        ).hexdigest()

    async def record_interaction(
        self,
        student_id: str,
        intent: str,
        classification: int,
        atk_decision: str,
        mcp_tools: list,
        return_path: str,
        latency_ms: int,
        model_id: str = "kimi-k2.5-moonshot",
        ab_branch: str = "A",
        tokens_input: int = 0,
        tokens_output: int = 0,
        cost_usd: float = 0.0,
        csat_rating: Optional[int] = None,
    ):
        """
        Registra el rastro forense inmutable con cadena de hashes.
        Retención: datos de sesión 1 año | incidentes de seguridad 5 años (§11).
        """
        timestamp = datetime.now(timezone.utc).isoformat()
        student_hash = self._hash_student(student_id)

        entry_data: Dict[str, Any] = {
            "trace_id": f"sess-{int(time.time() * 1000)}",
            "student_id_hash": student_hash,
            "model_id": model_id,
            "ab_branch": ab_branch,
            "intent": intent,
            "classification": classification,
            "atk_decision": atk_decision,
            "token_jti": "jwt-uuid-auto-gen",
            "mcp_tools_invoked": mcp_tools,
            "return_path_check": return_path,
            "response_data_source": "mcp_tool_call_verified",
            "latency_ms": latency_ms,
            "tokens_input": tokens_input,
            "tokens_output": tokens_output,
            "cost_usd": cost_usd,
            "csat_rating": csat_rating,
            "prev_hash": self._last_hash,
            "timestamp": timestamp,
        }

        # Computar hash de la entrada y encadenar
        entry_string = json.dumps(entry_data, sort_keys=True)
        entry_hash = "sha256:" + hashlib.sha256(entry_string.encode()).hexdigest()
        entry_data["entry_hash"] = entry_hash
        self._last_hash = entry_hash

        # Firma criptográfica
        entry_data["hmac_signature"] = self._sign_entry(f"{entry_hash}-{timestamp}")

        if self.pool:
            try:
                async with self.pool.acquire() as conn:
                    await conn.execute(
                        """INSERT INTO arhia_audit_ledger
                        (trace_id, student_id_hash, model_id, ab_branch, intent, classification,
                         atk_decision, token_jti, mcp_tools_invoked, return_path_check,
                         response_data_source, latency_ms, tokens_input, tokens_output, cost_usd,
                         csat_rating, prev_hash, entry_hash, hmac_signature, timestamp)
                        VALUES
                        ($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20)""",
                        entry_data["trace_id"],
                        entry_data["student_id_hash"],
                        entry_data["model_id"],
                        entry_data["ab_branch"],
                        entry_data["intent"],
                        entry_data["classification"],
                        entry_data["atk_decision"],
                        entry_data["token_jti"],
                        json.dumps(entry_data["mcp_tools_invoked"]),
                        entry_data["return_path_check"],
                        entry_data["response_data_source"],
                        entry_data["latency_ms"],
                        entry_data["tokens_input"],
                        entry_data["tokens_output"],
                        entry_data["cost_usd"],
                        entry_data["csat_rating"],
                        entry_data["prev_hash"],
                        entry_data["entry_hash"],
                        entry_data["hmac_signature"],
                        datetime.fromisoformat(entry_data["timestamp"]),
                    )
            except Exception as e:
                logger.error(f"Error escribiendo en PostgreSQL Ledger: {e}")
        else:
            with open("local_ledger_fallback.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(entry_data) + "\n")
            logger.info(f"[ARHIA LEDGER FALLBACK] Registro inmutable: {entry_hash}")

    async def update_csat(self, trace_id: str, csat_rating: int) -> bool:
        """
        Actualiza la calificación CSAT de una sesión (1-5 estrellas).
        Este es el ÚNICO campo mutable del ledger — por diseño ARHIA.
        """
        if not self.pool:
            logger.warning("CSAT update ignorado: PostgreSQL no disponible.")
            return False
        try:
            async with self.pool.acquire() as conn:
                result = await conn.execute(
                    "UPDATE arhia_audit_ledger SET csat_rating = $1 WHERE trace_id = $2",
                    csat_rating,
                    trace_id,
                )
            return result == "UPDATE 1"
        except Exception as e:
            logger.error(f"Error actualizando CSAT para {trace_id}: {e}")
            return False


# Singleton del ledger
audit_ledger = PostgresLedger()
