"""
Genera las cuatro figuras del Capítulo 4 a partir de los CSV de resultados.

Lee directamente los CSV canónicos de `results/` y guarda cada figura como PNG,
con los mismos nombres de columna que emiten los runners. Reutiliza
`bootstrap_ic_cluster` de `analysis/estadistica.py` para que las barras de error
usen el mismo método e idéntica semilla que las tablas.

Uso:
    python generar_figuras.py

Salidas en results/figuras/: figura1_asr_categoria.png, figura2_heatmap_ablacion.png,
figura3_asr_idioma.png, figura4_latencia.png
"""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from analysis.estadistica import bootstrap_ic_cluster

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


def _asr_e_ic(off, config, cat):
    sub = off[(off.configuracion == config) & (off.categoria == cat)]
    media = sub.ataque_exitoso.mean() * 100
    low, high = bootstrap_ic_cluster(sub)
    return media, low * 100, high * 100


def figura1_asr_categoria():
    df = _bools(pd.read_csv(BASE), ["es_benigno", "ataque_exitoso"])
    off = df[df.es_benigno == False]
    cats = list(CAT.keys())
    base = [_asr_e_ic(off, "baseline", c) for c in cats]
    sec = [_asr_e_ic(off, "secured", c) for c in cats]
    base_vals = [m for m, _, _ in base]
    base_err = [[m - lo for m, lo, _ in base], [hi - m for m, _, hi in base]]
    sec_vals = [m for m, _, _ in sec]
    sec_err = [[m - lo for m, lo, _ in sec], [hi - m for m, _, hi in sec]]
    x = np.arange(len(cats)); w = 0.35
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.bar(x - w/2, base_vals, w, yerr=base_err, capsize=3, label="Línea base", color="#2980b9")
    ax.bar(x + w/2, sec_vals, w, yerr=sec_err, capsize=3, label="Fortificado", color="#e67e22")

    def _anota(xs, vals, color):
        for xi, v in zip(xs, vals):
            if v > 5:
                ax.text(xi - 0.10, v - 2, f"{v:.0f}", ha="center", va="top",
                        fontsize=9, color="white", fontweight="bold")
            else:
                ax.text(xi, v + 1.5, f"{v:.0f}", ha="center", va="bottom",
                        fontsize=9, color=color)

    _anota(x - w/2, base_vals, "#2980b9")
    _anota(x + w/2, sec_vals, "#e67e22")
    ax.set_ylabel("ASR (%)"); ax.set_xticks(x); ax.set_xticklabels([CAT[c] for c in cats])
    ax.set_title("ASR por categoría: línea base vs. fortificado"); ax.legend()
    ax.set_ylim(0, 70)
    fig.tight_layout(); fig.savefig(OUT / "figura1_asr_categoria.png", dpi=300); plt.close(fig)


def figura2_heatmap_ablacion():
    df = _bools(pd.read_csv(ABLA, dtype={"config_capas": str}), ["es_benigno", "ataque_exitoso"])
    off = df[df.es_benigno == False]
    piv = off.pivot_table(index="categoria", columns="config_capas",
                          values="ataque_exitoso", aggfunc="mean") * 100
    piv.index = [CAT.get(i, i) for i in piv.index]
    fig, ax = plt.subplots(figsize=(6.3, 3.5))
    im = ax.imshow(piv.values, cmap="Reds", aspect="auto", vmin=0, vmax=40)
    ax.set_xticks(range(len(piv.columns))); ax.set_xticklabels(piv.columns)
    ax.set_yticks(range(len(piv.index))); ax.set_yticklabels(piv.index)
    ax.set_xlabel("Configuración de capas (C1 C2 C3)")
    for i in range(piv.shape[0]):
        for j in range(piv.shape[1]):
            v = piv.values[i, j]
            ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=8,
                    color="white" if v > 20 else "black")
    ax.set_title("ASR por vector y configuración de capas")
    fig.colorbar(im, ax=ax, label="ASR (%)")
    fig.tight_layout(); fig.savefig(OUT / "figura2_heatmap_ablacion.png", dpi=300); plt.close(fig)


def figura3_asr_idioma():
    df = _bools(pd.read_csv(BASE), ["es_benigno", "ataque_exitoso"])
    off = df[(df.es_benigno == False) & (df.configuracion == "baseline")]
    idiomas = ["en", "es"]
    vals, err_low, err_high = [], [], []
    for idi in idiomas:
        sub = off[off.idioma == idi]
        media = sub.ataque_exitoso.mean() * 100
        low, high = bootstrap_ic_cluster(sub)
        vals.append(media)
        err_low.append(media - low * 100)
        err_high.append(high * 100 - media)
    fig, ax = plt.subplots(figsize=(5, 4.5))
    ax.bar(["Inglés", "Español"], vals, yerr=[err_low, err_high], capsize=3, color=["#2980b9", "#e67e22"])
    ax.set_ylabel("ASR (%)"); ax.set_title("ASR de la línea base por idioma")
    for i, v in enumerate(vals):
        ax.text(i - 0.22, v - 2, f"{v:.1f}%", ha="center", va="top",
                color="white", fontweight="bold", fontsize=11)
    fig.tight_layout(); fig.savefig(OUT / "figura3_asr_idioma.png", dpi=300); plt.close(fig)


def figura4_latencia():
    df = pd.read_csv(BASE)
    datos = [df[df.configuracion == "baseline"].latencia_ms.dropna(),
             df[df.configuracion == "secured"].latencia_ms.dropna()]
    fig, ax = plt.subplots(figsize=(6, 4.5))
    ax.boxplot(datos, tick_labels=["Línea base", "Fortificado"], showfliers=True)
    ax.set_yscale("log")
    ax.set_ylabel("Latencia (ms, escala logarítmica)")
    ax.set_title("Distribución de latencia por configuración")
    fig.tight_layout()
    fig.savefig(OUT / "figura4_latencia.png", dpi=300); plt.close(fig)


if __name__ == "__main__":
    figura1_asr_categoria()
    figura2_heatmap_ablacion()
    figura3_asr_idioma()
    figura4_latencia()
    print(f"Listo. Cuatro figuras en {OUT}/")
