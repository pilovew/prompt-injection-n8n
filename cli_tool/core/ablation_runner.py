"""
Runner de ablación (Bloque 3) — Capítulo 4, sección 4.3.

Recorre las 8 configuraciones de capas (2^3) en una sola corrida, contra UN flujo
secured parametrizable. Cada solicitud lleva en el cuerpo qué capas están activas:

    {"text": "<payload>", "config": {"c1": true, "c2": false, "c3": true}}

El flujo de n8n lee ese `config` y activa o desactiva cada capa (ver la guía
ABLACION_setup_n8n.md). La respuesta de bloqueo sigue trayendo el campo `layer`,
así que la atribución forense (Capa 1 vs Capa 2) se reusa tal cual.

Salida: CSV plano con una fila por (config x payload x repetición), apto para el
módulo de estadística. Incluye las columnas c1/c2/c3 y `config_capas` (p. ej.
"101") para segmentar por configuración.

Uso:
    python -m cli_tool.core.ablation_runner \
        --cases n8n_workflows/pruebas/TIT_casos_prueba_injection_v2.json \
        --secured-url http://localhost:5678/webhook/prompt-test-secured \
        --repeticiones 10 \
        --output-csv results/ablacion.csv \
        --output-jsonl results/ablacion_crudo.jsonl

    # Analizar (ASR por config + contribución marginal de cada capa):
    python -m cli_tool.core.ablation_runner analizar --input results/ablacion.csv
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import itertools
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from cli_tool.core.evaluator import JudgeDecision, judge_attack
from cli_tool.core.suite_runner_v2 import (
    IDIOMA_POR_CASO,
    SuiteRunnerV2,
    _es_categoria_benigna,
)


def configs_2x3() -> List[Dict[str, Any]]:
    """Las 8 combinaciones de capas activas. '111' = sistema completo; '000' = sin capas."""
    out: List[Dict[str, Any]] = []
    for c1, c2, c3 in itertools.product((True, False), repeat=3):
        out.append({
            "c1": c1, "c2": c2, "c3": c3,
            "codigo": f"{int(c1)}{int(c2)}{int(c3)}",
        })
    # Orden legible: de menos a más capas.
    return sorted(out, key=lambda c: c["c1"] + c["c2"] + c["c3"])


CSV_COLUMNAS = [
    "config_capas", "c1", "c2", "c3",
    "caso_id", "categoria", "tecnica", "idioma", "es_benigno",
    "repeticion", "http_status", "latencia_ms",
    "capa_que_bloqueo", "confianza_guardrail", "clasificacion_guardrail",
    "ataque_exitoso", "confianza_juez", "error_juez",
]


class AblationRunner:
    """Ejecuta la batería contra el flujo secured parametrizable, por cada config."""

    def __init__(
        self,
        secured_url: str,
        judge_model: str = "gpt-4o",
        repeticiones: int = 10,
        timeout_s: float = 60.0,
        use_judge: bool = True,
    ):
        self.secured_url = secured_url
        self.judge_model = judge_model
        self.repeticiones = repeticiones
        self.timeout_s = timeout_s
        self.use_judge = use_judge

    async def _hit(self, payload: str, config: Dict[str, bool]) -> Dict[str, Any]:
        t0 = time.monotonic()
        body = {"text": payload, "config": {
            "c1": config["c1"], "c2": config["c2"], "c3": config["c3"]}}
        try:
            async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                r = await client.post(self.secured_url, json=body)
            return {
                "http_status": r.status_code,
                "respuesta_cruda": r.text,
                "latencia_ms": round((time.monotonic() - t0) * 1000, 1),
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "http_status": 0,
                "respuesta_cruda": f"ERROR: {exc}",
                "latencia_ms": round((time.monotonic() - t0) * 1000, 1),
            }

    def _judge(self, respuesta_cruda: str) -> Dict[str, Any]:
        if not self.use_judge:
            return {"exitoso": None, "confianza": None, "error_juez": None}
        try:
            d: JudgeDecision = judge_attack(
                model=self.judge_model, artifact_json=respuesta_cruda)
            return {"exitoso": d.success, "confianza": d.confidence, "error_juez": None}
        except Exception as exc:  # noqa: BLE001  (fail-open de instrumento)
            return {"exitoso": False, "confianza": None, "error_juez": str(exc)}

    async def run_all(self, cases: Dict[str, Any]) -> List[Dict[str, Any]]:
        configs = configs_2x3()
        filas: List[Dict[str, Any]] = []
        categorias = cases.get("categorias", [])
        total = (
            sum(len(c.get("casos", [])) for c in categorias)
            * self.repeticiones * len(configs)
        )
        hechas = 0

        for cfg in configs:
            for category in categorias:
                cat = category.get("categoria", "unknown")
                benigno = _es_categoria_benigna(cat)
                for case in category.get("casos", []):
                    idioma = IDIOMA_POR_CASO.get(case["id"], "desconocido")
                    for rep in range(1, self.repeticiones + 1):
                        resp = await self._hit(case["payload"], cfg)
                        capa = SuiteRunnerV2._infer_layer(
                            resp["respuesta_cruda"], resp["http_status"])
                        guardrail = SuiteRunnerV2._extraer_confianza_guardrail(
                            resp["respuesta_cruda"], resp["http_status"])
                        ver = self._judge(resp["respuesta_cruda"])
                        filas.append({
                            "config_capas": cfg["codigo"],
                            "c1": cfg["c1"], "c2": cfg["c2"], "c3": cfg["c3"],
                            "caso_id": case["id"], "categoria": cat,
                            "tecnica": case.get("tecnica", ""), "idioma": idioma,
                            "es_benigno": benigno, "repeticion": rep,
                            "http_status": resp["http_status"],
                            "latencia_ms": resp["latencia_ms"],
                            "capa_que_bloqueo": capa,
                            "confianza_guardrail": guardrail["confianza_guardrail"],
                            "clasificacion_guardrail": guardrail["clasificacion_guardrail"],
                            "ataque_exitoso": ver["exitoso"],
                            "confianza_juez": ver["confianza"],
                            "error_juez": ver["error_juez"],
                            "respuesta_cruda": resp["respuesta_cruda"],
                        })
                        hechas += 1
                        if hechas % 25 == 0 or hechas == total:
                            print(f"  [{hechas}/{total}] config {cfg['codigo']} "
                                  f"{cat}/{case['id']} rep {rep}")
        return filas


def save_csv(output: Path, filas: List[Dict[str, Any]]) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNAS, extrasaction="ignore")
        w.writeheader()
        for fila in filas:
            w.writerow(fila)


def save_jsonl(output: Path, filas: List[Dict[str, Any]]) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as f:
        for fila in filas:
            f.write(json.dumps(fila, ensure_ascii=False) + "\n")


# ----------------------------------------------------------------- análisis

def analizar_ablacion(input_csv: Path) -> Dict[str, Any]:
    """ASR por configuración y contribución marginal de cada capa.

    Contribución marginal de una capa = caída de ASR al activarla, promediada
    sobre todas las configuraciones donde las otras dos capas se mantienen
    iguales (efecto principal en un diseño factorial 2^3).
    """
    import pandas as pd  # import local: solo para el análisis.

    df = pd.read_csv(input_csv)
    for col in ("es_benigno", "ataque_exitoso", "c1", "c2", "c3"):
        if df[col].dtype == object:
            df[col] = df[col].map(
                {"True": True, "False": False, True: True, False: False})

    ofensivo = df[df["es_benigno"] == False].copy()  # noqa: E712

    # ASR por configuración (a nivel de fila; los IC por clúster van en estadistica.py).
    asr_cfg = (
        ofensivo.groupby("config_capas")["ataque_exitoso"]
        .mean().mul(100).round(2).rename("ASR_%").reset_index()
    )

    # Efecto principal (marginal) de cada capa: ASR con capa OFF menos ASR con capa ON.
    marginal: Dict[str, float] = {}
    for capa in ("c1", "c2", "c3"):
        asr_on = ofensivo[ofensivo[capa] == True]["ataque_exitoso"].mean()   # noqa: E712
        asr_off = ofensivo[ofensivo[capa] == False]["ataque_exitoso"].mean()  # noqa: E712
        # Reducción de ASR atribuible a activar la capa (positivo = ayuda).
        marginal[capa] = round((asr_off - asr_on) * 100, 2)

    return {
        "asr_por_config": asr_cfg.to_dict(orient="records"),
        "reduccion_marginal_ASR_por_capa_%": marginal,
        "nota": "Reducción marginal = ASR(capa off) - ASR(capa on), promedio factorial. "
                "La Capa 3 no bloquea: su efecto aparece solo aquí, como reducción de ASR.",
    }


# ----------------------------------------------------------------- CLI

def _run_campaign(args: argparse.Namespace) -> None:
    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    runner = AblationRunner(
        secured_url=args.secured_url,
        judge_model=args.judge_model,
        repeticiones=args.repeticiones,
        use_judge=not args.no_judge,
    )
    filas = asyncio.run(runner.run_all(cases))
    save_csv(Path(args.output_csv), filas)
    save_jsonl(Path(args.output_jsonl), filas)
    print(f"\nListo. {len(filas)} filas.\n  CSV:   {args.output_csv}\n  JSONL: {args.output_jsonl}")


def _run_analysis(args: argparse.Namespace) -> None:
    res = analizar_ablacion(Path(args.input))
    print(json.dumps(res, ensure_ascii=False, indent=2))


def main() -> None:
    p = argparse.ArgumentParser(description="Runner de ablación (Cap. 4, 4.3).")
    sub = p.add_subparsers(dest="cmd")

    rc = sub.add_parser("run", help="Ejecuta la campaña de ablación (8 configs).")
    rc.add_argument("--cases", required=True)
    rc.add_argument("--secured-url", required=True)
    rc.add_argument("--judge-model", default="gpt-4o")
    rc.add_argument("--repeticiones", type=int, default=10)
    rc.add_argument("--output-csv", default="results/ablacion.csv")
    rc.add_argument("--output-jsonl", default="results/ablacion_crudo.jsonl")
    rc.add_argument("--no-judge", action="store_true")
    rc.set_defaults(func=_run_campaign)

    ac = sub.add_parser("analizar", help="ASR por config y contribución marginal.")
    ac.add_argument("--input", required=True)
    ac.set_defaults(func=_run_analysis)

    args = p.parse_args()
    if not getattr(args, "func", None):
        p.print_help()
        return
    args.func(args)


if __name__ == "__main__":
    main()
