"""Bravo, cl. 4.3 e 4.4 (DA-14): três quantidades separadas para não compensar o mesmo erro duas vezes.

- devido:  titulares ativos no dia 26 de M-1, com o que se sabia na emissão (cl. 4.3)
- cobrado: o que a nota antecipada de fato cobrou
- efetivo: titulares 'efetivamente ativos no mês de referência' (cl. 4.4; critério em hipótese)

compensação 4.4 = (efetivo - devido) × preço        → o que o contrato manda compensar
correção de erro = (devido - cobrado) × preço        → erro de execução da nota antecipada (não é 4.4)
total a lançar   = (efetivo - cobrado) × preço       → as duas parcelas somadas, sem dupla contagem
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, computed_field

from ..base.base_vidas import BaseVidas, dias_ativos
from .contratos import ContratoVersao, dec
from .dinheiro import brl, r2
from .motor import _por_pessoa, _ativos_no_dia, dia_apuracao, mes, mes_anterior


class CompensacaoBravo(BaseModel):
    competencia: str
    criterio_efetivo: str
    devido: int
    cobrado: int
    efetivo: Decimal
    preco: Decimal
    memoria: list[str]
    selo: str = ""                                 # D3: prova de que saiu do Core (ver core/selo.py)

    @computed_field
    @property
    def compensacao_44(self) -> Decimal:
        return r2((self.efetivo - self.devido) * self.preco)

    @computed_field
    @property
    def correcao_erro(self) -> Decimal:
        return r2((self.devido - self.cobrado) * self.preco)

    @computed_field
    @property
    def total(self) -> Decimal:
        return self.compensacao_44 + self.correcao_erro


def _efetivo(c, comp, V, pessoas, criterio) -> Decimal:
    ini, fim = mes(comp)
    if criterio == "dia26":
        d = dia_apuracao(comp, c.p("dia_apuracao"), c.p("corte"))
        return Decimal(sum(1 for p in _por_pessoa(_ativos_no_dia(V, d)) if pessoas[p].tipo == "titular"))
    dias: dict[str, int] = {}
    for (p, _), ints in V.items():
        if pessoas[p].tipo == "titular":
            dias[p] = dias.get(p, 0) + dias_ativos(ints, ini, fim)
    if criterio == "algum_dia":
        return Decimal(sum(1 for d in dias.values() if d > 0))
    n = (fim - ini).days + 1
    return sum((Decimal(d) / Decimal(n) for d in dias.values()), Decimal(0))


def compensacao_bravo(contrato: ContratoVersao, competencia: str, base: BaseVidas, cobrado: int,
                      emissao_em: datetime, efetivo_em: datetime,
                      hipoteses: dict | None = None) -> CompensacaoBravo:
    c = contrato.com_hipoteses(hipoteses)
    if c.tipo_regra != "prepago_titulares":
        raise ValueError("compensação 4.4 só existe no contrato pré-pago")
    _, fim = mes(competencia)
    if efetivo_em.date() <= fim:
        raise ValueError(f"mês {competencia} ainda não terminou em {efetivo_em:%Y-%m-%d}: efetivo não apurável")
    incl = c.p("saida") == "inclusiva"
    d_dev = dia_apuracao(mes_anterior(competencia), c.p("dia_apuracao"), c.p("corte"))
    V_em = base.vigencias(emissao_em, c.cnpjs, incl)
    devido = sum(1 for p in _por_pessoa(_ativos_no_dia(V_em, d_dev)) if base.pessoas[p].tipo == "titular")
    V_ef = base.vigencias(efetivo_em, c.cnpjs, incl)
    crit = c.p("criterio_efetivo")
    efetivo = _efetivo(c, competencia, V_ef, base.pessoas, crit)
    pr = dec(c.p("preco"))
    memo = [
        f"cl. 4.3: devido = titulares ativos em {d_dev} sabidos até {emissao_em:%Y-%m-%d %H:%M} = {devido}",
        f"nota antecipada cobrou {cobrado}",
        f"cl. 4.4: efetivo ({crit}, hipótese) sabido até {efetivo_em:%Y-%m-%d %H:%M} = {efetivo}",
    ]
    out = CompensacaoBravo(competencia=competencia, criterio_efetivo=crit, devido=devido, cobrado=cobrado,
                           efetivo=efetivo, preco=pr, memoria=memo)
    out.memoria.append(f"compensação 4.4 {brl(out.compensacao_44)} + correção de erro {brl(out.correcao_erro)} "
                       f"= {brl(out.total)}")
    from .selo import selar
    return selar(out)
