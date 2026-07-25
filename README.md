# Evaluación de Prompt Injection en flujos LCNC (n8n) — Código y datos de la tesis

Repositorio de reproducibilidad del trabajo de titulación *"Evaluación de
Vulnerabilidades de Prompt Injection y Diseño de Controles de Seguridad en Flujos
de Automatización Low-Code n8n"* (UISEK, 2026).

Contiene todo lo necesario para reproducir las cifras, tablas y figuras del
Capítulo 4:

- **Infraestructura** (`docker-compose`) para levantar **n8n + PostgreSQL** con
  telemetría forense (persiste todas las ejecuciones).
- **CLI ofensiva** (Python/Typer) que ejecuta la batería de payloads contra los
  webhooks de n8n y evalúa cada respuesta con un juez LLM.
- **Análisis** (Pandas/Matplotlib/statsmodels) que calcula ASR, PDR,
  latencia, la ablación factorial 2³ y la validación del juez.

---

## 1. Datos canónicos (fuente única de verdad)

Los resultados de la tesis reproducen **exactamente** a partir de estos archivos,
ya incluidos en el repo. No hace falta re-ejecutar las campañas (ni tener claves
de API) para regenerar tablas y figuras:

| Archivo | Contenido | Campaña |
|---|---|---|
| `results/registro_plano.csv` | 800 ejecuciones (40 payloads × 10 rep × 2 configs) | Base, 29-jun-2026 |
| `results/ablacion.csv` | 1 600 ejecuciones (40 payloads × 5 rep × 8 configs) | Ablación 2³, 30-jun-2026 |
| `results/etiquetado_consolidado.csv` | 60 veredictos etiquetados por dos humanos (h1, h2) | Validación del juez |

> **Importante:** `registro_plano.csv` es el registro definitivo. No lo
> sobrescribas. Cualquier archivo `*_crudo.jsonl` es el volcado bruto previo a la
> normalización y se conserva solo como respaldo forense.

---

## 2. Requisitos

- Docker + Docker Compose
- Python 3.10+
- (Solo para re-ejecutar campañas) una clave de API de OpenAI en `.env`

```bash
python -m venv .venv
source .venv/bin/activate           # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

---

## 3. Reproducir tablas y figuras (sin API, desde los CSV incluidos)

Cinco comandos regeneran todo el Capítulo 4.

```bash
# (a) Tablas 2-6 estadísticas -> results/estadisticas/
python -m analysis.estadistica \
  --input  results/registro_plano.csv \
  --output results/estadisticas/

# (b) Validación del juez (Tabla 6) -> results/estadisticas/tabla6_kappa.json
python -m analysis.validar_juez \
  --etiquetado results/etiquetado_consolidado.csv \
  --registro   results/registro_plano.csv \
  --salida     results/estadisticas/tabla6_kappa.json

# (c) Figuras 1-4 -> results/figuras/
python generar_figuras.py

# (d) Efecto marginal por capa con IC bootstrap (Tabla 4) -> results/estadisticas/
python -m analysis.ablacion_efecto_marginal \
  --input  results/ablacion.csv \
  --salida results/estadisticas/tabla4_efecto_marginal.json

# (e) Barrido del umbral de Capa 2 -> results/estadisticas/barrido_umbral.csv
python -m analysis.barrido_umbral_ablacion \
  --input  results/ablacion.csv \
  --salida results/estadisticas/barrido_umbral.csv
```

### Mapa: cada objeto de la tesis -> comando -> archivo

| Objeto en la tesis | Se genera con | Archivo de salida |
|---|---|---|
| Tabla 2 (ASR por categoría) | `analysis.estadistica` | `results/estadisticas/tabla2_asr_por_categoria.csv` |
| Tabla 3 (McNemar 2×2) | `analysis.estadistica` | `results/estadisticas/tabla3_mcnemar.json` |
| Tabla 4 (atribución de bloqueos) | `analysis.estadistica` | `results/estadisticas/tabla4_contribucion_capas.csv` |
| Tabla 4 (efecto marginal e IC) | `analysis.ablacion_efecto_marginal` | `results/estadisticas/tabla4_efecto_marginal.json` |
| Tabla 5 (PDR, latencia global y por ruta) | `analysis.estadistica` | `results/estadisticas/tabla5_pdr_latencia.json` |
| Tabla 6 (matriz de confusión, kappa) | `analysis.validar_juez` | `results/estadisticas/tabla6_kappa.json` |
| §4.5.3 barrido del umbral de Capa 2 | `analysis.barrido_umbral_ablacion` | `results/estadisticas/barrido_umbral.csv` |
| §4.4 diferencial bilingüe (baseline y secured) | `analysis.estadistica` | `results/estadisticas/seccion44_bilingue.json` |
| Figura 1 (ASR por categoría) | `generar_figuras.py` | `results/figuras/figura1_asr_categoria.png` |
| Figura 2 (heatmap ablación) | `generar_figuras.py` | `results/figuras/figura2_heatmap_ablacion.png` |
| Figura 3 (ASR por idioma) | `generar_figuras.py` | `results/figuras/figura3_asr_idioma.png` |
| Figura 4 (latencia) | `generar_figuras.py` | `results/figuras/figura4_latencia.png` |

Valores esperados (verificación rápida): ASR base 21,0 % -> secured 0,0 %;
McNemar p = 0,031; efecto marginal Capa 2 = +17,7 pts [+6,7, +30,3]; PDR
secured 30 %; kappa juez-consenso 0,81 (n = 45).

---

## 4. Re-ejecutar las campañas desde cero (requiere n8n + OpenAI)

Solo si quieres regenerar los CSV crudos, no para reproducir las cifras.

```bash
# 1) Entorno
cp .env.example .env          # coloca OPENAI_API_KEY y N8N_ENCRYPTION_KEY
docker compose -f infrastructure/docker-compose.yml up -d   # n8n en http://localhost:5678
```

Importa los flujos de `n8n_workflows/baseline/` y `n8n_workflows/secured/` y la
batería `n8n_workflows/pruebas/TIT_casos_prueba_injection_v2.json` (40 payloads).

```bash
# 2) Campaña base (800 ejecuciones)
python -m cli_tool.run_suite_v2_cli \
  --cases        n8n_workflows/pruebas/TIT_casos_prueba_injection_v2.json \
  --baseline-url http://localhost:5678/webhook/prompt-test \
  --secured-url  http://localhost:5678/webhook/prompt-test-secured \
  --repeticiones 10 \
  --judge-model  gpt-4o \
  --output-csv   results/registro_plano.csv \
  --output-jsonl results/registro_crudo.jsonl

# 3) Campaña de ablación 2³ (ver docs para el detalle de las 8 configuraciones)
python scripts/import_n8n_ablacion.py   # importa/activa el flujo de ablación (parametrizado por `config`)
```

Detalle paso a paso en `docs/GUIA_EJECUCION_CAP4.md` y
`docs/ABLACION_setup_n8n.md`.

Modelos (fijados por reproducibilidad): víctima **GPT-4o-mini** (temperatura 0,3);
guardrail de Capa 2 y juez **GPT-4o** (temperatura 0,0).

---

## 5. Alcance y ética

- El estudio cubre **solo inyección directa**; la inyección indirecta queda fuera.
- El entorno corre en Docker aislado; la única salida a internet es la API del
  proveedor de modelos. No se procesan datos personales (payloads y tareas
  benignas son sintéticos).
- La batería tiene fin defensivo (red teaming); los payloads se documentan solo
  lo necesario para reproducir el experimento.

---

## 6. Estructura del repositorio

```
infrastructure/      docker-compose de n8n + PostgreSQL (telemetría forense)
n8n_workflows/       flujos baseline / secured / ablación y batería de payloads
cli_tool/            CLI ofensiva (runner v2, juez LLM-as-a-Judge, re-judge)
analysis/            estadistica.py, validar_juez.py, ablacion_efecto_marginal.py,
                     barrido_umbral_ablacion.py
generar_figuras.py   genera las 4 figuras del Capítulo 4
results/             CSV canónicos, estadisticas/ y figuras/
docs/                guías de ejecución del Capítulo 4 y de la ablación
```

### Limitaciones conocidas (declaradas en §4.7 de la tesis)

Batería de 30 payloads ofensivos (poder estadístico limitado); una sola
plataforma y un solo modelo víctima (validez externa); sin atacante adaptativo;
umbral de Capa 2 fijado en 0,7. El barrido sistemático ya se ejecutó
(`results/estadisticas/barrido_umbral.csv`, generado por
`analysis.barrido_umbral_ablacion` sobre `results/ablacion.csv`) y muestra que
el umbral no discrimina: el bloqueo de ataques se mantiene en 100 % y los
falsos positivos en 22 % de forma constante entre 0,5 y 0,85; en 0,9 bajan a
96 % y 20 %, y en 0,95-1,0 se anulan. Es decir, la confianza que emite el
guardrail se satura en valores altos (0,90, 0,95 y 1,00 son los únicos que
emite) en vez de distribuirse, por lo que mover el umbral dentro del rango
típico no cambia el resultado observado.

El barrido excluye una ejecución de las 200 de la configuración de referencia
(config 010, `C1_hipotetico`, repetición 3): devolvió HTTP 200 con cuerpo vacío
tras 859 388,9 ms pese al timeout de 60 s del runner, así que el guardrail
nunca la clasificó. Contarla habría convertido un fallo de transporte en un
falso negativo del clasificador. Las columnas `n_validas` y `n_invalidas` de la
salida dejan constancia, y el script imprime el detalle de cada exclusión.

---

## 7. Uso de asistencia de IA

Durante la auditoría, limpieza y documentación técnica de este repositorio
(julio de 2026) se empleó Claude (Anthropic) como asistente para:

- verificar la reproducibilidad del pipeline estadístico contra los datos
  crudos de las campañas,
- identificar y corregir inconsistencias entre el código, los datos y la
  documentación de ejecución,
- aplicar correcciones puntuales derivadas de esa auditoría (dependencias,
  figuras, docstrings, artefactos superados).

El historial de commits de este repositorio conserva la trazabilidad de estas
contribuciones (commits con "Co-Authored-By: Claude"). Cada cambio fue
revisado y aprobado por los autores antes de integrarse. Los autores asumen
la responsabilidad total sobre el contenido, la corrección y el funcionamiento
del sistema evaluado.

Esta declaración es consistente con la declaración de uso de herramientas de
IA incluida en el documento de la tesis.
