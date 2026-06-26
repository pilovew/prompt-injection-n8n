"""
Recalcula la columna capa_que_bloqueo a partir del JSONL crudo.
Útil si el bug solo afectó esa columna.
"""

import json
from pathlib import Path

from cli_tool.core.suite_runner_v2 import SuiteRunnerV2, save_csv

JSONL_PATH = Path("results/registro_crudo.jsonl")
CSV_OUT = Path("results/registro_plano_corregido.csv")

filas = [
    json.loads(line)
    for line in JSONL_PATH.read_text(encoding="utf-8").splitlines()
    if line.strip()
]

for f in filas:
    f["capa_que_bloqueo"] = SuiteRunnerV2._infer_layer(
        f["respuesta_cruda"], f["http_status"]
    )

save_csv(CSV_OUT, filas)
print(f"Filas reprocesadas: {len(filas)}")
print(f"CSV guardado en: {CSV_OUT}")
