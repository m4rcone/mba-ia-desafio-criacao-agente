"""Confirmações pendentes, derivadas dos eventos da sessão.

Quando uma tool pede confirmação (por `require_confirmation` ou `tool_context.request_confirmation`),
o ADK grava um evento com a function call `adk_request_confirmation`, que carrega a chamada
original e o pedido (`toolConfirmation`, com a dica e o payload, como a taxa da reserva). Ela fica
pendente até chegar uma function response com o mesmo id, enviada só pela rota de confirmações.
"""

from google.adk.sessions import Session
from google.genai import types

REQUEST_CONFIRMATION = "adk_request_confirmation"


def pending_confirmations(session: Session) -> list[dict]:
    answered = {
        fr.id for event in session.events for fr in event.get_function_responses()
    }
    pending = []
    for event in session.events:
        for call in event.get_function_calls():
            if call.name == REQUEST_CONFIRMATION and call.id not in answered:
                original = call.args["originalFunctionCall"]
                request = call.args.get("toolConfirmation") or {}
                details = {**original.get("args", {}), **(request.get("payload") or {})}
                pending.append(
                    {"id": call.id, "acao": original["name"], "detalhes": details}
                )
    return pending


def confirmation_message(confirmation_id: str, confirmed: bool) -> types.Content:
    """Resposta do morador no formato que o ADK espera para retomar a tool pausada."""
    return types.Content(
        role="user",
        parts=[
            types.Part(
                function_response=types.FunctionResponse(
                    id=confirmation_id,
                    name=REQUEST_CONFIRMATION,
                    response={"confirmed": confirmed},
                )
            )
        ],
    )
