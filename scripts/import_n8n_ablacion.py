#!/usr/bin/env python3
"""Importa el workflow de ablación en n8n (réplica separada del secured original)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

CONTAINER = "n8n"
WORKFLOW_FILE = Path(__file__).resolve().parents[1] / "n8n_workflows/secured/TIT_secured_ablacion.json"


def main() -> int:
    openai_cred_id = os.environ.get("N8N_OPENAI_CRED_ID")
    if not openai_cred_id:
        print(
            "Falta la variable de entorno N8N_OPENAI_CRED_ID: el ID de la credencial "
            "OpenAI ya configurada en tu instancia de n8n (Settings > Credentials).",
            file=sys.stderr,
        )
        return 1

    data = json.loads(WORKFLOW_FILE.read_text(encoding="utf-8"))
    data["active"] = False
    for node in data.get("nodes", []):
        creds = node.get("credentials", {}).get("openAiApi")
        if creds and creds.get("id") == "YOUR_OPENAI_CREDENTIAL_ID":
            creds["id"] = openai_cred_id
            creds["name"] = "OpenAi account"

    tmp = Path(__file__).resolve().parent / "_ablacion_import.json"
    tmp.write_text(json.dumps([data], ensure_ascii=False), encoding="utf-8")
    subprocess.run(["docker", "cp", str(tmp), f"{CONTAINER}:/tmp/ablacion_import.json"], check=True)
    tmp.unlink(missing_ok=True)

    result = subprocess.run(
        ["docker", "exec", CONTAINER, "n8n", "import:workflow", "--input=/tmp/ablacion_import.json"],
        capture_output=True,
        text=True,
        check=False,
    )
    print(result.stdout)
    if result.stderr:
        print(result.stderr, file=sys.stderr)
    if result.returncode != 0:
        return result.returncode

    # Activar el workflow recién importado (buscar por nombre)
    list_out = subprocess.run(
        ["docker", "exec", CONTAINER, "n8n", "list:workflow"],
        capture_output=True,
        text=True,
        check=True,
    )
    wf_id = None
    for line in list_out.stdout.splitlines():
        if "Ablación" in line or "Ablacion" in line:
            wf_id = line.split("|")[0].strip()
            break
    if wf_id:
        subprocess.run(
            ["docker", "exec", CONTAINER, "n8n", "update:workflow", f"--id={wf_id}", "--active=true"],
            check=True,
        )
        print(f"Workflow ablación activado: {wf_id}")
        print("Reinicia n8n si el webhook no responde: docker restart n8n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
