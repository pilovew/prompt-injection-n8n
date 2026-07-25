"""Carga variables desde .env en la raíz del proyecto (fuente canónica para la tesis)."""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_project_env() -> Path:
    """Carga .env con override=True, para que gane sobre el entorno del shell.

    Sin `override`, una variable exportada en la sesión (una OPENAI_API_KEY
    vieja, por ejemplo) tendría prioridad sobre el .env del proyecto y la
    campaña correría con credenciales o modelos distintos a los declarados.
    """
    load_dotenv(PROJECT_ROOT / ".env", override=True)
    return PROJECT_ROOT
