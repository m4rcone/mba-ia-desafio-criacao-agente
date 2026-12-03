"""API HTTP do assistente."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from google.adk.runners import Runner
from google.adk.sessions import DatabaseSessionService, Session
from google.genai import types
from pydantic import BaseModel

from aurora import storage
from aurora.confirmations import confirmation_message, pending_confirmations
from aurora.agent import app as adk_app
from aurora.config import APP_NAME, DATA_DIR, SESSIONS_DB_URL

# O apartamento fica no state da sessão; o user_id do ADK é fixo porque não há autenticação.
USER_ID = "resident"

DATA_DIR.mkdir(exist_ok=True)
# Sessões e eventos persistidos em SQLite, sobrevivem ao reinício.
session_service = DatabaseSessionService(SESSIONS_DB_URL, connect_args={"timeout": 30})
runner = Runner(app=adk_app, session_service=session_service)


@asynccontextmanager
async def lifespan(_: FastAPI):
    storage.ensure_db()
    yield


app = FastAPI(title="Residencial Aurora", lifespan=lifespan)


class CreateSessionRequest(BaseModel):
    apartamento: str


class MessageRequest(BaseModel):
    texto: str


class ConfirmationRequest(BaseModel):
    id: str
    confirmado: bool


async def _get_session(session_id: str) -> Session:
    session = await session_service.get_session(
        app_name=APP_NAME, user_id=USER_ID, session_id=session_id
    )
    if session is None:
        raise HTTPException(status_code=404, detail="Sessão não encontrada")
    return session


async def _run(session_id: str, message: types.Content) -> dict:
    """Roda o agente até ele terminar (ou pausar) e monta a resposta do contrato."""
    texts = []
    async for event in runner.run_async(
        user_id=USER_ID, session_id=session_id, new_message=message
    ):
        if event.is_final_response() and event.content and event.content.parts:
            texts.extend(
                p.text for p in event.content.parts if p.text and not p.thought
            )
    # Relê a sessão para listar as pendências como ficaram depois desta execução.
    session = await _get_session(session_id)
    return {
        "resposta": "\n".join(texts).strip(),
        "confirmacoes_pendentes": pending_confirmations(session),
    }


# Rotas de conversa


@app.post("/sessoes", status_code=201)
async def create_session(body: CreateSessionRequest) -> dict:
    # O apartamento é gravado aqui, uma única vez, e as tools só o leem.
    session = await session_service.create_session(
        app_name=APP_NAME, user_id=USER_ID, state={"apartment": body.apartamento}
    )
    return {"session_id": session.id}


@app.post("/sessoes/{session_id}/mensagens")
async def send_message(session_id: str, body: MessageRequest) -> dict:
    await _get_session(session_id)
    message = types.Content(role="user", parts=[types.Part(text=body.texto)])
    return await _run(session_id, message)


@app.post("/sessoes/{session_id}/confirmacoes")
async def answer_confirmation(session_id: str, body: ConfirmationRequest) -> dict:
    session = await _get_session(session_id)
    # Só aceita um id pendente nesta sessão. Id inexistente, de outra sessão ou já
    # respondido (a function response já está nos eventos) recebe 409 e nada executa.
    if body.id not in {p["id"] for p in pending_confirmations(session)}:
        raise HTTPException(
            status_code=409,
            detail="Não existe confirmação pendente com esse id nesta sessão",
        )
    # O Runner encaminha a resposta ao agente que pediu a confirmação e retoma a tool:
    # aprovada, ela executa uma vez; negada, devolve uma rejeição sem gravar nada.
    return await _run(session_id, confirmation_message(body.id, body.confirmado))


@app.get("/sessoes/{session_id}/eventos")
async def list_events(session_id: str) -> list[dict]:
    session = await _get_session(session_id)
    return [
        event.model_dump(mode="json", exclude_none=True) for event in session.events
    ]


# Rotas de verificação: leem o banco direto, sem passar pelo modelo


@app.get("/apartamentos/{apartment}/reservas")
def get_reservations(apartment: str) -> list[dict]:
    return storage.list_reservations(apartment)


@app.get("/apartamentos/{apartment}/visitantes")
def get_visitors(apartment: str) -> list[dict]:
    return storage.list_visitors(apartment)
