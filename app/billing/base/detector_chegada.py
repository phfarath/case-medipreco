"""Detector na chegada do lote (revisão do D3, ponto 3).

O detector do D1 (`detector.py`) olha a base inteira, inclusive o que veio depois do lote: ele só acha a carga
da Delta porque o suporte desfez as 600 entradas dois dias depois. Isso serve para auditar o passado, não para
antecipar. Este detector responde no momento do upload, usando só o histórico processado ANTES do lote.

Sinais (nenhum é específico da Delta; todos são calculados contra o histórico do próprio cliente):

Anomalias (o lote parece errado):
- retroatividade: >= 50% dos eventos com data informada mais de 60 dias antes do recebimento. Um RH em dia
  informa o movimento perto de quando ele aconteceu; um arquivo com datas de anos atrás costuma ser carga
  histórica, planilha errada ou reenvio.
- composicao: >= 95% de entradas, >= 90% delas de pessoas que o cliente nunca informou, num cliente cujo
  histórico mistura entradas e saídas (entre 10% e 90% de entradas, com 50+ eventos). Isso separa admissão em
  massa de pessoas novas de uma transferência entre CNPJs (pessoas já conhecidas) e de um cliente novo (que só
  tem entradas no histórico).

Amplificadores (se estiver errado, o estrago é grande):
- tamanho: lote com 20+ eventos e >= 3x o percentil 95 dos lotes anteriores do cliente (10+ lotes).
- repeticao: segundo lote grande (pelo critério acima) do mesmo cliente no mesmo mês.
- impacto: o lote faz a quantidade da competência atravessar uma faixa de preço, ou muda o valor em >= 5%.
  Calculado pelo motor e passado de fora (`Impacto`); a base sozinha não sabe preço.

Regra: suspeito = duas anomalias, ou uma anomalia e um amplificador. Um lote só grande, ou só com impacto, não é
suspeito: cliente cresce e contrata em massa. Suspeito não anula nada (DA-2): vai para quarentena e vira conversa.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Iterable, Protocol

from .base_vidas import BaseVidas

ORIGENS_DO_CLIENTE = {"carga_rh", "portal_rh", "upload_portal"}
DIAS_RETRO = 60
ANOMALIAS = ("retroatividade", "composicao")
AMPLIFICADORES = ("tamanho", "repeticao", "impacto")


class EventoLike(Protocol):
    pessoa_id: str
    tipo: str
    informado_em: date


@dataclass
class HistoricoCliente:
    """Só o que veio antes do lote. Montado incrementalmente em `avaliar_base` ou de uma vez em `historico_ate`."""
    tamanhos: list[int] = field(default_factory=list)
    tipos: Counter = field(default_factory=Counter)
    pessoas: set[str] = field(default_factory=set)
    grandes_por_mes: Counter = field(default_factory=Counter)

    def p95(self) -> int | None:
        if len(self.tamanhos) < 10:
            return None
        t = sorted(self.tamanhos)
        return t[int(0.95 * (len(t) - 1))]

    def grande(self, n: int) -> bool:
        p = self.p95()
        return p is not None and n >= 20 and n >= 3 * p

    def somar(self, eventos: list, quando: datetime) -> None:
        n = len(eventos)
        if self.grande(n):
            self.grandes_por_mes[quando.strftime("%Y-%m")] += 1
        self.tamanhos.append(n)
        for e in eventos:
            self.tipos[e.tipo] += 1
            self.pessoas.add(e.pessoa_id)


@dataclass(frozen=True)
class Impacto:
    quantidade_antes: int
    quantidade_depois: int
    total_antes: str
    total_depois: str
    cruza_faixa: bool

    @property
    def variacao(self) -> float:
        a = float(self.total_antes)
        return abs(float(self.total_depois) - a) / a if a else 0.0


@dataclass
class AvaliacaoChegada:
    lote_id: str
    cliente: str
    eventos: int
    sinais: dict[str, bool]
    medidas: dict[str, float]
    motivos: list[str]

    @property
    def anomalias(self) -> list[str]:
        return [s for s in ANOMALIAS if self.sinais.get(s)]

    @property
    def amplificadores(self) -> list[str]:
        return [s for s in AMPLIFICADORES if self.sinais.get(s)]

    @property
    def suspeito(self) -> bool:
        return len(self.anomalias) >= 2 or (len(self.anomalias) >= 1 and len(self.amplificadores) >= 1)

    @property
    def placar(self) -> float:
        """Para ordenar a fila: anomalia vale 0,35, amplificador 0,1. Não decide nada (quem decide é `suspeito`)."""
        return round(min(1.0, 0.35 * len(self.anomalias) + 0.1 * len(self.amplificadores)), 2)


def avaliar_chegada(lote_id: str, cliente: str, eventos: list[EventoLike], recebido_em: datetime,
                    hist: HistoricoCliente, impacto: Impacto | None = None) -> AvaliacaoChegada:
    n = len(eventos)
    hoje = recebido_em.date()
    sinais: dict[str, bool] = {}
    medidas: dict[str, float] = {"eventos": n}
    motivos: list[str] = []

    retro = sum(1 for e in eventos if (hoje - e.informado_em).days > DIAS_RETRO) / n if n else 0.0
    medidas["fracao_retroativa"] = round(retro, 3)
    sinais["retroatividade"] = n >= 10 and retro >= 0.5
    if sinais["retroatividade"]:
        motivos.append(f"{retro:.0%} dos eventos têm data informada mais de {DIAS_RETRO} dias antes do envio")

    entradas = [e for e in eventos if e.tipo == "entrada"]
    frac_ent = len(entradas) / n if n else 0.0
    novas = sum(1 for e in entradas if e.pessoa_id not in hist.pessoas) / len(entradas) if entradas else 0.0
    tot_hist = sum(hist.tipos.values())
    ent_hist = hist.tipos["entrada"] / tot_hist if tot_hist else 0.0
    medidas.update(fracao_entradas=round(frac_ent, 3), fracao_novas=round(novas, 3),
                   entradas_no_historico=round(ent_hist, 3))
    sinais["composicao"] = (n >= 20 and frac_ent >= 0.95 and novas >= 0.9 and tot_hist >= 50
                            and 0.1 <= ent_hist <= 0.9)
    if sinais["composicao"]:
        motivos.append(f"{frac_ent:.0%} entradas e {novas:.0%} de pessoas nunca informadas, num cliente "
                       f"que costuma mandar {ent_hist:.0%} de entradas")

    p95 = hist.p95()
    medidas["p95_lotes_anteriores"] = float(p95) if p95 is not None else -1.0
    sinais["tamanho"] = hist.grande(n)
    if sinais["tamanho"]:
        motivos.append(f"{n} eventos, {n / p95:.0f}x o percentil 95 dos lotes anteriores do cliente ({p95})")
    sinais["repeticao"] = sinais["tamanho"] and hist.grandes_por_mes[recebido_em.strftime("%Y-%m")] >= 1
    if sinais["repeticao"]:
        motivos.append("segundo lote grande do cliente no mesmo mês")

    sinais["impacto"] = bool(impacto and (impacto.cruza_faixa or impacto.variacao >= 0.05))
    if impacto is not None:
        medidas["variacao_valor"] = round(impacto.variacao, 4)
    if sinais["impacto"]:
        partes = [f"leva a competência de {impacto.quantidade_antes} para {impacto.quantidade_depois} vidas"]
        if impacto.cruza_faixa:
            partes.append("atravessando uma faixa de preço")
        partes.append(f"e muda o valor em {impacto.variacao:.1%}")
        motivos.append(" ".join(partes))
    return AvaliacaoChegada(lote_id, cliente, n, sinais, medidas, motivos)


def historico_ate(base: BaseVidas, cliente: str, antes_de: datetime, excluir_lote: str | None = None) -> HistoricoCliente:
    """Histórico do cliente com o que foi processado antes de `antes_de`, lote a lote, em ordem."""
    por_lote: dict[str, list] = defaultdict(list)
    for e in base.eventos:
        if (base.cliente_do_cnpj.get(e.cnpj) == cliente and e.processado_em < antes_de and e.lote_id != excluir_lote
                and e.origem in ORIGENS_DO_CLIENTE):
            por_lote[e.lote_id].append(e)
    h = HistoricoCliente()
    for lid in sorted(por_lote, key=lambda l: min(e.processado_em for e in por_lote[l])):
        evs = por_lote[lid]
        h.somar(evs, min(e.processado_em for e in evs))
    return h


def avaliar_base(base: BaseVidas, origens: Iterable[str] = ORIGENS_DO_CLIENTE) -> list[AvaliacaoChegada]:
    """Reproduz a chegada de cada lote de cliente na ordem em que foi processado, sem olhar o futuro.

    Serve para medir falso positivo sobre o histórico inteiro. Não calcula `impacto` (precisaria do motor por lote).
    """
    origens = set(origens)
    por_lote: dict[str, list] = defaultdict(list)
    for e in base.eventos:
        if e.origem in origens:
            por_lote[e.lote_id].append(e)
    hist: dict[str, HistoricoCliente] = defaultdict(HistoricoCliente)
    out = []
    for lid in sorted(por_lote, key=lambda l: (min(e.processado_em for e in por_lote[l]), l)):
        evs = por_lote[lid]
        cli = base.cliente_do_cnpj.get(evs[0].cnpj, "?")
        quando = min(e.processado_em for e in evs)
        out.append(avaliar_chegada(lid, cli, evs, quando, hist[cli]))
        hist[cli].somar(evs, quando)
    return out
