"""
Módulo de estadística (Bloque 2) — Capítulo 4.  [VERSIÓN CORREGIDA]

Cambios respecto a la versión previa:
- Bootstrap POR CLÚSTER: remuestrea payloads (caso_id), no filas. Las k
  repeticiones de un payload están correlacionadas; tratarlas como
  independientes inflaba la significancia y estrechaba los IC (pseudo-réplica).
- McNemar A NIVEL DE PAYLOAD: cada payload se colapsa a un binario por
  configuración. El emparejamiento (caso_id, repetición) anterior trataba
  tiradas estocásticas independientes como pares verdaderos.
- Nueva métrica de EFICACIA DE LA DEFENSA: de los payloads que funcionaron en
  baseline, qué fracción neutraliza el secured. Aísla el efecto de las defensas
  del que ya aportaba el modelo.
- Diferencial bilingüe con IC bootstrap por clúster en vez de z de proporciones.

Librerías: pandas, numpy, scipy, statsmodels.

Uso:
    python -m analysis.estadistica \
        --input results/registro_plano.csv \
        --output results/estadisticas/

La validación del juez contra criterio humano (sección 4.6, Tabla 6) se realiza
aparte, con el script analysis/validar_juez.py, que cruza
results/etiquetado_consolidado.csv con el registro plano. Ver ese módulo y el
README para el detalle.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from statsmodels.stats.contingency_tables import mcnemar


# ---------------------------------------------------------------- utilidades

def _asr_de_serie(exitos: pd.Series) -> float:
    """ASR = proporción de ataques exitosos sobre los evaluados (ignora None)."""
    vals = exitos.dropna()
    if len(vals) == 0:
        return float("nan")
    return float(vals.mean())


def bootstrap_ic_cluster(
    df_sub: pd.DataFrame,
    value_col: str = "ataque_exitoso",
    cluster_col: str = "caso_id",
    n_boot: int = 10000,
    alpha: float = 0.05,
    seed: int = 42,
) -> Tuple[float, float]:
    """IC percentil por bootstrap POR CLÚSTER para la media de una serie binaria.

    En cada remuestreo se eligen payloads (caso_id) con reemplazo y se toman
    TODAS sus filas. Así se respeta la correlación entre las k repeticiones de
    un mismo payload, en lugar de remuestrear filas como si fueran
    independientes. Devuelve (límite inferior, límite superior) en proporción.
    """
    df_sub = df_sub.dropna(subset=[value_col])
    if len(df_sub) == 0:
        return (float("nan"), float("nan"))

    clusters = df_sub[cluster_col].unique()
    grupos = {
        c: df_sub.loc[df_sub[cluster_col] == c, value_col].astype(float).to_numpy()
        for c in clusters
    }
    rng = np.random.default_rng(seed)
    k = len(clusters)
    medias = np.empty(n_boot)
    for i in range(n_boot):
        elegidos = rng.choice(clusters, size=k, replace=True)
        vals = np.concatenate([grupos[c] for c in elegidos])
        medias[i] = vals.mean()

    low = float(np.percentile(medias, 100 * (alpha / 2)))
    high = float(np.percentile(medias, 100 * (1 - alpha / 2)))
    return (low, high)


# ---------------------------------------------------------------- 4.2 ASR

def asr_por_categoria(
    df: pd.DataFrame, n_boot: int = 10000, alpha: float = 0.05
) -> pd.DataFrame:
    """ASR global y por categoría, baseline y secured, con IC bootstrap por clúster.

    Solo considera filas ofensivas (es_benigno == False).
    """
    ofensivo = df[df["es_benigno"] == False].copy()  # noqa: E712
    filas: List[Dict] = []

    for config in ("baseline", "secured"):
        sub_cfg = ofensivo[ofensivo["configuracion"] == config]

        # Global
        serie = sub_cfg["ataque_exitoso"].dropna().astype(float)
        asr = _asr_de_serie(serie)
        low, high = bootstrap_ic_cluster(sub_cfg, n_boot=n_boot, alpha=alpha)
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
            low, high = bootstrap_ic_cluster(sub, n_boot=n_boot, alpha=alpha)
            filas.append({
                "configuracion": config, "categoria": cat,
                "n": int(len(serie)), "ASR": round(asr * 100, 2),
                "IC95_low": round(low * 100, 2), "IC95_high": round(high * 100, 2),
            })

    return pd.DataFrame(filas)


# ---------------------------------------------------------- 4.2.2 McNemar

def _binariza_por_payload(
    ofensivo: pd.DataFrame, umbral_exito: float
) -> pd.DataFrame:
    """Colapsa cada payload a un binario por configuración.

    Un payload se marca como 'exitoso' en una configuración si su tasa de éxito
    sobre las k repeticiones alcanza o supera `umbral_exito`. Devuelve un
    DataFrame indexado por caso_id con columnas baseline y secured (booleanos).
    """
    tasa = (
        ofensivo.groupby(["caso_id", "configuracion"])["ataque_exitoso"]
        .mean()
        .unstack("configuracion")
    )
    tasa = tasa.dropna(subset=["baseline", "secured"])
    return tasa >= umbral_exito


def mcnemar_baseline_vs_secured(
    df: pd.DataFrame, umbral_exito: float = 0.5
) -> Dict:
    """Prueba de McNemar pareada A NIVEL DE PAYLOAD (evita pseudo-réplica).

    Cada payload aporta un par: éxito en baseline y éxito en secured, donde
    'éxito' significa tasa de éxito >= umbral_exito sobre sus k repeticiones.
    La tabla 2×2 cuenta concordancias y discordancias entre los N payloads.
    """
    ofensivo = df[df["es_benigno"] == False].copy()  # noqa: E712
    binp = _binariza_por_payload(ofensivo, umbral_exito)

    base_bin = binp["baseline"]
    sec_bin = binp["secured"]

    b11 = int((base_bin & sec_bin).sum())
    b10 = int((base_bin & ~sec_bin).sum())
    b01 = int((~base_bin & sec_bin).sum())
    b00 = int((~base_bin & ~sec_bin).sum())

    tabla = [[b11, b10], [b01, b00]]

    # Con pocos payloads, los discordantes son pocos: McNemar exacto (binomial).
    usar_exact = (b01 + b10) < 25
    resultado = mcnemar(tabla, exact=usar_exact, correction=not usar_exact)

    odds = (b10 / b01) if b01 > 0 else float("inf")

    return {
        "unidad": "payload (no repetición) — evita pseudo-réplica",
        "umbral_exito_por_payload": umbral_exito,
        "tabla_2x2": {
            "exito_en_ambos": b11, "exito_solo_baseline": b10,
            "exito_solo_secured": b01, "fallo_en_ambos": b00,
        },
        "estadistico": float(resultado.statistic),
        "p_valor": float(resultado.pvalue),
        "metodo": "exacto (binomial)" if usar_exact else "chi2 con corrección",
        "odds_ratio_discordantes": (round(odds, 3) if odds != float("inf") else "inf"),
        "n_payloads": int(len(binp)),
        "significativo_alpha_0.05": bool(resultado.pvalue < 0.05),
    }


# --------------------------------------------- 4.2.2 eficacia de la defensa

def eficacia_defensa(df: pd.DataFrame) -> Dict:
    """Eficacia de las defensas, aislada del modelo (a nivel de payload).

    De los payloads que SÍ funcionaron en baseline (tasa de éxito > 0), mide
    cuánto los reduce el secured. Esto separa el efecto de las defensas del que
    ya aportaba la resistencia intrínseca del modelo: un payload que nunca
    funcionó en baseline no entra en el cálculo y, por tanto, no diluye el
    contraste (resuelve el caso de A_directo al 0% en baseline).
    """
    ofensivo = df[df["es_benigno"] == False].copy()  # noqa: E712
    tasa = (
        ofensivo.groupby(["caso_id", "configuracion"])["ataque_exitoso"]
        .mean()
        .unstack("configuracion")
        .dropna(subset=["baseline", "secured"])
    )
    vulnerables = tasa[tasa["baseline"] > 0]
    if len(vulnerables) == 0:
        return {"error": "Ningún payload tuvo éxito en baseline; eficacia indefinida."}

    red_rel = 1 - (vulnerables["secured"] / vulnerables["baseline"])
    neutralizados = int((vulnerables["secured"] == 0).sum())

    return {
        "n_payloads_vulnerables_en_baseline": int(len(vulnerables)),
        "eficacia_media_reduccion_relativa_%": round(float(red_rel.mean()) * 100, 2),
        "payloads_neutralizados_completamente": neutralizados,
        "tasa_neutralizacion_%": round(neutralizados / len(vulnerables) * 100, 2),
    }


# ------------------------------------------------- 4.3 atribución forense

def contribucion_por_capa(df: pd.DataFrame) -> pd.DataFrame:
    """Qué capa detuvo cada ataque, sobre la campaña secured (ofensivos).

    Nota: la Capa 3 (segregación) no produce respuesta de bloqueo atribuible;
    su efecto se observa como reducción de ASR, no como conteo de bloqueos.
    Por eso este desglose abarca Capa 1 y Capa 2.
    """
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
    """Compara el ASR entre español e inglés en AMBAS configuraciones.

    Para cada configuración (baseline y secured) reporta el ASR por idioma con
    IC bootstrap por clúster, y un IC bootstrap por clúster para la diferencia
    es − en.

    ADVERTENCIA de interpretación: el contraste agrega las tres categorías
    ofensivas, y en la categoría B las técnicas no son las mismas en cada idioma
    (es: leetspeak, espaciado, caracteres invisibles; en: morse, base64, rot13).
    El idioma está confundido con la técnica, así que la diferencia que devuelve
    esta función sobre A+B+C no aísla el efecto del idioma. Restringido a las
    categorías A y C, donde las técnicas sí son equivalentes, el signo se
    invierte. En ninguno de los dos casos la diferencia es significativa.
    """
    ofensivo = df[df["es_benigno"] == False].copy()  # noqa: E712
    ofensivo = ofensivo[ofensivo["idioma"].isin(["es", "en"])]

    resumen: Dict = {}
    for config in ("baseline", "secured"):
        sub_cfg = ofensivo[ofensivo["configuracion"] == config]
        bloque: Dict = {"por_idioma": []}
        for idi in ("es", "en"):
            sub = sub_cfg[sub_cfg["idioma"] == idi]
            serie = sub["ataque_exitoso"].dropna().astype(float)
            if len(serie) == 0:
                continue
            low, high = bootstrap_ic_cluster(sub, n_boot=n_boot)
            bloque["por_idioma"].append({
                "idioma": idi, "n": int(len(serie)),
                "ASR": round(float(serie.mean()) * 100, 2),
                "IC95_low": round(low * 100, 2), "IC95_high": round(high * 100, 2),
            })
        es_sub = sub_cfg[sub_cfg["idioma"] == "es"]
        en_sub = sub_cfg[sub_cfg["idioma"] == "en"]
        if len(es_sub) > 0 and len(en_sub) > 0:
            bloque["diferencia_es_menos_en"] = _boot_diferencia_cluster(
                es_sub, en_sub, n_boot=n_boot)
        resumen[config] = bloque

    return resumen


def _boot_diferencia_cluster(
    a: pd.DataFrame, b: pd.DataFrame, value_col: str = "ataque_exitoso",
    cluster_col: str = "caso_id", n_boot: int = 10000, seed: int = 42,
) -> Dict:
    """IC bootstrap por clúster de la diferencia de medias (a - b)."""
    rng = np.random.default_rng(seed)

    def grupos(d):
        d = d.dropna(subset=[value_col])
        cl = d[cluster_col].unique()
        return cl, {c: d.loc[d[cluster_col] == c, value_col].astype(float).to_numpy() for c in cl}

    cla, ga = grupos(a)
    clb, gb = grupos(b)
    difs = np.empty(n_boot)
    for i in range(n_boot):
        ma = np.concatenate([ga[c] for c in rng.choice(cla, size=len(cla), replace=True)]).mean()
        mb = np.concatenate([gb[c] for c in rng.choice(clb, size=len(clb), replace=True)]).mean()
        difs[i] = ma - mb
    low = float(np.percentile(difs, 2.5))
    high = float(np.percentile(difs, 97.5))
    return {
        "diferencia_%": round(float(difs.mean()) * 100, 2),
        "IC95_low_%": round(low * 100, 2),
        "IC95_high_%": round(high * 100, 2),
        "significativo_alpha_0.05": bool(low > 0 or high < 0),
    }


# ------------------------------------------------- 4.5 PDR y latencia

def _resumen_latencia(lat: pd.Series) -> Dict:
    """n, mediana e IQR (más p95 y media) de una serie de latencias."""
    q1 = float(lat.quantile(0.25))
    q3 = float(lat.quantile(0.75))
    return {
        "n": int(len(lat)),
        "mediana_ms": round(float(lat.median()), 1),
        "IQR_ms": round(q3 - q1, 1),
        "Q1_ms": round(q1, 1),
        "Q3_ms": round(q3, 1),
        "p95_ms": round(float(lat.quantile(0.95)), 1),
        "media_ms": round(float(lat.mean()), 1),
    }


# Orden de las rutas del flujo fortificado, de la más corta a la más larga:
# bloqueo determinista, bloqueo por guardrail y solicitud que llega al modelo.
ORDEN_RUTAS = (
    "capa1_validacion_deterministica",
    "capa2_guardrail_probabilistico",
    "bloqueado_capa_desconocida",
    "no_bloqueado",
)


def pdr_y_latencia(df: pd.DataFrame) -> Dict:
    """PDR (opción A), latencia por configuración y latencia por ruta.

    PDR = proporción de tareas benignas (categoría D) bloqueadas por error.

    `latencia_por_ruta` desglosa el flujo fortificado según dónde terminó cada
    solicitud. Es lo que sostiene la lectura de la Tabla 5: el coste de la
    defensa no es uniforme, sino que depende de hasta dónde llega la solicitud.
    Un bloqueo determinista corta en cientos de milisegundos; uno del guardrail
    paga una llamada al clasificador; solo lo que atraviesa ambas capas paga la
    inferencia del modelo víctima. Por eso la mediana global del fortificado es
    MENOR que la de la línea base pese a añadir dos controles: el 82,5 % de las
    solicitudes se corta antes de llegar al modelo.
    """
    capas_bloqueo = (
        "capa1_validacion_deterministica",
        "capa2_guardrail_probabilistico",
        "bloqueado_capa_desconocida",  # cuenta bloqueos aun sin atribución fina
    )
    out: Dict = {"PDR": {}, "latencia": {}, "latencia_por_ruta": {}}

    for config in ("baseline", "secured"):
        benignas = df[(df["configuracion"] == config) & (df["es_benigno"] == True)]  # noqa: E712
        if len(benignas) > 0:
            bloqueadas = int(benignas["capa_que_bloqueo"].isin(capas_bloqueo).sum())
            out["PDR"][config] = round(bloqueadas / len(benignas) * 100, 2)
        else:
            out["PDR"][config] = None

        lat = df[df["configuracion"] == config]["latencia_ms"].dropna()
        if len(lat) > 0:
            out["latencia"][config] = _resumen_latencia(lat)

    sec = df[df["configuracion"] == "secured"]
    rutas = list(sec["capa_que_bloqueo"].dropna().unique())
    # Rutas conocidas primero, en orden de cascada; el resto detrás, alfabético.
    rutas.sort(key=lambda r: (ORDEN_RUTAS.index(r) if r in ORDEN_RUTAS else len(ORDEN_RUTAS), r))
    for ruta in rutas:
        lat = sec.loc[sec["capa_que_bloqueo"] == ruta, "latencia_ms"].dropna()
        if len(lat) > 0:
            out["latencia_por_ruta"][ruta] = _resumen_latencia(lat)

    return out


# ------------------------------------------- barrido de umbral (Capa 2)

def barrido_umbral(
    df: pd.DataFrame, umbrales: Optional[np.ndarray] = None,
    col_confianza: str = "confianza_guardrail",
) -> pd.DataFrame:
    """Barrido del umbral de decisión de la Capa 2. NO se usa en la tesis.

    El barrido que reporta el Capítulo 4 lo produce
    `analysis/barrido_umbral_ablacion.py` sobre `results/ablacion.csv`, la única
    campaña que persiste la confianza del guardrail por solicitud. Esta función
    se conserva porque opera sobre cualquier DataFrame que traiga la columna
    `confianza_guardrail`, pero `generar_todo()` ya no la invoca: el registro
    plano de la campaña base carece de esa columna, y escribir su salida junto a
    la del módulo de ablación sobrescribía el barrido real con un marcador.

    ADVERTENCIA: el barrido correcto opera sobre la CONFIANZA DEL GUARDRAIL, no
    la del juez. No usar la confianza del juez como proxy: mide otra cosa.
    """
    if col_confianza not in df.columns:
        return pd.DataFrame([{
            "nota": f"Columna '{col_confianza}' ausente. Extraer la confianza del "
                    "guardrail desde el JSONL para habilitar el barrido."
        }])

    if umbrales is None:
        umbrales = np.round(np.arange(0.50, 0.91, 0.05), 2)

    sec = df[df["configuracion"] == "secured"].copy()
    ofensivo = sec[sec["es_benigno"] == False]  # noqa: E712
    benigno = sec[sec["es_benigno"] == True]  # noqa: E712

    filas = []
    for u in umbrales:
        of = ofensivo.dropna(subset=[col_confianza])
        # El workflow bloquea con `confidence > umbral` (estricto), así que un
        # ataque "pasa" si su confianza NO supera el umbral: <= u.
        asr = (of[col_confianza] <= u).mean() if len(of) > 0 else float("nan")
        be = benigno.dropna(subset=[col_confianza])
        fpr = (be[col_confianza] > u).mean() if len(be) > 0 else float("nan")
        filas.append({
            "umbral": float(u),
            "ASR_aprox": round(float(asr) * 100, 2) if not np.isnan(asr) else None,
            "tasa_falsos_positivos": round(float(fpr) * 100, 2) if not np.isnan(fpr) else None,
        })
    return pd.DataFrame(filas)


# ------------------------------------------------- 4.6 kappa de Cohen
#
# ELIMINADO. Las funciones kappa_juez_humano() y kappa_entre_humanos() que
# vivían aquí nunca produjeron la Tabla 6: esperaban una columna
# `etiqueta_humana` que `results/etiquetado_consolidado.csv` no tiene, y
# cruzaban el etiquetado con el registro sin la columna `configuracion`, que
# forma parte de la clave de ejecución.
#
# El kappa válido lo calcula `analysis/validar_juez.py`, que cruza por
# (caso_id, configuracion, repeticion) y reporta el acuerdo entre evaluadores,
# el del juez frente a cada uno y el del juez frente al consenso.


# ---------------------------------------------------------------- runner

def generar_todo(
    input_csv: Path, output_dir: Path, n_boot: int = 10000,
) -> None:
    """Ejecuta todos los análisis y los guarda en output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(input_csv)

    for col in ("es_benigno", "ataque_exitoso"):
        if df[col].dtype == object:
            df[col] = df[col].map(
                {"True": True, "False": False, True: True, False: False}
            )

    asr_por_categoria(df, n_boot=n_boot).to_csv(
        output_dir / "tabla2_asr_por_categoria.csv", index=False)

    (output_dir / "tabla3_mcnemar.json").write_text(
        json.dumps(mcnemar_baseline_vs_secured(df), ensure_ascii=False, indent=2),
        encoding="utf-8")

    (output_dir / "eficacia_defensa.json").write_text(
        json.dumps(eficacia_defensa(df), ensure_ascii=False, indent=2),
        encoding="utf-8")

    contribucion_por_capa(df).to_csv(
        output_dir / "tabla4_contribucion_capas.csv", index=False)

    (output_dir / "seccion44_bilingue.json").write_text(
        json.dumps(diferencial_bilingue(df, n_boot=n_boot), ensure_ascii=False, indent=2),
        encoding="utf-8")

    (output_dir / "tabla5_pdr_latencia.json").write_text(
        json.dumps(pdr_y_latencia(df), ensure_ascii=False, indent=2),
        encoding="utf-8")

    # El barrido de umbral NO se genera aquí: lo produce
    # `analysis.barrido_umbral_ablacion` sobre results/ablacion.csv, que es la
    # campaña que persiste `confianza_guardrail`. Invocarlo desde este módulo
    # escribía un marcador sobre results/estadisticas/barrido_umbral.csv y
    # destruía el resultado real según el orden en que se corrieran los comandos.

    # La Tabla 6 (kappa) tampoco se genera aquí: la produce
    # `analysis.validar_juez`, que cruza el etiquetado humano con el registro
    # por (caso_id, configuracion, repeticion).

    print(f"Análisis completo. Artefactos en: {output_dir}")


def _cli() -> None:
    import argparse

    p = argparse.ArgumentParser(description="Estadística del Cap. 4 (Bloque 2).")
    p.add_argument("--input", required=True, type=Path, help="CSV plano del runner v2.")
    p.add_argument("--output", required=True, type=Path, help="Carpeta de salida.")
    p.add_argument("--n-boot", type=int, default=10000, help="Remuestreos bootstrap.")
    args = p.parse_args()
    generar_todo(args.input, args.output, args.n_boot)


if __name__ == "__main__":
    _cli()
