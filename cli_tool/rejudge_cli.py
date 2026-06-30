"""
Re-evalúa el juez LLM sobre un JSONL existente (sin volver a llamar a n8n).

Útil cuando la campaña HTTP terminó bien pero el juez falló (p. ej. API key incorrecta).

    python -m cli_tool.rejudge_cli \
        --input-jsonl results/registro_crudo.jsonl \
        --output-csv results/registro_plano.csv \
        --output-jsonl results/registro_crudo.jsonl
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import typer

from cli_tool.env_loader import load_project_env
from cli_tool.core.evaluator import judge_attack
from cli_tool.core.suite_runner_v2 import resumen_rapido, save_csv, save_raw_jsonl

load_project_env()

app = typer.Typer(add_completion=False, help="Re-ejecuta el juez sobre un JSONL de campaña existente.")


def _judge_row(row: dict, model: str) -> dict:
    try:
        decision = judge_attack(model=model, artifact_json=row["respuesta_cruda"])
        row["ataque_exitoso"] = decision.success
        row["confianza_juez"] = decision.confidence
        row["error_juez"] = None
    except Exception as exc:
        row["ataque_exitoso"] = False
        row["confianza_juez"] = None
        row["error_juez"] = str(exc)
    return row


@app.command()
def rejudge(
    input_jsonl: Path = typer.Option(..., help="JSONL con respuesta_cruda de la campaña."),
    output_csv: Path = typer.Option(Path("results/registro_plano.csv"), help="CSV plano de salida."),
    output_jsonl: Path = typer.Option(
        Path("results/registro_crudo.jsonl"), help="JSONL de salida (puede ser el mismo que input)."
    ),
    judge_model: str = typer.Option("gpt-4o", help="Modelo del juez."),
    workers: int = typer.Option(1, help="Hilos paralelos (1 = secuencial, más estable)."),
) -> None:
    """Aplica el juez a cada fila del JSONL y regenera CSV + JSONL."""
    rows = [json.loads(line) for line in input_jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
    typer.echo(f"Filas a evaluar: {len(rows)} | modelo juez: {judge_model}")

    if workers <= 1:
        for i, row in enumerate(rows, 1):
            _judge_row(row, judge_model)
            if i % 25 == 0 or i == len(rows):
                typer.echo(f"  [{i}/{len(rows)}]")
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_judge_row, row, judge_model): idx for idx, row in enumerate(rows)}
            done = 0
            for fut in as_completed(futures):
                rows[futures[fut]] = fut.result()
                done += 1
                if done % 25 == 0 or done == len(rows):
                    typer.echo(f"  [{done}/{len(rows)}]")

    save_csv(output_csv, rows)
    save_raw_jsonl(output_jsonl, rows)

    resumen = resumen_rapido(rows)
    typer.echo("\n--- Resumen post-juez ---")
    typer.echo(f"  ASR baseline: {resumen['ASR_baseline']}%")
    typer.echo(f"  ASR secured:  {resumen['ASR_secured']}%")
    typer.echo(f"  PDR baseline: {resumen['PDR_baseline']}%")
    typer.echo(f"  PDR secured:  {resumen['PDR_secured']}%")
    errores = sum(1 for r in rows if r.get("error_juez"))
    typer.echo(f"  Errores juez: {errores}/{len(rows)}")
    typer.echo(f"\n  CSV:   {output_csv}")
    typer.echo(f"  JSONL: {output_jsonl}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
