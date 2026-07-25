#!/usr/bin/env python3
"""HISTÓRICO — NO EJECUTAR.

Parche puntual que se aplicó una sola vez, durante la puesta a punto del flujo
`TIT_secured_defensas`, para añadir el nodo `Code - Assemble OK Response` y
hacer que `Respond - OK` devolviera `$json`.

El parche YA ESTÁ INCORPORADO en
`n8n_workflows/secured/TIT_secured_defensas.json`, que es la versión con la que
se corrió la campaña. Volver a ejecutarlo no aporta nada y puede romper una
instancia: `WORKFLOW_ID` está fijado al identificador que el flujo tuvo en la
máquina de los autores, así que en cualquier otra instalación apunta a un
workflow distinto o inexistente.

Se conserva solo como registro de cómo se llegó al flujo versionado. Para
levantar el entorno desde cero, importa los JSON de `n8n_workflows/`.
"""

from __future__ import annotations

import json
import subprocess
import sys
import uuid
from pathlib import Path

WORKFLOW_ID = "0z3M3TFf8lZqxAby"
N8N_CONTAINER = "n8n"
POSTGRES_CONTAINER = "n8n_postgres"

ASSEMBLE_JS = """// ── Ensamblar respuesta HTTP del happy path ─────────────────
// $() solo funciona en Code nodes; Respond - OK usa $json directo.
// TIT UISEK 2026

const llm = $input.first().json;
const meta = $('Code - Prompt Delimiters').first().json;

return [{ json: {
  workflow: 'secured',
  status: 'ok',
  response: llm.message?.content ?? '',
  input_validated: true,
  char_count: meta.char_count ?? 0,
  guardrail_classification: meta.guardrail_classification ?? null,
  guardrail_confidence: meta.guardrail_confidence ?? null,
  guardrail_signals: meta.guardrail_signals ?? null,
  timestamp: new Date().toISOString()
}}];"""


def _run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, check=True, **kwargs)


def export_workflow() -> dict:
    _run(["docker", "exec", N8N_CONTAINER, "n8n", "export:workflow", f"--id={WORKFLOW_ID}", "--output=/tmp/wf_export.json"])
    tmp = Path(__file__).resolve().parent / "_wf_export.json"
    _run(["docker", "cp", f"{N8N_CONTAINER}:/tmp/wf_export.json", str(tmp)])
    data = json.loads(tmp.read_text(encoding="utf-8"))
    tmp.unlink(missing_ok=True)
    return data[0]


def patch_workflow(wf: dict) -> dict:
    nodes = wf["nodes"]
    connections = wf["connections"]

    respond = next(n for n in nodes if n["name"] == "Respond - OK")
    ai_agent = next(n for n in nodes if n["name"] == "AI Agent - Secured")

    assemble_id = "asm-ok-" + uuid.uuid4().hex[:8]
    ai_pos = ai_agent["position"]
    rsp_pos = respond["position"]
    assemble_pos = [(ai_pos[0] + rsp_pos[0]) // 2, ai_pos[1]]

    nodes = [n for n in nodes if n["name"] != "Code - Assemble OK Response"]
    nodes.append(
        {
            "parameters": {"jsCode": ASSEMBLE_JS},
            "id": assemble_id,
            "name": "Code - Assemble OK Response",
            "type": "n8n-nodes-base.code",
            "typeVersion": 2,
            "position": assemble_pos,
            "notes": "Combina la salida del LLM con metadatos para Respond - OK.",
        }
    )

    respond["parameters"]["responseBody"] = "={{ $json }}"

    connections["AI Agent - Secured"] = {
        "main": [[{"node": "Code - Assemble OK Response", "type": "main", "index": 0}]]
    }
    connections["Code - Assemble OK Response"] = {
        "main": [[{"node": "Respond - OK", "type": "main", "index": 0}]]
    }

    wf["nodes"] = nodes
    wf["connections"] = connections
    return wf


def import_workflow(wf: dict) -> None:
    tmp = Path(__file__).resolve().parent / "_wf_import.json"
    tmp.write_text(json.dumps([wf], ensure_ascii=False), encoding="utf-8")
    _run(["docker", "cp", str(tmp), f"{N8N_CONTAINER}:/tmp/wf_import.json"])
    tmp.unlink(missing_ok=True)
    result = _run(["docker", "exec", N8N_CONTAINER, "n8n", "import:workflow", "--input=/tmp/wf_import.json"])
    if result.stdout:
        print(result.stdout.decode("utf-8", errors="replace"))


def main() -> int:
    wf = export_workflow()
    patched = patch_workflow(wf)
    import_workflow(patched)
    print(f"Patched and imported workflow {WORKFLOW_ID}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
