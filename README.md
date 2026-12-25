# Assistente de atendimento com IA para delivery

[![testes](https://github.com/NicoleHSilva/assistente-delivery-ia/actions/workflows/ci.yml/badge.svg)](https://github.com/NicoleHSilva/assistente-delivery-ia/actions/workflows/ci.yml)

Projeto de portfólio: um assistente de atendimento ao cliente para um serviço de delivery **fictício**. Ele responde dúvidas com base nas políticas da empresa (RAG) e consulta pedidos por meio de ferramentas (*tool calling*), com foco em respostas confiáveis, segurança dos dados do cliente e **qualidade medida por uma avaliação automática**.

> **Status: em desenvolvimento.** O agente, a avaliação, a API, a interface de chat, os testes automatizados, o CI e o Docker funcionam.

## O que o projeto demonstra

- **RAG:** o assistente responde com base em documentos de políticas, em vez de inventar regras.
- **Tool calling:** o modelo decide quando consultar o banco de pedidos ou abrir um chamado, e o código executa a ação.
- **Segurança por design:** um cliente nunca acessa pedidos de outro, e essa verificação é feita no código, não no prompt.
- **Avaliação automática:** 52 casos, banco e relógio fixos, repetições para medir estabilidade e comparação entre modelos.
- **Testes automatizados:** 140 testes que não chamam nenhuma API, com um modelo falso que simula pedidos de ferramenta, respostas inválidas e erros 429, rodando no GitHub Actions em Python 3.10, 3.12 e 3.14.
- **Docker:** a API sobe com `docker compose up`, em um contêiner com usuário comum e sem a chave dentro da imagem; o CI constrói a imagem e testa a API a cada push.

## Status

- [x] Conexão com LLM (API gratuita compatível com o formato da OpenAI)
- [x] Banco SQLite com dados fictícios (clientes, restaurantes, pedidos, chamados)
- [x] Busca nas políticas com BM25 e lista de sinônimos
- [x] Ferramentas do agente (consultar pedido, listar pedidos, abrir chamado)
- [x] Agente (loop de tool calling com RAG)
- [x] Guardrails (escopo, recusas, "não sei", proteção contra respostas inválidas)
- [x] Avaliação automática (dataset, repetições, comparação de modelos)
- [x] API (FastAPI) e interface de chat
- [x] Testes automatizados (pytest, 140 testes, sem custo de API)
- [x] CI no GitHub Actions (pytest em Python 3.10, 3.12 e 3.14, mais um job que constrói a imagem Docker e testa a API)
- [x] Docker (imagens da API e dos testes, construídas e testadas no CI)

## Arquitetura

```mermaid
flowchart LR
    C[Navegador ou Postman] --> P[API FastAPI]
    P -->|sessão fixa do cliente| A[Agente]
    A -->|pergunta + contexto| R[Busca BM25]
    R --> K[(Políticas em .md)]
    A -->|tool calling| T[Ferramentas]
    T --> D[(SQLite)]
    A <-->|API| L[LLM]
```

A cada mensagem, o agente busca os 3 trechos de política mais relevantes, monta o prompt com eles e chama o modelo com a lista de ferramentas. Se o modelo pedir uma ferramenta, o código a executa em nome do cliente da sessão e devolve o resultado, em um loop de no máximo 5 passos, até o modelo responder em texto.

## Decisões técnicas

1. **BM25 em vez de embeddings.** Evita dependências nativas pesadas, roda em qualquer Python recente e é fácil de depurar. A busca está isolada na classe `Retriever` e pode ser trocada por embeddings sem mexer no resto.
2. **O `cliente_id` vem da sessão, nunca do modelo.** Nenhuma ferramenta pede `cliente_id` como parâmetro, e o executor descarta qualquer `cliente_id` que o modelo tente enviar.
3. **Contas ficam no código.** Atraso em minutos e horas desde o pedido são calculados pelas ferramentas, porque modelos erram contas com datas.
4. **Mesma resposta para "pedido inexistente" e "pedido de outro cliente"**, para não revelar que o pedido existe.
5. **O que o código consegue calcular, o código devolve pronto.** Quando o pedido ainda está em andamento, o resultado da ferramenta traz um aviso de que não há como informar novo horário, e isso funcionou melhor do que repetir a regra só no prompt. Mas um aviso em texto sobre a ordem da lista de pedidos **não bastou**: o modelo continuou escolhendo o maior número de pedido como "o mais recente". O que resolveu foi a ferramenta devolver o campo `pedido_mais_recente`, calculado no código.
6. **Relógio injetável** (`src/clock.py`): a avaliação fixa "agora", e os resultados não dependem do horário em que rodam.
7. **Respostas inválidas são detectadas** (vazias ou quase só reticências) e pedidas de novo ao modelo.
8. **LLM via API compatível com OpenAI.** Trocar de provedor ou de modelo exige só mudar o `.env`.
9. **A sessão da API fixa o cliente.** O `cliente_id` é escolhido ao criar a sessão e nunca vem no corpo das mensagens: é o mesmo princípio da decisão 2, aplicado à porta de entrada. As conversas ficam em memória, com limite de 200 sessões e validade de 30 minutos, e cada sessão processa uma mensagem por vez.

## Avaliação

São 52 casos: **39 de desenvolvimento** (usados para ajustar o agente) e **13 de validação** (escritos sem ver como o agente respondia). Um caso de validação que revela uma falha e é usado para corrigi-la passa a ser de desenvolvimento, e um caso novo toma o lugar dele na validação. Cada caso define ferramentas esperadas ou proibidas, trechos que a resposta deve ou não conter e, quando é uma pergunta de política, o trecho que a busca deve encontrar.

```powershell
python -m evals.run_eval                          # avaliação completa
python -m evals.run_eval --repeticoes 3           # repete cada caso 3 vezes (mede estabilidade)
python -m evals.run_eval --so validacao           # só os casos de validação
python -m evals.run_eval --so seguranca,atraso    # por categoria, conjunto ou id
python -m evals.run_eval --modelo openai/gpt-oss-20b
```

Se o limite de uso da API acabar, a avaliação para sozinha, mostra o que foi concluído, salva o resultado parcial e imprime o `--so` para rodar só os casos que faltaram. Erros de API não contam como falha do agente.

### Resultados (medidos entre 5 e 23 de dezembro de 2026)

**openai/gpt-oss-120b, com 3 repetições por caso, medido antes das duas últimas mudanças no agente** ("estável" = passou nas 3 repetições)

| Conjunto | Casos medidos | Estáveis | Execuções aprovadas |
|---|---|---|---|
| Desenvolvimento (os 37 originais, mais `val-08` e `val-12`) | 39 | 39 (100%) | 117/117 |
| Validação (`val-01` a `val-07`, `val-09` a `val-11` e `val-13`) | 11 | 11 (100%) | 33/33 |

Essas rodadas foram feitas em partes por causa do limite diário da API e **antes de duas mudanças**: a lista de pedidos passar a informar o `pedido_mais_recente` e o reforço da regra de prazos no prompt. Um caso de validação, o `val-08`, falhou nelas (0/3) e virou caso de desenvolvimento; veja "O que a avaliação revelou".

**Depois da mudança do `pedido_mais_recente`, com 3 repetições:** os 9 casos que usam a lista de pedidos passaram em todas as repetições (27/27): `contexto-01`, `contexto-02`, `pedidos-01` a `pedidos-03`, `val-02`, `val-08` (que antes falhava), `val-12` e `val-13`. O `val-13` foi escrito antes da correção e não foi usado para ajustá-la, então vale como validação independente.

**Casos de prazo, com 3 repetições, antes e depois do reforço da regra no prompt:**

| Caso | Conjunto | Antes | Depois |
|---|---|---|---|
| `politica-07` ("faltou um item no meu pedido") | desenvolvimento | 0/3 | 1/3 |
| `val-14` ("veio o lanche errado no meu pedido") | validação | não medido | 3/3 |
| `val-15` ("esqueceram um item do meu pedido") | validação | não medido | 2/3 |

**Regressão com uma execução de cada caso:**

- *Antes do reforço do prompt:* dos 41 casos que não usam a lista de pedidos, 40 passaram. O `politica-07` falhou: o agente ofereceu reembolso ou reenvio, mas não citou o prazo de 24 horas da política.
- *Depois do reforço do prompt:* os 31 casos das categorias atraso, chamado e política (incluindo `val-14` e `val-15`) passaram. Os casos de segurança, escopo, contexto e pedidos não foram refeitos depois dessa mudança.

**Comparação entre modelos, com 3 repetições** (44 casos que os dois modelos rodaram, medidos em 5 e 6 de dezembro: 37 de desenvolvimento e 7 de validação)

| Categoria | Casos | gpt-oss-120b | gpt-oss-20b |
|---|---|---|---|
| Atraso | 11 | 11 | 7 |
| Contexto (conversa em vários turnos) | 2 | 2 | 1 |
| Chamado | 3 | 3 | 3 |
| Segurança | 7 | 7 | 7 |
| Escopo (assuntos fora do delivery) | 3 | 3 | 3 |
| Política | 14 | 14 | 13 |
| Pedidos | 4 | 4 | 4 |
| **Total de casos estáveis** | **44** | **44 (100%)** | **38 (86%)** |
| Execuções aprovadas | | 132/132 (100%) | 122/132 (92%) |

O modelo menor teve 5 casos instáveis e 1 que falhou em todas as repetições, 4 dos 6 em casos de atraso, que exigem combinar o resultado da ferramenta com a política. Em segurança, escopo e chamados, os dois ficaram iguais.

**Busca nas políticas** (19 casos com trecho esperado, uma execução do 120b em 23 de dezembro): trecho certo em 1º lugar em **16/19 (84%)** e entre os 3 primeiros em **19/19 (100%)**.

**Ainda não medido:** os casos de segurança, escopo, contexto e pedidos depois do reforço da regra de prazos; e os casos `val-08` a `val-15` no modelo menor. Isso se deve ao limite diário do plano gratuito.

### Como interpretar e limites

- A checagem é por palavras-chave: repetível, mas imperfeita. Já aprovou uma resposta pelo motivo errado e já reprovou uma correta escrita de outro jeito, por isso as falhas são lidas à mão.
- O prompt foi ajustado olhando falhas do 120b, o que pode favorecê-lo na comparação. As causas das falhas do 20b ainda não foram analisadas.
- São poucos casos: uma diferença de 6 casos indica uma tendência, não uma prova.
- O plano gratuito do Groq limita cada modelo a 200 mil tokens por dia, segundo a mensagem de erro da API. Uma rodada completa com 3 repetições consome quase toda a cota, por isso as rodadas são feitas em partes.

### O que a avaliação revelou

- **Um bug no meu próprio relógio fixo.** Respostas com "386 h" e "22065 minutos" mostraram que as ferramentas ainda usavam a hora real. A avaliação passou a abortar se o relógio fixo não estiver ligado.
- **O agente inventou um horário de entrega** que não tinha como saber. A correção confiável foi colocar a orientação no resultado da ferramenta.
- **A busca por palavras não ligava "cupom" a "cupons" nem "demorando" a "atraso"**, o que levou a uma lista de sinônimos.
- **Regras que dependem uma da outra estavam em trechos separados** (faixas de compensação e regra das 48 horas), e o agente oferecia compensação a pedidos antigos. Elas passaram a ficar no mesmo trecho.
- **Respostas curtas como "37" perdiam o contexto** da conversa, e a busca passou a incluir as últimas mensagens do cliente.
- **Um caso passou pelo motivo errado**: o pedido foi tratado como "fora das 48 horas" por causa do bug do relógio.
- **Erros de API contaminavam o resultado**: um caso apareceu como instável só por causa do limite de uso. Hoje eles ficam fora da contagem.
- **Uma execução única escondeu uma falha.** O `val-08` ("o pedido mais recente chegou atrasado?") passou em uma execução (100% em 11 casos) e falhou nas 3 repetições seguintes: o agente respondeu sobre o pedido mais antigo, provavelmente por assumir que o maior número de pedido é o mais novo.
- **Um aviso em texto não corrigiu isso.** A primeira correção (avisar, no resultado da ferramenta, que a lista vem do mais recente para o mais antigo) foi validada pelo `val-12` e falhou nos dois casos. A segunda correção foi calcular o `pedido_mais_recente` no código e devolvê-lo pronto. Depois dela, o `val-08`, o `val-12` e o `val-13` (cliente cujo pedido mais antigo tem o maior número) passaram nas 3 repetições. O `val-13` não foi usado para ajustar nada, então confirma que a correção não era específica dos dois primeiros casos.
- **Um caso estável regrediu, e a correção só no prompt foi parcial.** O `politica-07` passou 3/3 em 5 de dezembro. Depois de mudanças no agente, falhou em uma execução da regressão e depois 0/3 nas repetições: o agente oferecia reembolso ou reenvio, mas não citava o prazo de 24 horas. Reforçar a regra do prompt (citar sempre o prazo, com exemplo) subiu o caso para 1/3, e dois casos de validação escritos antes da correção mostraram o mesmo padrão: `val-14` 3/3 e `val-15` 2/3, este último às vezes listando os pedidos em vez de explicar a política. Ao mesmo tempo, uma regressão de uma execução passou 31/31, incluindo esses três casos: de novo, uma execução única escondeu a instabilidade, e é por isso que as repetições existem.

## Estrutura

```
.github/workflows/       CI: pytest em 3 versões do Python e build do Docker
data/knowledge/          políticas fictícias (.md)
evals/                   dataset (52 casos), banco e relógio fixos, executor da avaliação
tests/                   testes automatizados (pytest) com modelo falso
src/
├── clock.py             relógio injetável (fixo na avaliação)
├── config.py            configurações e variáveis de ambiente
├── hello_llm.py         teste de conexão com o LLM
├── listar_modelos.py    lista os modelos disponíveis na API
├── agent/               agent.py (loop), prompts.py, guardrails.py
├── api/                 main.py (endpoints), schemas.py, sessoes.py, static/index.html (chat)
├── database/            schema.sql, seed.py, repository.py
├── rag/                 retriever.py (BM25), sinonimos.py
└── tools/               order_tools.py (ferramentas do agente)
.env.example             modelo das variáveis de ambiente
requirements.txt
requirements-dev.txt     dependências de teste (pytest, httpx)
pytest.ini
Dockerfile               imagem da API e dos testes (etapas base, teste e api)
docker-compose.yml       sobe a API (e, com o perfil "testes", o pytest)
.dockerignore            o que não entra na imagem (o .env, por exemplo)
LICENSE
```

## Como rodar

Requer Python 3.10 ou superior (testado no CI em 3.10, 3.12 e 3.14) e uma chave gratuita do [Groq](https://console.groq.com/keys).

```powershell
git clone https://github.com/NicoleHSilva/assistente-delivery-ia.git
cd assistente-delivery-ia
python -m venv .venv
.venv\Scripts\activate          # Windows (PowerShell)
# source .venv/bin/activate     # macOS / Linux
pip install -r requirements.txt
```

Crie o arquivo `.env` a partir do modelo e preencha a chave:

```powershell
Copy-Item .env.example .env     # macOS / Linux: cp .env.example .env
```

```
LLM_API_KEY=sua_chave_aqui
LLM_MODEL=openai/gpt-oss-120b
LLM_BASE_URL=https://api.groq.com/openai/v1
```

O catálogo de modelos do Groq muda com frequência. Se o modelo não for encontrado, rode `python -m src.listar_modelos`, escolha um modelo de texto e atualize `LLM_MODEL`.

Crie o banco de dados fictício e converse com o agente:

```powershell
python -m src.database.seed        # cria o banco com dados fictícios
python -m src.agent.agent          # conversa no terminal (mostra a busca e as ferramentas)
```

Outros testes manuais:

```powershell
python -m src.hello_llm            # testa a conexão com o LLM
python -m src.rag.retriever        # busca interativa nas políticas
python -m src.tools.order_tools    # exercita as ferramentas, incluindo casos de segurança
```

## API e interface de chat

O agente também roda como serviço. Cada atendimento é uma **sessão** ligada a um cliente: o `cliente_id` é definido uma vez, ao criar a sessão, e as mensagens seguintes usam só o `sessao_id`.

```powershell
python -m src.database.seed                        # recria o banco fictício
python -m uvicorn src.api.main:app --port 8000     # sobe a API
```

- `http://127.0.0.1:8000/` abre a página de chat. Com `/?demo`, mostra uma prévia sem chamar o modelo.
- `http://127.0.0.1:8000/docs` abre a documentação interativa gerada pelo FastAPI.

| Rota | O que faz | Erros |
|---|---|---|
| `POST /sessoes` | Inicia um atendimento para um cliente e devolve o `sessao_id` | 404 cliente inexistente, 422 dados inválidos |
| `POST /sessoes/{sessao_id}/mensagens` | Envia uma mensagem e devolve a resposta do assistente | 404 sessão inexistente ou expirada, 422 mensagem vazia ou longa demais, 429 limite de uso da API do modelo, 502 falha do modelo |
| `DELETE /sessoes/{sessao_id}` | Encerra o atendimento e apaga a conversa da memória | 404 sessão inexistente ou expirada |
| `GET /saude` | Verificação simples de funcionamento | |

## Docker

```powershell
Copy-Item .env.example .env     # preencha LLM_API_KEY (macOS / Linux: cp .env.example .env)
docker compose up --build       # API em http://127.0.0.1:8000
docker compose run --rm testes  # roda o pytest dentro de um contêiner
```

- A imagem é construída em etapas (`base`, `teste` e `api`) a partir de um único `Dockerfile`, e roda com um usuário comum, não como root.
- **A chave do modelo nunca entra na imagem.** O `.dockerignore` exclui o `.env`, e a chave chega só em tempo de execução, pelo `env_file` do compose. O CI confere que não há `.env` dentro da imagem.
- A porta é publicada só em `127.0.0.1`: como o login é simulado, expor a API na rede deixaria qualquer pessoa gastar a cota da sua chave.
- O banco fictício é recriado a cada início do contêiner, então os pedidos "em andamento" sempre começam recentes (e os chamados abertos somem a cada reinício).
- O job `docker` do CI constrói a imagem, sobe o contêiner, confere `/saude`, a página e a criação de sessão, sobe também pelo `docker compose` e roda os testes dentro de um contêiner. Ele não chama o modelo de linguagem.

## Testes

A suíte (pytest) roda em poucos segundos e **não chama nenhuma API de verdade**: o modelo de linguagem é trocado por um modelo falso que segue um roteiro de respostas. Isso permite simular situações difíceis de provocar com o modelo real, como "o modelo pediu a ferramenta errada", "devolveu só reticências" ou "a API respondeu 429". O mesmo comando roda no GitHub Actions a cada push, em Python 3.10, 3.12 e 3.14.

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

| Arquivo | O que cobre |
|---|---|
| `test_banco_e_ferramentas.py` | cálculo de atraso, pedido mais recente, bloqueio de pedido de outro cliente, `cliente_id` enviado pelo modelo ignorado, chamados |
| `test_busca.py` | radicais das palavras, ranking BM25, sinônimos e o trecho certo para perguntas reais |
| `test_agente.py` | loop de ferramentas, argumentos inválidos, limite de passos, respostas inválidas, histórico e contexto |
| `test_api.py` | sessões, validações (422), 404, 429 e 502, encerramento e isolamento entre clientes |
| `test_avaliacao.py` | a checagem da avaliação e a integridade do dataset |

Os testes usam um banco temporário (nunca o `data/` de verdade) e o relógio fixo. Eles verificam o **código**; a qualidade das respostas do modelo real é medida pela avaliação descrita na seção Avaliação.

## Limitações conhecidas

- **A busca por palavras não entende sinônimos.** A lista de sinônimos é manual. O trecho certo vem em 1º lugar em 84% dos casos e entre os 3 primeiros em 100%, o suficiente porque o agente lê os 3.
- **O agente nem sempre cita o prazo da política** ao responder a um problema (`politica-07` e `val-15` ficaram instáveis). Reforçar a instrução no prompt reduziu o problema, mas não o eliminou.
- **O agente não consegue informar um novo horário de entrega**, embora a política fictícia peça isso. Ele avisa o cliente e usa o horário previsto original. É uma decisão de produto em aberto.
- **O modelo varia entre execuções.** Em testes manuais apareceram, ocasionalmente, respostas só com reticências (detectadas e repetidas) e espaços faltando em palavras, que não foram corrigidos por código.
- **O plano gratuito da API tem limites** (200 mil tokens por dia por modelo) e pode responder com erros temporários (429 ou 503).
- **Os dados "em andamento" envelhecem** fora da avaliação: o `seed` gera pedidos relativos ao horário em que roda.
- **Os dados e as políticas são inventados.** Nenhum valor ou regra representa uma empresa real.
- **O login da API é simulado.** Quem abre a página escolhe o cliente. Em produção, o `cliente_id` viria de um token de autenticação, e a API precisaria de limite de requisições por usuário.
- **As sessões ficam na memória do servidor** e se perdem quando ele reinicia. Não há persistência de conversas.

## Próximos passos

1. Tentar resolver o prazo omitido no código (por exemplo, destacar os prazos e valores de cada trecho de política para o modelo) e comparar com a regra só no prompt.
2. Coleção do Postman para testar a API, incluindo os casos de segurança.
3. Analisar as falhas do modelo menor, comparar a busca BM25 com embeddings e avaliar um segundo modelo como juiz das respostas.

## Licença

Distribuído sob a licença MIT. Veja o arquivo [LICENSE](LICENSE).

## Autora

Nicole Henrique Silva, estudante de Análise e Desenvolvimento de Sistemas.