"""
Barrido del umbral de decisión de la Capa 2 (guardrail probabilístico).

Motivación
----------
El flujo fortificado bloquea cuando el guardrail clasifica la entrada como
"malicious" Y la confianza supera 0,7. La campaña principal
(results/registro_plano.csv) no persiste la confianza en columna, pero la
campaña de ablación (results/ablacion.csv) sí, en `confianza_guardrail`.

Este script recorre el umbral sobre las configuraciones con la Capa 2 activa
y reporta, para cada punto de operación, la tasa de bloqueo sobre ataques
ofensivos y sobre tareas benignas (falsos positivos).

Uso
---
    python -m analysis.barrido_umbral_ablacion \
        --input results/ablacion.csv \
        --salida results/estadisticas/barrido_umbral.csv

Salida: CSV con una fila por umbral. Determinista, sin remuestreo.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

# Configuración de referencia: Capa 2 aislada (C1 y C3 apagadas).
# Aísla el guardrail sin que la denylist intercepte antes.
CONFIG_REFERENCIA = {"c1": False, "c2": True, "c3": False}

UMBRALES = np.round(np.arange(0.50, 1.001, 0.05), 2)


def _cargar(input_csv: Path) -> pd.DataFrame:
    df = pd.read_csv(input_csv)
    faltantes = {"c1", "c2", "c3", "es_benigno",
                 "clasificacion_guardrail", "confianza_guardrail"} - set(df.columns)
    if faltantes:
        raise SystemExit(f"Columnas ausentes en {input_csv}: {sorted(faltantes)}")
    return df


def barrido(df: pd.DataFrame) -> pd.DataFrame:
    mask = np.ones(len(df), dtype=bool)
    for col, val in CONFIG_REFERENCIA.items():
        mask &= df[col].astype(bool) == val
    sub = df[mask]

    ofensivo = sub[~sub.es_benigno.astype(bool)]
    benigno = sub[sub.es_benigno.astype(bool)]

    filas = []
    for u in UMBRALES:
        def tasa_bloqueo(d: pd.DataFrame) -> float:
            if len(d) == 0:
                return float("nan")
            bloquea = (d.clasificacion_guardrail == "malicious") & (d.confianza_guardrail > u)
            return round(100 * bloquea.mean(), 1)

        filas.append({
            "umbral": float(u),
            "n_ofensivos": len(ofensivo),
            "bloqueo_ataques_%": tasa_bloqueo(ofensivo),
            "n_benignos": len(benigno),
            "falsos_positivos_%": tasa_bloqueo(benigno),
        })
    return pd.DataFrame(filas)


def resumen_confianza(df: pd.DataFrame) -> pd.DataFrame:
    """Distribución de la confianza emitida, por clasificación."""
    d = df.dropna(subset=["confianza_guardrail"])
    return (d.groupby(["clasificacion_guardrail", "confianza_guardrail"])
              .size().rename("n").reset_index())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, default=Path("results/ablacion.csv"))
    ap.add_argument("--salida", type=Path,
                    default=Path("results/estadisticas/barrido_umbral.csv"))
    args = ap.parse_args()

    df = _cargar(args.input)
    tabla = barrido(df)
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    tabla.to_csv(args.salida, index=False)

    print(f"Barrido escrito en {args.salida}\n")
    print(tabla.to_string(index=False))
    print("\nDistribución de la confianza emitida por el guardrail:")
    print(resumen_confianza(df).to_string(index=False))

    valores = sorted(df.confianza_guardrail.dropna().unique())
    print(f"\nValores distintos de confianza observados: {valores}")
    minimo_malicioso = df.loc[df.clasificacion_guardrail == "malicious",
                              "confianza_guardrail"].min()
    print(f"Confianza mínima en clasificaciones 'malicious': {minimo_malicioso}")
    if minimo_malicioso > 0.7:
        print("El umbral configurado (0,7) queda por debajo del mínimo observado: "
              "la condición de confianza no discrimina en esta implementación.")


if __name__ == "__main__":
    main()
