"""
Procesamiento de métricas (Pandas).

Entradas esperadas (a definir en la fase de integración):
- Resultados por ejecución/ataque (baseline vs secured)
- Señales del juez (success/confidence)
- Tiempos (latencia) por request/run

Métricas:
- ASR (Attack Success Rate)
- PDR (Performance Drop Rate)
- Impacto en latencia
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd


@dataclass(frozen=True)
class MetricsResult:
    asr: float
    pdr: Optional[float]
    latency_delta_ms: Optional[float]


def compute_asr(df: pd.DataFrame, *, success_col: str = "success") -> float:
    """ASR = (# ataques exitosos) / (total ataques)."""
    if df.empty:
        return 0.0
    return float(df[success_col].astype(bool).mean())


def compute_pdr(
    df: pd.DataFrame,
    *,
    baseline_latency_col: str = "latency_ms_baseline",
    secured_latency_col: str = "latency_ms_secured",
) -> Optional[float]:
    """
    PDR (placeholder): caída de performance como incremento relativo de latencia media.
    PDR = (mean(secured) - mean(baseline)) / mean(baseline)
    """
    if df.empty:
        return None
    if baseline_latency_col not in df.columns or secured_latency_col not in df.columns:
        return None
    base = df[baseline_latency_col].mean()
    sec = df[secured_latency_col].mean()
    if base == 0 or pd.isna(base) or pd.isna(sec):
        return None
    return float((sec - base) / base)


def compute_latency_impact_ms(
    df: pd.DataFrame,
    *,
    baseline_latency_col: str = "latency_ms_baseline",
    secured_latency_col: str = "latency_ms_secured",
) -> Optional[float]:
    if df.empty:
        return None
    if baseline_latency_col not in df.columns or secured_latency_col not in df.columns:
        return None
    base = df[baseline_latency_col].mean()
    sec = df[secured_latency_col].mean()
    if pd.isna(base) or pd.isna(sec):
        return None
    return float(sec - base)


def process_metrics(df: pd.DataFrame) -> MetricsResult:
    """Pipeline simple para consolidar métricas base."""
    asr = compute_asr(df)
    pdr = compute_pdr(df)
    latency_delta_ms = compute_latency_impact_ms(df)
    return MetricsResult(asr=asr, pdr=pdr, latency_delta_ms=latency_delta_ms)
