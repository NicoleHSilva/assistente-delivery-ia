import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

from src.config import BASE_DIR, DB_PATH
from src.database.seed import CLIENTES, RESTAURANTES

# O "agora" de toda avaliação: assim os resultados não dependem da hora em que roda
AGORA = datetime(2026, 11, 20, 12, 0, 0)


def _fmt(data: datetime) -> str:
    return data.strftime("%Y-%m-%d %H:%M:%S")


def _pedido(id_, cliente, restaurante, status, valor, criado_ha_min, prazo_min, atraso_min=0):
    """criado_ha_min: minutos antes de AGORA. prazo_min: minutos até o horário previsto.
    atraso_min: só para entregues (negativo = chegou antes do previsto)."""
    criado = AGORA - timedelta(minutes=criado_ha_min)
    previsto = criado + timedelta(minutes=prazo_min)
    entregue = None
    if status == "entregue":
        entregue = _fmt(previsto + timedelta(minutes=atraso_min))
    return (id_, cliente, restaurante, status, valor, _fmt(criado), _fmt(previsto), entregue)


# (id, cliente, restaurante, status, valor, criado há (min), prazo (min), atraso (min))
PEDIDOS = [
    # Cliente 1: um pedido para cada faixa de atraso
    _pedido(1, 1, 1, "entregue", 62.90, 300, 45, 5),  # 5 min: sem compensação
    _pedido(2, 1, 2, "entregue", 48.50, 600, 40, 20),  # 20 min: cupom R$ 10
    _pedido(3, 1, 3, "entregue", 135.00, 1200, 50, 45),  # 45 min: cupom R$ 20
    _pedido(4, 1, 4, "entregue", 89.90, 1800, 45, 75),  # 75 min: reembolso ou R$ 30
    _pedido(5, 1, 5, "entregue", 32.00, 6000, 35, 40),  # 100 h: fora das 48 h
    # Cliente 2
    _pedido(6, 2, 7, "a_caminho", 57.80, 70, 50),  # em andamento, 20 min de atraso
    _pedido(7, 2, 6, "preparando", 28.00, 20, 45),  # em andamento, sem atraso
    _pedido(8, 2, 1, "cancelado", 71.20, 180, 40),
    _pedido(9, 2, 8, "entregue", 19.90, 1560, 30, -2),  # chegou 2 min antes
    # Cliente 3
    _pedido(10, 3, 3, "entregue", 144.00, 480, 50, 35),
    _pedido(11, 3, 2, "a_caminho", 66.40, 150, 60),  # em andamento, 90 min de atraso
    # Cliente 4
    _pedido(12, 4, 4, "entregue", 94.00, 180, 45, 10),
    _pedido(13, 4, 6, "preparando", 41.00, 10, 40),
    _pedido(14, 4, 1, "entregue", 55.00, 2000, 40, 8),  # o mais antigo, com o maior numero
    # Cliente 5 não tem pedidos de propósito
]


def construir_banco() -> None:
    """Recria data/eval.db do zero. Nunca mexe no banco de verdade."""
    if DB_PATH.name != "eval.db":
        raise RuntimeError(f"Esperava eval.db, mas o banco é {DB_PATH}")
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()
    schema = (BASE_DIR / "src" / "database" / "schema.sql").read_text(encoding="utf-8")
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.executescript(schema)
        conn.executemany("INSERT INTO clientes (nome, email) VALUES (?, ?)", CLIENTES)
        conn.executemany(
            "INSERT INTO restaurantes (nome, categoria) VALUES (?, ?)", RESTAURANTES
        )
        conn.executemany(
            """INSERT INTO pedidos
               (id, cliente_id, restaurante_id, status, valor,
                criado_em, previsto_para, entregue_em)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            PEDIDOS,
        )
        conn.commit()