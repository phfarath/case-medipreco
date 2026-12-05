"""Conciliação por componentes temporais (refinamento v2, seção 1.1 e 1.4).

Cada linha de nota emitida vira cinco valores e quatro componentes:

    C        cobrado
    P        processo de hoje reproduzido (foto em contagem_em, sem anulação explícita)
    R_corte  regra do contrato com o conhecimento de contagem_em
    R_emis   regra do contrato com o conhecimento da emissão (data_emissao 00:00)
    R_hoje   regra do contrato com o conhecimento da extração (13/11)

    E_exec   = P − C          erro de execução: o processo não fez o que ele mesmo diz fazer → corrigir
    D_metodo = R_corte − P    o processo usa uma regra diferente da cláusula → decisão de produto/contrato
    D_janela = R_emis − R_corte  informação que chegou entre o corte e a emissão → escolha de processo
    D_retro  = R_hoje − R_emis   informação indisponível na emissão → ajuste posterior, nunca "erro"

Sinal positivo = cobrado a menos (a cobrar). Um componente é objetivo quando dá o mesmo valor em toda a
grade de hipóteses que afetam a linha (a própria memória de cálculo diz quais são: `Linha.hipoteses`).

Bruto e líquido andam juntos: o líquido de um grupo pode esconder duas notas erradas em sentidos opostos
(Cedro out/26: +1.024 numa nota e −920 na outra).
"""
from __future__ import annotations

import itertools
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any, Iterable, Literal

from pydantic import BaseModel, computed_field

from ..base.base_vidas import BaseVidas
from ..base.repositorio import EXTRACAO
from ..core.contratos import ContratoVersao
from ..core.memoria import Ref
from ..core.motor import Calculo, calcular
from ..core.processo_atual import reproduzir_nota
from ..core.selo import selar

NomeComp = Literal["E_exec", "D_metodo", "D_janela", "D_retro"]
COMPONENTES: tuple[NomeComp, ...] = ("E_exec", "D_metodo", "D_janela", "D_retro")
QUEM_RESOLVE = {
    "E_exec": "erro de execução: corrigir",
    "D_metodo": "diferença de método: decisão de produto ou contrato",
    "D_janela": "janela entre a contagem e a emissão: escolha de processo",
    "D_retro": "retroativo: ajuste posterior, não é erro",
}
Z = Decimal("0.00")


class LinhaNota(BaseModel):
    """Uma linha de cobrança comparável com uma linha do motor."""
    chave: str                  # Base/Plus (Aurora), CNPJ (Cedro) ou 'nota'
    cliente: str
    competencia: str
    nota_id: str
    cnpj_tomador: str
    item_motor: str
    contagem_em: datetime
    emissao_em: datetime
    cobrado: Decimal
    itens_nota: list[dict]

    @property
    def chave_ref(self) -> str:
        return self.chave.replace("/", "-")

    @property
    def ref(self) -> str:
        return Ref.nota(self.nota_id) + ("" if self.chave == "nota" else f"#{self.chave_ref}")


def _item_motor(cliente: str, tipo_regra: str, nota: dict) -> str:
    if "Plano Base" in nota["item"]:
        return "Mensalidade Plano Base"
    if "Plano Plus" in nota["item"]:
        return "Mensalidade Plano Plus"
    return {"prepago_titulares": "Mensalidade antecipada", "pro_rata": "Mensalidade pró-rata"}.get(tipo_regra,
                                                                                                   "Mensalidade")


def linhas_de_nota(notas: Iterable[dict], contratos: dict[str, ContratoVersao]) -> list[LinhaNota]:
    agrup: dict[tuple, list[dict]] = defaultdict(list)
    for n in notas:
        c = contratos[n["cliente"]]
        if c.tipo_regra == "foto_dia" and ("Plano" in n["item"]):
            chave = "Base" if "Base" in n["item"] else "Plus"
        elif c.faturamento == "nota_por_cnpj":
            chave = n["cnpj_tomador"]
        else:
            chave = "nota"
        agrup[(n["cliente"], n["competencia"], chave)].append(n)
    out = []
    for (cli, comp, chave), ns in sorted(agrup.items()):
        c = contratos[cli]
        n0 = ns[0]
        out.append(LinhaNota(
            chave=chave, cliente=cli, competencia=comp, nota_id=n0["nota_id"], cnpj_tomador=n0["cnpj_tomador"],
            item_motor=_item_motor(cli, c.tipo_regra, n0), contagem_em=datetime.fromisoformat(n0["contagem_em"]),
            emissao_em=datetime.fromisoformat(n0["data_emissao"] + " 00:00:00"),
            cobrado=sum((Decimal(str(n["valor_item"])) for n in ns), Z), itens_nota=ns))
    return out


class Componente(BaseModel):
    nome: NomeComp
    valor: Decimal
    faixa: tuple[Decimal, Decimal]
    hipoteses_que_mexem: list[str]
    de: str                    # ref do lado de partida (nota, processo ou linha de cálculo)
    para: str                  # ref do lado de chegada

    @computed_field
    @property
    def objetivo(self) -> bool:
        return self.faixa[0] == self.faixa[1]

    @computed_field
    @property
    def quem_resolve(self) -> str:
        return QUEM_RESOLVE[self.nome]


class LinhaConciliada(BaseModel):
    nota: LinhaNota
    hipoteses: dict[str, Any]
    C: Decimal
    P: Decimal
    R_corte: Decimal
    R_emis: Decimal
    R_hoje: Decimal
    componentes: dict[str, Componente]
    calculos: dict[str, str]          # K → ref da linha do motor (corte, emissao, hoje)
    faixa_R_emis: tuple[Decimal, Decimal]
    faixa_R_hoje: tuple[Decimal, Decimal]
    selo: str = ""                    # D3: prova de que saiu do Core (ver core/selo.py)

    @property
    def ref(self) -> str:
        return f"componente:{self.nota.nota_id}/{self.nota.chave_ref}"

    def ref_componente(self, nome: str) -> str:
        return f"{self.ref}/{nome}"

    @computed_field
    @property
    def total_emissao(self) -> Decimal:
        return self.R_emis - self.C

    @computed_field
    @property
    def total_hoje(self) -> Decimal:
        return self.R_hoje - self.C


class Agregado(BaseModel):
    liquido: Decimal
    a_cobrar: Decimal
    a_devolver: Decimal
    bruto: Decimal
    linhas_afetadas: int
    linhas: int

    @classmethod
    def de(cls, vals: list[Decimal]) -> "Agregado":
        return cls(liquido=sum(vals, Z), a_cobrar=sum((v for v in vals if v > 0), Z),
                   a_devolver=sum((v for v in vals if v < 0), Z), bruto=sum((abs(v) for v in vals), Z),
                   linhas_afetadas=sum(1 for v in vals if v != 0), linhas=len(vals))


class Conciliacao(BaseModel):
    hipoteses_padrao: dict[str, dict[str, Any]]
    linhas: list[LinhaConciliada]

    def _vals(self, nome: str, filtro=lambda l: True) -> list[Decimal]:
        get = {"total_emissao": lambda l: l.total_emissao, "total_hoje": lambda l: l.total_hoje}.get(
            nome, lambda l: l.componentes[nome].valor)
        return [get(l) for l in self.linhas if filtro(l)]

    def agregado(self, nome: str, cliente: str | None = None) -> Agregado:
        return Agregado.de(self._vals(nome, lambda l: cliente is None or l.nota.cliente == cliente))

    @property
    def totais(self) -> dict[str, Decimal]:
        return {"cobrado": sum((l.C for l in self.linhas), Z), "R_emis": sum((l.R_emis for l in self.linhas), Z),
                "R_hoje": sum((l.R_hoje for l in self.linhas), Z)}

    def objetivos(self) -> list[tuple[LinhaConciliada, Componente]]:
        return [(l, c) for l in self.linhas for c in l.componentes.values() if c.objetivo and c.valor != 0]

    def resumo(self) -> dict:
        return {
            "componentes": {n: self.agregado(n).model_dump(mode="json") for n in COMPONENTES},
            "total_emissao": self.agregado("total_emissao").model_dump(mode="json"),
            "total_hoje": self.agregado("total_hoje").model_dump(mode="json"),
            "totais": {k: str(v) for k, v in self.totais.items()},
            "por_cliente": {cli: {"emissao": self.agregado("total_emissao", cli).model_dump(mode="json"),
                                  "retro": self.agregado("D_retro", cli).model_dump(mode="json")}
                            for cli in sorted({l.nota.cliente for l in self.linhas})},
            "objetivos": [{"ref": l.ref_componente(c.nome), "valor": str(c.valor)} for l, c in self.objetivos()],
        }


class _Cache:
    def __init__(self, base: BaseVidas):
        self.base = base
        self.calc: dict[tuple, Calculo] = {}
        self.proc: dict[str, Decimal] = {}

    def R(self, c: ContratoVersao, comp: str, K: datetime, h: dict, detalhar: bool) -> Calculo:
        k = (c.contrato_id, comp, K, tuple(sorted(h.items())), detalhar)
        if k not in self.calc:
            self.calc[k] = calcular(c, comp, K, self.base, h, detalhar=detalhar)
        return self.calc[k]


def _combos(c: ContratoVersao, nomes: list[str]) -> list[dict]:
    alts = [c.params[n].alternativas for n in nomes]
    return [dict(zip(nomes, vs)) for vs in itertools.product(*alts)] or [{}]


def conciliar(notas: Iterable[dict], contratos: dict[str, ContratoVersao], base: BaseVidas,
              hipoteses: dict[str, dict[str, Any]] | None = None, grade: bool = True,
              extracao: datetime = EXTRACAO, registrar=None) -> Conciliacao:
    """Concilia todas as linhas de nota. `hipoteses` troca o padrão por cliente; `grade=False` pula as faixas.
    `registrar(calculo)` (ex.: Rastreador.registrar) recebe os cálculos detalhados do cenário escolhido."""
    hipoteses = hipoteses or {}
    cache = _Cache(base)
    linhas = []
    for ln in linhas_de_nota(notas, contratos):
        c = contratos[ln.cliente]
        h0 = hipoteses.get(ln.cliente, {})
        Ks = {"corte": ln.contagem_em, "emissao": ln.emissao_em, "hoje": extracao}
        calc0 = {k: cache.R(c, ln.competencia, K, h0, True) for k, K in Ks.items()}
        lin0 = {k: calc0[k].linha(ln.cnpj_tomador, ln.item_motor) for k in Ks}
        if registrar:
            for x in calc0.values():
                registrar(x)
        P = sum((reproduzir_nota(n, c, base)["reproduzido"] for n in ln.itens_nota), Z)
        val0 = {"P": P, "R_corte": lin0["corte"].valor, "R_emis": lin0["emissao"].valor, "R_hoje": lin0["hoje"].valor}
        comp0 = _componentes(ln.cobrado, val0)
        # grade: só as hipóteses que a memória diz afetar esta linha (em qualquer um dos três instantes)
        afetam = sorted({n for l in lin0.values() for n in l.hipoteses})
        por_h: list[dict[str, Decimal]] = []
        if grade:
            for h in _combos(c, afetam):
                hh = {**h0, **h}
                vs = {"P": P, **{nome: cache.R(c, ln.competencia, Ks[k], hh, False).linha(
                    ln.cnpj_tomador, ln.item_motor).valor for nome, k in
                    (("R_corte", "corte"), ("R_emis", "emissao"), ("R_hoje", "hoje"))}}
                por_h.append({**vs, **_componentes(ln.cobrado, vs)})
        else:
            por_h.append({**val0, **comp0})
        faixa = lambda k: (min(x[k] for x in por_h), max(x[k] for x in por_h))
        mexem = _sensibilidade(c, h0, afetam, por_h) if grade else {k: [] for k in COMPONENTES}
        refs = {k: calc0[k].ref_linha(lin0[k]) for k in Ks}
        proc = f"processo:{ln.nota_id}#{ln.chave_ref}"
        pontas = {"E_exec": (ln.ref, proc), "D_metodo": (proc, refs["corte"]),
                  "D_janela": (refs["corte"], refs["emissao"]), "D_retro": (refs["emissao"], refs["hoje"])}
        comps = {k: Componente(nome=k, valor=comp0[k], faixa=faixa(k), hipoteses_que_mexem=mexem[k],
                               de=pontas[k][0], para=pontas[k][1]) for k in COMPONENTES}
        linhas.append(selar(LinhaConciliada(nota=ln, hipoteses={**c.hipoteses(), **h0}, C=ln.cobrado, **val0,
                                            componentes=comps, calculos=refs,
                                            faixa_R_emis=faixa("R_emis"), faixa_R_hoje=faixa("R_hoje"))))
    padrao = {cli: {**c.hipoteses(), **hipoteses.get(cli, {})} for cli, c in contratos.items()}
    return Conciliacao(hipoteses_padrao=padrao, linhas=linhas)


def _sensibilidade(c: ContratoVersao, h0: dict, afetam: list[str], por_h: list[dict]) -> dict[str, list[str]]:
    """Para cada componente, as hipóteses que, trocadas sozinhas (as outras no padrão), mudam o valor."""
    combos = _combos(c, afetam)
    padrao = {n: h0.get(n, c.params[n].valor) for n in afetam}
    out = {}
    for k in COMPONENTES:
        out[k] = [n for n in afetam
                  if len({x[k] for x, h in zip(por_h, combos)
                          if all(h[m] == padrao[m] for m in afetam if m != n)}) > 1]
    return out


def _componentes(C: Decimal, v: dict[str, Decimal]) -> dict[str, Decimal]:
    return {"E_exec": v["P"] - C, "D_metodo": v["R_corte"] - v["P"], "D_janela": v["R_emis"] - v["R_corte"],
            "D_retro": v["R_hoje"] - v["R_emis"]}


def registrar_no_rastreador(rast, conc: Conciliacao, base: BaseVidas, contratos: dict[str, ContratoVersao]) -> None:
    """Deixa cada componente, cada linha conciliada e cada reprodução do processo navegável por referência."""
    for l in conc.linhas:
        ln = l.nota
        c = contratos[ln.cliente]
        rast.registrar_objeto(f"processo:{ln.nota_id}#{ln.chave_ref}", cliente=ln.cliente, carga={
            "descricao": "processo de hoje reproduzido: foto do sistema em contagem_em, sem anulação explícita",
            "contagem_em": ln.contagem_em.isoformat(),
            "itens": [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in reproduzir_nota(n, c, base).items()}
                      for n in ln.itens_nota],
            "valor": str(l.P), "links": [ln.ref]})
        rast.registrar_objeto(l.ref, cliente=ln.cliente, carga={
            "cliente": ln.cliente, "competencia": ln.competencia, "nota": ln.ref, "cobrado": str(l.C),
            "P": str(l.P), "R_corte": str(l.R_corte), "R_emis": str(l.R_emis), "R_hoje": str(l.R_hoje),
            "total_emissao": str(l.total_emissao), "total_hoje": str(l.total_hoje), "hipoteses": l.hipoteses,
            "componentes": {k: str(v.valor) for k, v in l.componentes.items()},
            "links": [l.ref_componente(k) for k in COMPONENTES] + list(l.calculos.values())})
        for k, comp in l.componentes.items():
            rast.registrar_objeto(l.ref_componente(k), cliente=ln.cliente, carga={
                **comp.model_dump(mode="json"), "cliente": ln.cliente, "competencia": ln.competencia,
                "nota": ln.ref, "links": [comp.de, comp.para, l.ref]})
