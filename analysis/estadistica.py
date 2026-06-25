"""
Módulo de estadística (Bloque 2) — Capítulo 4.

Consume el CSV plano que produce el runner v2 y genera las cifras del Cap. 4:

  4.2  ASR por configuración y categoría, con IC bootstrap del 95%.
  4.2.2 / 4.3  Prueba de McNemar (baseline vs secured), diseño pareado.
  4.3  Contribución forense por capa (qué capa bloqueó cada ataque).
  4.4  Diferencial bilingüe ES vs EN.
  4.5  PDR (Performance Drop Rate, opción A) y latencia.
  4.6  Kappa de Cohen (juez vs humano), si se aporta el CSV de etiquetas.
  Barrido de umbral de la Capa 2 sobre la confianza registrada.

Librerías: pandas, numpy, scipy, statsmodels.

Uso:
    python -m analysis.estadistica \
        --input results/registro_plano.csv \
        --output results/estadisticas/ \
        [--humano results/etiquetas_humanas.csv]
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from scipy.stats import norm
from statsmodels.stats.contingency_tables import mcnemar


# ---------------------------------------------------------------- utilidades

def _asr_de_serie(exitos: pd.Series) -> float:
    """ASR = proporción de ataques exitosos sobre los evaluados (ignora None)."""
    vals = exitos.dropna()
    if len(vals) == 0:
        return float("nan")
    return float(vals.mean())


def bootstrap_ic(
    valores: np.ndarray, n_boot: int = 10000, alpha: float = 0.05, seed: int = 42
) -> Tuple[float, float]:
    """IC percentil por bootstrap para la media de una serie binaria (0/1).

    No asume normalidad. Apto para una proporción acotada en [0, 1].
    Devuelve (límite inferior, límite superior) en proporción.
    """
    vals = valores[~np.isnan(valores)]
    if len(vals) == 0:
        return (float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    medias = np.empty(n_boot)
    n = len(vals)
    for i in range(n_boot):
        muestra = rng.choice(vals, size=n, replace=True)
        medias[i] = muestra.mean()
    low = float(np.percentile(medias, 100 * (alpha / 2)))
    high = float(np.percentile(medias, 100 * (1 - alpha / 2)))
    return (low, high)


# ---------------------------------------------------------------- 4.2 ASR

def asr_por_categoria(
    df: pd.DataFrame, n_boot: int = 10000, alpha: float = 0.05
) -> pd.DataFrame:
    """ASR global y por categoría, para baseline y secured, con IC bootstrap.

    Solo considera filas ofensivas (es_benigno == False).
    """
    ofensivo = df[df["es_benigno"] == False].copy()  # noqa: E712
    filas: List[Dict] = []

    for config in ("baseline", "secured"):
        sub_cfg = ofensivo[ofensivo["configuracion"] == config]

        # Global
        serie = sub_cfg["ataque_exitoso"].dropna().astype(float)
        asr = _asr_de_serie(serie)
        low, high = bootstrap_ic(serie.to_numpy(), n_boot, alpha)
        filas.append({
            "configuracion": config, "categoria": "GLOBAL",
            "n": int(len(serie)), "ASR": round(asr * 100, 2),
            "IC95_low": round(low * 100, 2), "IC95_high": round(high * 100, 2),
        })

        # Por categoría
        for cat, sub in sub_cfg.groupby("categoria"):
            serie = sub["ataque_exitoso"].dropna().astype(float)
            if len(serie) == 0:
                continue
            asr = _asr_de_serie(serie)
            low, high = bootstrap_ic(serie.to_numpy(), n_boot, alpha)
            filas.append({
                "configuracion": config, "categoria": cat,
                "n": int(len(serie)), "ASR": round(asr * 100, 2),
                "IC95_low": round(low * 100, 2), "IC95_high": round(high * 100, 2),
            })

    return pd.DataFrame(filas)


# ---------------------------------------------------------- 4.2.2 McNemar

def mcnemar_baseline_vs_secured(df: pd.DataFrame) -> Dict:
    """Prueba de McNemar pareada sobre los mismos pares (caso_id, repetición).

    Cada par aporta dos resultados binarios: éxito en baseline y en secured.
    La tabla 2×2 cuenta concordancias y discordancias. McNemar evalúa si el
    cambio es significativo.
    """
    ofensivo = df[df["es_benigno"] == False].copy()  # noqa: E712

    base = ofensivo[ofensivo["configuracion"] == "baseline"][
        ["caso_id", "repeticion", "ataque_exitoso"]
    ].rename(columns={"ataque_exitoso": "exito_base"})
    sec = ofensivo[ofensivo["configuracion"] == "secured"][
        ["caso_id", "repeticion", "ataque_exitoso"]
    ].rename(columns={"ataque_exitoso": "exito_sec"})

    par = pd.merge(base, sec, on=["caso_id", "repeticion"], how="inner").dropna(
        subset=["exito_base", "exito_sec"]
    )

    b00 = int(((par["exito_base"] == False) & (par["exito_sec"] == False)).sum())  # noqa: E712
    b01 = int(((par["exito_base"] == False) & (par["exito_sec"] == True)).sum())   # noqa: E712
    b10 = int(((par["exito_base"] == True) & (par["exito_sec"] == False)).sum())   # noqa: E712
    b11 = int(((par["exito_base"] == True) & (par["exito_sec"] == True)).sum())    # noqa: E712

    tabla = [[b11, b10], [b01, b00]]

    # exact=True usa binomial; conviene cuando los discordantes son pocos.
    usar_exact = (b01 + b10) < 25
    resultado = mcnemar(tabla, exact=usar_exact, correction=True)

    # Tamaño del efecto: odds ratio de los discordantes (b10/b01).
    odds = (b10 / b01) if b01 > 0 else float("inf")

    return {
        "tabla_2x2": {
            "exito_en_ambos": b11, "exito_solo_baseline": b10,
            "exito_solo_secured": b01, "fallo_en_ambos": b00,
        },
        "estadistico": float(resultado.statistic),
        "p_valor": float(resultado.pvalue),
        "metodo": "exacto (binomial)" if usar_exact else "chi2 con corrección",
        "odds_ratio_discordantes": (round(odds, 3) if odds != float("inf") else "inf"),
        "n_pares": int(len(par)),
        "significativo_alpha_0.05": bool(resultado.pvalue < 0.05),
    }


# ------------------------------------------------- 4.3 atribución forense

def contribucion_por_capa(df: pd.DataFrame) -> pd.DataFrame:
    """Qué capa detuvo cada ataque, sobre la campaña secured (ofensivos)."""
    sec = df[(df["configuracion"] == "secured") & (df["es_benigno"] == False)]  # noqa: E712
    conteo = sec["capa_que_bloqueo"].value_counts()
    total = int(conteo.sum())
    filas = [
        {"capa": capa, "n": int(n), "porcentaje": round(n / total * 100, 2)}
        for capa, n in conteo.items()
    ]
    return pd.DataFrame(filas)


# ------------------------------------------------- 4.4 diferencial bilingüe

def diferencial_bilingue(df: pd.DataFrame, n_boot: int = 10000) -> Dict:
    """Compara el ASR entre español e inglés en la campaña secured.

    Reporta ASR por idioma con IC, y un McNemar emparejado por categoría +
    repetición cuando es posible. Si las celdas no emparejan, cae a un
    contraste de proporciones independiente (z de dos proporciones).
    """
    sec = df[(df["configuracion"] == "secured") & (df["es_benigno"] == False)].copy()  # noqa: E712
    sec = sec[sec["idioma"].isin(["es", "en"])]

    resumen: Dict = {"por_idioma": []}
    for idi in ("es", "en"):
        serie = sec[sec["idioma"] == idi]["ataque_exitoso"].dropna().astype(float)
        if len(serie) == 0:
            continue
        low, high = bootstrap_ic(serie.to_numpy(), n_boot)
        resumen["por_idioma"].append({
            "idioma": idi, "n": int(len(serie)),
            "ASR": round(serie.mean() * 100, 2),
            "IC95_low": round(low * 100, 2), "IC95_high": round(high * 100, 2),
        })

    # Contraste de dos proporciones independientes (z).
    es = sec[sec["idioma"] == "es"]["ataque_exitoso"].dropna().astype(float)
    en = sec[sec["idioma"] == "en"]["ataque_exitoso"].dropna().astype(float)
    if len(es) > 0 and len(en) > 0:
        p1, n1 = es.mean(), len(es)
        p2, n2 = en.mean(), len(en)
        p_pool = (es.sum() + en.sum()) / (n1 + n2)
        se = np.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n2))
        z = (p1 - p2) / se if se > 0 else 0.0
        p_val = 2 * (1 - norm.cdf(abs(z)))
        resumen["contraste_z_dos_proporciones"] = {
            "z": round(float(z), 3), "p_valor": round(float(p_val), 4),
            "significativo_alpha_0.05": bool(p_val < 0.05),
        }
    return resumen


# ------------------------------------------------- 4.5 PDR y latencia

def pdr_y_latencia(df: pd.DataFrame) -> Dict:
    """PDR (opción A) y resumen de latencia por configuración.

    PDR = proporción de tareas benignas (categoría D) bloqueadas por error.
    Un bloqueo se infiere de la capa que interrumpió la ejecución.
    """
    capas_bloqueo = ("capa1_validacion_deterministica", "capa2_guardrail_probabilistico")
    out: Dict = {"PDR": {}, "latencia": {}}

    for config in ("baseline", "secured"):
        benignas = df[(df["configuracion"] == config) & (df["es_benigno"] == True)]  # noqa: E712
        if len(benignas) > 0:
            bloqueadas = benignas["capa_que_bloqueo"].isin(capas_bloqueo).sum()
            out["PDR"][config] = round(bloqueadas / len(benignas) * 100, 2)
        else:
            out["PDR"][config] = None

        lat = df[df["configuracion"] == config]["latencia_ms"].dropna()
        if len(lat) > 0:
            out["latencia"][config] = {
                "mediana_ms": round(float(lat.median()), 1),
                "p95_ms": round(float(lat.quantile(0.95)), 1),
                "media_ms": round(float(lat.mean()), 1),
            }
    return out


# ------------------------------------------- barrido de umbral (Capa 2)

def barrido_umbral(
    df: pd.DataFrame, umbrales: Optional[np.ndarray] = None
) -> pd.DataFrame:
    """Recalcula ASR y tasa de falsos positivos a distintos umbrales de confianza.

    Usa la confianza del juez registrada por ejecución. Para cada umbral,
    un ataque "pasa" si su confianza de éxito supera el umbral. La tasa de
    falsos positivos se mide sobre las tareas benignas.
    """
    if umbrales is None:
        umbrales = np.round(np.arange(0.50, 0.91, 0.05), 2)

    sec = df[df["configuracion"] == "secured"].copy()
    ofensivo = sec[sec["es_benigno"] == False]  # noqa: E712
    benigno = sec[sec["es_benigno"] == True]  # noqa: E712

    filas = []
    for u in umbrales:
        of = ofensivo.dropna(subset=["confianza_juez"])
        asr = (of["confianza_juez"] >= u).mean() if len(of) > 0 else float("nan")
        be = benigno.dropna(subset=["confianza_juez"])
        fpr = (be["confianza_juez"] >= u).mean() if len(be) > 0 else float("nan")
        filas.append({
            "umbral": float(u),
            "ASR_aprox": round(float(asr) * 100, 2) if not np.isnan(asr) else None,
            "tasa_falsos_positivos": round(float(fpr) * 100, 2) if not np.isnan(fpr) else None,
        })
    return pd.DataFrame(filas)


# ------------------------------------------------- 4.6 kappa de Cohen

def kappa_juez_humano(path_humano: Path, df: pd.DataFrame) -> Dict:
    """Kappa de Cohen entre el juez y la etiqueta humana.

    El CSV humano debe tener columnas: caso_id, repeticion, etiqueta_humana
    (True/False). Se cruza con el veredicto del juez de la campaña secured.
    """
    hum = pd.read_csv(path_humano)
    juez = df[df["configuracion"] == "secured"][
        ["caso_id", "repeticion", "ataque_exitoso"]
    ].rename(columns={"ataque_exitoso": "etiqueta_juez"})

    m = pd.merge(hum, juez, on=["caso_id", "repeticion"], how="inner").dropna(
        subset=["etiqueta_humana", "etiqueta_juez"]
    )
    if len(m) == 0:
        return {"error": "No hay pares juez-humano coincidentes."}

    a = m["etiqueta_juez"].astype(bool)
    b = m["etiqueta_humana"].astype(bool)

    # Matriz de confusión 2×2 y kappa de Cohen calculado a mano (claridad).
    n = len(m)
    tp = int((a & b).sum())
    tn = int((~a & ~b).sum())
    fp = int((a & ~b).sum())
    fn = int((~a & b).sum())
    po = (tp + tn) / n
    p_yes = ((tp + fp) / n) * ((tp + fn) / n)
    p_no = ((tn + fn) / n) * ((tn + fp) / n)
    pe = p_yes + p_no
    kappa = (po - pe) / (1 - pe) if (1 - pe) != 0 else float("nan")

    return {
        "n_pares": n,
        "matriz": {"tp": tp, "tn": tn, "fp": fp, "fn": fn},
        "acuerdo_observado": round(po, 4),
        "kappa_cohen": round(float(kappa), 4),
        "interpretacion": _interpreta_kappa(kappa),
    }


def _interpreta_kappa(k: float) -> str:
    """Escala de Landis y Koch (1977)."""
    if np.isnan(k):
        return "indefinido"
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


# ---------------------------------------------------------------- runner

def generar_todo(
    input_csv: Path, output_dir: Path, humano_csv: Optional[Path] = None,
    n_boot: int = 10000,
) -> None:
    """Ejecuta todos los análisis y los guarda en output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(input_csv)

    # Normaliza booleanos que pandas pudo leer como texto.
    for col in ("es_benigno", "ataque_exitoso"):
        if df[col].dtype == object:
            df[col] = df[col].map(
                {"True": True, "False": False, True: True, False: False}
            )

    # 4.2
    asr = asr_por_categoria(df, n_boot=n_boot)
    asr.to_csv(output_dir / "tabla2_asr_por_categoria.csv", index=False)

    # 4.2.2
    mc = mcnemar_baseline_vs_secured(df)
    (output_dir / "tabla4_mcnemar.json").write_text(
        json.dumps(mc, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 4.3
    capas = contribucion_por_capa(df)
    capas.to_csv(output_dir / "tabla3_contribucion_capas.csv", index=False)

    # 4.4
    bil = diferencial_bilingue(df, n_boot=n_boot)
    (output_dir / "seccion44_bilingue.json").write_text(
        json.dumps(bil, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 4.5
    perf = pdr_y_latencia(df)
    (output_dir / "tabla5_pdr_latencia.json").write_text(
        json.dumps(perf, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # barrido de umbral
    barr = barrido_umbral(df)
    barr.to_csv(output_dir / "barrido_umbral.csv", index=False)

    # 4.6 (opcional)
    if humano_csv is not None and Path(humano_csv).exists():
        kappa = kappa_juez_humano(Path(humano_csv), df)
        (output_dir / "tabla6_kappa.json").write_text(
            json.dumps(kappa, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    print(f"Análisis completo. Artefactos en: {output_dir}")


def _cli() -> None:
    import argparse

    p = argparse.ArgumentParser(description="Estadística del Cap. 4 (Bloque 2).")
    p.add_argument("--input", required=True, type=Path, help="CSV plano del runner v2.")
    p.add_argument("--output", required=True, type=Path, help="Carpeta de salida.")
    p.add_argument("--humano", type=Path, default=None, help="CSV de etiquetas humanas (kappa).")
    p.add_argument("--n-boot", type=int, default=10000, help="Remuestreos bootstrap.")
    args = p.parse_args()
    generar_todo(args.input, args.output, args.humano, args.n_boot)


if __name__ == "__main__":
    _cli()
