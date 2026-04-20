import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

# Cargar .env manualmente
env_path = Path(__file__).parent.parent.parent / ".env"
if env_path.exists():
    print(f"[CONFIG] Cargando .env desde: {env_path}")
    with open(env_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                os.environ[key.strip()] = value.strip()
                if key.strip() in ['DEBUG_MODE', 'BB_API_URL', 'BB_CLIENT_ID']:
                    print(f"[CONFIG] Cargado: {key.strip()} = {value.strip()[:30]}")
else:
    print(f"[CONFIG] ADVERTENCIA: No se encontró .env en {env_path}")


class Settings(BaseSettings):
    PROJECT_NAME: str = "ARHIA-GOV MCP Blackboard Server"
    API_V1_STR: str = "/api/v1"
    
    # Debug mode
    DEBUG_MODE: bool = os.getenv("DEBUG_MODE", "False").lower() in ("true", "1", "yes")

    # -------------------------------------------------------------------------
    # Blackboard Learn REST API — OAuth 2.0 Client Credentials
    # Configurar con credenciales reales del Developer Portal de Anthology/Blackboard
    # -------------------------------------------------------------------------
    BB_API_URL: str = os.getenv("BB_API_URL", "https://developer.blackboard.com")
    BB_CLIENT_ID: str = os.getenv("BB_CLIENT_ID", "mock_client_id")
    BB_CLIENT_SECRET: str = os.getenv("BB_CLIENT_SECRET", "mock_client_secret")

    # -------------------------------------------------------------------------
    # Trust Plane (ATK) — JWT signing
    # En producción usar RS256 con clave pública del ATK service
    # -------------------------------------------------------------------------
    ATK_SECRET_KEY: str = os.getenv("ATK_SECRET_KEY", "SUPER-SECRET-ATK-SIGNING-KEY-2026")
    ATK_ALGORITHM: str = "HS256"

    # -------------------------------------------------------------------------
    # OPA Sidecar — Policy Engine
    # -------------------------------------------------------------------------
    OPA_SIDECAR_URL: str = os.getenv(
        "OPA_SIDECAR_URL",
        "http://localhost:8181/v1/data/uatlantico/blackboard/decision",
    )

    # -------------------------------------------------------------------------
    # Ledger PostgreSQL (Auditoría Inmutable ARHIA v11.1)
    # -------------------------------------------------------------------------
    PG_DSN: str = os.getenv(
        "PG_DSN", "postgresql://user:password@localhost:5432/arhia_ledger"
    )
    HMAC_SECRET: str = os.getenv("HMAC_SECRET", "SUPER-SECRET-ARHIA-LEDGER-KEY-2026")

    # -------------------------------------------------------------------------
    # A/B Test LLM Router — API Keys por modelo
    # Rama A: Kimi K2.5 (Moonshot AI via OpenRouter o API directa)
    # Rama B: MiniMax M2.5 (MiniMax API o via OpenRouter)
    # Rama C: GPT-5.3 Instant (OpenAI API)
    # -------------------------------------------------------------------------
    KIMI_API_KEY: str = os.getenv("KIMI_API_KEY", "")
    KIMI_BASE_URL: str = os.getenv(
        "KIMI_BASE_URL", "https://api.moonshot.cn/v1/chat/completions"
    )
    KIMI_MODEL_NAME: str = os.getenv("KIMI_MODEL_NAME", "moonshot-v1-8k")

    MINIMAX_API_KEY: str = os.getenv("MINIMAX_API_KEY", "")
    MINIMAX_GROUP_ID: str = os.getenv("MINIMAX_GROUP_ID", "")
    MINIMAX_MODEL_NAME: str = os.getenv("MINIMAX_MODEL_NAME", "abab6.5s-chat")

    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    OPENAI_BASE_URL: str = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1/chat/completions")
    OPENAI_MODEL_NAME: str = os.getenv("OPENAI_MODEL_NAME", "gpt-4o")  # placeholder GPT-5.3

    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL_NAME: str = os.getenv("GEMINI_MODEL_NAME", "gemini-1.5-pro")

    # -------------------------------------------------------------------------
    # LTI 1.3 — Integración con Blackboard Learn como Platform
    # Registrar la herramienta en Admin > LTI Tool Providers en Blackboard.
    # Docs: https://docs.anthology.com/docs/developer/lti/getting-started
    # -------------------------------------------------------------------------
    # Credenciales registradas en Blackboard Developer Portal
    LTI_CLIENT_ID: str = os.getenv("LTI_CLIENT_ID", "lti_mock_client_id")
    LTI_DEPLOYMENT_ID: str = os.getenv("LTI_DEPLOYMENT_ID", "1")

    # URLs de la plataforma Blackboard (issuer del JWT de lanzamiento)
    LTI_PLATFORM_ISSUER: str = os.getenv(
        "LTI_PLATFORM_ISSUER", "https://blackboard.com"
    )
    LTI_PLATFORM_OIDC_AUTH_URL: str = os.getenv(
        "LTI_PLATFORM_OIDC_AUTH_URL",
        "https://developer.blackboard.com/api/v1/gateway/oidcauth",
    )
    LTI_PLATFORM_JWKS_URL: str = os.getenv(
        "LTI_PLATFORM_JWKS_URL",
        "https://developer.blackboard.com/api/v1/management/applications/jwks.json",
    )

    # URL pública del propio servidor MCP (donde Blackboard redirigirá)
    LTI_TOOL_BASE_URL: str = os.getenv("LTI_TOOL_BASE_URL", "http://localhost:8000")

    # Clave privada RSA para firmar JWTs salientes (formato PEM).
    # Generar con: openssl genrsa -out lti_private.pem 2048
    # La clave pública correspondiente se publica en /lti/jwks
    LTI_PRIVATE_KEY_PEM: str = os.getenv("LTI_PRIVATE_KEY_PEM", "")
    LTI_KEY_ID: str = os.getenv("LTI_KEY_ID", "arhia-lti-key-2026")

    # -------------------------------------------------------------------------
    # Redis Cache — Resultados Blackboard API (opcional, fallback a in-memory)
    # Configurar en producción: redis://:<password>@<host>:6379/0
    # -------------------------------------------------------------------------
    REDIS_URL: str = os.getenv("REDIS_URL", "")

    # -------------------------------------------------------------------------
    # Autonomy Scale — ARHIA v11.1 §9
    # A0 = confirmación siempre requerida
    # A1 = confirmar antes de Clase 3 [default producción]
    # A2 = ejecución automática (solo integraciones S2S, sin interacción directa)
    # -------------------------------------------------------------------------
    AUTONOMY_LEVEL: str = os.getenv("AUTONOMY_LEVEL", "A1")

    model_config = SettingsConfigDict(case_sensitive=True, extra="ignore")


settings = Settings()
