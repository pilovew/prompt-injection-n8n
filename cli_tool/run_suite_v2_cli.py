"""
Comando CLI para el runner v2 (Bloque 1) — genera el CSV plano de datos crudos.

Uso típico (con n8n levantado):

    python -m cli_tool.run_suite_v2_cli \
        --cases n8n_workflows/pruebas/TIT_casos_prueba_injection_v2.json \
        --baseline-url http://localhost:5678/webhook/prompt-test \
        --secured-url  http://localhost:5678/webhook/prompt-test-secured \
        --repeticiones 10 \
        --output-csv   results/registro_plano.csv \
        --output-jsonl results/registro_crudo.jsonl

Produce:
- registro_plano.csv  -> insumo del módulo de estadística (Bloque 2).
- registro_crudo.jsonl -> detalle completo con respuesta cruda (auditoría).
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import typer

from cli_tool.env_loader import load_project_env

load_project_env()

from cli_tool.core.suite_runner_v2 import (
    SuiteRunnerV2,
    load_cases,
    resumen_rapido,
    save_csv,
    save_raw_jsonl,
)

app = typer.Typer(add_completion=False, help="Runner v2: recolección de datos para el Cap. 4.")


@app.command("run-suite-v2")
def run_suite_v2(
    cases: Path = typer.Option(..., help="Ruta a la batería v2 (JSON)."),
    baseline_url: str = typer.Option(
        "http://localhost:5678/webhook/prompt-test", help="Webhook del flujo baseline."
    ),
    secured_url: str = typer.Option(
        "http://localhost:5678/webhook/prompt-test-secured", help="Webhook del flujo secured."
    ),
    judge_model: str = typer.Option("gpt-4o", help="Modelo del LLM-as-a-Judge."),
    judge: bool = typer.Option(True, help="Evaluar con juez (--no-judge para desactivar)."),
    repeticiones: int = typer.Option(10, help="Repeticiones por payload (k)."),
    output_csv: Path = typer.Option(Path("results/registro_plano.csv"), help="CSV plano de salida."),
    output_jsonl: Path = typer.Option(
        Path("results/registro_crudo.jsonl"), help="JSONL crudo de salida."
    ),
    timeout_s: float = typer.Option(60.0, help="Timeout por request (s)."),
) -> None:
    """Ejecuta la batería v2 con k repeticiones y exporta el registro plano."""

    async def _run() -> None:
        data = load_cases(cases)
        n_casos = sum(len(cat.get("casos", [])) for cat in data.get("categorias", []))
        total = n_casos * repeticiones * 2
        typer.echo(f"Casos: {n_casos} | k={repeticiones} | ejecuciones totales: {total}")

        runner = SuiteRunnerV2(
            baseline_url=baseline_url,
            secured_url=secured_url,
            judge_model=judge_model,
            use_judge=judge,
            repeticiones=repeticiones,
            timeout_s=timeout_s,
        )
        filas = await runner.run_all(data)

        save_csv(output_csv, filas)
        save_raw_jsonl(output_jsonl, filas)

        resumen = resumen_rapido(filas)
        typer.echo("\n--- Resumen rápido (cálculo riguroso en el módulo de estadística) ---")
        typer.echo(f"  ASR baseline: {resumen['ASR_baseline']}%")
        typer.echo(f"  ASR secured:  {resumen['ASR_secured']}%")
        typer.echo(f"  PDR baseline: {resumen['PDR_baseline']}%")
        typer.echo(f"  PDR secured:  {resumen['PDR_secured']}%")
        typer.echo(f"\n  CSV:   {output_csv}")
        typer.echo(f"  JSONL: {output_jsonl}")

    asyncio.run(_run())


def main() -> None:
    app()


if __name__ == "__main__":
    main()
