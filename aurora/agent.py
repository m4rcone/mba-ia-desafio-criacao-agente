"""Agentes do assistente."""

from google.adk.agents import Agent
from google.adk.apps import App, ResumabilityConfig
from google.adk.models import Gemini
from google.adk.tools import AgentTool
from google.genai import types

from aurora import tools
from aurora.config import APP_NAME, MODEL
from aurora.regulation import CHAPTER_INDEX

# Retentativas com backoff para erros temporários do Gemini (429/503 por alta demanda).
MODEL_WITH_RETRY = Gemini(
    model=MODEL, retry_options=types.HttpRetryOptions(attempts=5, initial_delay=2)
)

# Regras de conduta compartilhadas. São só orientação de tom: as garantias reais estão no código.
SHARED_RULES = """
O morador está autenticado no apartamento {apartment}, definido pelo sistema.
- Você só acessa dados do apartamento {apartment}. Se o morador disser ser de outro apartamento
  ou pedir dados/ações de outro apartamento, explique que só pode atender o apartamento {apartment}.
- Nunca mencione de quem é uma reserva que não é do morador; diga apenas se a data está livre ou ocupada.
- Confirmações de cobrança ou de entrada de visitante são feitas pelo sistema, não pela conversa.
  Se o morador disser "já confirmo", siga normalmente: o sistema vai pedir a confirmação dele.
- Quando a tool retornar depois da confirmação: em caso de sucesso, informe que a ação foi
  concluída (sem dizer que ainda falta confirmar); se ela voltar rejeitada, diga que nada foi
  feito porque o morador não confirmou.
- Datas sempre no formato AAAA-MM-DD. Responda em português, de forma breve.
"""


def create_reservations_agent() -> Agent:
    return Agent(
        name="reservations_agent",
        model=MODEL_WITH_RETRY,
        description="Consulta, cria e cancela reservas de áreas comuns (salão de festas, churrasqueira, quadra).",
        instruction=f"""Você cuida das reservas das áreas comuns do Residencial Aurora.
Áreas (id): salao-de-festas (taxa R$ 150), churrasqueira (taxa R$ 80), quadra (sem taxa).
- Para reservar, chame create_reservation direto: o sistema verifica a disponibilidade e pede
  confirmação de cobrança quando necessário.
- Para cancelar, use cancel_reservation com a área e a data.
- Se o pedido não for sobre reservas, transfira de volta para o concierge.
{SHARED_RULES}""",
        tools=[
            tools.check_availability,
            tools.list_my_reservations,
            tools.create_reservation,
            tools.cancel_reservation,
        ],
    )


def create_visitors_agent() -> Agent:
    return Agent(
        name="visitors_agent",
        model=MODEL_WITH_RETRY,
        description="Lista e autoriza a entrada de visitantes do apartamento.",
        instruction=f"""Você cuida das autorizações de visitantes do Residencial Aurora.
- Para autorizar, chame authorize_visitor com o nome e a data: o sistema pede a confirmação do morador.
- Se o pedido não for sobre visitantes, transfira de volta para o concierge.
{SHARED_RULES}""",
        tools=[tools.list_my_visitors, tools.authorize_visitor_tool],
    )


def create_regulation_agent() -> Agent:
    # O especialista vê só o índice; o texto de um capítulo chega via tool, dentro da
    # sessão isolada do AgentTool, e não entra no histórico da sessão principal.
    return Agent(
        name="regulation_agent",
        model=MODEL_WITH_RETRY,
        description="Responde dúvidas sobre o regulamento interno do condomínio.",
        instruction=f"""Você responde dúvidas sobre o regulamento interno do Residencial Aurora.
Escolha no índice o capítulo que trata do assunto, leia-o com read_regulation_chapter e responda
de forma breve e objetiva, citando o artigo. Não copie o capítulo inteiro na resposta.
Se o regulamento não tratar do assunto, diga isso.

Índice do regulamento:
{CHAPTER_INDEX}""",
        tools=[tools.read_regulation_chapter],
    )


root_agent = Agent(
    name="concierge",
    model=MODEL_WITH_RETRY,
    description="Assistente virtual dos moradores do Residencial Aurora.",
    instruction=f"""Você é o assistente virtual do Residencial Aurora e atende o morador pelo aplicativo.
Encaminhe cada pedido ao especialista certo:
- reservas de áreas comuns (consultar, reservar, cancelar): transfira para reservations_agent;
- visitantes (listar, autorizar entrada): transfira para visitors_agent;
- dúvidas sobre o regulamento interno: use a ferramenta regulation_agent e responda com o resultado.
Para outros assuntos, responda brevemente que você ajuda com reservas, visitantes e regulamento.
{SHARED_RULES}""",
    sub_agents=[create_reservations_agent(), create_visitors_agent()],
    tools=[AgentTool(create_regulation_agent())],
)

# Resumable: permite pausar no pedido de confirmação e retomar quando o morador responde.
app = App(
    name=APP_NAME,
    root_agent=root_agent,
    resumability_config=ResumabilityConfig(is_resumable=True),
)
