"""Quando uma competência pode ser fechada (revisão do D3, ponto 5).

A regra sai do tipo de contagem do contrato, não de uma data fixa:

    foto_dia            a foto é tirada no dia de apuração da própria competência (Aurora, Estrela: dia 26).
    prepago_titulares   a foto da competência C é tirada no dia de apuração do mês ANTERIOR (Bravo, cl. 4.3).
    demais              presença no mês, máximo do mês, pro rata: o mês precisa ter acabado (Cedro, Delta, Faro).

Fechar antes disso congelaria uma contagem que ainda não existe. O instante de conhecimento K do fechamento
precisa ser >= `abre_em`. O fim da janela (emissão) é informativo: fechar depois dele ainda é possível, mas o
movimento informado entre a emissão e o fechamento vira ajuste.
"""
from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel

from ..core.contratos import ContratoVersao


class ForaDaJanela(RuntimeError):
    pass


class Janela(BaseModel):
    contrato_id: str
    competencia: str
    abre_em: datetime
    regra: str
    fonte: str
    status: str


def _mes(comp: str, delta: int) -> tuple[int, int]:
    a, m = map(int, comp.split("-"))
    m += delta
    return a + (m - 1) // 12, (m - 1) % 12 + 1


def janela(c: ContratoVersao, competencia: str) -> Janela:
    if c.tipo_regra in ("foto_dia", "prepago_titulares"):
        dia = int(c.p("dia_apuracao"))
        a, m = _mes(competencia, -1 if c.tipo_regra == "prepago_titulares" else 0)
        prm = c.params["dia_apuracao"]
        quando = "do mês anterior " if c.tipo_regra == "prepago_titulares" else ""
        return Janela(contrato_id=c.contrato_id, competencia=competencia, abre_em=datetime(a, m, dia),
                      regra=f"a foto do dia {dia} {quando}precisa existir", fonte=prm.fonte, status=prm.status)
    a, m = _mes(competencia, 1)
    return Janela(contrato_id=c.contrato_id, competencia=competencia, abre_em=datetime(a, m, 1),
                  regra="a contagem é do mês inteiro: o mês precisa ter acabado",
                  fonte=f"tipo de regra {c.tipo_regra} ({c.emissao.fonte})", status="confirmado")


def conferir_janela(c: ContratoVersao, competencia: str, K: datetime) -> Janela:
    j = janela(c, competencia)
    if K < j.abre_em:
        raise ForaDaJanela(f"{c.contrato_id} {competencia} só pode fechar a partir de {j.abre_em:%d/%m/%Y}: {j.regra}")
    return j
