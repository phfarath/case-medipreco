"""Base de vidas bitemporal.

Duas leituras do mesmo log (como na análise):
- foto(K): o que o sistema mostrava em K, aplicando eventos na ordem de processamento.
- vigencias(K): intervalos de cada vínculo pela data informada, com o que se sabia até K,
  descontando lotes cuja anulação já era conhecida em K.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Iterable

from .modelos import AnulacaoLote, Evento, Intervalo, Pessoa, ResumoLote, ReversaoAnulacao

Chave = tuple[str, str]  # (pessoa_id, cnpj)


class BaseVidas:
    def __init__(self, eventos: Iterable[Evento], pessoas: dict[str, Pessoa],
                 cliente_do_cnpj: dict[str, str] | None = None,
                 anulacoes: Iterable[AnulacaoLote] = (),
                 reversoes: Iterable[ReversaoAnulacao] = ()):
        self.eventos: list[Evento] = sorted(eventos, key=lambda e: (e.processado_em, e.evento_id))
        self.pessoas = pessoas
        self.cliente_do_cnpj = cliente_do_cnpj or {}
        self.anulacoes: list[AnulacaoLote] = list(anulacoes)
        self.reversoes: list[ReversaoAnulacao] = list(reversoes)
        ids = {a.anulacao_id for a in self.anulacoes}
        if len(ids) != len(self.anulacoes):
            raise ValueError("anulacao_id repetido")
        for r in self.reversoes:
            if r.anulacao_id not in ids:
                raise ValueError(f"reversão cita anulação inexistente: {r.anulacao_id}")
        lotes = {e.lote_id for e in self.eventos}
        for a in self.anulacoes:
            faltando = set(a.lotes) - lotes
            if faltando:
                raise ValueError(f"anulação {a.anulacao_id} cita lotes inexistentes: {sorted(faltando)}")
        self._cache: dict = {}

    # ---------- variações (imutável: devolve outra base) ----------
    def com_anulacoes(self, anulacoes: Iterable[AnulacaoLote],
                      reversoes: Iterable[ReversaoAnulacao] = ()) -> "BaseVidas":
        return BaseVidas(self.eventos, self.pessoas, self.cliente_do_cnpj, anulacoes, reversoes)

    def com_eventos(self, extras: Iterable[Evento]) -> "BaseVidas":
        return BaseVidas([*self.eventos, *extras], self.pessoas, self.cliente_do_cnpj, self.anulacoes, self.reversoes)

    # ---------- lotes ----------
    def lotes(self) -> dict[str, ResumoLote]:
        agg: dict[str, list[Evento]] = defaultdict(list)
        for e in self.eventos:
            agg[e.lote_id].append(e)
        return {lid: ResumoLote(lid, evs[0].origem, self.cliente_do_cnpj.get(evs[0].cnpj, "?"), len(evs),
                                evs[0].processado_em, evs[-1].processado_em) for lid, evs in agg.items()}

    def eventos_do_lote(self, lote_id: str) -> list[Evento]:
        return [e for e in self.eventos if e.lote_id == lote_id]

    def lotes_anulados(self, K: datetime) -> set[str]:
        revertidas = {r.anulacao_id for r in self.reversoes if r.conhecido_em <= K}
        return {l for a in self.anulacoes
                if a.conhecido_em <= K and a.anulacao_id not in revertidas for l in a.lotes}

    # ---------- conhecimento em K ----------
    def eventos_conhecidos(self, K: datetime, cnpjs: Iterable[str] | None = None,
                           aplicar_anulacoes: bool = True) -> list[Evento]:
        cn = set(cnpjs) if cnpjs is not None else None
        anul = self.lotes_anulados(K) if aplicar_anulacoes else set()
        out = []
        for e in self.eventos:
            if e.processado_em > K:
                break
            if (cn is None or e.cnpj in cn) and e.lote_id not in anul:
                out.append(e)
        return out

    def hash_conhecimento(self, K: datetime, cnpjs: Iterable[str]) -> str:
        """Impressão digital do que o cálculo pode ver em K (base para fechamento reproduzível)."""
        ids = ",".join(str(e.evento_id) for e in self.eventos_conhecidos(K, cnpjs))
        anul = ",".join(sorted(self.lotes_anulados(K)))
        return hashlib.sha256(f"{ids}|{anul}".encode()).hexdigest()

    def foto(self, K: datetime, cnpjs: Iterable[str], aplicar_anulacoes: bool = False) -> dict[Chave, str]:
        """Estado mostrado pelo sistema em K (ordem de processamento). Por padrão sem anulação explícita,
        porque reproduz o que o processo atual via."""
        estado: dict[Chave, str] = {}
        for e in self.eventos_conhecidos(K, cnpjs, aplicar_anulacoes):
            k = (e.pessoa_id, e.cnpj)
            if e.tipo in ("entrada", "troca_plano"):
                estado[k] = e.plano
            elif e.tipo == "saida":
                estado.pop(k, None)
        return estado

    def vigencias(self, K: datetime, cnpjs: Iterable[str], saida_inclusiva: bool = True) -> dict[Chave, list[Intervalo]]:
        cn = tuple(sorted(cnpjs))
        chave = (K, cn, saida_inclusiva, tuple(sorted(self.lotes_anulados(K))))
        if chave in self._cache:
            return self._cache[chave]
        por_chave: dict[Chave, list[Evento]] = defaultdict(list)
        for e in self.eventos_conhecidos(K, cn):
            por_chave[(e.pessoa_id, e.cnpj)].append(e)
        out: dict[Chave, list[Intervalo]] = {}
        for k, evs in por_chave.items():
            evs.sort(key=lambda e: (e.informado_em, e.processado_em, e.evento_id))
            ints: list[Intervalo] = []
            aberto: tuple[date, str, int] | None = None
            for e in evs:
                if e.tipo == "entrada":
                    if aberto is None:
                        aberto = (e.informado_em, e.plano, e.evento_id)
                    # entrada com vínculo já aberto: duplicidade, ignorada (anomalia registrada na análise)
                elif e.tipo == "troca_plano":
                    if aberto is not None:
                        if e.informado_em > aberto[0]:
                            ints.append(Intervalo(aberto[0], e.informado_em - timedelta(days=1), aberto[1], aberto[2], e.evento_id))
                        aberto = (e.informado_em, e.plano, e.evento_id)
                elif e.tipo == "saida":
                    if aberto is not None:
                        fim = e.informado_em if saida_inclusiva else e.informado_em - timedelta(days=1)
                        if fim >= aberto[0]:
                            ints.append(Intervalo(aberto[0], fim, aberto[1], aberto[2], e.evento_id))
                        aberto = None
            if aberto is not None:
                ints.append(Intervalo(aberto[0], None, aberto[1], aberto[2], None))
            if ints:
                out[k] = ints
        self._cache[chave] = out
        return out


def ativo_em(ints: list[Intervalo], dia: date) -> Intervalo | None:
    for i in ints:
        if i.inicio <= dia and (i.fim is None or dia <= i.fim):
            return i
    return None


def dias_ativos(ints: list[Intervalo], ini: date, fim: date) -> int:
    n = 0
    for i in ints:
        lo = max(i.inicio, ini)
        hi = min(i.fim if i.fim is not None else fim, fim)
        if hi >= lo:
            n += (hi - lo).days + 1
    return n
