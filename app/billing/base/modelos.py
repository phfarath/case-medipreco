"""Tipos da base de vidas.

FATO: a base original não tem identificador de lote. Aqui o `lote_id` é DERIVADO (HIPÓTESE H-lote):
origem + cliente + dia de processamento. Em produção, o lote_id vem do upload (refinamento v2, 1.2).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, model_validator

TipoEvento = Literal["entrada", "saida", "troca_plano"]


@dataclass(frozen=True, slots=True)
class Evento:
    evento_id: int
    pessoa_id: str
    cnpj: str
    tipo: TipoEvento
    plano: str
    processado_em: datetime      # quando o sistema soube (tempo de conhecimento)
    informado_em: date           # quando o fato aconteceu segundo o RH (tempo de validade)
    origem: str
    lote_id: str


@dataclass(frozen=True, slots=True)
class Pessoa:
    pessoa_id: str
    tipo: Literal["titular", "dependente"]
    titular_id: str | None


@dataclass(frozen=True, slots=True)
class Intervalo:
    """Vigência de um vínculo (pessoa, CNPJ) pela data informada. `fim` é inclusivo; None = aberto."""
    inicio: date
    fim: date | None
    plano: str
    evento_inicio: int
    evento_fim: int | None


class AnulacaoLote(BaseModel):
    """Evento explícito de anulação (DA-2). Os eventos dos lotes citados deixam de valer
    a partir de `conhecido_em` (bitemporal): cálculos com conhecimento anterior não mudam."""
    anulacao_id: str
    lotes: list[str]
    motivo: str
    solicitado_por: str
    aprovado_por: str
    conhecido_em: datetime

    @model_validator(mode="after")
    def _aprovacao_dupla(self):
        if not self.lotes:
            raise ValueError("anulação precisa citar ao menos um lote")
        if self.solicitado_por.strip().lower() == self.aprovado_por.strip().lower():
            raise ValueError("anulação exige aprovador diferente de quem solicitou")
        return self


class ReversaoAnulacao(BaseModel):
    """Desfaz uma anulação (ex.: o lote era legítimo). Também é bitemporal e também exige dois nomes."""
    anulacao_id: str
    motivo: str
    solicitado_por: str
    aprovado_por: str
    conhecido_em: datetime

    @model_validator(mode="after")
    def _aprovacao_dupla(self):
        if self.solicitado_por.strip().lower() == self.aprovado_por.strip().lower():
            raise ValueError("reversão exige aprovador diferente de quem solicitou")
        return self


@dataclass(frozen=True, slots=True)
class ResumoLote:
    lote_id: str
    origem: str
    cliente: str
    eventos: int
    primeiro_processamento: datetime
    ultimo_processamento: datetime
