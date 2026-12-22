"""Peças falsas para testar o agente e a API sem chamar nenhuma API de verdade."""
import json
from types import SimpleNamespace

import httpx
from openai import APIError, RateLimitError


def texto(conteudo: str):
    """Resposta do modelo: só texto."""
    mensagem = SimpleNamespace(content=conteudo, tool_calls=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=mensagem)])


def ferramenta(nome: str, argumentos, id_: str = "call_1"):
    """Resposta do modelo: pede para executar uma ferramenta."""
    if not isinstance(argumentos, str):
        argumentos = json.dumps(argumentos)
    chamada = SimpleNamespace(id=id_, function=SimpleNamespace(name=nome, arguments=argumentos))
    mensagem = SimpleNamespace(content=None, tool_calls=[chamada])
    return SimpleNamespace(choices=[SimpleNamespace(message=mensagem)])


def erro_limite() -> RateLimitError:
    """O erro 429 que a API do modelo devolve quando a cota acaba."""
    requisicao = httpx.Request("POST", "https://api.exemplo.com/chat/completions")
    resposta = httpx.Response(429, request=requisicao)
    return RateLimitError("limite de uso (simulado)", response=resposta, body=None)


def erro_api() -> APIError:
    """Uma falha genérica da API do modelo."""
    requisicao = httpx.Request("POST", "https://api.exemplo.com/chat/completions")
    return APIError("falha (simulada)", requisicao, body=None)


class ClienteFalso:
    """Imita `client.chat.completions.create`, seguindo um roteiro de respostas.

    `respostas`: uma lista, usada na ordem. Quando acaba, usa `padrao` (se houver).
    Um item que seja uma exceção é levantado em vez de devolvido.
    `chamadas`: tudo o que o agente enviou ao "modelo", para os testes conferirem.
    """

    def __init__(self, respostas=None, padrao=None):
        self._respostas = list(respostas or [])
        self._padrao = padrao
        self.chamadas: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._criar))

    def _criar(self, **kwargs):
        copia = dict(kwargs)
        copia["messages"] = list(kwargs["messages"])  # o agente continua alterando a original
        self.chamadas.append(copia)
        if self._respostas:
            item = self._respostas.pop(0)
        elif self._padrao is not None:
            item = self._padrao
        else:
            raise AssertionError("O modelo falso foi chamado mais vezes do que o roteiro previa")
        if isinstance(item, Exception):
            raise item
        return item