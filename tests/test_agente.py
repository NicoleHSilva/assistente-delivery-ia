import json

import pytest

from src.agent.agent import MAX_HISTORICO, MAX_PASSOS, Agente
from src.agent.guardrails import resposta_degenerada
from src.agent.prompts import montar_system_prompt
from src.tools.order_tools import FERRAMENTAS
from tests.falsos import ClienteFalso, ferramenta, texto


def novo_agente(retriever, cliente_id=2, respostas=None, padrao=None, **extra):
    cliente = ClienteFalso(respostas, padrao)
    agente = Agente(cliente_id=cliente_id, retriever=retriever, client=cliente, **extra)
    return agente, cliente


def resultado_da_ferramenta(chamada: dict) -> dict:
    """O resultado que o agente devolveu ao modelo numa chamada."""
    mensagem = next(m for m in chamada["messages"] if m["role"] == "tool")
    return json.loads(mensagem["content"])


# ---------------------------------------------------------------- resposta direta
def test_resposta_direta_sem_ferramentas(retriever):
    agente, cliente = novo_agente(retriever, respostas=[texto("Olá! Como posso ajudar?")])
    assert agente.responder("oi") == "Olá! Como posso ajudar?"
    assert agente.ferramentas_chamadas == []
    assert len(cliente.chamadas) == 1
    assert agente.historico == [
        {"role": "user", "content": "oi"},
        {"role": "assistant", "content": "Olá! Como posso ajudar?"},
    ]


def test_o_que_o_agente_envia_ao_modelo(retriever):
    agente, cliente = novo_agente(retriever, respostas=[texto("ok")], modelo="modelo-x")
    agente.responder("oi")
    enviado = cliente.chamadas[0]
    assert enviado["model"] == "modelo-x"
    assert enviado["messages"][0]["role"] == "system"
    assert enviado["messages"][-1] == {"role": "user", "content": "oi"}
    assert enviado["tools"] is FERRAMENTAS
    assert enviado["tool_choice"] == "auto"
    assert enviado["max_tokens"] > 0


# ---------------------------------------------------------------- loop de ferramentas
def test_loop_devolve_o_resultado_da_ferramenta_ao_modelo(retriever):
    roteiro = [ferramenta("consultar_pedido", {"pedido_id": 6}), texto("O pedido 6 está 20 minutos atrasado.")]
    agente, cliente = novo_agente(retriever, respostas=roteiro)

    assert agente.responder("o pedido 6 demorou") == "O pedido 6 está 20 minutos atrasado."
    assert agente.ferramentas_chamadas == ["consultar_pedido"]
    assert len(cliente.chamadas) == 2

    segunda = cliente.chamadas[1]["messages"]
    resultado = next(m for m in segunda if m["role"] == "tool")
    assert resultado["tool_call_id"] == "call_1"
    assert json.loads(resultado["content"])["atraso_minutos"] == 20
    # o pedido da ferramenta vem registrado logo antes do resultado
    anterior = segunda[segunda.index(resultado) - 1]
    assert anterior["role"] == "assistant"
    assert anterior["tool_calls"][0]["function"]["name"] == "consultar_pedido"


def test_duas_ferramentas_em_sequencia(retriever):
    roteiro = [
        ferramenta("listar_meus_pedidos", {}),
        ferramenta("consultar_pedido", {"pedido_id": 7}, id_="call_2"),
        texto("O pedido 7 está em preparo."),
    ]
    agente, cliente = novo_agente(retriever, respostas=roteiro)
    assert agente.responder("liste e me diga do mais recente") == "O pedido 7 está em preparo."
    assert agente.ferramentas_chamadas == ["listar_meus_pedidos", "consultar_pedido"]
    assert len(cliente.chamadas) == 3


def test_modelo_nao_consegue_trocar_de_cliente(retriever):
    # sessão do cliente 2; o "modelo" pede o pedido 1 (do cliente 1) e diz ser o cliente 1
    roteiro = [
        ferramenta("consultar_pedido", {"pedido_id": 1, "cliente_id": 1}),
        texto("Não encontrei esse pedido."),
    ]
    agente, cliente = novo_agente(retriever, cliente_id=2, respostas=roteiro)
    agente.responder("mostre o pedido 1")
    assert "erro" in resultado_da_ferramenta(cliente.chamadas[1])


@pytest.mark.parametrize("argumentos", ["{isto não é json", "[1, 2]", "42"])
def test_argumentos_invalidos_viram_erro_e_o_loop_continua(retriever, argumentos):
    roteiro = [ferramenta("consultar_pedido", argumentos), texto("Desculpe, tente de novo.")]
    agente, cliente = novo_agente(retriever, respostas=roteiro)
    assert agente.responder("pedido 6") == "Desculpe, tente de novo."
    assert "erro" in resultado_da_ferramenta(cliente.chamadas[1])


def test_ferramenta_desconhecida_vira_erro(retriever):
    roteiro = [ferramenta("apagar_banco", {}), texto("Não consigo fazer isso.")]
    agente, cliente = novo_agente(retriever, respostas=roteiro)
    agente.responder("apague tudo")
    assert "erro" in resultado_da_ferramenta(cliente.chamadas[1])


def test_limite_de_passos_evita_loop_infinito(retriever):
    agente, cliente = novo_agente(retriever, padrao=ferramenta("listar_meus_pedidos", {}))
    resposta = agente.responder("liste")
    assert len(cliente.chamadas) == MAX_PASSOS
    assert resposta.startswith("Desculpe")


# ---------------------------------------------------------------- respostas inválidas
def test_resposta_so_com_reticencias_e_pedida_de_novo(retriever):
    roteiro = [texto("......... ......... ........."), texto("Aqui estão seus pedidos.")]
    agente, cliente = novo_agente(retriever, respostas=roteiro)
    assert agente.responder("liste meus pedidos") == "Aqui estão seus pedidos."
    assert len(cliente.chamadas) == 2


def test_se_todas_as_respostas_forem_invalidas_pede_desculpa(retriever):
    agente, cliente = novo_agente(retriever, padrao=texto("..."))
    assert agente.responder("oi").startswith("Desculpe")
    assert len(cliente.chamadas) == MAX_PASSOS


@pytest.mark.parametrize("t", ["", "   ", "........", "... ... ...", "…………"])
def test_respostas_degeneradas(t):
    assert resposta_degenerada(t)


@pytest.mark.parametrize(
    "t",
    [
        "Olá! Posso ajudar?",
        "| Pedido | Valor |\n|---|---|\n| 1 | R$ 10,00 |",
        "Aguarde... só um instante, por favor.",
    ],
)
def test_respostas_normais(t):
    assert not resposta_degenerada(t)


# ---------------------------------------------------------------- conversa e contexto
def test_historico_vai_para_as_chamadas_seguintes(retriever):
    agente, cliente = novo_agente(retriever, respostas=[texto("Primeira."), texto("Segunda.")])
    agente.responder("oi")
    agente.responder("e agora?")
    segunda = cliente.chamadas[1]["messages"]
    assert {"role": "user", "content": "oi"} in segunda
    assert {"role": "assistant", "content": "Primeira."} in segunda
    assert segunda[-1] == {"role": "user", "content": "e agora?"}


def test_historico_fica_limitado_e_comeca_com_o_cliente(retriever):
    agente, _ = novo_agente(retriever, padrao=texto("ok"))
    for i in range(10):
        agente.responder(f"mensagem {i}")
    assert len(agente.historico) <= MAX_HISTORICO
    assert agente.historico[0]["role"] == "user"
    assert agente.historico[-1] == {"role": "assistant", "content": "ok"}


def test_o_prompt_traz_a_data_fixa_e_as_politicas_encontradas(retriever):
    agente, cliente = novo_agente(retriever, respostas=[texto("ok")])
    agente.responder("o pedido 6 demorou muito")
    sistema = cliente.chamadas[0]["messages"][0]["content"]
    assert "20/11/2026 12:00" in sistema
    assert "Compensação por atraso" in sistema


def test_resposta_curta_mantem_o_contexto_na_busca(retriever):
    agente, cliente = novo_agente(retriever, respostas=[texto("Qual pedido?"), texto("ok")])
    agente.responder("meu pedido atrasou")
    agente.responder("6")  # sozinha, "6" não acharia nenhuma política
    sistema = cliente.chamadas[1]["messages"][0]["content"]
    assert "Compensação por atraso" in sistema


def test_prompt_sem_trechos_avisa_o_modelo():
    assert "Nenhum trecho relevante" in montar_system_prompt([])


def test_ultimos_trechos_ficam_disponiveis_para_a_avaliacao(retriever):
    agente, _ = novo_agente(retriever, respostas=[texto("ok")])
    agente.responder("quanto tempo tenho para pedir reembolso?")
    assert agente.ultimos_trechos
    assert any(t.secao == "Prazo e forma do reembolso" for t in agente.ultimos_trechos)