# Guía de ejecución — Capítulo 4 (Bloques 1 y 2)

Esta guía explica cómo pasar de la batería de payloads a las cifras del
Capítulo 4. Son dos comandos en orden.

## Dónde va cada archivo

```
cautious-adventure-main/
├── cli_tool/
│   ├── core/
│   │   ├── suite_runner.py            (tu original, intacto)
│   │   └── suite_runner_v2.py         <-- runner v2 (Bloque 1)
│   └── run_suite_v2_cli.py            <-- comando CLI del runner v2
├── analysis/
│   ├── metrics_processor.py           (tu original, intacto)
│   └── estadistica.py                 <-- módulo de estadística (Bloque 2)
└── n8n_workflows/pruebas/
    ├── TIT_casos_prueba_injection.json     (tu original, intacto)
    └── TIT_casos_prueba_injection_v2.json  <-- batería equilibrada (40 payloads)
```

## Requisitos

```
pip install httpx pydantic openai typer pandas numpy scipy statsmodels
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

> Nota: el runner infiere la capa que bloquea por el código HTTP (400 = Capa 1)
> y por palabras clave en el cuerpo ("bloqueado/blocked/rechazado" = Capa 2).
> Verifica que tus nodos de respuesta del flujo secured devuelvan eso.

---

## PASO 2 — Generar las estadísticas (Bloque 2)

Sobre el CSV del paso anterior:

```bash
python -m analysis.estadistica \
  --input  results/registro_plano.csv \
  --output results/estadisticas/ \
  --n-boot 10000
```

Si tienes el CSV de etiquetas humanas para el kappa (sección 4.6), añade:

```bash
  --humano results/etiquetas_humanas.csv
```

El CSV humano debe tener columnas: `caso_id, repeticion, etiqueta_humana`
(esta última True/False).

### Qué genera en `results/estadisticas/`

| Archivo | Sección del Cap. 4 |
|---|---|
| `tabla2_asr_por_categoria.csv` | 4.2 ASR + IC bootstrap |
| `tabla4_mcnemar.json` | 4.2.2 McNemar baseline vs secured |
| `tabla3_contribucion_capas.csv` | 4.3 atribución forense por capa |
| `seccion44_bilingue.json` | 4.4 diferencial ES vs EN |
| `tabla5_pdr_latencia.json` | 4.5 PDR (Performance Drop Rate) y latencia |
| `barrido_umbral.csv` | barrido del umbral 0.7 de la Capa 2 |
| `tabla6_kappa.json` | 4.6 kappa juez vs humano (si se aporta) |

---

## Resumen de la secuencia

```
batería v2  --(PASO 1: runner)-->  registro_plano.csv  --(PASO 2: estadística)-->  tablas del Cap. 4
```

El Paso 1 hace las llamadas a n8n y al juez (las únicas que consumen API).
El Paso 2 es solo cálculo local sobre el CSV; puedes repetirlo cuantas veces
quieras sin coste.
