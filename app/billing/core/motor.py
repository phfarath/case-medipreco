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
from .memoria import Fundamento, Memoria, ParamUsado, Passo, Ref, Vinculo, parametros_usados


class Linha(BaseModel):
    cnpj_tomador: str
    item: str
    base_calculo: str
    quantidade: Decimal
    valor_unitario: Decimal | None
    valor: Decimal
    # --- D2: rastreabilidade (não entram no hash_resultado, que segue igual ao D1) ---
    id: str = ""                                   # id local no cálculo (L1, L2...); ref completa em Calculo.ref_linha
    clausulas: list[str] = []
    parametros: list[str] = []
    hipoteses: list[str] = []                      # nomes dos parâmetros em hipótese que afetam esta linha
    fundamentos: list[Fundamento] = []             # as vidas que somam `quantidade` (soma dos pesos)

    @computed_field
    @property
    def definitiva(self) -> bool:
        return not self.hipoteses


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
    # --- D2 ---
    passos: list[Passo] = []
    parametros: dict[str, ParamUsado] = {}
    detalhado: bool = True

    @computed_field
    @property
    def ref(self) -> str:
        """Referência estável do cálculo: muda se mudar entrada, resultado ou memória (revisão do PH, ponto 6).
        O hash_resultado sozinho não basta: o mesmo cálculo com e sem a lista de vidas, ou o mesmo valor por
        caminhos diferentes, teriam a mesma referência e um sobrescreveria o outro no rastreador."""
        return f"calculo:{self.identidade}"

    @property
    def identidade(self) -> str:
        return hashlib.sha256(f"{self.hash_resultado}|{self.hash_memoria}".encode()).hexdigest()[:32]

    def ref_linha(self, linha: "Linha | str") -> str:
        lid = linha if isinstance(linha, str) else linha.id
        return f"linha:{self.identidade}/{lid}"

    @computed_field
    @property
    def hash_memoria(self) -> str:
        """Hash da explicação inteira (passos, parâmetros e fundamentos). Dois cálculos com o mesmo
        hash_resultado e hash_memoria diferente chegaram ao mesmo valor por caminhos diferentes."""
        corpo = {
            "resultado": self.hash_resultado, "detalhado": self.detalhado,
            "passos": [p.model_dump(mode="json") for p in self.passos],
            "parametros": {k: v.model_dump(mode="json") for k, v in self.parametros.items()},
            "linhas": [{"id": l.id, "clausulas": l.clausulas, "parametros": l.parametros, "hipoteses": l.hipoteses,
                        "fundamentos": [[f.pessoa_id, str(f.peso), f.motivo,
                                         [[v.cnpj, str(v.inicio), str(v.fim), v.plano, v.evento_inicio, v.evento_fim]
                                          for v in f.vinculos]] for f in l.fundamentos]}
                       for l in self.linhas],
        }
        return hashlib.sha256(json.dumps(corpo, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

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


# ---------------- fundamentos ----------------
def _fund(pessoas, pid: str, vinculos: list[tuple[str, Any]], peso, motivo: str) -> Fundamento:
    vs = tuple(Vinculo.model_construct(cnpj=cn, inicio=iv.inicio, fim=iv.fim, plano=iv.plano,
                                       evento_inicio=iv.evento_inicio, evento_fim=iv.evento_fim)
               for cn, iv in vinculos)
    return Fundamento.model_construct(pessoa_id=pid, tipo_pessoa=pessoas[pid].tipo, peso=Decimal(peso),
                                      vinculos=vs, motivo=motivo)


# ---------------- regras ----------------
def _foto_dia(c, comp, V, pessoas, m: Memoria):
    d = dia_apuracao(comp, c.p("dia_apuracao"), c.p("corte"))
    pp = _por_pessoa(_ativos_no_dia(V, d))
    precos = {k: dec(v) for k, v in c.p("precos").items()}
    tom = c.tomadores[0].cnpj
    motivo = f"ativa em {d.isoformat()}"
    planos = list(precos) if "*" not in precos else ["*"]
    ids = [f"L{i + 1}" for i in range(len(planos))]
    m.add(f"{c.params['dia_apuracao'].fonte}: vidas ativas em {d.isoformat()} (pessoas distintas, {len(c.cnpjs)} CNPJ(s)) = {len(pp)}",
          m.cl("dia_apuracao", "corte"), m.pr("dia_apuracao", "corte", "saida"), tuple(ids), len(pp))
    if "*" in precos:
        q = len(pp)
        cobr = max(q, c.p("minimo_vidas"))
        if cobr > q:
            m.add(f"{c.params['minimo_vidas'].fonte}: {q} abaixo do mínimo; cobra {cobr} vidas",
                  m.cl("minimo_vidas"), m.pr("minimo_vidas"), ("L1",), cobr)
        v = r2(cobr * precos["*"])
        m.add(f"{c.params['precos'].fonte}: {cobr} × {brl(precos['*'])} = {brl(v)}",
              m.cl("precos"), m.pr("precos"), ("L1",), cobr, v)
        fund = [_fund(pessoas, p, [iv], 1, motivo) for p, iv in sorted(pp.items())] if m.detalhar else []
        return [Linha(id="L1", cnpj_tomador=tom, item="Mensalidade", base_calculo="vidas", quantidade=Decimal(cobr),
                      valor_unitario=precos["*"], valor=v, fundamentos=m.vidas(lambda: fund))]
    if c.p("minimo_vidas"):
        raise ValueError("mínimo de vidas com preço por plano não está definido em nenhum contrato")
    linhas = []
    extra = ("dependentes_seguem_titular",) if "dependentes_seguem_titular" in c.params else ()
    for lid, (plano, pr) in zip(ids, precos.items()):
        sel = sorted((p, ci) for p, ci in pp.items() if ci[1].plano == plano)
        q = len(sel)
        v = r2(q * pr)
        m.add(f"{c.params['precos'].fonte}: plano {plano}: {q} × {brl(pr)} = {brl(v)}",
              m.cl("precos", *extra), m.pr("precos", *extra), (lid,), q, v)
        linhas.append(Linha(id=lid, cnpj_tomador=tom, item=f"Mensalidade Plano {plano}", base_calculo="vidas",
                            quantidade=Decimal(q), valor_unitario=pr, valor=v,
                            fundamentos=m.vidas(lambda: [_fund(pessoas, p, [ci], 1, f"{motivo} no plano {plano}")
                                                         for p, ci in sel])))
    return linhas


def _titulares_ativos(c, V, pessoas, d):
    return sorted(p for p in _por_pessoa(_ativos_no_dia(V, d)) if pessoas[p].tipo == "titular")


def _prepago(c, comp, V, pessoas, m: Memoria):
    ref = mes_anterior(comp)
    d = dia_apuracao(ref, c.p("dia_apuracao"), c.p("corte"))
    pp = _por_pessoa(_ativos_no_dia(V, d))
    tit = sorted(p for p in pp if pessoas[p].tipo == "titular")
    q = len(tit)
    pr = dec(c.p("preco"))
    v = r2(q * pr)
    m.add(f"cl. 4.3: competência {comp} é cobrada antecipada com os titulares ativos em {d.isoformat()} = {q}",
          m.cl("4.3"), m.pr("dia_apuracao", "corte", "saida"), ("L1",), q)
    m.add(f"cl. 4.2: dependentes não entram; cl. 4.1: {q} × {brl(pr)} = {brl(v)}",
          m.cl("4.2", "4.1"), m.pr("base", "preco"), ("L1",), q, v)
    m.add("cl. 4.4: a compensação do mês de referência sai em compensacao_bravo(), não nesta linha", m.cl("4.4"),
          m.pr("criterio_efetivo"))
    fund = [_fund(pessoas, p, [pp[p]], 1, f"titular ativo em {d.isoformat()}") for p in tit] if m.detalhar else []
    return [Linha(id="L1", cnpj_tomador=c.tomadores[0].cnpj, item="Mensalidade antecipada", base_calculo="titulares",
                  quantidade=Decimal(q), valor_unitario=pr, valor=v, fundamentos=m.vidas(lambda: fund))]


def _presenca_faixa(c, comp, V, pessoas, m: Memoria):
    ini, fim = mes(comp)
    pp: dict[str, int] = defaultdict(int)
    vincs: dict[str, list] = defaultdict(list)
    for (p, cn), ints in V.items():
        dd = dias_ativos(ints, ini, fim)
        pp[p] += dd
        if dd:
            vincs[p] += [(cn, iv) for iv in ints if iv.inicio <= fim and (iv.fim is None or iv.fim >= ini)]
    minimo = c.p("presenca_minima_dias")
    sel = sorted(p for p, d in pp.items() if d >= minimo)
    q = len(sel)
    v, unit, txt = preco_faixas(q, c.p("faixas"), c.p("faixa"))
    m.add(f"cl. 7.2: vidas com ao menos {minimo} dia ativo entre {ini} e {fim} = {q}",
          m.cl("7.2"), m.pr("presenca_minima_dias", "saida"), ("L1",), q)
    m.add(f"cl. 7.1: {txt} = {brl(v)}", m.cl("7.1"), m.pr("faixas", "faixa"), ("L1",), q, v)
    fund = [_fund(pessoas, p, vincs[p], 1, f"{pp[p]} dia(s) ativo(s) em {ini:%m/%Y}") for p in sel] if m.detalhar else []
    return [Linha(id="L1", cnpj_tomador=c.tomadores[0].cnpj, item="Mensalidade", base_calculo="vidas",
                  quantidade=Decimal(q), valor_unitario=unit, valor=v, fundamentos=m.vidas(lambda: fund))]


def _pro_rata(c, comp, V, pessoas, m: Memoria):
    ini, fim = mes(comp)
    n = (fim - ini).days + 1 if c.p("divisor") == "dias_mes" else int(c.p("divisor"))
    pr = dec(c.p("preco"))
    por_chave = []
    for (p, cn), ints in sorted(V.items()):
        dd = min(dias_ativos(ints, ini, fim), n)
        if dd > 0:
            por_chave.append((p, cn, ints, dd))
    dias = [x[3] for x in por_chave]
    vd = sum(dias)
    if c.p("arredondamento") == "no_total":
        v = r2(pr * vd / n)
    else:
        v = sum((r2(pr * d / n) for d in dias), Decimal("0.00"))
    m.add(f"cl. 4.2: {len(dias)} vidas somam {vd} vidas-dia em {ini:%m/%Y}; divisor {n} ({c.p('divisor')})",
          m.cl("4.2"), m.pr("divisor", "saida"), ("L1",), vd)
    m.add(f"cl. 4.1: {brl(pr)} × {vd} / {n} = {brl(v)} (arredondamento {c.p('arredondamento')})",
          m.cl("4.1"), m.pr("preco", "arredondamento"), ("L1",), vd, v)
    fund = [_fund(pessoas, p, [(cn, iv) for iv in ints if iv.inicio <= fim and (iv.fim is None or iv.fim >= ini)],
                  dd, f"{dd} dia(s) ativo(s) em {ini:%m/%Y} no CNPJ {cn}") for p, cn, ints, dd in por_chave] if m.detalhar else []
    return [Linha(id="L1", cnpj_tomador=c.tomadores[0].cnpj, item="Mensalidade pró-rata", base_calculo="vidas-dia",
                  quantidade=Decimal(vd), valor_unitario=None, valor=v, fundamentos=m.vidas(lambda: fund))]


def _maximo_rateio(c, comp, V, pessoas, m: Memoria):
    ini, fim = mes(comp)
    pr = dec(c.p("preco"))
    dias = []
    d = ini
    while d <= fim:
        at = _ativos_no_dia(V, d)
        cont: dict[str, list] = defaultdict(list)
        if c.p("contagem") == "pessoas":
            for p, (cn, iv) in _por_pessoa(at, c.p("desempate_transferencia")).items():
                cont[cn].append((p, iv))
        else:
            for (p, cn), iv in at.items():
                cont[cn].append((p, iv))
        dias.append((d, dict(cont)))
        d += timedelta(days=1)
    tam = lambda x: sum(len(v) for v in x[1].values())
    dmax, cont = max(dias, key=tam)   # primeiro dia com o máximo
    tot = tam((dmax, cont))
    ids = {cn: f"L{i + 1}" for i, cn in enumerate(c.cnpjs)}
    pc = m.pr("contagem", "desempate_transferencia", "saida")
    if c.p("rateio") == "maximo_por_empresa":
        linhas = []
        for cn in c.cnpjs:
            dia_cn, q = max(((x[0], len(x[1].get(cn, []))) for x in dias), key=lambda t: t[1])
            sel = sorted(next(x[1] for x in dias if x[0] == dia_cn).get(cn, []))
            linhas.append(Linha(id=ids[cn], cnpj_tomador=cn, item="Mensalidade", base_calculo="vidas",
                                quantidade=Decimal(q), valor_unitario=pr, valor=r2(q * pr),
                                fundamentos=m.vidas(lambda: [_fund(pessoas, p, [(cn, iv)], 1,
                                                                   f"ativa em {dia_cn} (máximo do CNPJ)") for p, iv in sel])))
        m.add(f"cl. 6.2: máximo do grupo = {tot} em {dmax}; rateio 'máximo de cada empresa' "
              f"soma {sum(l.quantidade for l in linhas)} vidas (pode passar do máximo do grupo)",
              m.cl("6.2", "rateio"), pc + m.pr("rateio", "preco"), tuple(ids.values()), tot)
        return linhas
    grupo = r2(tot * pr)
    partes = ratear(grupo, {cn: len(cont.get(cn, [])) for cn in c.cnpjs})
    m.add(f"cl. 6.2: máximo de vidas no mês = {tot} em {dmax.isoformat()} ({c.p('contagem')}); grupo = {brl(grupo)}",
          m.cl("6.2", "contagem"), pc + m.pr("preco"), tuple(ids.values()), tot, grupo)
    m.add("cl. 6.3: rateio pelas vidas de cada empresa naquele dia: "
          + ", ".join(f"{cn} {len(cont.get(cn, []))} → {brl(partes[cn])}" for cn in c.cnpjs),
          m.cl("6.3", "rateio"), m.pr("rateio"), tuple(ids.values()))
    return [Linha(id=ids[cn], cnpj_tomador=cn, item="Mensalidade", base_calculo="vidas",
                  quantidade=Decimal(len(cont.get(cn, []))), valor_unitario=pr, valor=partes[cn],
                  fundamentos=m.vidas(lambda: [_fund(pessoas, p, [(cn, iv)], 1,
                                                     f"ativa em {dmax.isoformat()} (dia do máximo do grupo)")
                                               for p, iv in sorted(cont.get(cn, []))]))
            for cn in c.cnpjs]


_REGRAS = {"foto_dia": _foto_dia, "prepago_titulares": _prepago, "presenca_mes_faixa": _presenca_faixa,
           "pro_rata": _pro_rata, "maximo_mes_rateio": _maximo_rateio}


def calcular(contrato: ContratoVersao, competencia: str, conhecimento_ate: datetime, base: BaseVidas,
             hipoteses: dict[str, Any] | None = None, detalhar: bool = True) -> Calculo:
    """`detalhar=False` pula a lista de vidas por linha (para grades de hipóteses). Valores e hashes de
    resultado são os mesmos; só um cálculo detalhado pode ser congelado num fechamento."""
    c = contrato.com_hipoteses(hipoteses)
    V = base.vigencias(conhecimento_ate, c.cnpjs, saida_inclusiva=(c.p("saida") == "inclusiva"))
    anul = sorted(l for l in base.lotes_anulados(conhecimento_ate)
                  if any(e.cnpj in c.cnpjs for e in base.eventos_do_lote(l)[:1]))
    m = Memoria(c, detalhar)
    m.add(f"Contrato {c.contrato_id} v{c.versao}, competência {competencia}, "
          f"conhecimento até {conhecimento_ate:%Y-%m-%d %H:%M}")
    if anul:
        m.add("Lotes anulados conhecidos nesse instante (fora do cálculo): " + ", ".join(anul))
    if c.tipo_regra not in _REGRAS:                    # pragma: no cover (Literal já barra)
        raise ValueError(c.tipo_regra)
    linhas = _REGRAS[c.tipo_regra](c, competencia, V, base.pessoas, m)
    hip = c.hipoteses()
    if hip:
        m.add("Hipóteses pendentes usadas: " + ", ".join(f"{k}={v}" for k, v in hip.items()),
              parametros=m.pr(*hip))
    params = parametros_usados(c)
    # cada linha herda as cláusulas e os parâmetros dos passos que a explicam
    por_ref = {v.ref: v for v in params.values()}
    for l in linhas:
        ps = [p for p in m.passos if l.id in p.linhas]
        l.clausulas = list(dict.fromkeys(x for p in ps for x in p.clausulas))
        l.parametros = list(dict.fromkeys(x for p in ps for x in p.parametros))
        l.hipoteses = [por_ref[x].nome for x in l.parametros if por_ref[x].status == "hipotese"]
    return Calculo(contrato_id=c.contrato_id, versao=c.versao, cliente=c.cliente, competencia=competencia,
                   conhecimento_ate=conhecimento_ate, linhas=linhas, memoria=[p.texto for p in m.passos],
                   hipoteses_usadas=hip, lotes_anulados=anul,
                   hash_conhecimento=base.hash_conhecimento(conhecimento_ate, c.cnpjs),
                   passos=m.passos, parametros=params, detalhado=detalhar)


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
