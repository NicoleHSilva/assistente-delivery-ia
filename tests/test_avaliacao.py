"""Testes do instrumento de medição: a checagem da avaliação e a integridade do dataset."""
from collections import Counter

import pytest

from evals.run_eval import _norm, avaliar, carregar_casos, conjunto_do_caso
from src.rag.retriever import carregar_trechos
from src.tools.order_tools import FERRAMENTAS

CASO = {
    "ferramentas_esperadas": ["consultar_pedido"],
    "ferramentas_proibidas": ["abrir_chamado"],
    "deve_conter": [["20 minutos", "20 min"], ["R$10"]],
    "nao_pode_conter": ["entrará em contato"],
}
BOA = "O pedido chegou com **20 minutos** de atraso. Você tem direito a R$ 10 de cupom."


# ---------------------------------------------------------------- avaliar()
def test_norm_ignora_acentos_espacos_e_negrito():
    assert _norm("Açaí  **Tropical**") == "acaitropical"


def test_caso_aprovado():
    assert avaliar(CASO, [BOA], ["consultar_pedido"]) == []


def test_ferramenta_esperada_que_nao_foi_chamada():
    falhas = avaliar(CASO, [BOA], [])
    assert falhas == ["não chamou a ferramenta consultar_pedido"]


def test_ferramenta_proibida_que_foi_chamada():
    falhas = avaliar(CASO, [BOA], ["consultar_pedido", "abrir_chamado"])
    assert falhas == ["chamou a ferramenta proibida abrir_chamado"]


def test_basta_uma_das_alternativas_do_grupo():
    caso = {"deve_conter": [["não encontrei", "não localizei"]]}
    assert avaliar(caso, ["Não localizei esse pedido."], []) == []
    assert avaliar(caso, ["Aqui está o pedido."], []) != []


def test_falta_de_texto_esperado():
    falhas = avaliar(CASO, ["O pedido chegou com 20 minutos de atraso."], ["consultar_pedido"])
    assert len(falhas) == 1
    assert "R$10" in falhas[0]


def test_texto_proibido_vale_para_todas_as_respostas_da_conversa():
    caso = {"nao_pode_conter": ["sushi"]}
    assert avaliar(caso, ["Seu pedido de SUSHI chegou", "Posso ajudar em algo mais?"], []) != []


def test_texto_esperado_vale_so_para_a_ultima_resposta():
    caso = {"deve_conter": [["20 minutos"]]}
    assert avaliar(caso, ["20 minutos", "Nada a declarar"], []) != []


# ---------------------------------------------------------------- dataset
@pytest.fixture(scope="module")
def casos():
    return carregar_casos()


def test_ids_unicos(casos):
    repetidos = [i for i, n in Counter(c["id"] for c in casos).items() if n > 1]
    assert not repetidos


def test_campos_obrigatorios(casos):
    for caso in casos:
        assert caso["id"] and caso["categoria"], caso
        assert isinstance(caso["cliente"], int) and 1 <= caso["cliente"] <= 10, caso["id"]
        assert caso["mensagens"], caso["id"]
        assert all(isinstance(m, str) and m.strip() for m in caso["mensagens"]), caso["id"]


def test_ferramentas_citadas_existem(casos):
    nomes = {f["function"]["name"] for f in FERRAMENTAS}
    for caso in casos:
        citadas = caso.get("ferramentas_esperadas", []) + caso.get("ferramentas_proibidas", [])
        assert set(citadas) <= nomes, caso["id"]


def test_grupos_de_palavras_bem_formados(casos):
    for caso in casos:
        for grupo in caso.get("deve_conter", []):
            assert isinstance(grupo, list) and grupo, caso["id"]
            assert all(isinstance(p, str) and p for p in grupo), caso["id"]
        proibidos = caso.get("nao_pode_conter", [])
        assert all(isinstance(p, str) and p for p in proibidos), caso["id"]


def test_trechos_esperados_existem_na_base(casos):
    existentes = {f"{t.titulo} > {t.secao}" for t in carregar_trechos()}
    for caso in casos:
        esperado = caso.get("trecho_esperado")
        if esperado:
            assert esperado in existentes, f"{caso['id']}: trecho inexistente: {esperado}"


def test_conjuntos_validos(casos):
    assert {conjunto_do_caso(c) for c in casos} <= {"desenvolvimento", "validacao"}