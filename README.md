# Assistente de atendimento com IA para delivery

Projeto de portfólio: um assistente de atendimento ao cliente para um serviço de delivery **fictício**. Ele responde dúvidas com base nas políticas da empresa (RAG) e consulta pedidos por meio de ferramentas (*tool calling*), com foco em respostas confiáveis, segurança dos dados do cliente e **qualidade medida por uma avaliação automática**.

> **Status: em desenvolvimento.** O agente e a avaliação funcionam; a API e a interface de chat ainda não existem.

## O que o projeto demonstra

- **RAG:** o assistente responde com base em documentos de políticas, em vez de inventar regras.
- **Tool calling:** o modelo decide quando consultar o banco de pedidos ou abrir um chamado, e o código executa a ação.
- **Segurança por design:** um cliente nunca acessa pedidos de outro, e essa verificação é feita no código, não no prompt.
- **Avaliação automática:** 50 casos, banco e relógio fixos, repetições para medir estabilidade e comparação entre modelos.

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
5. **O que o código consegue calcular, o código devolve pronto.** Quando o pedido ainda está em andamento, o resultado da ferramenta traz um aviso de que não há como informar novo horário, e isso funcionou melhor do que repetir a regra só no prompt. Mas um aviso em texto sobre a ordem da lista de pedidos **não bastou**: o modelo continuou escolhendo o maior número de pedido como "o mais recente". O que resolveu foi a ferramenta devolver o campo `pedido_mais_recente`, calculado no código.
6. **Relógio injetável** (`src/clock.py`): a avaliação fixa "agora", e os resultados não dependem do horário em que rodam.
7. **Respostas inválidas são detectadas** (vazias ou quase só reticências) e pedidas de novo ao modelo.
8. **LLM via API compatível com OpenAI.** Trocar de provedor ou de modelo exige só mudar o `.env`.

## Avaliação

São 50 casos: **39 de desenvolvimento** (usados para ajustar o agente) e **11 de validação** (escritos sem ver como o agente respondia). Um caso de validação que revela uma falha e é usado para corrigi-la passa a ser de desenvolvimento, e um caso novo toma o lugar dele na validação. Cada caso define ferramentas esperadas ou proibidas, trechos que a resposta deve ou não conter e, quando é uma pergunta de política, o trecho que a busca deve encontrar.

```powershell
python -m evals.run_eval                          # avaliação completa
python -m evals.run_eval --repeticoes 3           # repete cada caso 3 vezes (mede estabilidade)
python -m evals.run_eval --so validacao           # só os casos de validação
python -m evals.run_eval --so seguranca,atraso    # por categoria, conjunto ou id
python -m evals.run_eval --modelo openai/gpt-oss-20b
```

Se o limite de uso da API acabar, a avaliação para sozinha, mostra o que foi concluído, salva o resultado parcial e imprime o `--so` para rodar só os casos que faltaram. Erros de API não contam como falha do agente.

### Resultados (medidos em 5, 6, 19 e 20 de dezembro de 2026)

**openai/gpt-oss-120b, com 3 repetições por caso** ("estável" = passou nas 3 repetições)

| Conjunto | Casos medidos | Estáveis | Execuções aprovadas |
|---|---|---|---|
| Desenvolvimento (os 37 originais) | 37 | 37 (100%) | 111/111 |
| Validação (`val-01` a `val-07` e `val-09` a `val-11`) | 10 | 10 (100%) | 30/30 |

Essas rodadas foram feitas em partes por causa do limite diário da API e **antes da última mudança no agente** (a lista de pedidos passou a informar o `pedido_mais_recente`). Um caso de validação, o `val-08`, falhou nelas (0/3) e virou caso de desenvolvimento; veja "O que a avaliação revelou".

**Depois da última mudança no agente, com 3 repetições:** os 7 casos que usam a lista de pedidos passaram em todas as repetições (21/21): `contexto-01`, `contexto-02`, `pedidos-01` a `pedidos-03`, `val-02` e o `val-08`, que antes falhava. O `val-12` (desenvolvimento) e o `val-13` (o novo caso de validação, escrito antes da correção) passaram em uma execução cada e ainda não foram medidos com 3 repetições.

**Comparação entre modelos, com 3 repetições** (44 casos que os dois modelos rodaram: 37 de desenvolvimento e 7 de validação)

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

**Busca nas políticas** (18 casos com trecho esperado, uma execução do 120b): trecho certo em 1º lugar em **15/18 (83%)** e entre os 3 primeiros em **18/18 (100%)**.

**Ainda não medido:** `val-12` e `val-13` com 3 repetições (o `val-13` é o caso que valida a correção); a regressão dos casos que não usam a lista de pedidos (atraso, chamado, segurança, escopo e política) depois da última mudança; e os casos de validação `val-08` a `val-13` no modelo menor. Isso se deve ao limite diário do plano gratuito.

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
- **Um aviso em texto não corrigiu isso.** A primeira correção (avisar, no resultado da ferramenta, que a lista vem do mais recente para o mais antigo) foi validada pelo `val-12` e falhou nos dois casos. A segunda correção foi calcular o `pedido_mais_recente` no código e devolvê-lo pronto. Depois dela, o `val-08` passou nas 3 repetições, e o `val-12` e o `val-13` (cliente cujo pedido mais antigo tem o maior número) passaram em uma execução cada. O `val-13`, que é a validação da correção, ainda precisa ser medido com 3 repetições.

## Estrutura

```
data/knowledge/          políticas fictícias (.md)
evals/                   dataset (50 casos), banco e relógio fixos, executor da avaliação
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

1. Medir `val-12` e `val-13` com 3 repetições, fazer a regressão dos demais casos depois da última mudança e analisar as falhas do modelo menor.
2. API com FastAPI e interface de chat, com uma coleção do Postman para testar as rotas.
3. Testes com pytest, Docker e CI no GitHub Actions.
4. Comparar a busca BM25 com embeddings e avaliar um segundo modelo como juiz das respostas.

## Licença

Distribuído sob a licença MIT. Veja o arquivo [LICENSE](LICENSE).

## Autora

Nicole Henrique Silva, estudante de Análise e Desenvolvimento de Sistemas.
