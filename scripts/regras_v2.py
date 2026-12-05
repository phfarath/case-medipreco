"""Regras dos 6 contratos, parametrizadas por hipótese (revisão v2).
Cada regra recebe vigências já construídas com um instante de conhecimento K e devolve
{chave_da_linha: (quantidade, unidade, valor)}; a chave casa com a linha da nota emitida:
Aurora -> plano; Cedro -> CNPJ tomador; demais -> 'nota'.
Hipóteses (h): saida (incl|excl), corte (dia26|util_anterior), faixa (volume|progressiva), divisor (dias_mes|30),
rateio (dia_do_maximo|maximo_por_empresa), contagem_cedro (pessoas|vinculos), anulacao (confirmada|nao)."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import *
from regras import AURORA, BRAVO, DELTA, FARO, ESTRELA, CEDRO, cargas_anuladas, r2
from decimal import Decimal as D
from datetime import date, timedelta
from collections import defaultdict

CLIENTE_CNPJS = {'Aurora Logística': [AURORA], 'Bravo Tecnologia': [BRAVO], 'Delta Benefícios': [DELTA],
                 'Faro Serviços': [FARO], 'Estrela Indústria': ESTRELA, 'Grupo Cedro': CEDRO}
UNDO_TS = '2026-10-09 16:05:00'   # processamento das saídas do suporte (ver 05_anulacao_delta.py)

DEFAULT = dict(saida='incl', corte='dia26', faixa='volume', divisor='dias_mes', rateio='dia_do_maximo',
               contagem_cedro='pessoas', anulacao='confirmada')
GRADE = {  # hipóteses que mexem em cada cliente
    'Aurora Logística': dict(saida=['incl', 'excl'], corte=['dia26', 'util_anterior']),
    'Estrela Indústria': dict(saida=['incl', 'excl'], corte=['dia26', 'util_anterior']),
    'Bravo Tecnologia': dict(saida=['incl', 'excl'], corte=['dia26', 'util_anterior']),
    'Grupo Cedro': dict(saida=['incl', 'excl'], rateio=['dia_do_maximo', 'maximo_por_empresa'], contagem_cedro=['pessoas', 'vinculos']),
    'Delta Benefícios': dict(saida=['incl', 'excl'], faixa=['volume', 'progressiva'], anulacao=['confirmada', 'nao']),
    'Faro Serviços': dict(saida=['incl', 'excl'], divisor=['dias_mes', '30']),
}

_cache = {}
def vig(ev, K, cnpjs, h):
    anul = h['anulacao'] == 'confirmada' and K >= UNDO_TS
    key = (K, tuple(cnpjs), h['saida'], anul)
    if key not in _cache:
        excl = cargas_anuladas(ev) if anul else set()
        base = [e for e in ev if e[2] in cnpjs and e[0] not in excl]
        _cache[key] = vigencias(base, K, saida_inclusiva=(h['saida'] == 'incl'))
    return _cache[key]


def dia_apuracao(y, m, h):
    dd = date(y, m, 26)
    if h['corte'] == 'util_anterior':
        while dd.weekday() >= 5: dd -= timedelta(days=1)
    return dd


def regra(cliente, comp, ev, K, pessoas, h):
    cn = CLIENTE_CNPJS[cliente]; V = vig(ev, K, cn, h)
    y, m = map(int, comp.split('-')); ini, fim = mes(comp)
    if cliente == 'Aurora Logística':
        a = ativos_no_dia(V, dia_apuracao(y, m, h)); pr = {'Base': D('7.50'), 'Plus': D('12.00')}
        return {pl: (q, 'vidas', r2(q * pr[pl])) for pl in pr for q in [sum(1 for v in a.values() if v == pl)]}
    if cliente == 'Estrela Indústria':
        q = len(ativos_no_dia(V, dia_apuracao(y, m, h))); c = max(q, 500)
        return {'nota': (c, 'vidas', r2(c * D('9.50')))}
    if cliente == 'Bravo Tecnologia':  # antecipado: titulares no dia 26 do mês anterior
        yy, mm = (y - 1, 12) if m == 1 else (y, m - 1)
        a = ativos_no_dia(V, dia_apuracao(yy, mm, h)); q = sum(1 for k in a if pessoas[k[0]][0] == 'titular')
        return {'nota': (q, 'titulares', r2(q * 15))}
    if cliente == 'Delta Benefícios':
        q = sum(1 for ints in V.values() if sum(dias_no_mes(ints, ini, fim).values()) > 0)
        return {'nota': (q, 'vidas', preco_delta(q, h['faixa']))}
    if cliente == 'Faro Serviços':
        n = (fim - ini).days + 1 if h['divisor'] == 'dias_mes' else 30
        vd = sum(min(sum(dias_no_mes(ints, ini, fim).values()), n) for ints in V.values())
        return {'nota': (vd, 'vidas-dia', r2(D(11) * D(vd) / D(n)))}
    if cliente == 'Grupo Cedro':
        return cedro_v2(V, ini, fim, h)
    raise ValueError(cliente)


def preco_delta(q, faixa):
    tab = [(5000, D('10.00')), (10000, D('9.00')), (None, D('8.00'))]
    if faixa == 'volume':
        return r2(q * next(p for lim, p in tab if lim is None or q <= lim))
    tot, ant = D(0), 0
    for lim, p in tab:
        n = max(0, min(q, lim or q) - ant); tot += n * p; ant = lim or ant
    return r2(tot)


def cedro_v2(V, ini, fim, h):
    dias = []
    dd = ini
    while dd <= fim:
        a = ativos_no_dia(V, dd)
        if h['contagem_cedro'] == 'pessoas':
            pp = {}
            for (p, cn) in sorted(a): pp[p] = cn     # transferência no dia: fica num CNPJ só
            cont = defaultdict(int)
            for p, cn in pp.items(): cont[cn] += 1
        else:
            cont = defaultdict(int)
            for (p, cn) in a: cont[cn] += 1
        dias.append((dd, dict(cont))); dd += timedelta(days=1)
    if h['rateio'] == 'maximo_por_empresa':
        return {cn: (q, 'vidas', r2(q * 8)) for cn in CEDRO for q in [max(c.get(cn, 0) for _, c in dias)]}
    dmax, cont = max(dias, key=lambda x: sum(x[1].values()))
    tot = sum(cont.values()); cents = tot * 800
    base = {cn: cents * cont.get(cn, 0) // tot for cn in CEDRO}
    for cn in sorted(CEDRO, key=lambda c: -(cents * cont.get(c, 0) % tot))[:cents - sum(base.values())]: base[cn] += 1
    return {cn: (cont.get(cn, 0), 'vidas', D(base[cn]) / 100) for cn in CEDRO}


def processo(cliente, comp, ev, K, pessoas):
    """'Jeito de hoje' com a base de cálculo que o contrato pede (foto do sistema em K)."""
    cn = CLIENTE_CNPJS[cliente]; f = {k: v for k, v in foto_sistema(ev, K).items() if k[1] in cn}
    if cliente == 'Aurora Logística':
        pr = {'Base': D('7.50'), 'Plus': D('12.00')}
        return {pl: (q, 'vidas', r2(q * pr[pl])) for pl in pr for q in [sum(1 for v in f.values() if v == pl)]}
    if cliente == 'Estrela Indústria':
        c = max(len(f), 500); return {'nota': (c, 'vidas', r2(c * D('9.50')))}
    if cliente == 'Bravo Tecnologia':
        q = sum(1 for k in f if pessoas[k[0]][0] == 'titular'); return {'nota': (q, 'titulares', r2(q * 15))}
    if cliente == 'Delta Benefícios':
        return {'nota': (len(f), 'vidas', preco_delta(len(f), 'volume'))}
    if cliente == 'Faro Serviços':
        return {'nota': (len(f), 'vidas', r2(len(f) * 11))}
    if cliente == 'Grupo Cedro':
        return {c: (q, 'vidas', r2(q * 8)) for c in CEDRO for q in [sum(1 for k in f if k[1] == c)]}
