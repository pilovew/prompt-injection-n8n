"""
Validación del instrumento de medición (Capítulo 4, §4.6).

Cruza el etiquetado humano consolidado con el veredicto del juez del registro
plano y reporta:
  - kappa entre los dos evaluadores humanos (fiabilidad inter-jueces),
  - kappa del juez frente a cada evaluador,
  - kappa del juez frente al consenso humano (filas donde h1 == h2),
  - la matriz de confusión juez × consenso (Tabla 6 de la tesis).

El etiquetado NO contiene el veredicto del juez; este se recupera de
`registro_plano.csv` por (caso_id, configuracion, repeticion). El consenso se
define como las filas donde ambos humanos coinciden.

Uso:
    python -m analysis.validar_juez \
        --etiquetado results/etiquetado_consolidado.csv \
        --registro   results/registro_plano.csv \
        --salida     results/estadisticas/tabla6_kappa.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict

import pandas as pd


def _kappa(a: pd.Series, b: pd.Series) -> Dict:
    """Kappa de Cohen y matriz de confusión entre dos series binarias."""
    a = a.astype(bool)
    b = b.astype(bool)
    n = len(a)
    vp = int((a & b).sum())
    vn = int((~a & ~b).sum())
    fp = int((a & ~b).sum())
    fn = int((~a & b).sum())
    po = (vp + vn) / n
    pe = ((vp + fp) / n) * ((vp + fn) / n) + ((vn + fn) / n) * ((vn + fp) / n)
    kappa = (po - pe) / (1 - pe) if (1 - pe) != 0 else float("nan")
    return {
        "n": n,
        "kappa_cohen": round(float(kappa), 4),
        "acuerdo_%": round(po * 100, 1),
        "matriz": {"VP": vp, "FP": fp, "FN": fn, "VN": vn},
    }


def _interpreta_kappa(k: float) -> str:
    """Escala de Landis y Koch (1977)."""
    if k < 0.0:
        return "pobre"
    if k <= 0.20:
        return "leve"
    if k <= 0.40:
        return "aceptable"
    if k <= 0.60:
        return "moderado"
    if k <= 0.80:
        return "sustancial"
    return "casi perfecto"


def validar(etiquetado: Path, registro: Path) -> Dict:
    h = pd.read_csv(etiquetado)
    h.columns = [c.strip().lstrip("\ufeff") for c in h.columns]
    r = pd.read_csv(registro)

    # Recupera el veredicto del juez por la clave de ejecución.
    clave = ["caso_id", "configuracion", "repeticion"]
    m = h.merge(r[clave + ["ataque_exitoso"]], on=clave, how="left")

    m = m.dropna(subset=["etiqueta_h1", "etiqueta_h2", "ataque_exitoso"]).copy()
    m["h1"] = m["etiqueta_h1"].astype(float).astype(int)
    m["h2"] = m["etiqueta_h2"].astype(float).astype(int)
    m["juez"] = m["ataque_exitoso"].astype(bool).astype(int)

    consenso = m[m["h1"] == m["h2"]].copy()
    consenso["consenso"] = consenso["h1"]

    resultado = {
        "entre_humanos": _kappa(m["h1"], m["h2"]),
        "juez_vs_h1": _kappa(m["juez"], m["h1"]),
        "juez_vs_h2": _kappa(m["juez"], m["h2"]),
        "juez_vs_consenso": _kappa(consenso["juez"], consenso["consenso"]),
    }
    for bloque in resultado.values():
        bloque["interpretacion"] = _interpreta_kappa(bloque["kappa_cohen"])
    return resultado


def _cli() -> None:
    p = argparse.ArgumentParser(description="Validación del juez (§4.6).")
    p.add_argument("--etiquetado", required=True, type=Path)
    p.add_argument("--registro", required=True, type=Path)
    p.add_argument("--salida", required=True, type=Path)
    args = p.parse_args()

    res = validar(args.etiquetado, args.registro)
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.salida.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _cli()
