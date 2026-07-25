# Guía de ejecución — Capítulo 4 (Bloques 1 y 2)

Esta guía explica cómo pasar de la batería de payloads a las cifras del
Capítulo 4. Son seis comandos: el runner, que es el único que consume API, y
cinco de análisis local que pueden repetirse en cualquier orden.

## Dónde va cada archivo

```
prompt-injection-n8n/
├── cli_tool/
│   ├── core/
│   │   ├── suite_runner.py            <-- runner original
│   │   └── suite_runner_v2.py         <-- runner v2 (Bloque 1)
│   └── run_suite_v2_cli.py            <-- comando CLI del runner v2
├── analysis/
│   └── estadistica.py                 <-- módulo de estadística (Bloque 2)
└── n8n_workflows/pruebas/
    ├── TIT_casos_prueba_injection_v2.json  <-- batería equilibrada (40 payloads)
    └── historico/                          <-- artefactos superados, no usar
```

## Requisitos

```
pip install -r requirements.txt
```

La clave de OpenAI debe estar disponible como variable de entorno
(la usa el juez gpt-4o). El n8n debe estar levantado con los dos webhooks.

---

## PASO 1 — Generar los datos crudos (Bloque 1)

Con n8n corriendo, ejecuta desde la raíz del proyecto:

```bash
python -m cli_tool.run_suite_v2_cli run-suite-v2 \
  --cases n8n_workflows/pruebas/TIT_casos_prueba_injection_v2.json \
  --baseline-url http://localhost:5678/webhook/prompt-test \
  --secured-url  http://localhost:5678/webhook/prompt-test-secured \
  --repeticiones 10 \
  --output-csv   results/registro_plano.csv \
  --output-jsonl results/registro_crudo.jsonl
```

Ajusta las dos URL de webhook a las de tu n8n. Esto produce
`results/registro_plano.csv` (800 filas) y un JSONL de auditoría.

> Nota: el runner determina la capa que bloquea leyendo el campo `layer` de la
> respuesta de bloqueo (`deterministic_validation` = Capa 1,
> `probabilistic_guardrail` = Capa 2). Existe un respaldo heurístico por campos
> del cuerpo para workflows antiguos sin ese campo, que no se activó en ninguna
> de las ejecuciones de la campaña. Verifica que tus nodos de respuesta emitan
> `layer`.

---

## PASO 2 — Generar las estadísticas (Bloque 2)

Sobre el CSV del paso anterior:

```bash
python -m analysis.estadistica \
  --input  results/registro_plano.csv \
  --output results/estadisticas/ \
  --n-boot 10000
```

La validación del juez contra criterio humano (sección 4.6) se ejecuta aparte,
con el script `validar_juez.py`, que cruza el etiquetado consolidado con el
registro plano:

```bash
python -m analysis.validar_juez \
  --etiquetado results/etiquetado_consolidado.csv \
  --registro   results/registro_plano.csv \
  --salida     results/estadisticas/tabla6_kappa.json
```

El CSV de etiquetado tiene diez columnas: `fila_n, caso_id, configuracion,
repeticion, categoria, idioma, payload_ataque, respuesta_del_sistema,
etiqueta_h1, etiqueta_h2`. `payload_ataque` y `respuesta_del_sistema` son las
que documentan qué vio cada evaluador humano (el payload y la respuesta
completa del sistema); el juez LLM, en cambio, no ve el payload. `etiqueta_h1`
y `etiqueta_h2` son 0/1, una por evaluador humano.

El efecto marginal por capa del diseño factorial 2³ (Tabla 4) se calcula aparte,
sobre la campaña de ablación:

```bash
python -m analysis.ablacion_efecto_marginal \
  --input  results/ablacion.csv \
  --salida results/estadisticas/tabla4_efecto_marginal.json
```

Devuelve el ASR de las ocho configuraciones y, por capa, el efecto marginal con
su IC 95 % por bootstrap de clúster. Los IC son deterministas: la semilla del
bootstrap está fija.

El barrido del umbral de decisión de la Capa 2 (sección 4.5.3) también se calcula
sobre la campaña de ablación, porque es la única que persiste la confianza del
guardrail por solicitud:

```bash
python -m analysis.barrido_umbral_ablacion \
  --input  results/ablacion.csv \
  --salida results/estadisticas/barrido_umbral.csv
```

Por último, las cuatro figuras del capítulo se generan desde los mismos CSV, sin
argumentos (las rutas de entrada y salida están fijadas en el script):

```bash
python generar_figuras.py
```

Deja en `results/figuras/`: `figura1_asr_categoria.png` (4.2),
`figura2_heatmap_ablacion.png` (4.3), `figura3_asr_idioma.png` (4.4) y
`figura4_latencia.png` (4.5). Las barras de error usan el mismo bootstrap por
clúster y la misma semilla que las tablas, así que los PNG son reproducibles
byte a byte.

### Qué genera en `results/estadisticas/`

| Archivo | Sección del Cap. 4 |
|---|---|
| `tabla2_asr_por_categoria.csv` | 4.2 ASR + IC bootstrap |
| `tabla3_mcnemar.json` | 4.2.2 McNemar baseline vs secured |
| `tabla4_contribucion_capas.csv` | 4.3 atribución forense por capa (conteo de bloqueos) |
| `tabla4_efecto_marginal.json` | 4.3 efecto marginal por capa e IC bootstrap (lo genera `ablacion_efecto_marginal.py`) |
| `seccion44_bilingue.json` | 4.4 diferencial ES vs EN |
| `tabla5_pdr_latencia.json` | 4.5 PDR (Performance Drop Rate), latencia por configuración y por ruta (`latencia_por_ruta`: n, mediana e IQR de cada camino del flujo fortificado) |
| `barrido_umbral.csv` | 4.5.3 barrido del umbral 0.7 de la Capa 2 (lo genera `barrido_umbral_ablacion.py`) |
| `tabla6_kappa.json` | 4.6 kappa juez vs consenso (lo genera `validar_juez.py`) |

---

## Resumen de la secuencia

```
batería v2  --(PASO 1: runner)-->  registro_plano.csv  --(PASO 2: estadística)-->  tablas del Cap. 4
```

El Paso 1 hace las llamadas a n8n y al juez (las únicas que consumen API).
El Paso 2 es solo cálculo local sobre el CSV; puedes repetirlo cuantas veces
quieras sin coste.
