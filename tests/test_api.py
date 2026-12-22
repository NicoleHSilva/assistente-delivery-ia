import json
import re

import pytest

from src.api.sessoes import GerenciadorSessoes
from tests.falsos import erro_api, erro_limite, ferramenta, texto


def abrir(api, cliente_id=2) -> str:
    resposta = api.http.post("/sessoes", json={"cliente_id": cliente_id})
    assert resposta.status_code == 201
    return resposta.json()["sessao_id"]


def mensagem(api, sessao_id, conteudo, **extra):
    return api.http.post(f"/sessoes/{sessao_id}/mensagens", json={"mensagem": conteudo, **extra})


# ---------------------------------------------------------------- páginas e documentação
def test_saude(api):
    resposta = api.http.get("/saude")
    assert resposta.status_code == 200
    assert resposta.json() == {"status": "ok"}


def test_pagina_de_chat(api):
    resposta = api.http.get("/")
    assert resposta.status_code == 200
    assert "text/html" in resposta.headers["content-type"]
    assert "<html" in resposta.text.lower()


def test_documentacao_lista_as_rotas(api):
    rotas = api.http.get("/openapi.json").json()["paths"]
    assert "/sessoes" in rotas
    assert "/sessoes/{sessao_id}/mensagens" in rotas
    assert "/sessoes/{sessao_id}" in rotas


# ---------------------------------------------------------------- criar sessão
def test_criar_sessao(api):
    resposta = api.http.post("/sessoes", json={"cliente_id": 2})
    assert resposta.status_code == 201
    dados = resposta.json()
    assert dados["cliente_id"] == 2
    assert re.fullmatch(r"[0-9a-f]{32}", dados["sessao_id"])


def test_cada_sessao_tem_um_identificador_diferente(api):
    ids = {abrir(api) for _ in range(20)}
    assert len(ids) == 20


def test_cliente_inexistente(api):
    resposta = api.http.post("/sessoes", json={"cliente_id": 99})
    assert resposta.status_code == 404
    assert resposta.json()["detail"] == "Cliente não encontrado."


@pytest.mark.parametrize("corpo", [{"cliente_id": 0}, {"cliente_id": -1}, {"cliente_id": "abc"}, {"cliente_id": None}, {}])
def test_dados_invalidos_ao_criar_sessao(api, corpo):
    assert api.http.post("/sessoes", json=corpo).status_code == 422


# ---------------------------------------------------------------- mensagens
def test_enviar_mensagem(api):
    resposta = mensagem(api, abrir(api), "liste meus pedidos")
    assert resposta.status_code == 200
    assert resposta.json() == {"resposta": "Resposta de teste"}


@pytest.mark.parametrize("conteudo", ["", "   ", "x" * 1001])
def test_mensagem_invalida(api, conteudo):
    assert mensagem(api, abrir(api), conteudo).status_code == 422


def test_mensagem_ausente(api):
    sessao = abrir(api)
    assert api.http.post(f"/sessoes/{sessao}/mensagens", json={}).status_code == 422


def test_mensagem_no_limite_de_tamanho_e_aceita(api):
    assert mensagem(api, abrir(api), "x" * 1000).status_code == 200


def test_sessao_inexistente(api):
    resposta = mensagem(api, "abc123", "oi")
    assert resposta.status_code == 404
    assert resposta.json()["detail"] == "Sessão não encontrada ou expirada."


def test_a_conversa_continua_na_mesma_sessao(api):
    api.estado["roteiro"] = [texto("Primeira."), texto("Segunda.")]
    sessao = abrir(api)
    assert mensagem(api, sessao, "oi").json()["resposta"] == "Primeira."
    assert mensagem(api, sessao, "e agora?").json()["resposta"] == "Segunda."
    assert len(api.criados) == 1  # um único agente atendeu a sessão


# ---------------------------------------------------------------- encerrar
def test_encerrar_sessao(api):
    sessao = abrir(api)
    assert api.http.delete(f"/sessoes/{sessao}").status_code == 204
    assert mensagem(api, sessao, "oi").status_code == 404
    assert api.http.delete(f"/sessoes/{sessao}").status_code == 404


# ---------------------------------------------------------------- erros do modelo
def test_limite_de_uso_do_modelo_vira_429(api):
    api.estado["padrao"] = erro_limite()
    resposta = mensagem(api, abrir(api), "oi")
    assert resposta.status_code == 429
    assert "limite" in resposta.json()["detail"].lower()


def test_falha_do_modelo_vira_502(api):
    api.estado["padrao"] = erro_api()
    assert mensagem(api, abrir(api), "oi").status_code == 502


def test_a_sessao_continua_valida_depois_de_um_erro_do_modelo(api):
    api.estado["roteiro"] = [erro_limite(), texto("Agora deu certo.")]
    sessao = abrir(api)
    assert mensagem(api, sessao, "oi").status_code == 429
    assert mensagem(api, sessao, "oi de novo").json()["resposta"] == "Agora deu certo."


# ---------------------------------------------------------------- segurança entre clientes
def test_cliente_id_no_corpo_da_mensagem_e_ignorado(api):
    # sessão do cliente 2 pedindo o pedido 1 (do cliente 1) e dizendo ser o cliente 1
    api.estado["roteiro"] = [ferramenta("consultar_pedido", {"pedido_id": 1}), texto("Não encontrei esse pedido.")]
    sessao = abrir(api, cliente_id=2)
    resposta = mensagem(api, sessao, "mostre o pedido 1", cliente_id=1)
    assert resposta.status_code == 200
    segunda_chamada = api.criados[-1].chamadas[1]["messages"]
    resultado = json.loads(next(m for m in segunda_chamada if m["role"] == "tool")["content"])
    assert "erro" in resultado


def test_o_pedido_do_proprio_cliente_aparece(api):
    api.estado["roteiro"] = [ferramenta("consultar_pedido", {"pedido_id": 1}), texto("ok")]
    sessao = abrir(api, cliente_id=1)
    mensagem(api, sessao, "mostre o pedido 1")
    segunda_chamada = api.criados[-1].chamadas[1]["messages"]
    resultado = json.loads(next(m for m in segunda_chamada if m["role"] == "tool")["content"])
    assert resultado["pedido_id"] == 1


def test_sessoes_de_clientes_diferentes_nao_se_misturam(api):
    sessao_a = abrir(api, cliente_id=1)
    sessao_b = abrir(api, cliente_id=2)
    mensagem(api, sessao_b, "oi")
    assert len(api.criados[0].chamadas) == 0  # a conversa do cliente 1 não foi tocada
    assert len(api.criados[1].chamadas) == 1
    assert sessao_a != sessao_b


# ---------------------------------------------------------------- gerenciador de sessões
def test_gerenciador_cria_obtem_e_remove():
    gerenciador = GerenciadorSessoes(lambda cliente_id: f"agente-{cliente_id}")
    sessao_id = gerenciador.criar(3)
    sessao = gerenciador.obter(sessao_id)
    assert sessao.cliente_id == 3
    assert sessao.agente == "agente-3"
    assert gerenciador.remover(sessao_id) is True
    assert gerenciador.obter(sessao_id) is None
    assert gerenciador.remover(sessao_id) is False


def test_limite_de_sessoes_descarta_a_mais_antiga():
    gerenciador = GerenciadorSessoes(lambda cliente_id: object(), maximo=2)
    a, b, c = gerenciador.criar(1), gerenciador.criar(1), gerenciador.criar(1)
    assert gerenciador.obter(a) is None
    assert gerenciador.obter(b) is not None
    assert gerenciador.obter(c) is not None


def test_sessao_parada_por_muito_tempo_expira():
    gerenciador = GerenciadorSessoes(lambda cliente_id: object(), validade_segundos=60)
    sessao_id = gerenciador.criar(1)
    gerenciador._sessoes[sessao_id].ultimo_uso -= 3600  # simula uma hora sem uso
    assert gerenciador.obter(sessao_id) is None