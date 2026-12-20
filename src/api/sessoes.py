import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field


@dataclass
class Sessao:
    cliente_id: int
    agente: object
    lock: threading.Lock = field(default_factory=threading.Lock)
    ultimo_uso: float = field(default_factory=time.monotonic)


class GerenciadorSessoes:
    """Guarda as sessões na memória, com limite de quantidade e de tempo."""

    def __init__(self, fabrica_agente, maximo: int = 200, validade_segundos: int = 1800):
        self._fabrica = fabrica_agente
        self._maximo = maximo
        self._validade = validade_segundos
        self._sessoes: OrderedDict[str, Sessao] = OrderedDict()
        self._trava = threading.Lock()

    def criar(self, cliente_id: int) -> str:
        sessao_id = uuid.uuid4().hex  # difícil de adivinhar: funciona como senha da sessão
        sessao = Sessao(cliente_id=cliente_id, agente=self._fabrica(cliente_id))
        with self._trava:
            self._limpar_vencidas()
            self._sessoes[sessao_id] = sessao
            while len(self._sessoes) > self._maximo:
                self._sessoes.popitem(last=False)  # descarta a mais antiga
        return sessao_id

    def obter(self, sessao_id: str) -> Sessao | None:
        with self._trava:
            self._limpar_vencidas()
            sessao = self._sessoes.get(sessao_id)
            if sessao is not None:
                sessao.ultimo_uso = time.monotonic()
                self._sessoes.move_to_end(sessao_id)
            return sessao

    def remover(self, sessao_id: str) -> bool:
        with self._trava:
            return self._sessoes.pop(sessao_id, None) is not None

    def _limpar_vencidas(self) -> None:
        limite = time.monotonic() - self._validade
        vencidas = [i for i, s in self._sessoes.items() if s.ultimo_uso < limite]
        for sessao_id in vencidas:
            del self._sessoes[sessao_id]