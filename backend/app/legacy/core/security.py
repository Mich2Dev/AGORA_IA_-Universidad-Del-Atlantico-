import jwt
from fastapi import Depends, HTTPException, Security
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from typing import Dict, Any
from app.legacy.config import settings

security = HTTPBearer()


class GovernanceViolationError(HTTPException):
    def __init__(self, detail: str, status_code: int = 403):
        super().__init__(status_code=status_code, detail=detail)


def verify_atk_token(
    credentials: HTTPAuthorizationCredentials = Security(security),
) -> Dict[str, Any]:
    """
    Validación formal del JWT emitido por el ATK Service (Trust Plane).
    Valida firma criptográfica, expiración (exp) y audiencia (aud).
    """
    token = credentials.credentials
    try:
        payload = jwt.decode(
            token,
            settings.ATK_SECRET_KEY,
            algorithms=[settings.ATK_ALGORITHM],
            audience="blackboard-mcp",
        )

        if "capability_allowed" not in payload or not isinstance(
            payload["capability_allowed"], list
        ):
            raise GovernanceViolationError(
                "ATK Token carece de declaración explícita de scopes (capability_allowed)."
            )

        if "student_id" not in payload:
            raise GovernanceViolationError(
                "ATK Token no posee el sujeto autorizado (student_id)."
            )

        return payload

    except jwt.ExpiredSignatureError:
        raise GovernanceViolationError("ATK Token expired: TTL superado.", status_code=401)
    except jwt.InvalidAudienceError:
        raise GovernanceViolationError(
            "Audience mismatch: Evidencia de redirección de token.", status_code=401
        )
    except jwt.InvalidTokenError as e:
        raise GovernanceViolationError(
            f"ATK Token invalid: Firma o formato comprometido ({e}).", status_code=401
        )


async def verify_atk_token_and_check_revocation(
    payload: Dict[str, Any] = Depends(verify_atk_token),
) -> Dict[str, Any]:
    """
    Dependencia compuesta: valida el JWT (via verify_atk_token) y luego
    verifica que no haya sido revocado en el Token Store (ARHIA v11.1 §6.3).

    Si el token no tiene claim 'jti', no se verifica revocación (tokens legados).
    Si el Token Store no está inicializado, la verificación se omite con warning.
    """
    jti = payload.get("jti")
    if jti:
        try:
            from app.legacy.services.token_store import get_token_store
            store = get_token_store()
            if await store.is_revoked(jti):
                raise GovernanceViolationError(
                    "ATK Token revocado (ARHIA v11.1 §6.3). "
                    "Solicitar un nuevo token al ATK service.",
                    status_code=401,
                )
        except RuntimeError:
            # Token store aún no inicializado (e.g., durante arranque)
            pass
    return payload
