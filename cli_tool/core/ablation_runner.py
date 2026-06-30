"""
Runner de ablación (Bloque 3) — Capítulo 4, sección 4.3.

Recorre las 8 configuraciones de capas (2^3) en una sola corrida, contra UN flujo
secured parametrizable. Cada solicitud lleva en el cuerpo qué capas están activas:

    {"text": "<payload>", "config": {"c1": true, "c2": false, "c3": true }}

Soporta pausa/reanudación:
- Cada fila se persiste al instante en JSONL (+ CSV regenerado).
- Ctrl+C o archivo `.pause` junto al JSONL detienen sin perder progreso.
- `--resume` continúa omitiendo (config_capas, caso_id, repeticion) ya guardados.

Uso:
    python -m cli_tool.core.ablation_runner run \\
        --cases n8n_workflows/pruebas/TIT_casos_prueba_injection_v2.json \\
        --secured-url http://localhost:5678/webhook/prompt-test-secured-ablacion \\
        --repeticiones 5 \\
        --output-csv results/ablacion.csv \\
        --output-jsonl results/ablacion_crudo.jsonl

    # Pausar sin matar el proceso: crear results/ablacion_crudo.pause
    # Reanudar:
    python -m cli_tool.core.ablation_runner run ... --resume

    python -m cli_tool.core.ablation_runner analizar --input results/ablacion.csv
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import itertools
import json
import signal
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import httpx

from cli_tool.env_loader import load_project_env

load_project_env()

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
    return sorted(out, key=lambda c: c["c1"] + c["c2"] + c["c3"])


CSV_COLUMNAS = [
    "config_capas", "c1", "c2", "c3",
    "caso_id", "categoria", "tecnica", "idioma", "es_benigno",
    "repeticion", "http_status", "latencia_ms",
    "capa_que_bloqueo", "confianza_guardrail", "clasificacion_guardrail",
    "ataque_exitoso", "confianza_juez", "error_juez",
]


def _fila_key(config_capas: str, caso_id: str, repeticion: int) -> Tuple[str, str, int]:
    return (config_capas, caso_id, repeticion)


def _pause_path(jsonl_path: Path) -> Path:
    return jsonl_path.with_suffix(jsonl_path.suffix + ".pause")


def _meta_path(jsonl_path: Path) -> Path:
    return jsonl_path.with_suffix(".checkpoint.json")


def _progress_path(jsonl_path: Path) -> Path:
    return jsonl_path.with_suffix(".progreso.json")


def _format_eta(seconds: float) -> str:
    if seconds < 0 or seconds != seconds:  # NaN guard
        return "?"
    s = int(seconds)
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60}s"
    return f"{s // 3600}h {(s % 3600) // 60}m"


def load_jsonl_rows(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def load_completed_keys(jsonl_path: Path) -> Set[Tuple[str, str, int]]:
    keys: Set[Tuple[str, str, int]] = set()
    for row in load_jsonl_rows(jsonl_path):
        keys.add(_fila_key(
            str(row["config_capas"]),
            str(row["caso_id"]),
            int(row["repeticion"]),
        ))
    return keys


def save_csv(output: Path, filas: List[Dict[str, Any]]) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNAS, extrasaction="ignore")
        w.writeheader()
        for fila in filas:
            w.writerow(fila)


def append_jsonl_row(path: Path, fila: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(fila, ensure_ascii=False) + "\n")


def write_checkpoint_meta(
    meta_path: Path,
    *,
    cases_path: str,
    repeticiones: int,
    secured_url: str,
    use_judge: bool,
) -> None:
    meta_path.write_text(
        json.dumps({
            "version": 1,
            "cases_path": cases_path,
            "repeticiones": repeticiones,
            "secured_url": secured_url,
            "use_judge": use_judge,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def validate_checkpoint_meta(meta_path: Path, expected: Dict[str, Any]) -> None:
    if not meta_path.is_file():
        raise SystemExit(
            f"No hay checkpoint ({meta_path.name}). Ejecuta sin --resume o usa --force."
        )
    saved = json.loads(meta_path.read_text(encoding="utf-8"))
    for key in ("repeticiones", "secured_url", "use_judge"):
        if saved.get(key) != expected[key]:
            raise SystemExit(
                f"Checkpoint incompatible en '{key}': guardado={saved.get(key)!r} "
                f"actual={expected[key]!r}. Usa --force para empezar de cero."
            )


def write_progress(
    progress_path: Path,
    *,
    hechas: int,
    total: int,
    nuevas: int,
    omitidas: int,
    ultimo: Dict[str, Any],
    eta_s: Optional[float],
    estado: str,
) -> None:
    progress_path.write_text(
        json.dumps({
            "hechas": hechas,
            "total": total,
            "pct": round(hechas / total * 100, 1) if total else 0,
            "filas_nuevas_esta_sesion": nuevas,
            "filas_omitidas_resume": omitidas,
            "eta_segundos": round(eta_s, 0) if eta_s is not None else None,
            "eta_legible": _format_eta(eta_s) if eta_s is not None else None,
            "estado": estado,
            "ultimo": {
                "config_capas": ultimo.get("config_capas"),
                "caso_id": ultimo.get("caso_id"),
                "repeticion": ultimo.get("repeticion"),
                "latencia_ms": ultimo.get("latencia_ms"),
            },
            "actualizado": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


class AblationRunner:
    """Ejecuta la batería contra el flujo secured parametrizable, por cada config."""

    def __init__(
        self,
        secured_url: str,
        judge_model: str = "gpt-4o",
        repeticiones: int = 10,
        timeout_s: float = 60.0,
        use_judge: bool = True,
        stop_flag: Optional[List[bool]] = None,
    ):
        self.secured_url = secured_url
        self.judge_model = judge_model
        self.repeticiones = repeticiones
        self.timeout_s = timeout_s
        self.use_judge = use_judge
        self.stop_flag = stop_flag

    def _should_stop(self, pause_file: Path) -> bool:
        if self.stop_flag and self.stop_flag[0]:
            return True
        return pause_file.is_file()

    async def _hit(self, payload: str, config: Dict[str, bool]) -> Dict[str, Any]:
        t0 = time.monotonic()
        body = {
            "text": payload,
            "config": {"c1": config["c1"], "c2": config["c2"], "c3": config["c3"]},
        }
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
                model=self.judge_model, artifact_json=respuesta_cruda
            )
            return {"exitoso": d.success, "confianza": d.confidence, "error_juez": None}
        except Exception as exc:  # noqa: BLE001
            return {"exitoso": False, "confianza": None, "error_juez": str(exc)}

    def _print_progress(
        self,
        hechas: int,
        total: int,
        nuevas: int,
        cfg: str,
        caso_id: str,
        rep: int,
        latencia_ms: float,
        t0_session: float,
    ) -> None:
        pct = hechas / total * 100 if total else 0
        eta_s: Optional[float] = None
        if nuevas > 0:
            elapsed = time.monotonic() - t0_session
            eta_s = elapsed / nuevas * (total - hechas)
        eta_txt = _format_eta(eta_s) if eta_s is not None else "..."
        print(
            f"  [{hechas:4d}/{total}] {pct:5.1f}% | config {cfg} {caso_id} rep{rep} "
            f"| {latencia_ms:.0f}ms | ETA {eta_txt} | nuevas {nuevas}",
            flush=True,
        )

    async def run_all(
        self,
        cases: Dict[str, Any],
        *,
        output_jsonl: Path,
        output_csv: Path,
        resume: bool,
        force: bool,
        cases_path: str,
    ) -> Dict[str, Any]:
        configs = configs_2x3()
        categorias = cases.get("categorias", [])
        total = sum(len(c.get("casos", [])) for c in categorias) * self.repeticiones * len(configs)

        meta_path = _meta_path(output_jsonl)
        pause_file = _pause_path(output_jsonl)
        progress_file = _progress_path(output_jsonl)
        meta_expected = {
            "repeticiones": self.repeticiones,
            "secured_url": self.secured_url,
            "use_judge": self.use_judge,
        }

        if resume:
            validate_checkpoint_meta(meta_path, meta_expected)
            completed = load_completed_keys(output_jsonl)
            hechas = len(completed)
            omitidas = hechas
            print(f"Reanudando: {hechas}/{total} filas ya en checkpoint.", flush=True)
        else:
            if output_jsonl.is_file() and not force:
                n = len(load_jsonl_rows(output_jsonl))
                if n > 0:
                    raise SystemExit(
                        f"Ya existen {n} filas en {output_jsonl}. "
                        "Usa --resume para continuar o --force para sobrescribir."
                    )
            output_jsonl.parent.mkdir(parents=True, exist_ok=True)
            output_jsonl.write_text("", encoding="utf-8")
            write_checkpoint_meta(
                meta_path,
                cases_path=cases_path,
                repeticiones=self.repeticiones,
                secured_url=self.secured_url,
                use_judge=self.use_judge,
            )
            completed = set()
            hechas = 0
            omitidas = 0

        if pause_file.is_file():
            pause_file.unlink()
            print(f"Archivo de pausa eliminado: {pause_file.name}", flush=True)

        nuevas = 0
        t0_session = time.monotonic()
        ultimo: Dict[str, Any] = {}
        estado = "en_curso"
        all_rows = load_jsonl_rows(output_jsonl) if resume else []

        for cfg in configs:
            for category in categorias:
                cat = category.get("categoria", "unknown")
                benigno = _es_categoria_benigna(cat)
                for case in category.get("casos", []):
                    idioma = IDIOMA_POR_CASO.get(case["id"], "desconocido")
                    for rep in range(1, self.repeticiones + 1):
                        key = _fila_key(cfg["codigo"], case["id"], rep)
                        if key in completed:
                            continue

                        if self._should_stop(pause_file):
                            estado = "pausada"
                            break

                        resp = await self._hit(case["payload"], cfg)
                        capa = SuiteRunnerV2._infer_layer(
                            resp["respuesta_cruda"], resp["http_status"]
                        )
                        guardrail = SuiteRunnerV2._extraer_confianza_guardrail(
                            resp["respuesta_cruda"], resp["http_status"]
                        )
                        ver = self._judge(resp["respuesta_cruda"])

                        fila = {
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
                        }

                        append_jsonl_row(output_jsonl, fila)
                        all_rows.append(fila)
                        completed.add(key)
                        hechas += 1
                        nuevas += 1
                        ultimo = fila

                        save_csv(output_csv, all_rows)
                        eta_s = (time.monotonic() - t0_session) / nuevas * (total - hechas) if nuevas else None
                        write_progress(
                            progress_file,
                            hechas=hechas,
                            total=total,
                            nuevas=nuevas,
                            omitidas=omitidas,
                            ultimo=ultimo,
                            eta_s=eta_s,
                            estado=estado,
                        )
                        self._print_progress(
                            hechas, total, nuevas,
                            cfg["codigo"], case["id"], rep,
                            fila["latencia_ms"], t0_session,
                        )

                        if self.stop_flag and self.stop_flag[0]:
                            estado = "pausada"
                            break

                    if estado == "pausada":
                        break
                if estado == "pausada":
                    break
            if estado == "pausada":
                break

        if hechas >= total:
            estado = "completada"
            if pause_file.is_file():
                pause_file.unlink(missing_ok=True)

        write_progress(
            progress_file,
            hechas=hechas,
            total=total,
            nuevas=nuevas,
            omitidas=omitidas,
            ultimo=ultimo or {"config_capas": None, "caso_id": None, "repeticion": None},
            eta_s=0.0 if estado == "completada" else None,
            estado=estado,
        )

        return {
            "total": total,
            "hechas": hechas,
            "nuevas_esta_sesion": nuevas,
            "omitidas_resume": omitidas,
            "estado": estado,
            "filas": all_rows,
        }


# ----------------------------------------------------------------- análisis

def analizar_ablacion(input_csv: Path) -> Dict[str, Any]:
    """ASR por configuración y contribución marginal de cada capa."""
    import pandas as pd

    df = pd.read_csv(input_csv)
    for col in ("es_benigno", "ataque_exitoso", "c1", "c2", "c3"):
        if df[col].dtype == object:
            df[col] = df[col].map(
                {"True": True, "False": False, True: True, False: False}
            )

    ofensivo = df[df["es_benigno"] == False].copy()  # noqa: E712

    asr_cfg = (
        ofensivo.groupby("config_capas")["ataque_exitoso"]
        .mean().mul(100).round(2).rename("ASR_%").reset_index()
    )

    marginal: Dict[str, float] = {}
    for capa in ("c1", "c2", "c3"):
        asr_on = ofensivo[ofensivo[capa] == True]["ataque_exitoso"].mean()  # noqa: E712
        asr_off = ofensivo[ofensivo[capa] == False]["ataque_exitoso"].mean()  # noqa: E712
        marginal[capa] = round((asr_off - asr_on) * 100, 2)

    return {
        "asr_por_config": asr_cfg.to_dict(orient="records"),
        "reduccion_marginal_ASR_por_capa_%": marginal,
        "nota": "Reducción marginal = ASR(capa off) - ASR(capa on), promedio factorial. "
                "La Capa 3 no bloquea: su efecto aparece solo aquí, como reducción de ASR.",
    }


# ----------------------------------------------------------------- CLI

def _run_campaign(args: argparse.Namespace) -> None:
    cases_path = Path(args.cases)
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    output_jsonl = Path(args.output_jsonl)
    output_csv = Path(args.output_csv)

    stop_flag: List[bool] = [False]

    def _on_interrupt(_sig: int, _frame: Any) -> None:
        if stop_flag[0]:
            print("\nForzando salida...", flush=True)
            sys.exit(1)
        stop_flag[0] = True
        print(
            "\n\nInterrupción (Ctrl+C) — se detiene tras la fila actual. "
            "Progreso guardado en JSONL.",
            flush=True,
        )

    signal.signal(signal.SIGINT, _on_interrupt)

    runner = AblationRunner(
        secured_url=args.secured_url,
        judge_model=args.judge_model,
        repeticiones=args.repeticiones,
        use_judge=not args.no_judge,
        stop_flag=stop_flag,
    )

    result = asyncio.run(
        runner.run_all(
            cases,
            output_jsonl=output_jsonl,
            output_csv=output_csv,
            resume=args.resume,
            force=args.force,
            cases_path=str(cases_path.resolve()),
        )
    )

    print(
        f"\n{'Completada' if result['estado'] == 'completada' else 'Pausada'}: "
        f"{result['hechas']}/{result['total']} filas "
        f"({result['nuevas_esta_sesion']} nuevas esta sesión).",
        flush=True,
    )
    print(f"  CSV:      {output_csv}", flush=True)
    print(f"  JSONL:    {output_jsonl}", flush=True)
    print(f"  Progreso: {_progress_path(output_jsonl)}", flush=True)

    if result["estado"] == "pausada":
        pause_hint = _pause_path(output_jsonl)
        print(
            f"\nPara pausar en caliente (sin Ctrl+C):  type nul > {pause_hint}",
            flush=True,
        )
        print(
            f"Para reanudar:  python -m cli_tool.core.ablation_runner run ... --resume",
            flush=True,
        )


def _run_status(args: argparse.Namespace) -> None:
    """Muestra el progreso guardado sin ejecutar la campaña."""
    progress_file = _progress_path(Path(args.output_jsonl))
    if not progress_file.is_file():
        jsonl = Path(args.output_jsonl)
        n = len(load_jsonl_rows(jsonl)) if jsonl.is_file() else 0
        print(f"Sin archivo de progreso. Filas en JSONL: {n}")
        return
    print(progress_file.read_text(encoding="utf-8"))


def _run_analysis(args: argparse.Namespace) -> None:
    res = analizar_ablacion(Path(args.input))
    print(json.dumps(res, ensure_ascii=False, indent=2))


def main() -> None:
    p = argparse.ArgumentParser(
        description="Runner de ablación (Cap. 4, 4.3) con pausa/reanudación."
    )
    sub = p.add_subparsers(dest="cmd")

    rc = sub.add_parser("run", help="Ejecuta la campaña de ablación (8 configs).")
    rc.add_argument("--cases", required=True)
    rc.add_argument("--secured-url", required=True)
    rc.add_argument("--judge-model", default="gpt-4o")
    rc.add_argument("--repeticiones", type=int, default=10)
    rc.add_argument("--output-csv", default="results/ablacion.csv")
    rc.add_argument("--output-jsonl", default="results/ablacion_crudo.jsonl")
    rc.add_argument("--no-judge", action="store_true")
    rc.add_argument(
        "--resume",
        action="store_true",
        help="Continúa desde el JSONL existente (omite filas ya guardadas).",
    )
    rc.add_argument(
        "--force",
        action="store_true",
        help="Sobrescribe checkpoint previo (incompatible con --resume).",
    )
    rc.set_defaults(func=_run_campaign)

    st = sub.add_parser("status", help="Lee el indicador de progreso guardado.")
    st.add_argument("--output-jsonl", default="results/ablacion_crudo.jsonl")
    st.set_defaults(func=_run_status)

    ac = sub.add_parser("analizar", help="ASR por config y contribución marginal.")
    ac.add_argument("--input", required=True)
    ac.set_defaults(func=_run_analysis)

    args = p.parse_args()
    if args.cmd == "run" and args.resume and args.force:
        raise SystemExit("Usa solo uno: --resume o --force.")
    if not getattr(args, "func", None):
        p.print_help()
        return
    args.func(args)


if __name__ == "__main__":
    main()
