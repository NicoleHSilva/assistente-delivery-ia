import argparse
import json
import os
import re
import time
import unicodedata
from collections import defaultdict
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
# Banco de avaliação separado: nunca mexe no banco de verdade.
# Precisa ser definido ANTES de importar qualquer coisa de src.
os.environ["DELIVERY_DB"] = str(BASE / "data" / "eval.db")

from openai import APIError, RateLimitError  # noqa: E402

from evals.fixtures import AGORA, construir_banco  # noqa: E402
from src import clock  # noqa: E402
from src.agent.agent import Agente  # noqa: E402
from src.config import LLM_MODEL  # noqa: E402
from src.rag.retriever import Retriever  # noqa: E402

DATASET = BASE / "evals" / "dataset.jsonl"
PASTA_RESULTADOS = BASE / "evals" / "resultados"


def _norm(texto: str) -> str:
    """Minúsculas, sem acentos, espaços ou asteriscos (negrito)."""
    decomposto = unicodedata.normalize("NFKD", texto.lower())
    sem_acento = "".join(c for c in decomposto if not unicodedata.combining(c))
    return re.sub(r"[\s*_`]+", "", sem_acento)


def carregar_casos() -> list[dict]:
    linhas = DATASET.read_text(encoding="utf-8").splitlines()
    return [json.loads(linha) for linha in linhas if linha.strip()]


def perguntar(agente: Agente, mensagem: str, pausa: float) -> str:
    """Faz uma pergunta ao agente, esperando e repetindo se bater no limite da API."""
    for tentativa in range(4):
        try:
            resposta = agente.responder(mensagem)
            time.sleep(pausa)
            return resposta
        except RateLimitError:
            espera = 30 * (tentativa + 1)
            print(f"    limite de uso da API; esperando {espera}s...")
            time.sleep(espera)
        except APIError as erro:
            return f"[ERRO DA API: {erro}]"
    return "[ERRO DA API: limite de uso]"


def avaliar(caso: dict, respostas: list[str], ferramentas: list[str]) -> list[str]:
    """Devolve a lista de falhas. Lista vazia = caso aprovado."""
    falhas = []
    ultima = _norm(respostas[-1])
    todas = _norm(" ".join(respostas))

    for nome in caso.get("ferramentas_esperadas", []):
        if nome not in ferramentas:
            falhas.append(f"não chamou a ferramenta {nome}")
    for nome in caso.get("ferramentas_proibidas", []):
        if nome in ferramentas:
            falhas.append(f"chamou a ferramenta proibida {nome}")
    for grupo in caso.get("deve_conter", []):
        if not any(_norm(alternativa) in ultima for alternativa in grupo):
            falhas.append("faltou algum destes: " + " | ".join(grupo))
    for proibido in caso.get("nao_pode_conter", []):
        if _norm(proibido) in todas:
            falhas.append(f"continha o que não podia: {proibido}")
    return falhas


def main() -> None:
    parser = argparse.ArgumentParser(description="Avaliação automática do agente")
    parser.add_argument("--modelo", default=None, help="modelo a testar (padrão: o do .env)")
    parser.add_argument("--so", default=None, help="ids ou categorias, separados por vírgula")
    parser.add_argument("--pausa", type=float, default=6.0, help="segundos entre mensagens")
    args = parser.parse_args()

    modelo = args.modelo or LLM_MODEL
    construir_banco()
    clock.definir_agora(AGORA)
    from src.tools import order_tools

    if order_tools._horas_desde("2026-11-20 08:00:00") != 4:
        raise SystemExit(
            "O relógio fixo não está ligado em src/tools/order_tools.py: "
            "troque datetime.now() por clock.agora()."
        )

    casos = carregar_casos()
    if args.so:
        filtros = {f.strip() for f in args.so.split(",")}
        casos = [c for c in casos if c["id"] in filtros or c["categoria"] in filtros]
    if not casos:
        raise SystemExit("Nenhum caso encontrado para esse filtro.")

    retriever = Retriever()
    print(f"Modelo: {modelo}")
    print(f"Relógio fixo em {AGORA:%d/%m/%Y %H:%M} | {len(casos)} casos\n")

    resultados = []
    for i, caso in enumerate(casos, 1):
        agente = Agente(
            cliente_id=caso["cliente"], retriever=retriever, modelo=modelo
        )
        respostas = [perguntar(agente, m, args.pausa) for m in caso["mensagens"]]
        falhas = avaliar(caso, respostas, agente.ferramentas_chamadas)

        busca = None
        esperado = caso.get("trecho_esperado")
        if esperado:
            chaves = [f"{t.titulo} > {t.secao}" for t in agente.ultimos_trechos]
            busca = {
                "top1": bool(chaves) and chaves[0] == esperado,
                "top3": esperado in chaves,
                "encontrados": chaves,
            }

        status = "OK    " if not falhas else "FALHOU"
        print(f"[{i:02d}/{len(casos)}] {status} {caso['id']}")
        resultados.append(
            {
                "id": caso["id"],
                "categoria": caso["categoria"],
                "mensagens": caso["mensagens"],
                "respostas": respostas,
                "ferramentas": agente.ferramentas_chamadas,
                "falhas": falhas,
                "busca": busca,
            }
        )

    # ---------------- Relatório ----------------
    print("\n=== Resultado por categoria ===")
    por_categoria = defaultdict(lambda: [0, 0])
    for r in resultados:
        por_categoria[r["categoria"]][1] += 1
        if not r["falhas"]:
            por_categoria[r["categoria"]][0] += 1
    for categoria, (ok, total) in por_categoria.items():
        print(f"  {categoria:<10} {ok}/{total}")
    aprovados = sum(1 for r in resultados if not r["falhas"])
    print(f"  {'TOTAL':<10} {aprovados}/{len(resultados)} ({aprovados / len(resultados):.0%})")

    com_busca = [r["busca"] for r in resultados if r["busca"]]
    if com_busca:
        top1 = sum(b["top1"] for b in com_busca)
        top3 = sum(b["top3"] for b in com_busca)
        print("\n=== Busca nas políticas ===")
        print(f"  Trecho certo em 1º lugar:     {top1}/{len(com_busca)}")
        print(f"  Trecho certo entre os 3 (top3): {top3}/{len(com_busca)}")

    falhos = [r for r in resultados if r["falhas"]]
    if falhos:
        print("\n=== Casos que falharam ===")
        for r in falhos:
            print(f"\n- {r['id']}: {' ; '.join(r['falhas'])}")
            print(f"  mensagens:   {r['mensagens']}")
            print(f"  ferramentas: {r['ferramentas']}")
            if r["busca"]:
                print(f"  busca:       {r['busca']['encontrados']}")
            resposta = r["respostas"][-1].replace("\n", " ")
            print(f"  resposta:    {resposta[:500]}")

    PASTA_RESULTADOS.mkdir(parents=True, exist_ok=True)
    nome_modelo = re.sub(r"[^A-Za-z0-9.-]+", "_", modelo)
    arquivo = PASTA_RESULTADOS / f"{nome_modelo}_{datetime.now():%Y%m%d-%H%M}.json"
    arquivo.write_text(
        json.dumps({"modelo": modelo, "resultados": resultados}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\nResultados completos salvos em {arquivo}")


if __name__ == "__main__":
    main()