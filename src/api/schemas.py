from pydantic import BaseModel, ConfigDict, Field


class SessaoEntrada(BaseModel):
    cliente_id: int = Field(ge=1, description="Cliente do atendimento (login simulado).", examples=[2])


class SessaoSaida(BaseModel):
    sessao_id: str
    cliente_id: int


class MensagemEntrada(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    mensagem: str = Field(min_length=1, max_length=1000, examples=["liste meus pedidos"])


class RespostaSaida(BaseModel):
    resposta: str