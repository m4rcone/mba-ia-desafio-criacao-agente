"""Restaura reservas e visitantes ao estado de `dados/`. Uso: uv run python -m aurora.reset"""

from aurora.storage import reset_db

if __name__ == "__main__":
    reset_db()
    print("Dados restaurados a partir de dados/.")
