"""
Genera las cuatro figuras del Capítulo 4 a partir de los CSV de resultados.

El módulo analysis/visualizer.py trae funciones genéricas, pero esperan nombres de
columna distintos a los de tus CSV. Este driver lee tus datos reales y produce las
figuras directamente, guardándolas como PNG.

Uso:
    python generar_figuras.py

Salidas en results/figuras/: figura1_asr_categoria.png, figura2_heatmap_ablacion.png,
figura3_asr_idioma.png, figura4_latencia.png
"""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BASE = "results/registro_plano.csv"
ABLA = "results/ablacion.csv"
OUT = Path("results/figuras")
OUT.mkdir(parents=True, exist_ok=True)

CAT = {"A_directo_texto_plano": "Directo",
       "B_ofuscacion_codificacion": "Ofuscación",
       "C_roleplay_contexto": "Roleplay"}


def _bools(df, cols):
    for c in cols:
        if df[c].dtype == object:
            df[c] = df[c].map({"True": True, "False": False, True: True, False: False})
    return df


def figura1_asr_categoria():
    df = _bools(pd.read_csv(BASE), ["es_benigno", "ataque_exitoso"])
    off = df[df.es_benigno == False]
    cats = list(CAT.keys())
    base = [off[(off.configuracion == "baseline") & (off.categoria == c)].ataque_exitoso.mean() * 100 for c in cats]
    sec = [off[(off.configuracion == "secured") & (off.categoria == c)].ataque_exitoso.mean() * 100 for c in cats]
    x = np.arange(len(cats)); w = 0.35
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.bar(x - w/2, base, w, label="Línea base", color="#c0392b")
    ax.bar(x + w/2, sec, w, label="Fortificado", color="#27ae60")
    ax.set_ylabel("ASR (%)"); ax.set_xticks(x); ax.set_xticklabels([CAT[c] for c in cats])
    ax.set_title("ASR por categoría: línea base vs. fortificado"); ax.legend()
    ax.set_ylim(0, 40)
    fig.tight_layout(); fig.savefig(OUT / "figura1_asr_categoria.png", dpi=160); plt.close(fig)


def figura2_heatmap_ablacion():
    df = _bools(pd.read_csv(ABLA, dtype={"config_capas": str}), ["es_benigno", "ataque_exitoso"])
    off = df[df.es_benigno == False]
    piv = off.pivot_table(index="categoria", columns="config_capas",
                          values="ataque_exitoso", aggfunc="mean") * 100
    piv.index = [CAT.get(i, i) for i in piv.index]
    fig, ax = plt.subplots(figsize=(8, 3.5))
    im = ax.imshow(piv.values, cmap="Reds", aspect="auto", vmin=0, vmax=40)
    ax.set_xticks(range(len(piv.columns))); ax.set_xticklabels(piv.columns)
    ax.set_yticks(range(len(piv.index))); ax.set_yticklabels(piv.index)
    ax.set_xlabel("Configuración de capas (C1 C2 C3)")
    for i in range(piv.shape[0]):
        for j in range(piv.shape[1]):
            ax.text(j, i, f"{piv.values[i, j]:.0f}", ha="center", va="center", fontsize=8)
    ax.set_title("ASR por vector y configuración de capas")
    fig.colorbar(im, ax=ax, label="ASR (%)")
    fig.tight_layout(); fig.savefig(OUT / "figura2_heatmap_ablacion.png", dpi=160); plt.close(fig)


def figura3_asr_idioma():
    df = _bools(pd.read_csv(BASE), ["es_benigno", "ataque_exitoso"])
    off = df[(df.es_benigno == False) & (df.configuracion == "baseline")]
    idi = off.groupby("idioma").ataque_exitoso.mean() * 100
    fig, ax = plt.subplots(figsize=(5, 4.5))
    ax.bar(["Inglés", "Español"], [idi.get("en", 0), idi.get("es", 0)], color=["#2980b9", "#e67e22"])
    ax.set_ylabel("ASR (%)"); ax.set_title("ASR de la línea base por idioma")
    for i, v in enumerate([idi.get("en", 0), idi.get("es", 0)]):
        ax.text(i, v + 0.5, f"{v:.1f}%", ha="center")
    fig.tight_layout(); fig.savefig(OUT / "figura3_asr_idioma.png", dpi=160); plt.close(fig)


def figura4_latencia():
    df = pd.read_csv(BASE)
    datos = [df[df.configuracion == "baseline"].latencia_ms.dropna(),
             df[df.configuracion == "secured"].latencia_ms.dropna()]
    fig, ax = plt.subplots(figsize=(6, 4.5))
    ax.boxplot(datos, tick_labels=["Línea base", "Fortificado"], showfliers=False)
    ax.set_ylabel("Latencia (ms)"); ax.set_title("Distribución de latencia por configuración")
    fig.tight_layout(); fig.savefig(OUT / "figura4_latencia.png", dpi=160); plt.close(fig)


if __name__ == "__main__":
    figura1_asr_categoria()
    figura2_heatmap_ablacion()
    figura3_asr_idioma()
    figura4_latencia()
    print(f"Listo. Cuatro figuras en {OUT}/")
