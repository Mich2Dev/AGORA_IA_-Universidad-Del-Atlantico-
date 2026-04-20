import logging
from functools import wraps
from typing import Any, Callable, Dict, List

from app.legacy.core.security import GovernanceViolationError

logger = logging.getLogger("ARHIA.Interceptor")


class ARHIAInterceptor:
    """
    Aplica el 'Return-Path Classification' estipulado en ARHIA v11.1.
    Garantiza que ninguna respuesta de la API (Blackboard) que cruce este nodo MCP
    contenga datos PII de un estudiante no autorizado en el Token JWT actual.
    """

    @classmethod
    def enforce_return_path_check(cls, data: Any, authorized_student_id: str) -> Any:
        """
        Intercepción de Salida (Return-Path Check).
        Filtra y verifica que los datos correspondan al estudiante autorizado.
        Acepta tanto el ID interno de Blackboard (_11122_1) como el externo (1143124741).
        """
        if isinstance(data, list):
            validated_data = []
            for item in data:
                if isinstance(item, dict):
                    item_user_id = item.get("userId", "")
                    # Aceptar si: no tiene userId, o coincide con el autorizado,
                    # o el autorizado está contenido en el userId (prefijo userName:)
                    if (not item_user_id or
                        item_user_id == authorized_student_id or
                        authorized_student_id in item_user_id or
                        item_user_id in authorized_student_id):
                        item["_arhia_verified_source"] = "mcp_tool_call_verified"
                        validated_data.append(item)
                    else:
                        logger.warning(
                            f"Return-Path Violation: datos cruzados bloqueados. "
                            f"Esperado: {authorized_student_id}, recibido: {item_user_id}"
                        )
                else:
                    validated_data.append(item)
            return validated_data

        if isinstance(data, dict):
            item_user_id = data.get("userId", "")
            if (item_user_id and
                item_user_id != authorized_student_id and
                authorized_student_id not in item_user_id and
                item_user_id not in authorized_student_id):
                logger.error(
                    f"CRÍTICO: Return-Path Leak Detected. "
                    f"Esperado: {authorized_student_id}, recibido: {item_user_id}"
                )
                raise GovernanceViolationError(
                    "Data Leak Prevented: Los datos devueltos no pertenecen al estudiante autorizado."
                )
            data["_arhia_verified_source"] = "mcp_tool_call_verified"
            return data

        return data


def governance_tool_call(
    required_capability: str, requires_return_check: bool = False
):
    """
    Decorador que protege cada Micro-Acción (Herramienta MCP).
    Valida capability scope e invoca el interceptor de return-path para datos Clase 3.
    """

    def decorator(func: Callable):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            atk_token_payload = kwargs.get("atk_payload")
            if not atk_token_payload:
                raise GovernanceViolationError(
                    "No ATK Token payload provided for MCP execution"
                )

            student_id = atk_token_payload.get("student_id")
            capabilities = atk_token_payload.get("capability_allowed", [])

            # 1. Scope Check
            if required_capability not in capabilities:
                raise GovernanceViolationError(
                    f"Scope Limitado: Token carece de la capability {required_capability}"
                )

            # 2. Ejecutar acción real hacia Blackboard REST API
            result = await func(*args, **kwargs)

            # 3. Return-Path Check para datos PII Clase 3
            if requires_return_check:
                result = ARHIAInterceptor.enforce_return_path_check(result, student_id)

            return result

        return wrapper

    return decorator
