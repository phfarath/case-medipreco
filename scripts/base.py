"""Funções de leitura e reconstrução da base (bitemporal) — Case Medipreço.

Duas leituras do mesmo log de eventos:
- foto_sistema(K): o que o sistema mostrava no instante K (eventos com data_processamento <= K,
  aplicados na ordem de processamento). É o que o financeiro vê quando "consulta a base".
- vigencias(K): para cada (pessoa, cnpj), os intervalos de vigência pela data_informada,
  usando só o que se sabia até K. Com K = extração, é a melhor visão do "mês real".
"""
import sqlite3, os
from collections import defaultdict
from datetime import date, datetime, timedelta

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'input', 'base.sqlite')
EXTRACAO = '2026-11-13 00:00:00'


def conn():
    return sqlite3.connect(DB)


def carregar():
    c = conn()
    ev = c.execute("select evento_id, pessoa_id, cnpj, tipo_evento, plano, data_processamento, data_informada, origem "
                   "from eventos order by data_processamento, evento_id").fetchall()
    pessoas = {p: (t, tit) for p, t, tit in c.execute("select pessoa_id, tipo, titular_id from pessoas")}
    empresas = {cn: (rs, cl) for cn, rs, cl in c.execute("select cnpj, razao_social, cliente from empresas")}
    vinc = {(p, cn): (a, pl) for p, cn, a, pl in c.execute("select pessoa_id, cnpj, ativo, plano from vinculos")}
    notas = c.execute("select * from notas_emitidas").fetchall()
    cols = [d[1] for d in c.execute("pragma table_info(notas_emitidas)")]
    notas = [dict(zip(cols, n)) for n in notas]
    return ev, pessoas, empresas, vinc, notas


def foto_sistema(ev, K):
    """Estado {(pessoa,cnpj): plano} dos ativos no instante K, na ordem de processamento."""
    estado = {}
    for (eid, p, cn, tipo, pl, dp, di, orig) in ev:
        if dp > K:
            break
        if tipo == 'entrada' or tipo == 'troca_plano':
            estado[(p, cn)] = pl
        elif tipo == 'saida':
            estado.pop((p, cn), None)
    return estado


def d(s):
    return date.fromisoformat(s[:10])


def vigencias(ev, K=EXTRACAO, saida_inclusiva=True):
    """{(pessoa,cnpj): [(inicio, fim_inclusivo|None, plano), ...]} pela data_informada, com o que se sabia até K.
    Eventos da mesma chave são ordenados por data_informada e, no empate, por processamento.
    saida_inclusiva=True: a data de desligamento ainda é dia coberto (hipótese H-saida)."""
    por_chave = defaultdict(list)
    for e in ev:
        if e[5] <= K:
            por_chave[(e[1], e[2])].append(e)
    out = {}
    for k, lst in por_chave.items():
        lst.sort(key=lambda e: (e[6], e[5], e[0]))
        ints, aberto = [], None  # aberto = (inicio, plano)
        for (eid, p, cn, tipo, pl, dp, di, orig) in lst:
            dt = d(di)
            if tipo == 'entrada':
                if aberto is None:
                    aberto = (dt, pl)
                # entrada com vínculo já aberto: ignora (duplicidade), registrada como anomalia em outro lugar
            elif tipo == 'troca_plano':
                if aberto is not None:
                    if dt > aberto[0]:
                        ints.append((aberto[0], dt - timedelta(days=1), aberto[1]))
                    aberto = (dt, pl)
            elif tipo == 'saida':
                if aberto is not None:
                    fim = dt if saida_inclusiva else dt - timedelta(days=1)
                    if fim >= aberto[0]:
                        ints.append((aberto[0], fim, aberto[1]))
                    aberto = None
        if aberto is not None:
            ints.append((aberto[0], None, aberto[1]))
        out[k] = ints
    return out


def ativos_no_dia(vig, dia):
    """{(pessoa,cnpj): plano} ativos no dia (date)."""
    r = {}
    for k, ints in vig.items():
        for (a, b, pl) in ints:
            if a <= dia and (b is None or dia <= b):
                r[k] = pl
                break
    return r


def dias_no_mes(vig_ints, ini, fim):
    """Dias de vigência dentro de [ini, fim] (inclusive), por plano."""
    r = defaultdict(int)
    for (a, b, pl) in vig_ints:
        lo = max(a, ini)
        hi = min(b if b is not None else fim, fim)
        if hi >= lo:
            r[pl] += (hi - lo).days + 1
    return r


def mes(comp):
    y, m = map(int, comp.split('-'))
    ini = date(y, m, 1)
    fim = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
    return ini, fim
