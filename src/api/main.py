from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from openai import APIError, RateLimitError

from src.agent.agent import Agente
from src.api.schemas import MensagemEntrada, RespostaSaida, SessaoEntrada, SessaoSaida
from src.api.sessoes import GerenciadorSessoes
from src.config import LLM_API_KEY
from src.database import repository
from src.rag.retriever import Retriever

PAGINA = Path(__file__).parent / "static" / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not LLM_API_KEY:
        raise RuntimeError("Defina LLM_API_KEY no arquivo .env")
    retriever = Retriever()  # carregado uma vez e compartilhado entre as sessões
    app.state.sessoes = GerenciadorSessoes(
        lambda cliente_id: Agente(cliente_id=cliente_id, retriever=retriever)
    )
    yield


app = FastAPI(
    title="Assistente de atendimento com IA",
    description=(
        "API de um assistente de atendimento para um delivery **fictício**.\n\n"
        "O cliente é definido ao criar a sessão (`POST /sessoes`) e não pode ser "
        "trocado depois. O login é **simulado**: em produção, o `cliente_id` viria "
        "de um token de autenticação."
    ),
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/", include_in_schema=False)
def pagina_inicial():
    return FileResponse(PAGINA)


@app.get("/saude", tags=["Sistema"])
def saude():
    return {"status": "ok"}


@app.post("/sessoes", response_model=SessaoSaida, status_code=201, tags=["Atendimento"])
def criar_sessao(dados: SessaoEntrada):
    """Inicia um atendimento para um cliente e devolve o identificador da sessão."""
    if not repository.cliente_existe(dados.cliente_id):
        raise HTTPException(status_code=404, detail="Cliente não encontrado.")
    sessao_id = app.state.sessoes.criar(dados.cliente_id)
    return SessaoSaida(sessao_id=sessao_id, cliente_id=dados.cliente_id)


@app.post(
    "/sessoes/{sessao_id}/mensagens",
    response_model=RespostaSaida,
    tags=["Atendimento"],
)
def enviar_mensagem(sessao_id: str, dados: MensagemEntrada):
    """Envia uma mensagem do cliente e devolve a resposta do assistente."""
    sessao = app.state.sessoes.obter(sessao_id)
    if sessao is None:
        raise HTTPException(status_code=404, detail="Sessão não encontrada ou expirada.")
    with sessao.lock:  # uma mensagem por vez em cada conversa
        try:
            resposta = sessao.agente.responder(dados.mensagem)
        except RateLimitError:
            raise HTTPException(
                status_code=429,
                detail=(
                    "O assistente está temporariamente indisponível "
                    "(limite de uso da API). Tente de novo em alguns minutos."
                ),
            )
        except APIError:
            raise HTTPException(
                status_code=502,
                detail="Não foi possível falar com o modelo de linguagem agora.",
            )
    return RespostaSaida(resposta=resposta)


@app.delete("/sessoes/{sessao_id}", status_code=204, tags=["Atendimento"])
def encerrar_sessao(sessao_id: str):
    """Encerra o atendimento e apaga a conversa da memória."""
    if not app.state.sessoes.remover(sessao_id):
        raise HTTPException(status_code=404, detail="Sessão não encontrada ou expirada.")
    return Response(status_code=204)