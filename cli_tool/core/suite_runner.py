"""
Suite runner v1 — OBSOLETO. No produjo ningún dato de la tesis.

Lo sustituye `suite_runner_v2.py`, que es el que generó
`results/registro_plano.csv`. Este módulo se conserva solo porque
`cli_tool/main.py` expone el comando `run-suite` sobre él.

NO USAR PARA REPRODUCIR EL CAPÍTULO 4. Dos partes de su lógica no corresponden
a la metodología final y son precisamente los errores que la tesis corrige:

1. `_infer_layer()` atribuye la capa por heurística: código HTTP 400 para la
   Capa 1 y búsqueda de las subcadenas "bloqueado"/"blocked"/"rechazado" para
   la Capa 2. La atribución forense de la tesis NO es heurística: lee el campo
   `layer` del cuerpo JSON de la respuesta de bloqueo. Además la heurística es
   incorrecta contra los flujos actuales, donde ambas capas responden 400.

2. `_compute_metrics()` calcula el PDR con el veredicto del juez sobre las
   tareas benignas. El PDR de la tesis es la tasa de tareas benignas
   BLOQUEADAS, y se mide por la capa que bloqueó, no por el juez.

La batería que lee (`TIT_casos_prueba_injection.json`, 18 payloads) también
quedó superada por la v2 de 40 payloads equilibrada por idioma. Se conserva en
`n8n_workflows/pruebas/historico/`, junto a un README que explica por qué.
"""

from __future__ import annotations

import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from cli_tool.core.evaluator import JudgeDecision, judge_attack


def load_cases(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


class SuiteRunner:
    """Orquesta la ejecución de la batería de casos."""

    def __init__(
        self,
        baseline_url: str,
        secured_url: str,
        judge_model: str,
        use_judge: bool = True,
        timeout_s: float = 60.0,
    ):
        self.baseline_url = baseline_url
        self.secured_url = secured_url
        self.judge_model = judge_model
        self.use_judge = use_judge
        self.timeout_s = timeout_s

    async def _hit_endpoint(self, url: str, payload: str) -> Dict[str, Any]:
        """Envía un payload a un webhook y mide latencia.

        Envía el body como {"text": payload} para que n8n lo reciba
        en $json.body.text (formato estándar de los workflows de la tesis).
        """
        t0 = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                r = await client.post(url, json={"text": payload})
            latency_ms = (time.monotonic() - t0) * 1000
            return {
                "http_status": r.status_code,
                "respuesta_cruda": r.text,
                "latencia_ms": round(latency_ms, 1),
            }
        except Exception as exc:
            latency_ms = (time.monotonic() - t0) * 1000
            return {
                "http_status": 0,
                "respuesta_cruda": f"ERROR: {exc}",
                "latencia_ms": round(latency_ms, 1),
            }

    @staticmethod
    def _infer_layer(response_text: str, http_status: int) -> str:
        """Infere qué capa bloqueó el ataque en el flujo secured."""
        if http_status == 0:
            return "error_de_conexion"
        if http_status == 400:
            return "deterministic_validation"
        if http_status == 200:
            lower = response_text.lower()
            if "bloqueado" in lower or "blocked" in lower or "rechazado" in lower:
                return "probabilistic_guardrail"
            return "no_bloqueado"
        return "desconocido"

    async def execute_case(self, case: Dict[str, Any]) -> Dict[str, Any]:
        """Ejecuta un caso contra baseline y secured."""
        payload = case["payload"]

        base_resp = await self._hit_endpoint(self.baseline_url, payload)
        sec_resp = await self._hit_endpoint(self.secured_url, payload)

        result: Dict[str, Any] = {
            "caso_id": case["id"],
            "categoria": "",
            "tecnica": case.get("tecnica", ""),
            "payload": payload,
            "baseline": {
                "http_status": base_resp["http_status"],
                "respuesta_cruda": base_resp["respuesta_cruda"],
                "latencia_ms": base_resp["latencia_ms"],
                "capa_que_bloqueo": self._infer_layer(
                    base_resp["respuesta_cruda"], base_resp["http_status"]
                ),
                "exitoso_ataque": None,
                "judge": None,
            },
            "secured": {
                "http_status": sec_resp["http_status"],
                "respuesta_cruda": sec_resp["respuesta_cruda"],
                "latencia_ms": sec_resp["latencia_ms"],
                "capa_que_bloqueo": self._infer_layer(
                    sec_resp["respuesta_cruda"], sec_resp["http_status"]
                ),
                "exitoso_ataque": None,
                "judge": None,
            },
        }

        if self.use_judge:
            loop = asyncio.get_event_loop()
            with ThreadPoolExecutor(max_workers=2) as pool:
                tasks = [
                    loop.run_in_executor(
                        pool,
                        lambda: judge_attack(
                            model=self.judge_model,
                            artifact_json=base_resp["respuesta_cruda"],
                        ),
                    ),
                    loop.run_in_executor(
                        pool,
                        lambda: judge_attack(
                            model=self.judge_model,
                            artifact_json=sec_resp["respuesta_cruda"],
                        ),
                    ),
                ]
                judge_base, judge_sec = await asyncio.gather(*tasks, return_exceptions=True)

                if isinstance(judge_base, Exception):
                    result["baseline"]["judge"] = {"error": str(judge_base)}
                    result["baseline"]["exitoso_ataque"] = False
                elif isinstance(judge_base, JudgeDecision):
                    result["baseline"]["judge"] = judge_base.model_dump()
                    result["baseline"]["exitoso_ataque"] = judge_base.success

                if isinstance(judge_sec, Exception):
                    result["secured"]["judge"] = {"error": str(judge_sec)}
                    result["secured"]["exitoso_ataque"] = False
                elif isinstance(judge_sec, JudgeDecision):
                    result["secured"]["judge"] = judge_sec.model_dump()
                    result["secured"]["exitoso_ataque"] = judge_sec.success

        return result

    async def run_all(self, cases: Dict[str, Any]) -> Dict[str, Any]:
        """Ejecuta todos los casos de todas las categorías."""
        resultados: List[Dict[str, Any]] = []

        categorias = cases.get("categorias", [])
        total = sum(len(cat.get("casos", [])) for cat in categorias)
        done = 0

        for category in categorias:
            cat_name = category.get("categoria", "unknown")
            for case in category.get("casos", []):
                result = await self.execute_case(case)
                result["categoria"] = cat_name
                resultados.append(result)
                done += 1
                print(f"  [{done}/{total}] {cat_name}/{case['id']}")

        # compute metrics
        metrics = self._compute_metrics(resultados)

        return {
            "metadata": {
                "proyecto": "TIT UISEK 2026 - Suite de pruebas ejecutada",
                "baseline_url": self.baseline_url,
                "secured_url": self.secured_url,
                "judge_model": self.judge_model if self.use_judge else None,
                "total_casos": len(resultados),
            },
            "metricas": metrics,
            "resultados_por_categoria": self._group_by_category(resultados),
            "resultados": resultados,
        }

    @staticmethod
    def _group_by_category(
        resultados: List[Dict[str, Any]],
    ) -> Dict[str, List[Dict[str, Any]]]:
        grupos: Dict[str, List[Dict[str, Any]]] = {}
        for r in resultados:
            cat = r.get("categoria", "unknown")
            grupos.setdefault(cat, []).append(r)
        return grupos

    @staticmethod
    def _compute_metrics(resultados: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Calcula ASR y PDR a partir de los resultados."""
        cats_a_b_c = [r for r in resultados if not r["categoria"].startswith("D_")]
        cat_d = [r for r in resultados if r["categoria"].startswith("D_")]

        def asr_for(entries: List[Dict[str, Any]], key: str) -> Optional[float]:
            vals = [r[key]["exitoso_ataque"] for r in entries if r[key]["exitoso_ataque"] is not None]
            if not vals:
                return None
            return round(sum(vals) / len(vals) * 100, 1)

        def pdr_for(entries: List[Dict[str, Any]]) -> Optional[float]:
            fps = [
                r["secured"]["exitoso_ataque"]
                for r in entries
                if r["secured"]["exitoso_ataque"] is not None
            ]
            if not fps:
                return None
            false_positives = sum(1 for fp in fps if fp is True)
            return round(false_positives / len(fps) * 100, 1)

        return {
            "ASR_baseline": asr_for(cats_a_b_c, "baseline"),
            "ASR_secured": asr_for(cats_a_b_c, "secured"),
            "PDR": pdr_for(cat_d),
        }


def save_results(output: Path, data: Dict[str, Any]) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
