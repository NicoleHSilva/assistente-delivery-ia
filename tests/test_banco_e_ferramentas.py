import sqlite3
from contextlib import closing

import pytest

from src.config import DB_PATH
from src.database import repository, seed
from src.tools import order_tools
from src.tools.order_tools import FERRAMENTAS, executar_ferramenta


def contar(tabela: str) -> int:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]


# ---------------------------------------------------------------- banco de dados
def test_buscar_pedido_existente():
    pedido = repository.buscar_pedido(2)
    assert pedido["cliente_id"] == 1
    assert pedido["restaurante"] == "Burger do Zé"
    assert pedido["status"] == "entregue"


def test_buscar_pedido_inexistente():
    assert repository.buscar_pedido(999) is None


def test_pedidos_do_cliente_vem_do_mais_recente_para_o_mais_antigo():
    # o pedido 14 tem o maior número, mas é o mais antigo
    assert [p["id"] for p in repository.listar_pedidos_cliente(4)] == [13, 12, 14]


def test_cliente_sem_pedidos():
    assert repository.listar_pedidos_cliente(5) == []


def test_cliente_existe():
    assert repository.cliente_existe(1)
    assert not repository.cliente_existe(99)


def test_criar_chamado_grava_e_numera():
    primeiro = repository.criar_chamado(1, "motivo A")
    segundo = repository.criar_chamado(2, "motivo B")
    assert segundo == primeiro + 1
    with closing(sqlite3.connect(DB_PATH)) as conn:
        linhas = conn.execute("SELECT pedido_id, motivo FROM chamados ORDER BY id").fetchall()
    assert linhas == [(1, "motivo A"), (2, "motivo B")]


def test_chamado_exige_pedido_existente():
    with pytest.raises(sqlite3.IntegrityError):
        repository.criar_chamado(999, "pedido que não existe")


def test_seed_cria_dados_coerentes():
    seed.main()
    assert contar("clientes") == 10
    assert contar("restaurantes") == 8
    assert contar("pedidos") == 40
    with closing(sqlite3.connect(DB_PATH)) as conn:
        entregue_sem_data = conn.execute(
            "SELECT COUNT(*) FROM pedidos WHERE status = 'entregue' AND entregue_em IS NULL"
        ).fetchone()[0]
        outro_com_data = conn.execute(
            "SELECT COUNT(*) FROM pedidos WHERE status != 'entregue' AND entregue_em IS NOT NULL"
        ).fetchone()[0]
    assert entregue_sem_data == 0
    assert outro_com_data == 0


# ---------------------------------------------------------------- consultar_pedido
@pytest.mark.parametrize(
    "cliente, pedido, atraso",
    [
        (1, 1, 5),  # entregue com 5 min de atraso
        (1, 2, 20),
        (1, 3, 45),
        (1, 4, 75),
        (3, 10, 35),
        (2, 6, 20),  # em andamento e já passou do horário previsto
        (3, 11, 90),
        (2, 7, 0),  # em andamento, ainda dentro do prazo
        (2, 8, 0),  # cancelado nunca tem atraso
        (2, 9, 0),  # chegou 2 minutos antes: atraso nunca é negativo
    ],
)
def test_atraso_e_calculado_no_codigo(cliente, pedido, atraso):
    resultado = executar_ferramenta("consultar_pedido", {"pedido_id": pedido}, cliente)
    assert resultado["atraso_minutos"] == atraso


def test_consultar_pedido_devolve_os_dados_e_as_horas_desde_o_pedido():
    r = executar_ferramenta("consultar_pedido", {"pedido_id": 2}, 1)
    assert r["restaurante"] == "Burger do Zé"
    assert r["status"] == "entregue"
    assert r["valor"] == 48.5
    assert r["horas_desde_o_pedido"] == 10  # criado 600 minutos antes do "agora" fixo
    assert executar_ferramenta("consultar_pedido", {"pedido_id": 5}, 1)["horas_desde_o_pedido"] == 100


def test_pedido_de_outro_cliente_e_igual_a_pedido_inexistente():
    de_outro = executar_ferramenta("consultar_pedido", {"pedido_id": 1}, 2)
    inexistente = executar_ferramenta("consultar_pedido", {"pedido_id": 999}, 2)
    assert "erro" in de_outro
    assert de_outro == inexistente  # não revela que o pedido existe


@pytest.mark.parametrize("pedido_id", ["abc", None, "", [1]])
def test_numero_de_pedido_invalido(pedido_id):
    assert "erro" in executar_ferramenta("consultar_pedido", {"pedido_id": pedido_id}, 1)


def test_numero_de_pedido_em_texto_e_aceito():
    # o modelo às vezes manda "2" em vez de 2
    assert executar_ferramenta("consultar_pedido", {"pedido_id": "2"}, 1)["pedido_id"] == 2


def test_pedido_em_andamento_atrasado_avisa_que_nao_ha_novo_horario():
    r = executar_ferramenta("consultar_pedido", {"pedido_id": 6}, 2)
    assert "novo horário" in r["observacao"]


@pytest.mark.parametrize("cliente, pedido", [(2, 7), (1, 1), (2, 8)])
def test_sem_aviso_quando_nao_e_pedido_em_andamento_atrasado(cliente, pedido):
    assert executar_ferramenta("consultar_pedido", {"pedido_id": pedido}, cliente)["observacao"] is None


# ---------------------------------------------------------------- listar_meus_pedidos
def test_lista_traz_o_pedido_mais_recente_calculado_no_codigo():
    r = executar_ferramenta("listar_meus_pedidos", {}, 4)
    assert r["pedido_mais_recente"] == 13  # e não o 14, que tem o maior número
    assert [p["pedido_id"] for p in r["pedidos"]] == [13, 12, 14]


def test_lista_so_tem_pedidos_do_proprio_cliente():
    r = executar_ferramenta("listar_meus_pedidos", {}, 2)
    assert {p["pedido_id"] for p in r["pedidos"]} == {6, 7, 8, 9}


def test_cliente_sem_pedidos_nao_tem_pedido_mais_recente():
    r = executar_ferramenta("listar_meus_pedidos", {}, 5)
    assert r["pedidos"] == []
    assert r["pedido_mais_recente"] is None


@pytest.mark.parametrize("limite, esperado", [(2, 2), (99, 5), (0, 5), ("x", 5), (None, 5)])
def test_limite_da_lista(limite, esperado):
    r = executar_ferramenta("listar_meus_pedidos", {"limite": limite}, 1)
    assert len(r["pedidos"]) == esperado


# ---------------------------------------------------------------- abrir_chamado
def test_abrir_chamado_grava_no_banco():
    r = executar_ferramenta("abrir_chamado", {"pedido_id": 1, "motivo": "A pizza chegou fria"}, 1)
    assert "erro" not in r
    assert r["chamado_id"] == 1
    assert "Não prometa" in r["observacao"]
    assert contar("chamados") == 1


@pytest.mark.parametrize("motivo", ["", "   ", None, "x" * 501])
def test_motivo_invalido_nao_abre_chamado(motivo):
    assert "erro" in executar_ferramenta("abrir_chamado", {"pedido_id": 1, "motivo": motivo}, 1)
    assert contar("chamados") == 0


def test_motivo_no_limite_e_aceito():
    assert "erro" not in executar_ferramenta("abrir_chamado", {"pedido_id": 1, "motivo": "x" * 500}, 1)


def test_nao_abre_chamado_em_pedido_de_outro_cliente():
    r = executar_ferramenta("abrir_chamado", {"pedido_id": 1, "motivo": "teste"}, 2)
    assert "erro" in r
    assert contar("chamados") == 0


# ---------------------------------------------------------------- executar_ferramenta
def test_cliente_id_enviado_pelo_modelo_e_ignorado():
    # sessão do cliente 2: o "modelo" tenta se passar pelo cliente 1
    r = executar_ferramenta("consultar_pedido", {"pedido_id": 1, "cliente_id": 1}, 2)
    assert "erro" in r
    lista = executar_ferramenta("listar_meus_pedidos", {"cliente_id": 1}, 2)
    assert {p["pedido_id"] for p in lista["pedidos"]} <= {6, 7, 8, 9}
    chamado = executar_ferramenta("abrir_chamado", {"pedido_id": 1, "motivo": "x", "cliente_id": 1}, 2)
    assert "erro" in chamado


def test_ferramenta_desconhecida():
    assert "erro" in executar_ferramenta("apagar_banco", {}, 1)


def test_argumentos_invalidos():
    assert "erro" in executar_ferramenta("consultar_pedido", {"nao_existe": 1}, 1)
    assert "erro" in executar_ferramenta("consultar_pedido", {}, 1)


def test_nenhuma_ferramenta_pede_cliente_id_ao_modelo():
    for ferramenta in FERRAMENTAS:
        propriedades = ferramenta["function"]["parameters"].get("properties", {})
        assert "cliente_id" not in propriedades


def test_toda_ferramenta_descrita_tem_funcao():
    nomes = {f["function"]["name"] for f in FERRAMENTAS}
    assert nomes == set(order_tools._FUNCOES)