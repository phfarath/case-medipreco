"""Detector de lotes suspeitos (DA-2: a heurística só SINALIZA; anular é ato humano com dupla aprovação).

Sinais calculados por lote (todos explicáveis, nenhum decide sozinho):
- tamanho_relativo: eventos do lote / mediana dos lotes do mesmo cliente e origem.
- revertido: fração das entradas do lote desfeitas por uma saída de OUTRA origem processada em até
  `janela_dias`, com data informada na véspera ou no próprio dia da entrada (a pessoa nunca chegou a ter cobertura útil).
- novas: fração das pessoas do lote que nunca tinham aparecido nesse cliente antes (informativo).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from statistics import median

from .base_vidas import BaseVidas


@dataclass
class SinalLote:
    lote_id: str
    cliente: str
    origem: str
    eventos: int
    tamanho_relativo: float
    revertido: float
    novas: float
    pontuacao: float
    motivos: list[str] = field(default_factory=list)

    @property
    def suspeito(self) -> bool:
        return self.pontuacao >= 0.5


def pontuar_lotes(base: BaseVidas, janela_dias: int = 3, min_eventos: int = 20) -> list[SinalLote]:
    lotes = base.lotes()
    por_lote = defaultdict(list)
    for e in base.eventos:
        por_lote[e.lote_id].append(e)

    tamanhos = defaultdict(list)
    for r in lotes.values():
        tamanhos[(r.cliente, r.origem)].append(r.eventos)
    mediana = {k: median(v) for k, v in tamanhos.items()}

    saidas = defaultdict(list)            # (pessoa, cnpj) -> saídas
    primeira_vez: dict[tuple[str, str], object] = {}
    for e in base.eventos:
        if e.tipo == "saida":
            saidas[(e.pessoa_id, e.cnpj)].append(e)
        cli = base.cliente_do_cnpj.get(e.cnpj, "?")
        primeira_vez.setdefault((e.pessoa_id, cli), e.processado_em)

    out = []
    for lid, evs in por_lote.items():
        r = lotes[lid]
        if r.eventos < min_eventos:
            continue
        entradas = [e for e in evs if e.tipo == "entrada"]
        desfeitas = 0
        for e in entradas:
            for s in saidas.get((e.pessoa_id, e.cnpj), []):
                if (s.origem != e.origem and timedelta(0) < s.processado_em - e.processado_em <= timedelta(days=janela_dias)
                        and s.informado_em <= e.processado_em.date()):
                    desfeitas += 1
                    break
        rev = desfeitas / len(entradas) if entradas else 0.0
        novas = (sum(1 for e in entradas if primeira_vez[(e.pessoa_id, r.cliente)] == e.processado_em) / len(entradas)
                 if entradas else 0.0)
        rel = r.eventos / mediana[(r.cliente, r.origem)]
        motivos = []
        pont = 0.0
        if rev >= 0.5:
            pont += 0.6
            motivos.append(f"{rev:.0%} das entradas desfeitas por outra origem em até {janela_dias} dias")
        if rel >= 3:
            pont += 0.3
            motivos.append(f"lote {rel:.1f}x maior que a mediana do cliente nessa origem")
        if novas >= 0.9 and rel >= 3:
            pont += 0.1
            motivos.append(f"{novas:.0%} das pessoas nunca tinham aparecido no cliente")
        out.append(SinalLote(lid, r.cliente, r.origem, r.eventos, round(rel, 2), round(rev, 3), round(novas, 3),
                             round(pont, 2), motivos))
    out.sort(key=lambda s: (-s.pontuacao, -s.eventos, s.lote_id))
    return out
