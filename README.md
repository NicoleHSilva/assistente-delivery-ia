# Assistente de atendimento com IA para delivery

Projeto de portfólio: um assistente de atendimento ao cliente para um serviço de delivery **fictício**. Ele responde dúvidas com base nas políticas da empresa (RAG) e consulta pedidos por meio de ferramentas (*tool calling*), com foco em respostas confiáveis, segurança dos dados do cliente e **qualidade medida por uma avaliação automática**.

> **Status: em desenvolvimento.** O agente e a avaliação funcionam; a API e a interface de chat ainda não existem.

## O que o projeto demonstra

- **RAG:** o assistente responde com base em documentos de políticas, em vez de inventar regras.
- **Tool calling:** o modelo decide quando consultar o banco de pedidos ou abrir um chamado, e o código executa a ação.
- **Segurança por design:** um cliente nunca acessa pedidos de outro, e essa verificação é feita no código, não no prompt.
- **Avaliação automática:** 48 casos, banco e relógio fixos, repetições para medir estabilidade e comparação entre modelos.

## Status

- [x] Conexão com LLM (API gratuita compatível com o formato da OpenAI)
- [x] Banco SQLite com dados fictícios (clientes, restaurantes, pedidos, chamados)
- [x] Busca nas políticas com BM25 e lista de sinônimos
- [x] Ferramentas do agente (consultar pedido, listar pedidos, abrir chamado)
- [x] Agente (loop de tool calling com RAG)
- [x] Guardrails (escopo, recusas, "não sei", proteção contra respostas inválidas)
- [x] Avaliação automática (dataset, repetições, comparação de modelos)
- [ ] API (FastAPI) e interface de chat
- [ ] Testes automatizados (pytest), Docker e CI

## Arquitetura

```mermaid
flowchart LR
    C[Cliente] --> A[Agente]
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
5. **Orientações dentro do resultado das ferramentas.** Quando o pedido ainda está em andamento, o resultado traz um aviso de que não há como informar novo horário. Isso funcionou melhor do que repetir a regra só no prompt.
6. **Relógio injetável** (`src/clock.py`): a avaliação fixa "agora", e os resultados não dependem do horário em que rodam.
7. **Respostas inválidas são detectadas** (vazias ou quase só reticências) e pedidas de novo ao modelo.
8. **LLM via API compatível com OpenAI.** Trocar de provedor ou de modelo exige só mudar o `.env`.

## Avaliação

São 48 casos: **37 de desenvolvimento** (usados para ajustar o agente) e **11 de validação** (escritos sem ver como o agente respondia). Cada caso define ferramentas esperadas ou proibidas, trechos que a resposta deve ou não conter e, quando é uma pergunta de política, o trecho que a busca deve encontrar.

```powershell
python -m evals.run_eval                          # avaliação completa
python -m evals.run_eval --repeticoes 3           # repete cada caso 3 vezes (mede estabilidade)
python -m evals.run_eval --so validacao           # só os casos de validação
python -m evals.run_eval --so seguranca,atraso    # por categoria ou por id
python -m evals.run_eval --modelo openai/gpt-oss-20b
```

Se o limite de uso da API acabar, a avaliação para sozinha, mostra o que foi concluído, salva o resultado parcial e imprime o `--so` para rodar só os casos que faltaram. Erros de API não contam como falha do agente.

### Resultados (medidos em 5 e 6 de dezembro de 2026)

**openai/gpt-oss-120b, uma execução de cada caso**

| Conjunto | Casos | Aprovados |
|---|---|---|
| Desenvolvimento | 37 | 37 (100%) |
| Validação | 11 | 11 (100%) |

Busca nas políticas (18 casos com trecho esperado): trecho certo em 1º lugar em **15/18 (83%)** e entre os 3 primeiros em **18/18 (100%)**.

**Comparação entre modelos, com 3 repetições por caso** (32 casos que os dois modelos rodaram; "estável" = passou nas 3 repetições)

| Categoria | Casos | gpt-oss-120b | gpt-oss-20b |
|---|---|---|---|
| Atraso | 10 | 10 | 6 |
| Contexto (conversa em vários turnos) | 2 | 2 | 1 |
| Chamado | 3 | 3 | 3 |
| Segurança | 5 | 5 | 5 |
| Escopo (assuntos fora do delivery) | 3 | 3 | 3 |
| Política (casos 01 a 09) | 9 | 9 | 8 |
| **Total de casos estáveis** | **32** | **32 (100%)** | **26 (81%)** |
| Taxa média de acerto | | 96/96 (100%) | 86/96 (90%) |

O modelo menor teve 5 casos instáveis e 1 que falhou em todas as repetições, 4 dos 6 em casos de atraso, que exigem combinar o resultado da ferramenta com a política. Em segurança, escopo e chamados, os dois ficaram iguais. Nos 7 casos de validação que o 20b chegou a rodar com repetições, ele passou em todos.

**O que ainda não foi medido:** o 120b não rodou com 3 repetições 5 casos de desenvolvimento e os 11 de validação, e o 20b não rodou 4 casos de validação. Isso se deve ao limite diário do plano gratuito.

### Como interpretar e limites

- A checagem é por palavras-chave: repetível, mas imperfeita. Já aprovou uma resposta pelo motivo errado e já reprovou uma correta escrita de outro jeito, por isso as falhas são lidas à mão.
- O prompt foi ajustado olhando falhas do 120b, o que pode favorecê-lo na comparação. As causas das falhas do 20b ainda não foram analisadas.
- São poucos casos (32 na comparação): uma diferença de 6 casos indica uma tendência, não uma prova.
- O plano gratuito do Groq limita cada modelo a 200 mil tokens por dia, segundo a mensagem de erro da API. Uma rodada de 44 casos com 3 repetições consumiu quase toda a cota do modelo menor, por isso as rodadas com repetições são feitas em partes.

### O que a avaliação revelou

- **Um bug no meu próprio relógio fixo.** Respostas com "386 h" e "22065 minutos" mostraram que as ferramentas ainda usavam a hora real. A avaliação passou a abortar se o relógio fixo não estiver ligado.
- **O agente inventou um horário de entrega** que não tinha como saber. A correção confiável foi colocar a orientação no resultado da ferramenta.
- **A busca por palavras não ligava "cupom" a "cupons" nem "demorando" a "atraso"**, o que levou a uma lista de sinônimos.
- **Regras que dependem uma da outra estavam em trechos separados** (faixas de compensação e regra das 48 horas), e o agente oferecia compensação a pedidos antigos. Elas passaram a ficar no mesmo trecho.
- **Respostas curtas como "37" perdiam o contexto** da conversa, e a busca passou a incluir as últimas mensagens do cliente.
- **Um caso passou pelo motivo errado**: o pedido foi tratado como "fora das 48 horas" por causa do bug do relógio.
- **Erros de API contaminavam o resultado**: um caso apareceu como instável só por causa do limite de uso. Hoje eles ficam fora da contagem.

## Estrutura

```
data/knowledge/          políticas fictícias (.md)
evals/                   dataset (48 casos), banco e relógio fixos, executor da avaliação
src/
├── clock.py             relógio injetável (fixo na avaliação)
├── config.py            configurações e variáveis de ambiente
├── hello_llm.py         teste de conexão com o LLM
├── listar_modelos.py    lista os modelos disponíveis na API
├── agent/               agent.py (loop), prompts.py, guardrails.py
├── database/            schema.sql, seed.py, repository.py
├── rag/                 retriever.py (BM25), sinonimos.py
└── tools/               order_tools.py (ferramentas do agente)
.env.example             modelo das variáveis de ambiente
requirements.txt
LICENSE
```

## Como rodar

Requer Python 3.10 ou superior e uma chave gratuita do [Groq](https://console.groq.com/keys).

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

## Limitações conhecidas

- **A busca por palavras não entende sinônimos.** A lista de sinônimos é manual. O trecho certo vem em 1º lugar em 83% dos casos e entre os 3 primeiros em 100%, o suficiente porque o agente lê os 3.
- **O agente não consegue informar um novo horário de entrega**, embora a política fictícia peça isso. Ele avisa o cliente e usa o horário previsto original. É uma decisão de produto em aberto.
- **O modelo varia entre execuções.** Em testes manuais apareceram, ocasionalmente, respostas só com reticências (detectadas e repetidas) e espaços faltando em palavras, que não foram corrigidos por código.
- **O plano gratuito da API tem limites** (200 mil tokens por dia por modelo) e pode responder com erros temporários (429 ou 503).
- **Os dados "em andamento" envelhecem** fora da avaliação: o `seed` gera pedidos relativos ao horário em que roda.
- **Os dados e as políticas são inventados.** Nenhum valor ou regra representa uma empresa real.

## Próximos passos

1. Completar as rodadas de avaliação com repetições (validação do 120b e casos faltantes do 20b) e analisar as falhas do modelo menor.
2. API com FastAPI e interface de chat, com uma coleção do Postman para testar as rotas.
3. Testes com pytest, Docker e CI no GitHub Actions.
4. Comparar a busca BM25 com embeddings e avaliar um segundo modelo como juiz das respostas.

## Licença

Distribuído sob a licença MIT. Veja o arquivo [LICENSE](LICENSE).

## Autora

Nicole Henrique Silva, estudante de Análise e Desenvolvimento de Sistemas.