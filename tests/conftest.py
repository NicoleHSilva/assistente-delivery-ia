import os
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

# O banco dos testes é um arquivo temporário chamado eval.db (nome exigido por
# evals/fixtures.py). Isto precisa acontecer ANTES de importar qualquer coisa de src.
_PASTA = Path(tempfile.mkdtemp(prefix="testes_delivery_"))
os.environ["DELIVERY_DB"] = str(_PASTA / "eval.db")
os.environ.setdefault("LLM_API_KEY", "chave-falsa-de-teste")

import pytest  # noqa: E402

import src.config as config  # noqa: E402
from evals.fixtures import AGORA, construir_banco  # noqa: E402
from src import clock  # noqa: E402
from tests.falsos import ClienteFalso, texto  # noqa: E402

# Proteção: os testes nunca podem encostar no banco de verdade.
if _PASTA not in config.DB_PATH.parents:
    raise RuntimeError(
        f"Os testes iam usar {config.DB_PATH} em vez de um banco temporário. "
        "Confira se o .env não define DELIVERY_DB."
    )


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_PASTA, ignore_errors=True)


@pytest.fixture(autouse=True)
def banco():
    """Antes de cada teste: banco recriado com os dados fixos e relógio fixo."""
    construir_banco()
    clock.definir_agora(AGORA)
    yield
    clock.definir_agora(None)


@pytest.fixture(scope="session")
def retriever():
    from src.rag.retriever import Retriever

    return Retriever()


@pytest.fixture
def api(monkeypatch, retriever):
    """A API de verdade, mas com um modelo falso no lugar do LLM.

    api.http     cliente HTTP de teste
    api.estado   "roteiro" (respostas em ordem) e "padrao" (resposta repetida)
                 que cada NOVA sessão passa a usar
    api.criados  os modelos falsos criados, um por sessão
    """
    from fastapi.testclient import TestClient

    from src.agent.agent import Agente
    from src.api import main
    from src.api.sessoes import GerenciadorSessoes

    monkeypatch.setattr(main, "LLM_API_KEY", "chave-falsa-de-teste")
    estado = {"roteiro": [], "padrao": texto("Resposta de teste")}
    criados: list = []

    def fabrica(cliente_id):
        cliente = ClienteFalso(list(estado["roteiro"]), estado["padrao"])
        criados.append(cliente)
        return Agente(cliente_id=cliente_id, retriever=retriever, client=cliente)

    with TestClient(main.app) as http:
        main.app.state.sessoes = GerenciadorSessoes(fabrica)
        yield SimpleNamespace(http=http, estado=estado, criados=criados)