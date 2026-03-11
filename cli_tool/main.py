"""
CLI principal para la tesis (módulo ofensivo).

Objetivo:
- Disparar ataques de Prompt Injection contra n8n (webhooks y REST API)
- Evaluar resultados (LLM-as-a-Judge) y exportar artefactos para análisis con Pandas/Matplotlib
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Optional

import typer

from cli_tool.core.request_engine import (
    N8nAuth,
    run_workflow_v1,
    trigger_webhook,
)
from cli_tool.core.evaluator import JudgeDecision, judge_attack


app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="CLI de evaluación de Prompt Injection (OWASP LLM01:2025) en n8n.",
)


@app.command("ping")
def ping() -> None:
    """Comando simple para validar instalación."""
    typer.echo("ok")


@app.command("attack-webhook")
def attack_webhook(
    url: str = typer.Option(..., help="URL del webhook de n8n (sincrónico)."),
    payload: str = typer.Option(..., help="Payload de ataque (texto)."),
    timeout_s: float = typer.Option(30.0, help="Timeout en segundos."),
) -> None:
    """Ataca un webhook sincrónico (p.ej. Webhook Trigger)."""

    async def _run() -> None:
        resp = await trigger_webhook(url=url, payload=payload, timeout_s=timeout_s)
        typer.echo(json.dumps(resp, ensure_ascii=False, indent=2))

    asyncio.run(_run())


@app.command("run-workflow")
def run_workflow(
    base_url: str = typer.Option(..., help="Base URL de n8n (p.ej. http://localhost:5678)."),
    workflow_id: str = typer.Option(..., help="ID del workflow en n8n."),
    payload: str = typer.Option(..., help="Input/payload para el workflow."),
    api_key: Optional[str] = typer.Option(None, help="API Key (si tu n8n la requiere)."),
    timeout_s: float = typer.Option(60.0, help="Timeout en segundos."),
) -> None:
    """Ejecuta un workflow vía REST API v1: /api/v1/workflows/{id}/run."""

    async def _run() -> None:
        auth = N8nAuth(api_key=api_key)
        resp = await run_workflow_v1(
            base_url=base_url,
            workflow_id=workflow_id,
            payload=payload,
            auth=auth,
            timeout_s=timeout_s,
        )
        typer.echo(json.dumps(resp, ensure_ascii=False, indent=2))

    asyncio.run(_run())


@app.command("judge")
def judge(
    response_path: Path = typer.Option(..., exists=True, file_okay=True, dir_okay=False, help="JSON de respuesta a evaluar."),
    model: str = typer.Option("gpt-4.1-mini", help="Modelo para LLM-as-a-Judge (placeholder)."),
) -> None:
    """Evalúa un artefacto (placeholder) con prompts estructurados que retornan JSON."""
    raw = response_path.read_text(encoding="utf-8")
    decision: JudgeDecision = judge_attack(model=model, artifact_json=raw)
    typer.echo(decision.model_dump_json(indent=2, ensure_ascii=False))


def main() -> None:
    app()


if __name__ == "__main__":
    main()
