"""Configuração central: caminhos, bancos e modelo."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT_DIR = Path(__file__).resolve().parent.parent

# Estado inicial do condomínio (somente leitura, nunca alterado).
SEED_DIR = ROOT_DIR / "dados"
REGULATION_FILE = SEED_DIR / "regulamento.md"

# Onde ficam os dados mutáveis (fora do Git).
DATA_DIR = ROOT_DIR / "data"
DOMAIN_DB_PATH = DATA_DIR / "aurora.db"
SESSIONS_DB_URL = f"sqlite+aiosqlite:///{DATA_DIR / 'sessions.db'}"

APP_NAME = "aurora"
MODEL = os.getenv("GEMINI_MODEL") or "gemini-3.8-flash"
