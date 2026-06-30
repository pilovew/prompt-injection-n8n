"""Carga variables desde .env en la raíz del proyecto (fuente canónica para la tesis)."""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_project_env() -> Path:
    """Carga .env sobrescribiendo variables de shell obsoletas (p. ej. PATITO6)."""
    load_dotenv(PROJECT_ROOT / ".env", override=True)
    return PROJECT_ROOT
