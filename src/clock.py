from datetime import datetime

_fixo: datetime | None = None


def definir_agora(valor: datetime | None) -> None:
    """Fixa o 'agora' (usado na avaliação). None volta ao horário real."""
    global _fixo
    _fixo = valor


def agora() -> datetime:
    return _fixo or datetime.now()