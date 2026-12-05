"""Motor determinístico (camada 1). Uma função pura:

    calcular(contrato, competencia, conhecimento_ate, base, hipoteses=None) -> Calculo

Mesmas entradas, mesmo resultado e mesmo hash. A IA não entra aqui (tese 1).
"""
from __future__ import annotations

import calendar
import hashlib
import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, computed_field

from ..base.base_vidas import BaseVidas, ativo_em, dias_ativos
from .contratos import ContratoVersao, dec
from .dinheiro import brl, r2, ratear


class Linha(BaseModel):
    cnpj_tomador: str
    item: str
    base_calculo: str
    quantidade: Decimal
    valor_unitario: Decimal | None
    valor: Decimal


class Calculo(BaseModel):
    contrato_id: str
    versao: int
    cliente: str
    competencia: str
    conhecimento_ate: datetime
    linhas: list[Linha]
    memoria: list[str]
    hipoteses_usadas: dict[str, Any]
    lotes_anulados: list[str]
    hash_conhecimento: str

    @computed_field
    @property
    def total(self) -> Decimal:
        return sum((l.valor for l in self.linhas), Decimal("0.00"))

    @computed_field
    @property
    def definitivo(self) -> bool:
        """Só é definitivo quando nenhum parâmetro usado está em hipótese."""
        return not self.hipoteses_usadas

    @computed_field
    @property
    def hash_resultado(self) -> str:
        corpo = {
            "contrato": [self.contrato_id, self.versao], "competencia": self.competencia,
            "K": self.conhecimento_ate.isoformat(), "hipoteses": self.hipoteses_usadas,
            "conhecimento": self.hash_conhecimento,
            "linhas": [[l.cnpj_tomador, l.item, l.base_calculo, str(l.quantidade),
                        None if l.valor_unitario is None else str(l.valor_unitario), str(l.valor)] for l in self.linhas],
        }
        return hashlib.sha256(json.dumps(corpo, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    def linha(self, cnpj_tomador: str | None = None, item: str | None = None) -> Linha:
        ls = [l for l in self.linhas if (cnpj_tomador is None or l.cnpj_tomador == cnpj_tomador)
              and (item is None or l.item == item)]
        if len(ls) != 1:
            raise LookupError(f"{len(ls)} linhas para {cnpj_tomador}/{item}")
        return ls[0]


# ---------------- datas ----------------
def mes(competencia: str) -> tuple[date, date]:
    y, m = map(int, competencia.split("-"))
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def mes_anterior(competencia: str) -> str:
    y, m = map(int, competencia.split("-"))
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def dia_apuracao(competencia: str, dia: int, corte: str) -> date:
    y, m = map(int, competencia.split("-"))
    d = date(y, m, dia)
    if corte == "util_anterior":           # FATO: só fins de semana; feriados ficam para quando houver calendário
        while d.weekday() >= 5:
            d -= timedelta(days=1)
    return d


def _ativos_no_dia(V, dia: date) -> dict[tuple[str, str], Any]:
    out = {}
    for k, ints in V.items():
        iv = ativo_em(ints, dia)
        if iv is not None:
            out[k] = iv
    return out


def _por_pessoa(ativos: dict, desempate: str = "ordem_cnpj") -> dict[str, tuple[str, Any]]:
    """Uma vida por pessoa. Se a pessoa está ativa em dois CNPJs no mesmo dia (dia da transferência),
    'destino' fica com o vínculo que começou por último; 'ordem_cnpj' fica com o maior CNPJ (regra do v2)."""
    escolha: dict[str, tuple[str, Any]] = {}
    for (p, cn), iv in sorted(ativos.items()):
        atual = escolha.get(p)
        if atual is None:
            escolha[p] = (cn, iv)
        elif desempate == "destino":
            if (iv.inicio, cn) > (atual[1].inicio, atual[0]):
                escolha[p] = (cn, iv)
        else:
            escolha[p] = (cn, iv)          # ordem crescente: o último (maior CNPJ) fica
    return escolha


# ---------------- preços ----------------
def preco_faixas(q: int, faixas: list[dict], modo: str) -> tuple[Decimal, Decimal | None, str]:
    tab = [(f["ate"], dec(f["preco"])) for f in faixas]
    if modo == "volume":
        p = next(pr for lim, pr in tab if lim is None or q <= lim)
        return r2(q * p), p, f"{q} vidas na faixa de {brl(p)} (todas as vidas no preço da faixa)"
    tot, ant, partes = Decimal(0), 0, []
    for lim, pr in tab:
        n = max(0, min(q, lim if lim is not None else q) - ant)
        if n:
            tot += n * pr
            partes.append(f"{n} × {brl(pr)}")
        ant = lim if lim is not None else ant
    return r2(tot), None, "progressiva: " + " + ".join(partes)


# ---------------- regras ----------------
def _foto_dia(c, comp, V, memo):
    d = dia_apuracao(comp, c.p("dia_apuracao"), c.p("corte"))
    pp = _por_pessoa(_ativos_no_dia(V, d))
    precos = {k: dec(v) for k, v in c.p("precos").items()}
    tom = c.tomadores[0].cnpj
    memo.append(f"{c.params['dia_apuracao'].fonte}: vidas ativas em {d.isoformat()} (pessoas distintas, {len(c.cnpjs)} CNPJ(s)) = {len(pp)}")
    if "*" in precos:
        q = len(pp)
        cobr = max(q, c.p("minimo_vidas"))
        if cobr > q:
            memo.append(f"{c.params['minimo_vidas'].fonte}: {q} abaixo do mínimo; cobra {cobr} vidas")
        v = r2(cobr * precos["*"])
        memo.append(f"{c.params['precos'].fonte}: {cobr} × {brl(precos['*'])} = {brl(v)}")
        return [Linha(cnpj_tomador=tom, item="Mensalidade", base_calculo="vidas", quantidade=Decimal(cobr),
                      valor_unitario=precos["*"], valor=v)]
    if c.p("minimo_vidas"):
        raise ValueError("mínimo de vidas com preço por plano não está definido em nenhum contrato")
    linhas = []
    for plano, pr in precos.items():
        q = sum(1 for _, iv in pp.values() if iv.plano == plano)
        v = r2(q * pr)
        memo.append(f"{c.params['precos'].fonte}: plano {plano}: {q} × {brl(pr)} = {brl(v)}")
        linhas.append(Linha(cnpj_tomador=tom, item=f"Mensalidade Plano {plano}", base_calculo="vidas",
                            quantidade=Decimal(q), valor_unitario=pr, valor=v))
    return linhas


def _titulares_ativos(c, V, pessoas, d):
    return sorted(p for p in _por_pessoa(_ativos_no_dia(V, d)) if pessoas[p].tipo == "titular")


def _prepago(c, comp, V, pessoas, memo):
    ref = mes_anterior(comp)
    d = dia_apuracao(ref, c.p("dia_apuracao"), c.p("corte"))
    q = len(_titulares_ativos(c, V, pessoas, d))
    pr = dec(c.p("preco"))
    v = r2(q * pr)
    memo.append(f"cl. 4.3: competência {comp} é cobrada antecipada com os titulares ativos em {d.isoformat()} = {q}")
    memo.append(f"cl. 4.2: dependentes não entram; cl. 4.1: {q} × {brl(pr)} = {brl(v)}")
    memo.append("cl. 4.4: a compensação do mês de referência sai em compensacao_bravo(), não nesta linha")
    return [Linha(cnpj_tomador=c.tomadores[0].cnpj, item="Mensalidade antecipada", base_calculo="titulares",
                  quantidade=Decimal(q), valor_unitario=pr, valor=v)]


def _presenca_faixa(c, comp, V, memo):
    ini, fim = mes(comp)
    pp = defaultdict(int)
    for (p, _), ints in V.items():
        pp[p] += dias_ativos(ints, ini, fim)
    q = sum(1 for d in pp.values() if d >= c.p("presenca_minima_dias"))
    v, unit, txt = preco_faixas(q, c.p("faixas"), c.p("faixa"))
    memo.append(f"cl. 7.2: vidas com ao menos {c.p('presenca_minima_dias')} dia ativo entre {ini} e {fim} = {q}")
    memo.append(f"cl. 7.1: {txt} = {brl(v)}")
    return [Linha(cnpj_tomador=c.tomadores[0].cnpj, item="Mensalidade", base_calculo="vidas",
                  quantidade=Decimal(q), valor_unitario=unit, valor=v)]


def _pro_rata(c, comp, V, memo):
    ini, fim = mes(comp)
    n = (fim - ini).days + 1 if c.p("divisor") == "dias_mes" else int(c.p("divisor"))
    pr = dec(c.p("preco"))
    dias = [min(dias_ativos(ints, ini, fim), n) for ints in V.values()]
    dias = [d for d in dias if d > 0]
    vd = sum(dias)
    if c.p("arredondamento") == "no_total":
        v = r2(pr * vd / n)
    else:
        v = sum((r2(pr * d / n) for d in dias), Decimal("0.00"))
    memo.append(f"cl. 4.2: {len(dias)} vidas somam {vd} vidas-dia em {ini:%m/%Y}; divisor {n} ({c.p('divisor')})")
    memo.append(f"cl. 4.1: {brl(pr)} × {vd} / {n} = {brl(v)} (arredondamento {c.p('arredondamento')})")
    return [Linha(cnpj_tomador=c.tomadores[0].cnpj, item="Mensalidade pró-rata", base_calculo="vidas-dia",
                  quantidade=Decimal(vd), valor_unitario=None, valor=v)]


def _maximo_rateio(c, comp, V, memo):
    ini, fim = mes(comp)
    pr = dec(c.p("preco"))
    dias = []
    d = ini
    while d <= fim:
        at = _ativos_no_dia(V, d)
        cont = defaultdict(int)
        if c.p("contagem") == "pessoas":
            for cn, _ in _por_pessoa(at, c.p("desempate_transferencia")).values():
                cont[cn] += 1
        else:
            for (_, cn) in at:
                cont[cn] += 1
        dias.append((d, dict(cont)))
        d += timedelta(days=1)
    dmax, cont = max(dias, key=lambda x: sum(x[1].values()))   # primeiro dia com o máximo
    tot = sum(cont.values())
    if c.p("rateio") == "maximo_por_empresa":
        linhas = []
        for cn in c.cnpjs:
            q = max(x[1].get(cn, 0) for x in dias)
            linhas.append(Linha(cnpj_tomador=cn, item="Mensalidade", base_calculo="vidas", quantidade=Decimal(q),
                                valor_unitario=pr, valor=r2(q * pr)))
        memo.append(f"cl. 6.2: máximo do grupo = {tot} em {dmax}; rateio 'máximo de cada empresa' "
                    f"soma {sum(l.quantidade for l in linhas)} vidas (pode passar do máximo do grupo)")
        return linhas
    grupo = r2(tot * pr)
    partes = ratear(grupo, {cn: cont.get(cn, 0) for cn in c.cnpjs})
    memo.append(f"cl. 6.2: máximo de vidas no mês = {tot} em {dmax.isoformat()} ({c.p('contagem')}); grupo = {brl(grupo)}")
    memo.append("cl. 6.3: rateio pelas vidas de cada empresa naquele dia: "
                + ", ".join(f"{cn} {cont.get(cn, 0)} → {brl(partes[cn])}" for cn in c.cnpjs))
    return [Linha(cnpj_tomador=cn, item="Mensalidade", base_calculo="vidas", quantidade=Decimal(cont.get(cn, 0)),
                  valor_unitario=pr, valor=partes[cn]) for cn in c.cnpjs]


def calcular(contrato: ContratoVersao, competencia: str, conhecimento_ate: datetime, base: BaseVidas,
             hipoteses: dict[str, Any] | None = None) -> Calculo:
    c = contrato.com_hipoteses(hipoteses)
    V = base.vigencias(conhecimento_ate, c.cnpjs, saida_inclusiva=(c.p("saida") == "inclusiva"))
    anul = sorted(l for l in base.lotes_anulados(conhecimento_ate)
                  if any(e.cnpj in c.cnpjs for e in base.eventos_do_lote(l)[:1]))
    memo = [f"Contrato {c.contrato_id} v{c.versao}, competência {competencia}, "
            f"conhecimento até {conhecimento_ate:%Y-%m-%d %H:%M}"]
    if anul:
        memo.append("Lotes anulados conhecidos nesse instante (fora do cálculo): " + ", ".join(anul))
    t = c.tipo_regra
    if t == "foto_dia":
        linhas = _foto_dia(c, competencia, V, memo)
    elif t == "prepago_titulares":
        linhas = _prepago(c, competencia, V, base.pessoas, memo)
    elif t == "presenca_mes_faixa":
        linhas = _presenca_faixa(c, competencia, V, memo)
    elif t == "pro_rata":
        linhas = _pro_rata(c, competencia, V, memo)
    elif t == "maximo_mes_rateio":
        linhas = _maximo_rateio(c, competencia, V, memo)
    else:                                   # pragma: no cover (Literal já barra)
        raise ValueError(t)
    hip = c.hipoteses()
    if hip:
        memo.append("Hipóteses pendentes usadas: " + ", ".join(f"{k}={v}" for k, v in hip.items()))
    return Calculo(contrato_id=c.contrato_id, versao=c.versao, cliente=c.cliente, competencia=competencia,
                   conhecimento_ate=conhecimento_ate, linhas=linhas, memoria=memo, hipoteses_usadas=hip,
                   lotes_anulados=anul, hash_conhecimento=base.hash_conhecimento(conhecimento_ate, c.cnpjs))


def diferenca(antes: Calculo, depois: Calculo) -> dict[str, Any]:
    """Ajuste entre dois cálculos da mesma competência (ex.: emissão vs hoje). Positivo = cobrar a mais."""
    if (antes.contrato_id, antes.competencia) != (depois.contrato_id, depois.competencia):
        raise ValueError("só compara cálculos do mesmo contrato e competência")
    chaves = {(l.cnpj_tomador, l.item) for l in antes.linhas} | {(l.cnpj_tomador, l.item) for l in depois.linhas}
    va = {(l.cnpj_tomador, l.item): l for l in antes.linhas}
    vb = {(l.cnpj_tomador, l.item): l for l in depois.linhas}
    z = Decimal("0")
    por_linha = {f"{cn}|{it}": {"quantidade": (vb[(cn, it)].quantidade if (cn, it) in vb else z)
                                - (va[(cn, it)].quantidade if (cn, it) in va else z),
                                "valor": (vb[(cn, it)].valor if (cn, it) in vb else z)
                                - (va[(cn, it)].valor if (cn, it) in va else z)} for cn, it in sorted(chaves)}
    return {"total": depois.total - antes.total, "linhas": por_linha,
            "de": antes.conhecimento_ate, "para": depois.conhecimento_ate}
