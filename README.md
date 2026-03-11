# Tesis LCNC — Evaluación de Prompt Injection en n8n

Este repositorio contiene:
- **Infraestructura** con `docker-compose` para levantar **n8n + PostgreSQL** con configuración orientada a **auditoría forense / telemetría** (persistiendo ejecuciones).
- **CLI ofensiva (Python)** para ejecutar ataques contra webhooks y la API REST v1 de n8n.
- **Análisis (Pandas/Matplotlib)** para calcular métricas (ASR/PDR/latencia) y visualizaciones.

## Requisitos
- Docker + Docker Compose
- Python 3.10+

## Levantar n8n + PostgreSQL

1) Copia variables de entorno:

```bash
cp .env.example .env
```

2) Levanta servicios:

```bash
docker compose -f infrastructure/docker-compose.yml up -d
```

3) Abre n8n:
- `http://localhost:5678`

## Instalar CLI (local)

```bash
python -m venv .venv
source .venv/bin/activate  # en Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Uso rápido (placeholders)

```bash
python -m cli_tool.main ping
python -m cli_tool.main attack-webhook --url "http://localhost:5678/webhook/..." --payload "test"
python -m cli_tool.main run-workflow --base-url "http://localhost:5678" --workflow-id "123" --payload "test"
```

## Estructura
- `infrastructure/`: docker-compose de entorno vulnerable
- `n8n_workflows/`: JSON de workflows baseline/secured
- `cli_tool/`: módulo principal ofensivo (Typer + HTTPX)
- `analysis/`: scripts de métricas y visualización
