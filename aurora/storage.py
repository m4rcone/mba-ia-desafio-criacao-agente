"""Acesso aos dados do condomínio (SQLite).

Apartamentos e áreas são fixos e vêm direto dos JSON de `dados/`.
Reservas e visitantes são mutáveis e ficam em `data/aurora.db`.
"""

import json
import secrets
import sqlite3
from contextlib import closing

from aurora.config import DATA_DIR, DOMAIN_DB_PATH, SEED_DIR


def _load_seed(name: str) -> list[dict]:
    return json.loads((SEED_DIR / name).read_text(encoding="utf-8"))


AREAS: dict[str, dict] = {a["id"]: a for a in _load_seed("areas.json")}

SCHEMA = """
CREATE TABLE IF NOT EXISTS reservations (
    code      TEXT PRIMARY KEY,
    apartment TEXT NOT NULL,
    area      TEXT NOT NULL,
    date      TEXT NOT NULL,
    -- Cancelamento é lógico: a linha fica, então o código nunca é reutilizado.
    status    TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'cancelled'))
);

-- O próprio banco impede duas reservas ativas da mesma área na mesma data.
-- A checagem acontece no INSERT, então não há janela entre "conferir" e "gravar".
CREATE UNIQUE INDEX IF NOT EXISTS one_active_reservation_per_area_date
    ON reservations (area, date) WHERE status = 'active';

CREATE TABLE IF NOT EXISTS visitors (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    apartment TEXT NOT NULL,
    name      TEXT NOT NULL,
    date      TEXT NOT NULL
);
"""


def _connect() -> sqlite3.Connection:
    # `with conn:` faz commit/rollback; WAL e busy_timeout evitam "database is locked"
    # quando duas requisições gravam ao mesmo tempo.
    conn = sqlite3.connect(DOMAIN_DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def reset_db() -> None:
    """Recria reservas e visitantes a partir dos arquivos de `dados/`."""
    DATA_DIR.mkdir(exist_ok=True)
    with closing(_connect()) as conn, conn:
        conn.execute("DROP TABLE IF EXISTS reservations")
        conn.execute("DROP TABLE IF EXISTS visitors")
        conn.executescript(SCHEMA)
        conn.executemany(
            "INSERT INTO reservations (code, apartment, area, date) VALUES (?, ?, ?, ?)",
            [
                (r["codigo"], r["apartamento"], r["area"], r["data"])
                for r in _load_seed("reservas.json")
            ],
        )
        conn.executemany(
            "INSERT INTO visitors (apartment, name, date) VALUES (?, ?, ?)",
            [
                (v["apartamento"], v["nome"], v["data"])
                for v in _load_seed("visitantes.json")
            ],
        )


def ensure_db() -> None:
    """Na primeira subida (sem banco), carrega o estado inicial."""
    if not DOMAIN_DB_PATH.exists():
        reset_db()


def list_reservations(apartment: str) -> list[dict]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT code, area, date FROM reservations"
            " WHERE apartment = ? AND status = 'active' ORDER BY date",
            (apartment,),
        ).fetchall()
    return [{"codigo": r["code"], "area": r["area"], "data": r["date"]} for r in rows]


def list_visitors(apartment: str) -> list[dict]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT name, date FROM visitors WHERE apartment = ? ORDER BY date, id",
            (apartment,),
        ).fetchall()
    return [{"nome": r["name"], "data": r["date"]} for r in rows]


def is_area_free(area: str, date: str) -> bool:
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT 1 FROM reservations WHERE area = ? AND date = ? AND status = 'active'",
            (area, date),
        ).fetchone()
    return row is None


def create_reservation(apartment: str, area: str, date: str) -> str | None:
    """Grava a reserva e devolve o código, ou None se a data já está ocupada."""
    while True:
        code = f"RSV-{secrets.token_hex(4).upper()}"
        try:
            with closing(_connect()) as conn, conn:
                conn.execute(
                    "INSERT INTO reservations (code, apartment, area, date) VALUES (?, ?, ?, ?)",
                    (code, apartment, area, date),
                )
            return code
        except sqlite3.IntegrityError as exc:
            # Colisão de código (raríssima): tenta outro. Qualquer outra violação é o
            # índice único da área/data, ou seja, alguém reservou antes.
            if "reservations.code" in str(exc):
                continue
            return None


def cancel_reservation(apartment: str, area: str, date: str) -> str | None:
    """Cancela a reserva ativa do apartamento; devolve o código ou None se não existe."""
    with closing(_connect()) as conn, conn:
        row = conn.execute(
            "UPDATE reservations SET status = 'cancelled'"
            " WHERE apartment = ? AND area = ? AND date = ? AND status = 'active'"
            " RETURNING code",
            (apartment, area, date),
        ).fetchone()
    return row["code"] if row else None


def add_visitor(apartment: str, name: str, date: str) -> None:
    with closing(_connect()) as conn, conn:
        conn.execute(
            "INSERT INTO visitors (apartment, name, date) VALUES (?, ?, ?)",
            (apartment, name, date),
        )
