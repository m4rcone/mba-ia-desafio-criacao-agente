# AGENTS.md

Assistente virtual do Residencial Aurora: API em Python (FastAPI) com agentes Google ADK. A documentação do projeto (arquitetura, garantias, como rodar) está no `README.md`; o enunciado original está em `docs/ENUNCIADO.md`.

## Comandos

```bash
cp .env.example .env                          # depois preencha GOOGLE_API_KEY
uv sync                                       # instala dependências (versões do uv.lock)
uv run python -m aurora.reset                 # restaura reservas e visitantes a partir de dados/
uv run uvicorn aurora.api:app --port 8000     # sobe a API em http://localhost:8000
```

Verificação rápida com a API no ar:

```bash
curl -s localhost:8000/apartamentos/101/reservas    # deve listar RSV-1377
curl -s localhost:8000/apartamentos/302/visitantes  # deve listar Marina Duarte
```

Inspecionar agentes, transferências e pedidos de confirmação no navegador. Use a porta 8001 se a API já estiver na 8000:

```bash
uv run adk web . --port 8001                  # escolha o app "aurora"
```

O botão "New session" do adk web cria a sessão sem `apartment` no state, e a primeira mensagem falha com `KeyError: Context variable not found: apartment`. As instruções usam `{apartment}` e as tools leem `state["apartment"]`. Crie a sessão já com o apartamento e abra-a na lista de sessões da interface (recarregue a página se ela não aparecer):

```bash
curl -s -X POST localhost:8001/apps/aurora/users/user/sessions \
  -H 'Content-Type: application/json' -d '{"state": {"apartment": "101"}}'
```

O usuário na URL precisa ser `user`, o padrão da interface. As sessões do adk web ficam em `aurora/.adk/session.db`, separadas de `data/sessions.db`. Reservas e visitantes vão para o mesmo `data/aurora.db` da API. Os pedidos de confirmação aparecem na interface para aprovar ou rejeitar.

Dependências: use `uv add` / `uv remove`, nunca `pip`. O `google-adk` fica com versão exata fixada (`google-adk[db]==X.Y.Z`, série 2, ≥2.2.0).

## Estrutura

- `aurora/config.py`: caminhos, URLs dos bancos e modelo (`GEMINI_MODEL`).
- `aurora/storage.py`: SQLite do condomínio (`data/aurora.db`).
- `aurora/reset.py`: comando de restauração.
- `aurora/regulation.py`: regulamento dividido em capítulos + índice.
- `aurora/tools.py`: tools dos agentes.
- `aurora/agent.py`: agentes (`concierge` + especialistas) e `App` do ADK.
- `aurora/confirmations.py`: confirmações pendentes derivadas dos eventos da sessão.
- `aurora/api.py`: rotas do contrato da API (Runner + `DatabaseSessionService`).
- `dados/`: estado inicial do condomínio. **Nunca altere esses arquivos.**
- `data/`: bancos SQLite gerados em runtime (`aurora.db` e `sessions.db`, fora do Git).

## Regras que não podem quebrar

O modelo decide o caminho, o código decide o que é permitido:

- Regras críticas ficam em código, nunca só no prompt.
- O apartamento vem sempre de `tool_context.state["apartment"]`; nenhuma tool aceita apartamento como parâmetro.
- Ações que geram cobrança ou liberam acesso pedem confirmação pelo ADK (`require_confirmation` no visitante; `tool_context.request_confirmation` na reserva, para mostrar a taxa); a confirmação só vem pela rota `/confirmacoes`.
- O regulamento nunca entra nas instruções do agente principal nem na sessão principal por inteiro.
- A exclusividade de reserva é garantida pelo índice único do banco, no momento do INSERT.
- Nenhuma chave versionada: `.env` fica fora do Git.
