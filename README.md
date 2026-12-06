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
6. **Relógio injetável** (`src/clock.py`): a avaliação