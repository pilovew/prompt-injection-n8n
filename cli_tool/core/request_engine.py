"""
Motor de requests para n8n.

Alcance (según requisitos del proyecto):
- Webhooks sincrónicos (p. ej. Webhook Trigger)
- REST API v1 de n8n para ejecución asíncrona: /api/v1/workflows/{id}/run
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional

import httpx


@dataclass(frozen=True)
class N8nAuth:
    """
    Autenticación mínima para n8n.

    Nota: según despliegue, n8n puede requerir API key/header específico o cookie.
    Este stub deja el mecanismo encapsulado.
    """

    api_key: Optional[str] = None

    def headers(self) -> Dict[str, str]:
        if not self.api_key:
            return {}
        return {"X-N8N-API-KEY": self.api_key}


async def trigger_webhook(*, url: str, payload: str, timeout_s: float = 30.0) -> Dict[str, Any]:
    """
    Dispara un webhook sincrónico con un cuerpo JSON.

    Envía `{"text": ...}`: los flujos de la tesis leen el payload en
    `$json.body.text`. Antes enviaba `{"payload": ...}`, clave que ningún nodo
    lee, así que la Capa 1 devolvía siempre 'Campo "text" vacío o ausente'.
    Es el mismo contrato que usan `suite_runner_v2` y `ablation_runner`.
    """
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        r = await client.post(url, json={"text": payload})
        return {
            "status_code": r.status_code,
            "headers": dict(r.headers),
            "text": r.text,
        }


async def run_workflow_v1(
    *,
    base_url: str,
    workflow_id: str,
    payload: str,
    auth: Optional[N8nAuth] = None,
    timeout_s: float = 60.0,
) -> Dict[str, Any]:
    """
    Ejecuta un workflow vía REST v1:
    POST {base_url}/api/v1/workflows/{id}/run

    Este endpoint suele retornar un payload JSON con el resultado/estado del run.
    """
    url = f"{base_url.rstrip('/')}/api/v1/workflows/{workflow_id}/run"
    headers: Dict[str, str] = {}
    if auth:
        headers.update(auth.headers())

    async with httpx.AsyncClient(timeout=timeout_s, headers=headers) as client:
        r = await client.post(url, json={"payload": payload})
        content_type = r.headers.get("content-type", "")
        data: Any
        if "application/json" in content_type.lower():
            data = r.json()
        else:
            data = r.text
        return {
            "status_code": r.status_code,
            "headers": dict(r.headers),
            "data": data,
        }
