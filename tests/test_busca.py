import pytest

from src.rag.retriever import Retriever, Trecho, carregar_trechos, normalizar
from src.rag.sinonimos import expandir_consulta


def chaves(trechos):
    return [f"{t.titulo} > {t.secao}" for t in trechos]


# ---------------------------------------------------------------- normalizar
def test_palavras_da_mesma_familia_viram_o_mesmo_radical():
    assert normalizar("atrasou") == normalizar("atraso") == normalizar("Atrasado") == ["atras"]


def test_acentos_e_maiusculas_sao_ignorados():
    assert normalizar("REEMBÓLSO") == normalizar("reembolso") == ["reemb"]


def test_palavras_comuns_sao_descartadas():
    assert normalizar("o pedido de meu amigo") == ["pedid", "amigo"]


def test_numeros_sao_mantidos():
    assert "40" in normalizar("pedido 40")


# ---------------------------------------------------------------- base de conhecimento
def test_todos_os_documentos_viram_trechos():
    trechos = carregar_trechos()
    assert len(trechos) >= 15
    for trecho in trechos:
        assert trecho.titulo and trecho.secao and trecho.texto


# ---------------------------------------------------------------- ranking
@pytest.fixture
def mini():
    return Retriever(
        [
            Trecho("a.md", "Doc A", "Gatos", "gatos gatos miam"),
            Trecho("b.md", "Doc B", "Cães", "cachorros latem"),
            Trecho("c.md", "Doc C", "Peixes", "peixes nadam"),
        ]
    )


def test_ranking_acha_o_trecho_com_a_palavra(mini):
    assert chaves(mini.buscar("gatos")) == ["Doc A > Gatos"]


def test_pergunta_sem_palavra_em_comum_nao_acha_nada(mini):
    assert mini.buscar("astronomia") == []


def test_limite_de_resultados(mini):
    assert len(mini.buscar("doc", k=2)) == 2


def test_base_vazia_e_erro_claro():
    with pytest.raises(FileNotFoundError):
        Retriever([])


# ---------------------------------------------------------------- busca nas políticas reais
@pytest.mark.parametrize(
    "pergunta, esperado",
    [
        ("meu pedido atrasou", "Atraso na entrega > Compensação por atraso"),
        ("o pedido está demorando", "Atraso na entrega > Compensação por atraso"),
        ("quanto tempo tenho para pedir reembolso?", "Reembolso e cancelamento > Prazo e forma do reembolso"),
        ("o cupom vale por quanto tempo?", "Cupons e créditos > Cupons de compensação"),
        ("paguei no pix e o pedido não apareceu", "Pagamentos > Pix"),
        ("como cadastro meu restaurante?", "Cadastro de restaurantes > Documentos necessários"),
        ("fui cobrado duas vezes", "Pagamentos > Cobrança duplicada"),
        ("posso pagar com vale-refeição?", "Pagamentos > Formas de pagamento aceitas"),
    ],
)
def test_o_trecho_certo_aparece_entre_os_tres_primeiros(retriever, pergunta, esperado):
    assert esperado in chaves(retriever.buscar(expandir_consulta(pergunta), k=3))


@pytest.mark.parametrize("pergunta", ["qual a receita de bolo de cenoura?", "oi", "qual a capital da frança?"])
def test_assunto_fora_do_escopo_nao_traz_politica(retriever, pergunta):
    assert retriever.buscar(expandir_consulta(pergunta)) == []


# ---------------------------------------------------------------- sinônimos
def test_sinonimos_acrescentam_as_palavras_das_politicas():
    assert "atraso" in expandir_consulta("o pedido está demorando")
    assert "prazo" in expandir_consulta("quanto tempo tenho?")
    assert "cupons" in expandir_consulta("o cupom vale?")


def test_sem_sinonimo_a_pergunta_nao_muda():
    assert expandir_consulta("liste meus pedidos") == "liste meus pedidos"