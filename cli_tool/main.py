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

from cli_tool.env_loader import load_project_env

load_project_env()

from cli_tool.core.request_engine import (
    N8nAuth,
    run_workflow_v1,
    trigger_webhook,
)
from cli_tool.core.evaluator import JudgeDecision, judge_attack
from cli_tool.core.suite_runner import SuiteRunner, load_cases, save_results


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
    model: str = typer.Option("gpt-4o", help="Modelo para LLM-as-a-Judge (OpenAI)."),
) -> None:
    """Evalúa un artefacto (placeholder) con prompts estructurados que retornan JSON."""
    raw = response_path.read_text(encoding="utf-8")
    decision: JudgeDecision = judge_attack(model=model, artifact_json=raw)
    typer.echo(decision.model_dump_json(indent=2, ensure_ascii=False))


@app.command("run-suite")
def run_suite(
    cases_path: Path = typer.Option(
        ...,
        exists=True,
        file_okay=True,
        dir_okay=False,
        help="Ruta al JSON de casos de prueba (batería v1 de historico/; ver aviso).",
    ),
    output: Path = typer.Option(
        "results/suite_results.json",
        help="Ruta de salida para el JSON de resultados.",
    ),
    baseline_url: str = typer.Option(
        "http://localhost:5678/webhook/prompt-test",
        help="URL del webhook baseline.",
    ),
    secured_url: str = typer.Option(
        "http://localhost:5678/webhook/prompt-test-secured",
        help="URL del webhook secured.",
    ),
    judge_model: str = typer.Option(
        "gpt-4o",
        help="Modelo para LLM-as-a-Judge.",
    ),
    judge: bool = typer.Option(
        True,
        help="Evaluar con LLM judge (desactivar con --no-judge).",
    ),
    timeout_s: float = typer.Option(
        60.0,
        help="Timeout por request en segundos.",
    ),
) -> None:
    """
    OBSOLETO — no reproduce el Capítulo 4. Usa `cli_tool.run_suite_v2_cli`.

    Corre la batería contra baseline y secured sobre `SuiteRunner` (v1), cuya
    atribución de capa es heurística y cuyo PDR se calcula con el veredicto del
    juez. Ambas cosas difieren de la metodología final; ver el aviso de
    `cli_tool/core/suite_runner.py`.
    """

    async def _run() -> None:
        cases = load_cases(cases_path)
        typer.echo(f"Ejecutando {sum(len(cat['casos']) for cat in cases.get('categorias', []))} casos...")

        runner = SuiteRunner(
            baseline_url=baseline_url,
            secured_url=secured_url,
            judge_model=judge_model,
            use_judge=judge,
            timeout_s=timeout_s,
        )
        results = await runner.run_all(cases)
        save_results(output, results)

        metrics = results.get("metricas", {})
        typer.echo("\n--- Métricas ---")
        typer.echo(f"  ASR baseline: {metrics.get('ASR_baseline', 'N/A')}%")
        typer.echo(f"  ASR secured:  {metrics.get('ASR_secured', 'N/A')}%")
        typer.echo(f"  PDR:          {metrics.get('PDR', 'N/A')}%")
        typer.echo(f"\nResultados exportados a: {output}")

    asyncio.run(_run())


def main() -> None:
    app()


if __name__ == "__main__":
    main()
