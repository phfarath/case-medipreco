"""Leitura da base do kit (SQLite) para os tipos do domínio."""
from __future__ import annotations

import os
import sqlite3
from datetime import date, datetime
from pathlib import Path

import yaml

from .base_vidas import BaseVidas
from .modelos import AnulacaoLote, Evento, Pessoa

RAIZ = Path(__file__).resolve().parents[3]          # .../case-medipreco
DB_PADRAO = Path(os.environ.get("BILLING_DB", RAIZ / "input" / "base.sqlite"))
ANULACOES_PADRAO = RAIZ / "app" / "dados" / "anulacoes.yaml"
EXTRACAO = datetime(2026, 11, 13, 0, 0, 0)            # FATO: data da extração da base (LEIA-ME)


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def lote_derivado(origem: str, cliente: str, processado_em: datetime) -> str:
    """HIPÓTESE H-lote: um lote = origem + cliente + dia de processamento."""
    return f"{origem}:{cliente}:{processado_em.date().isoformat()}"


def carregar_anulacoes(caminho: Path = ANULACOES_PADRAO) -> list[AnulacaoLote]:
    if not caminho.exists():
        return []
    dados = yaml.safe_load(caminho.read_text(encoding="utf-8")) or []
    return [AnulacaoLote(**d) for d in dados]


def carregar_base(db: Path = DB_PADRAO, anulacoes: list[AnulacaoLote] | None = None) -> BaseVidas:
    c = sqlite3.connect(db)
    try:
        cliente_do_cnpj = dict(c.execute("select cnpj, cliente from empresas"))
        eventos = []
        for eid, p, cn, tipo, pl, dp, di, orig in c.execute(
            "select evento_id, pessoa_id, cnpj, tipo_evento, plano, data_processamento, data_informada, origem "
            "from eventos order by data_processamento, evento_id"
        ):
            proc = _dt(dp)
            eventos.append(Evento(eid, p, cn, tipo, pl, proc, date.fromisoformat(di[:10]), orig,
                                  lote_derivado(orig, cliente_do_cnpj[cn], proc)))
        pessoas = {p: Pessoa(p, t, tit) for p, t, tit in c.execute("select pessoa_id, tipo, titular_id from pessoas")}
    finally:
        c.close()
    if anulacoes is None:
        anulacoes = carregar_anulacoes()
    return BaseVidas(eventos, pessoas, cliente_do_cnpj, anulacoes)


def carregar_notas(db: Path = DB_PADRAO) -> list[dict]:
    c = sqlite3.connect(db)
    try:
        cols = [r[1] for r in c.execute("pragma table_info(notas_emitidas)")]
        return [dict(zip(cols, r)) for r in c.execute("select * from notas_emitidas order by nota_id")]
    finally:
        c.close()
