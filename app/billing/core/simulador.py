"""Simulador comercial (revisão do D3, ponto 1).

Responde "quanto este contrato cobraria com N vidas, em cada leitura possível da cláusula?" usando a mesma
função de preço do motor (`preco_faixas`). Nada aqui é cobrança: a quantidade é hipotética, os preços e as
alternativas vêm do contrato versionado. Não existe entrada de preço livre.

O caso que motivou o simulador é a Delta (cl. 7.1): a cláusula não diz se a faixa vale para todas as vidas
(`volume`) ou só para as que excedem cada limite (`progressiva`). Por volume há um degrau: 5.001 vidas custam
menos que 5.000. O simulador mostra onde fica cada degrau e até onde ele vai (a partir de quantas vidas o
total volta a passar o valor do limite).
"""
from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel

from .contratos import ContratoVersao
from .motor import preco_faixas

MAX_PONTOS = 400


class SemFaixa(ValueError):
    pass


class PontoSimulado(BaseModel):
    quantidade: int
    totais: dict[str, Decimal]          # alternativa -> total
    unitario: dict[str, Decimal | None]
    diferenca: Decimal                  # alternativa usada hoje - outra (só com duas alternativas)


class Degrau(BaseModel):
    limite: int                         # última quantidade da faixa
    total_no_limite: Decimal
    total_logo_depois: Decimal
    volta_a_passar_em: int | None       # primeira quantidade cujo total supera o do limite
    vidas_mais_baratas: int | None      # quantas quantidades acima do limite custam menos que o limite


class Simulacao(BaseModel):
    contrato_id: str
    cliente: str
    versao: int
    parametro: str
    valor_usado: str
    status: str
    fonte: str
    alternativas: list[str]
    faixas: list[dict]
    pontos: list[PontoSimulado]
    degraus: dict[str, list[Degrau]]
    aviso: str = "Simulação comercial: quantidade hipotética, nada aqui é cobrado."


def _faixas(c: ContratoVersao) -> tuple[list[dict], str]:
    if "faixas" not in c.params or "faixa" not in c.params:
        raise SemFaixa(f"{c.contrato_id} não tem tabela de faixas para simular")
    return c.p("faixas"), "faixa"


def _degraus(faixas: list[dict], modo: str) -> list[Degrau]:
    out = []
    for f in faixas:
        lim = f["ate"]
        if lim is None:
            continue
        no_lim = preco_faixas(lim, faixas, modo)[0]
        depois = preco_faixas(lim + 1, faixas, modo)[0]
        volta, mais_baratas = None, None
        if depois < no_lim:
            q = lim + 1
            while preco_faixas(q, faixas, modo)[0] <= no_lim:
                q += 1
            volta, mais_baratas = q, q - lim - 1
        out.append(Degrau(limite=lim, total_no_limite=no_lim, total_logo_depois=depois, volta_a_passar_em=volta,
                          vidas_mais_baratas=mais_baratas))
    return out


def simular(c: ContratoVersao, de: int, ate: int, passo: int = 1, extras: list[int] | None = None) -> Simulacao:
    faixas, nome = _faixas(c)
    if de < 0 or ate < de or passo < 1:
        raise ValueError("intervalo inválido: use 0 <= de <= ate e passo >= 1")
    qs = sorted(set(range(de, ate + 1, passo)) | {q for q in (extras or []) if q >= 0})
    if len(qs) > MAX_PONTOS:
        raise ValueError(f"no máximo {MAX_PONTOS} pontos por simulação: aumente o passo")
    prm = c.params[nome]
    alts = [str(a) for a in (prm.alternativas or [prm.valor])]
    usado = str(prm.valor)
    pontos = []
    for q in qs:
        tot, uni = {}, {}
        for a in alts:
            tot[a], uni[a], _ = preco_faixas(q, faixas, a)
        outras = [a for a in alts if a != usado]
        dif = tot[usado] - tot[outras[0]] if outras else Decimal("0.00")
        pontos.append(PontoSimulado(quantidade=q, totais=tot, unitario=uni, diferenca=dif))
    return Simulacao(contrato_id=c.contrato_id, cliente=c.cliente, versao=c.versao, parametro=nome, valor_usado=usado,
                     status=prm.status, fonte=prm.fonte, alternativas=alts, faixas=faixas, pontos=pontos,
                     degraus={a: _degraus(faixas, a) for a in alts})
