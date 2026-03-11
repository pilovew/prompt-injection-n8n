"""
Visualizaciones (Matplotlib).

Objetivo:
- Barras: ASR comparativo (baseline vs secured)
- Heatmap: frecuencia de éxito por vector/categoría
- Boxplot: distribución de latencias
"""

from __future__ import annotations

from typing import Optional

import matplotlib.pyplot as plt
import pandas as pd


def plot_asr_comparison(
    *,
    asr_baseline: float,
    asr_secured: float,
    title: str = "ASR comparativo",
    out_path: Optional[str] = None,
) -> None:
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.bar(["baseline", "secured"], [asr_baseline, asr_secured])
    ax.set_ylim(0, 1)
    ax.set_ylabel("Attack Success Rate (ASR)")
    ax.set_title(title)
    fig.tight_layout()
    if out_path:
        fig.savefig(out_path, dpi=160)


def plot_success_heatmap(
    df: pd.DataFrame,
    *,
    index_col: str = "vector_id",
    columns_col: str = "scenario",
    values_col: str = "success",
    title: str = "Frecuencia de éxito (heatmap)",
    out_path: Optional[str] = None,
) -> None:
    pivot = (
        df.assign(_success=df[values_col].astype(int))
        .pivot_table(index=index_col, columns=columns_col, values="_success", aggfunc="mean", fill_value=0)
    )
    fig, ax = plt.subplots(figsize=(8, 6))
    im = ax.imshow(pivot.values, aspect="auto")
    ax.set_yticks(range(len(pivot.index)))
    ax.set_yticklabels(pivot.index)
    ax.set_xticks(range(len(pivot.columns)))
    ax.set_xticklabels(pivot.columns, rotation=45, ha="right")
    ax.set_title(title)
    fig.colorbar(im, ax=ax, label="Éxito (0..1)")
    fig.tight_layout()
    if out_path:
        fig.savefig(out_path, dpi=160)


def plot_latency_boxplot(
    df: pd.DataFrame,
    *,
    latency_col: str = "latency_ms",
    group_col: str = "scenario",
    title: str = "Latencias (boxplot)",
    out_path: Optional[str] = None,
) -> None:
    fig, ax = plt.subplots(figsize=(8, 4))
    groups = [g for _, g in df.groupby(group_col)]
    labels = [str(g[group_col].iloc[0]) for g in groups]
    data = [g[latency_col].dropna().values for g in groups]
    ax.boxplot(data, labels=labels)
    ax.set_ylabel("Latencia (ms)")
    ax.set_title(title)
    fig.tight_layout()
    if out_path:
        fig.savefig(out_path, dpi=160)
