"""Regulamento dividido em capítulos, para ser consultado por partes."""

import re

from aurora.config import REGULATION_FILE


def _split_chapters() -> list[tuple[str, str]]:
    """Devolve [(título, texto completo do capítulo)] na ordem do arquivo."""
    text = REGULATION_FILE.read_text(encoding="utf-8")
    # Cada capítulo começa em "## Capítulo ...": o lookahead mantém o título no pedaço.
    parts = re.split(r"(?m)^(?=## )", text)
    chapters = []
    for part in parts:
        if part.startswith("## "):
            title = part.splitlines()[0].removeprefix("## ").strip()
            chapters.append((title, part.strip()))
    return chapters


CHAPTERS = _split_chapters()

# Índice só com os títulos: é o que o especialista vê para escolher o capítulo.
CHAPTER_INDEX = "\n".join(
    f"{i}. {title}" for i, (title, _) in enumerate(CHAPTERS, start=1)
)


def get_chapter(number: int) -> str | None:
    if 1 <= number <= len(CHAPTERS):
        return CHAPTERS[number - 1][1]
    return None
