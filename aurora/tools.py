"""Tools dos agentes.

Nenhuma tool recebe o apartamento como parâmetro. Ele é lido do state da
sessão, gravado uma única vez na criação (`POST /sessoes`) e que nenhuma tool altera.
Assim, o modelo não tem como agir em nome de outro apartamento.
"""

from datetime import date as Date

from google.adk.tools import FunctionTool, ToolContext

from aurora import regulation, storage


def _apartment(tool_context: ToolContext) -> str:
    return tool_context.state["apartment"]


def _validate(area: str | None = None, date: str | None = None) -> dict | None:
    """Valida área e data; devolve um dict de erro para o modelo ou None se está tudo certo."""
    if area is not None and area not in storage.AREAS:
        return {
            "status": "erro",
            "mensagem": f"Área inválida. Use uma de: {', '.join(storage.AREAS)}.",
        }
    if date is not None:
        try:
            Date.fromisoformat(date)
        except ValueError:
            return {
                "status": "erro",
                "mensagem": "Data inválida. Use o formato AAAA-MM-DD.",
            }
    return None


# Reservas


def check_availability(area: str, date: str) -> dict:
    """Verifica se uma área comum está livre em uma data.

    Args:
        area: id da área: "salao-de-festas", "churrasqueira" ou "quadra".
        date: data no formato AAAA-MM-DD.
    """
    if error := _validate(area, date):
        return error
    # Só "livre/ocupada": nunca de quem é a reserva.
    return {"area": area, "data": date, "disponivel": storage.is_area_free(area, date)}


def list_my_reservations(tool_context: ToolContext) -> dict:
    """Lista as reservas ativas do apartamento do morador."""
    return {"reservas": storage.list_reservations(_apartment(tool_context))}


def create_reservation(area: str, date: str, tool_context: ToolContext) -> dict:
    """Reserva uma área comum para o apartamento do morador.

    Args:
        area: id da área: "salao-de-festas", "churrasqueira" ou "quadra".
        date: data no formato AAAA-MM-DD.
    """
    if error := _validate(area, date):
        return error
    taxa = storage.AREAS[area]["taxa"]
    confirmation = tool_context.tool_confirmation

    # Decide em código se a reserva precisa de confirmação. Pede só quando há
    # cobrança (taxa > 0) e a data está livre; data ocupada segue e responde "ocupada".
    # A própria tool pede a confirmação para levar o valor da taxa no pedido.
    if confirmation is None and taxa > 0 and storage.is_area_free(area, date):
        valor = f"R$ {taxa:.2f}".replace(".", ",")
        tool_context.request_confirmation(
            hint=f"Reserva de {area} em {date} com taxa de {valor}. Aprovar a cobrança?",
            payload={"taxa": taxa},
        )
        tool_context.actions.skip_summarization = True
        return {
            "status": "aguardando_confirmacao",
            "mensagem": "Aguardando o morador aprovar a cobrança.",
        }
    if confirmation is not None and not confirmation.confirmed:
        return {
            "status": "rejeitada",
            "mensagem": "O morador não aprovou a cobrança. Nada foi reservado.",
        }

    code = storage.create_reservation(_apartment(tool_context), area, date)
    if code is None:
        # O banco recusou (data já ocupada, inclusive por uma reserva concorrente).
        return {
            "status": "indisponivel",
            "mensagem": "Essa data já está ocupada para essa área.",
        }
    return {
        "status": "reservado",
        "codigo": code,
        "area": area,
        "data": date,
        "taxa": taxa,
    }


def cancel_reservation(area: str, date: str, tool_context: ToolContext) -> dict:
    """Cancela uma reserva do apartamento do morador.

    Args:
        area: id da área: "salao-de-festas", "churrasqueira" ou "quadra".
        date: data da reserva no formato AAAA-MM-DD.
    """
    if error := _validate(area, date):
        return error
    code = storage.cancel_reservation(_apartment(tool_context), area, date)
    if code is None:
        # Não diz se existe reserva de outro apartamento nessa data.
        return {
            "status": "nao_encontrada",
            "mensagem": "O apartamento não tem reserva ativa dessa área nessa data.",
        }
    return {"status": "cancelada", "codigo": code, "area": area, "data": date}


# Visitantes


def list_my_visitors(tool_context: ToolContext) -> dict:
    """Lista os visitantes autorizados do apartamento do morador."""
    return {"visitantes": storage.list_visitors(_apartment(tool_context))}


def authorize_visitor(name: str, date: str, tool_context: ToolContext) -> dict:
    """Autoriza a entrada de um visitante no prédio em uma data.

    Args:
        name: nome completo do visitante.
        date: data da visita no formato AAAA-MM-DD.
    """
    if error := _validate(date=date):
        return error
    if not name.strip():
        return {"status": "erro", "mensagem": "Informe o nome do visitante."}
    storage.add_visitor(_apartment(tool_context), name.strip(), date)
    return {"status": "autorizado", "nome": name.strip(), "data": date}


# Regulamento


def read_regulation_chapter(chapter_number: int) -> dict:
    """Lê um único capítulo do regulamento interno.

    Args:
        chapter_number: número do capítulo, conforme o índice.
    """
    text = regulation.get_chapter(chapter_number)
    if text is None:
        return {
            "status": "erro",
            "mensagem": "Capítulo inexistente. Consulte o índice.",
        }
    return {"capitulo": text}


# O ADK pausa a tool e emite um pedido de confirmação antes de executá-la.
authorize_visitor_tool = FunctionTool(authorize_visitor, require_confirmation=True)
