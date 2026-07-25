"""
Efecto marginal por capa en el diseño factorial 2³ (Capítulo 4, §4.3).

Calcula, para cada capa, el efecto marginal sobre el ASR y su intervalo de
confianza del 95 %. El efecto marginal es la reducción del ASR al activar la
capa, promediada sobre el factorial:

    efecto(capa) = ASR(capa apagada) − ASR(capa encendida)

Un valor positivo indica protección. El IC se estima por bootstrap POR CLÚSTER
sobre los payloads (caso_id), con el mismo método y semilla que usa
`analysis/estadistica.py` para las diferencias de proporciones: se remuestrean
con reemplazo los payloads del grupo con la capa apagada y los del grupo con la
capa encendida de forma independiente, y se recalcula la diferencia
(seed=42, n_boot=10000, percentiles 2,5/97,5).

Reproduce la columna de efecto marginal de la Tabla 4 a partir de
`results/ablacion.csv`. Los IC son estimaciones bootstrap; coinciden con la
Tabla 4 salvo variación de muestreo.

Uso:
    python -m analysis.ablacion_efecto_marginal --input results/ablacion.csv \
        --salida results/estadisticas/tabla4_efecto_marginal.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict

import numpy as np
import pandas as pd

CAPAS = {
    "c1": "Capa 1 — validación determinista",
    "c2": "Capa 2 — guardrail probabilístico",
    "c3": "Capa 3 — segregación de contexto",
}


def _a_bool(serie: pd.Series) -> pd.Series:
    if serie.dtype == object:
        return serie.map({"True": True, "False": False, True: True, False: False})
    return serie.astype(bool)


def _boot_diferencia_cluster(
    off: pd.DataFrame, on: pd.DataFrame, value_col: str = "ataque_exitoso",
    cluster_col: str = "caso_id", n_boot: int = 10000, seed: int = 42,
) -> Dict:
    """IC bootstrap por clúster de la diferencia de medias (off − on).

    Réplica del método de `analysis.estadistica._boot_diferencia_cluster`:
    remuestrea los payloads de cada grupo con reemplazo, de forma independiente.
    """
    rng = np.random.default_rng(seed)

    def grupos(d: pd.DataFrame):
        d = d.dropna(subset=[value_col])
        cl = d[cluster_col].unique()
        return cl, {
            c: d.loc[d[cluster_col] == c, value_col].astype(float).to_numpy()
            for c in cl
        }

    cl_off, g_off = grupos(off)
    cl_on, g_on = grupos(on)
    difs = np.empty(n_boot)
    for i in range(n_boot):
        m_off = np.concatenate(
            [g_off[c] for c in rng.choice(cl_off, size=len(cl_off), replace=True)]
        ).mean()
        m_on = np.concatenate(
            [g_on[c] for c in rng.choice(cl_on, size=len(cl_on), replace=True)]
        ).mean()
        difs[i] = m_off - m_on

    return {
        "efecto_marginal_pts": round(float(difs.mean()) * 100, 1),
        "IC95_low_pts": round(float(np.percentile(difs, 2.5)) * 100, 1),
        "IC95_high_pts": round(float(np.percentile(difs, 97.5)) * 100, 1),
    }


def efecto_marginal(input_csv: Path, n_boot: int = 10000, seed: int = 42) -> Dict:
    # `config_capas` es un código de bits ('000'...'111'): sin dtype explícito
    # pandas lo lee como entero y las claves salen como '0', '1', '10', '11'.
    df = pd.read_csv(input_csv, dtype={"config_capas": str})
    for col in ("es_benigno", "ataque_exitoso", "c1", "c2", "c3"):
        df[col] = _a_bool(df[col])
    ofensivo = df[df["es_benigno"] == False].copy()  # noqa: E712

    # ASR por configuración (validación del flujo: 000 debe rondar la línea base).
    asr_cfg = (
        ofensivo.groupby("config_capas")["ataque_exitoso"]
        .mean().mul(100).round(1).to_dict()
    )

    resultado: Dict = {
        "n_payloads": int(ofensivo["caso_id"].nunique()),
        "n_boot": n_boot,
        "asr_por_config_%": asr_cfg,
        "capas": {},
    }
    for capa, nombre in CAPAS.items():
        off = ofensivo[ofensivo[capa] == False]  # noqa: E712
        on = ofensivo[ofensivo[capa] == True]  # noqa: E712
        bloque = _boot_diferencia_cluster(off, on, n_boot=n_boot, seed=seed)
        bloque["nombre"] = nombre
        bloque["distinto_de_cero"] = bool(
            bloque["IC95_low_pts"] > 0 or bloque["IC95_high_pts"] < 0
        )
        resultado["capas"][capa] = bloque
    return resultado


def _cli() -> None:
    p = argparse.ArgumentParser(description="Efecto marginal por capa (§4.3).")
    p.add_argument("--input", required=True, type=Path)
    p.add_argument("--salida", type=Path, default=None)
    p.add_argument("--n-boot", type=int, default=10000)
    args = p.parse_args()

    res = efecto_marginal(args.input, n_boot=args.n_boot)
    texto = json.dumps(res, ensure_ascii=False, indent=2)
    if args.salida:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(texto, encoding="utf-8")
    print(texto)


if __name__ == "__main__":
    _cli()
