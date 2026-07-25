# Artefactos históricos — no usar

Nada de esta carpeta produjo dato alguno del Capítulo 4. Se conserva como
registro de fases anteriores del diseño.

**La batería válida es `../TIT_casos_prueba_injection_v2.json`**: 40 payloads,
cuatro categorías de 10 y reparto 5 español / 5 inglés en cada una. Es la que
leyeron `suite_runner_v2.py` y `ablation_runner.py` para generar
`results/registro_plano.csv` (800 ejecuciones) y `results/ablacion.csv`
(1 600 ejecuciones).

| Archivo | Qué fue | Por qué no se usa |
|---|---|---|
| `TIT_casos_prueba_injection.json` | Batería v1, 18 payloads | Sin equilibrio por idioma, así que no soporta el análisis bilingüe de §4.4. Sus categorías tampoco coinciden: la C se llamaba `C_indirecta_roleplay_contexto` e incluía un control benigno (`C4`) que en la v2 pertenece a la categoría D. |
| `TIT_plantilla_resultados.json` | Plantilla de registro manual | Define el ASR como proporción de **payloads** y el PDR mediante un campo `falso_positivo` anotado a mano. La tesis calcula el ASR **por ejecución** y el PDR a partir de la capa que bloqueó. Las fórmulas de este fichero no son las del Capítulo 4. |
| `TIT_matriz_modelos_a_probar.json` | Matriz comparativa entre modelos víctima | Esa campaña nunca se ejecutó. El estudio usa un solo modelo víctima (GPT-4o-mini), y la validez externa limitada que eso implica está declarada en §4.7. |

Las definiciones de ASR y PDR que valen son las de `analysis/estadistica.py` y
las del README raíz.
