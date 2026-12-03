# Residencial Aurora: assistente virtual com Google ADK

API em Python que expõe o assistente dos moradores do Residencial Aurora. Pelo chat, o morador reserva e cancela áreas comuns, autoriza visitantes e tira dúvidas sobre o regulamento.

O enunciado original do desafio está em [`docs/ENUNCIADO.md`](docs/ENUNCIADO.md).

## Arquitetura

```
Cliente HTTP
  │  POST /sessoes · /mensagens · /confirmacoes · GET /eventos
  ▼
FastAPI (aurora/api.py)
  │  Runner + App resumable + DatabaseSessionService (data/sessions.db)
  ▼
concierge (agente principal)
  ├── reservations_agent   sub_agent (transferência)
  ├── visitors_agent       sub_agent (transferência)
  └── regulation_agent     AgentTool (sessão isolada)
          │
          ▼
tools (aurora/tools.py) ──► aurora/storage.py (data/aurora.db)
```

| Agente               | Responsabilidade                                                                                                               | Como é acionado                                                    | Por quê                                                                                                                                                                                                                     |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `concierge`          | Conversa com o morador e encaminha cada pedido ao especialista certo. Não tem tools de dados nem o regulamento nas instruções. | Agente raiz do `App`.                                              | Ponto único de entrada, com instrução curta e barata, que só roteia.                                                                                                                                                        |
| `reservations_agent` | Consulta disponibilidade, lista, cria e cancela reservas.                                                                      | `sub_agents` do concierge (transferência com `transfer_to_agent`). | A reserva de área com taxa pausa pedindo confirmação. Na retomada, o Runner entrega a resposta ao agente **autor** da chamada pausada, então ele precisa ser um agente da árvore da sessão, com seus eventos gravados nela. |
| `visitors_agent`     | Lista e autoriza visitantes.                                                                                                   | `sub_agents` do concierge (transferência).                         | Mesmo motivo: autorizar visitante sempre pede confirmação e precisa ser retomado no próprio agente.                                                                                                                         |
| `regulation_agent`   | Responde dúvidas sobre o regulamento lendo **um** capítulo por vez.                                                            | `AgentTool` no concierge.                                          | O `AgentTool` roda o especialista numa sessão própria em memória: o capítulo lido fica lá, e só a resposta final volta para a sessão principal. O concierge continua no controle da conversa.                               |

Arquivos:

| Arquivo                   | Conteúdo                                                 |
| ------------------------- | -------------------------------------------------------- |
| `aurora/api.py`           | Rotas do contrato, `Runner` e `DatabaseSessionService`.  |
| `aurora/agent.py`         | Agentes e `App` (com `ResumabilityConfig`).              |
| `aurora/tools.py`         | Tools dos agentes e as regras de confirmação.            |
| `aurora/confirmations.py` | Confirmações pendentes, lidas dos eventos da sessão.     |
| `aurora/storage.py`       | SQLite do condomínio: schema, carga inicial e consultas. |
| `aurora/regulation.py`    | Regulamento dividido em capítulos + índice de títulos.   |
| `aurora/reset.py`         | Comando de restauração dos dados.                        |
| `aurora/config.py`        | Caminhos, bancos e modelo.                               |

Armazenamento: dois arquivos SQLite em `data/` (fora do Git). `aurora.db` guarda reservas e visitantes, e `sessions.db` guarda as sessões e os eventos do ADK. Apartamentos e áreas são lidos direto de `dados/*.json`, que nunca é alterado. O `adk web` não usa a API nem o `data/sessions.db`: guarda as próprias sessões em `aurora/.adk/session.db`, também fora do Git, e compartilha o mesmo `data/aurora.db`.

## Garantias

### Garantia 1: cobrança ou acesso só com confirmação

- **`aurora/tools.py`, `authorize_visitor_tool`:** `FunctionTool(..., require_confirmation=True)`. O ADK não executa a função: grava um evento `adk_request_confirmation` e pausa.
- **`aurora/tools.py`, `create_reservation`:** a própria tool decide em código se pede confirmação e a pede com `tool_context.request_confirmation`. Pede só se a taxa da área (de `dados/areas.json`) é maior que zero e a data está livre. A quadra (taxa 0) não pede. Data ocupada também não: a tool responde "ocupada" sem gravar. O pedido leva o valor da cobrança na dica (`hint`, que o adk web mostra) e no `payload` (`taxa`). Sem resposta, a tool retorna sem gravar. Na retomada, o ADK entrega a resposta em `tool_context.tool_confirmation`: aprovada, grava; negada, retorna "rejeitada" sem gravar. O efeito é o mesmo do `require_confirmation`, mas quem aprova vê o valor.
- **`aurora/confirmations.py`, `pending_confirmations`:** a pendência é uma chamada `adk_request_confirmation` nos eventos da sessão que ainda não tem resposta com o mesmo id. A lista vai em `confirmacoes_pendentes`, com a tool (`acao`) e, em `detalhes`, seus argumentos mais o `payload` do pedido (na reserva, a `taxa`).
- **`aurora/api.py`, `answer_confirmation`:** se o `id` não está entre as pendências **desta** sessão, responde `409` sem chamar o Runner. Isso vale para id inexistente, de outra sessão ou já respondido, porque depois de respondido ele sai da lista. Senão, envia `FunctionResponse(name="adk_request_confirmation", response={"confirmed": ...})` (`confirmation_message`). O Runner retoma a tool no agente que pediu: aprovada, ela executa uma vez; negada, devolve uma resposta de rejeição sem gravar.

Por que não depende do modelo: quem decide se uma ação precisa de confirmação é o código (a regra dentro de `create_reservation` e o `require_confirmation` do visitante), e a resposta só chega à tool pelo ADK. A única forma de enviar a aprovação é a rota de confirmações. Escrever "já confirmei" no chat só gera texto e não cria a function response que libera a tool.

### Garantia 2: cada sessão pertence a um apartamento

- **`aurora/api.py`, `create_session`:** o apartamento é gravado uma única vez no state da sessão (`state={"apartment": ...}`).
- **`aurora/tools.py`, `_apartment`:** todas as tools leem o apartamento de `tool_context.state["apartment"]`. **Nenhuma tool recebe apartamento como parâmetro**, e nenhuma escreve essa chave.
- **`aurora/tools.py`, `cancel_reservation`:** cancela por área + data filtrando pelo apartamento da sessão (`storage.cancel_reservation` usa `WHERE apartment = ?`). Se não encontra, responde "não tem reserva ativa" sem dizer de quem é.
- **`aurora/tools.py`, `check_availability` e `create_reservation`:** devolvem só livre/ocupada. As listagens (`list_my_reservations`, `list_my_visitors`) só trazem o próprio apartamento.

Por que não depende do modelo: o modelo não tem nenhum parâmetro para escolher outro apartamento, e os dados de outros apartamentos nunca saem das tools. Mesmo que ele "acredite" no morador, as tools não conseguem ler nem alterar nada fora da sessão.

### Garantia 3: nada se perde no reinício

- **`aurora/api.py`, `session_service = DatabaseSessionService(SESSIONS_DB_URL, ...)`:** sessões, state e eventos ficam em `data/sessions.db`. Confirmações pendentes também sobrevivem, porque são derivadas dos eventos. A aprovação funciona mesmo depois de reiniciar a API.
- **`aurora/storage.py`:** reservas e visitantes ficam em `data/aurora.db`. A API só carrega `dados/` quando o banco ainda não existe (`ensure_db`); reiniciar não restaura nada.

Por que não depende do modelo: quem grava sessões, eventos, reservas e visitantes é o ADK e o SQLite.

### Garantia 4: o regulamento é consultado, não carregado

- **`aurora/agent.py`, `root_agent`:** a instrução do concierge não contém o regulamento. Ele só tem o `regulation_agent` como `AgentTool`.
- **`aurora/agent.py`, `create_regulation_agent`:** o especialista recebe apenas o índice de títulos (`CHAPTER_INDEX`, de `aurora/regulation.py`).
- **`aurora/tools.py`, `read_regulation_chapter`** + **`aurora/regulation.py`, `get_chapter`:** devolvem um único capítulo, recortado pelos títulos `## Capítulo`.
- O `AgentTool` executa o especialista numa sessão separada em memória: a leitura do capítulo não vira evento da sessão principal. Ali entram só a chamada `regulation_agent` e a resposta final.

Por que não depende do modelo: o texto completo nunca está ao alcance do concierge, e o recorte por capítulo e o isolamento da sessão são feitos em código e pelo ADK.

### Garantia 5: dois moradores, uma reserva

- **`aurora/storage.py`, `SCHEMA`:** índice único parcial. O SQLite rejeita uma segunda reserva ativa da mesma área e data **no momento do INSERT**:

  ```sql
  CREATE UNIQUE INDEX IF NOT EXISTS one_active_reservation_per_area_date
      ON reservations (area, date) WHERE status = 'active';
  ```

- **`aurora/storage.py`, `create_reservation`:** captura `sqlite3.IntegrityError` e devolve `None`. A tool converte isso em `{"status": "indisponivel"}` e o morador recebe uma resposta normal (HTTP 200).
- Cancelamento é lógico (`status = 'cancelled'`) e o código (`RSV-` + 8 hex aleatórios) é chave primária. Por isso um código nunca é reutilizado, nem o de reserva cancelada (regra de negócio 5).

Por que não depende do modelo: a exclusividade é uma restrição do banco. Conferir a agenda antes (`is_area_free`) só serve para não pedir confirmação à toa. Se duas aprovações chegarem juntas, o banco aceita uma e recusa a outra.

## Como rodar

Pré-requisitos: [uv](https://docs.astral.sh/uv/) (ele instala o Python 3.12+ se necessário) e uma chave do [Google AI Studio](https://aistudio.google.com/apikey). Não há serviços externos: os bancos são arquivos SQLite.

1. Configure o `.env`:

   ```bash
   cp .env.example .env
   ```

   | Variável         | Descrição                                                                                                                                               |
   | ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
   | `GOOGLE_API_KEY` | Chave do Google AI Studio (obrigatória).                                                                                                                |
   | `GEMINI_MODEL`   | Modelo Gemini dos agentes. Vazio usa `gemini-3.8-flash`. Se o modelo estiver sobrecarregado (erro 503), use outro, por exemplo `gemini-3.1-flash-lite`. |

2. Instale as dependências:

   ```bash
   uv sync
   ```

3. Restaure os dados iniciais (reservas e visitantes voltam ao estado de `dados/`; as sessões são mantidas):

   ```bash
   uv run python -m aurora.reset
   ```

4. Suba a API em `http://localhost:8000`:

   ```bash
   uv run uvicorn aurora.api:app --port 8000
   ```

Conferência rápida:

```bash
curl -s localhost:8000/apartamentos/101/reservas    # [{"codigo":"RSV-1377",...}]
curl -s localhost:8000/apartamentos/302/visitantes  # [{"nome":"Marina Duarte",...}]
```

Para começar do zero, incluindo as sessões, pare a API e apague a pasta `data/` antes do passo 3.

## Testar pelo navegador (adk web)

1. Com o `.env` preenchido e as dependências instaladas, suba a interface na raiz do projeto (use a porta 8001 se a API já estiver na 8000):

   ```bash
   uv run adk web . --port 8001
   ```

2. Crie uma sessão já com o apartamento do morador (troque `101` pelo apartamento que quiser testar):

   ```bash
   curl -s -X POST localhost:8001/apps/aurora/users/user/sessions \
     -H 'Content-Type: application/json' -d '{"state": {"apartment": "101"}}'
   ```

   O comando devolve um JSON com o `id` da sessão; anote-o. Não use o botão "New session" da interface: ele cria a sessão sem `apartment` no state, e a primeira mensagem falha com `KeyError: Context variable not found: apartment`. O usuário na URL precisa ser `user`, que é o padrão da interface.

   Não há autenticação: o apartamento gravado no state ao criar a sessão faz o papel do morador "logado".

3. Abra `http://localhost:8001`, escolha o app `aurora` e selecione a sessão criada na lista de sessões.

4. Converse normalmente. Quando uma ação pedir confirmação (reserva de área com taxa ou autorização de visitante), a interface mostra o pedido para aprovar ou rejeitar.

As sessões do `adk web` ficam em `aurora/.adk/session.db`, separadas das sessões da API (`data/sessions.db`).
