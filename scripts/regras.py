"""Regras de cobrança dos 6 contratos, como funções puras e determinísticas (protótipo da camada 1).
Valores em Decimal. Cada função devolve (itens, memoria) — a memória é a lista de passos auditáveis.
As escolhas marcadas com [H-...] são hipóteses que dependem de resposta da Medipreço (ver analise.md §d)."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import *
from decimal import Decimal as D, ROUND_HALF_UP
from datetime import date, timedelta
from collections import defaultdict

C = D('0.01')
def r2(x): return D(x).quantize(C, rounding=ROUND_HALF_UP)

AURORA = '41.220.871/0001-16'; BRAVO = '52.907.316/0001-75'; DELTA = '60.184.533/0001-10'
FARO = '71.403.268/0001-22'; ESTRELA = ['27.645.190/0001-60', '27.645.190/0002-41']
CEDRO = ['33.718.402/0001-95', '33.722.817/0001-32', '33.727.529/0001-70']


def cargas_anuladas(ev, janela_dias=3):
    """[H-anulacao] Pares entrada(carga) + saída(suporte_medipreco) da mesma pessoa/CNPJ, com a saída processada até
    `janela_dias` depois e data_informada da saída = dia em que a entrada foi processada: tratados como carga desfeita
    (a pessoa nunca esteve coberta), não como admissão seguida de desligamento. Devolve o set de evento_id anulados."""
    ent = {}
    out = set()
    for e in ev:
        k = (e[1], e[2])
        if e[3] == 'entrada':
            ent[k] = e
        elif e[3] == 'saida' and e[7] == 'suporte_medipreco' and k in ent:
            x = ent[k]
            dp_ent = d(x[5]); dp_sai = d(e[5])
            if (dp_sai - dp_ent).days <= janela_dias and d(e[6]) == dp_ent:
                out |= {x[0], e[0]}
    return out


def dia26(comp):
    y, m = map(int, comp.split('-')); return date(y, m, 26)


def ativos(vig, cnpjs, dia, pessoas, so_titular=False):
    a = ativos_no_dia({k: v for k, v in vig.items() if k[1] in cnpjs}, dia)
    if so_titular:
        a = {k: v for k, v in a.items() if pessoas[k[0]][0] == 'titular'}
    return a


def aurora(vig, pessoas, comp):
    dia = dia26(comp)
    a = ativos(vig, [AURORA], dia, pessoas)
    precos = {'Base': D('7.50'), 'Plus': D('12.00')}
    itens, mem = [], [f'Cl. 5.3: posição da base no dia {dia.isoformat()}; cl. 5.1: valor por vida conforme o plano']
    for pl in ['Base', 'Plus']:
        q = sum(1 for v in a.values() if v == pl)
        itens.append((AURORA, f'Plano {pl}', 'vidas', q, precos[pl], r2(q * precos[pl])))
        mem.append(f'{pl}: {q} vidas x R$ {precos[pl]} = R$ {r2(q * precos[pl])}')
    return itens, mem, a


def bravo(vig, pessoas, comp):
    """Pré-pago: nota da competência M usa titulares ativos no dia 26 de M-1 (cl. 4.3)."""
    y, m = map(int, comp.split('-'))
    ant = date(y - (m == 1), (m - 2) % 12 + 1, 26)
    a = ativos(vig, [BRAVO], ant, pessoas, so_titular=True)
    q = len(a)
    return [(BRAVO, 'Mensalidade antecipada', 'titulares', q, D('15.00'), r2(q * 15))], \
        [f'Cl. 4.3: titulares ativos em {ant.isoformat()} = {q}; cl. 4.1: {q} x R$ 15,00'], a


def bravo_efetivo(vig, pessoas, comp, criterio='dia26'):
    """Titulares 'efetivamente ativos no mês de referência' (cl. 4.4) — critério ambíguo [H-bravo-efetivo]."""
    ini, fim = mes(comp)
    sub = {k: v for k, v in vig.items() if k[1] == BRAVO and pessoas[k[0]][0] == 'titular'}
    if criterio == 'dia26':
        return D(len(ativos_no_dia(sub, dia26(comp))))
    if criterio == 'algum_dia':
        return D(sum(1 for k, ints in sub.items() if sum(dias_no_mes(ints, ini, fim).values()) > 0))
    if criterio == 'pro_rata':
        n = (fim - ini).days + 1
        return sum((D(sum(dias_no_mes(ints, ini, fim).values())) / D(n) for ints in sub.values()), D(0))


def cedro(vig, pessoas, comp, rateio='dia_do_maximo'):
    """Cl. 6.2: número máximo de vidas no mês; cl. 6.3: rateio na proporção das vidas de cada empresa.
    Vida = pessoa distinta (uma transferência entre CNPJs no mesmo dia não conta duas vezes) [D-pessoa]."""
    ini, fim = mes(comp)
    sub = {k: v for k, v in vig.items() if k[1] in CEDRO}
    melhor = None
    dia = ini
    while dia <= fim:
        a = ativos_no_dia(sub, dia)
        por_pessoa = {}
        for (p, cn) in sorted(a):  # empate (transferência no mesmo dia): fica no CNPJ de destino? [H-transferencia]
            por_pessoa[p] = cn
        tot = len(por_pessoa)
        if melhor is None or tot > melhor[0]:
            cont = defaultdict(int)
            for p, cn in por_pessoa.items(): cont[cn] += 1
            melhor = (tot, dia, dict(cont))
        dia += timedelta(days=1)
    tot, dmax, cont = melhor
    valor = r2(tot * 8)
    mem = [f'Cl. 6.2: máximo de vidas (pessoas distintas) no mês = {tot} em {dmax.isoformat()}', f'Total R$ {valor}']
    if rateio == 'maximo_por_empresa':  # alternativa: cada CNPJ pelo seu próprio máximo
        cont = {}
        for cn in CEDRO:
            s = {k: v for k, v in sub.items() if k[1] == cn}
            m_, dd = 0, ini
            while dd <= fim:
                m_ = max(m_, len(ativos_no_dia(s, dd))); dd += timedelta(days=1)
            cont[cn] = m_
        itens = [(cn, 'Mensalidade', 'vidas', cont[cn], D('8.00'), r2(cont[cn] * 8)) for cn in CEDRO]
        return itens, mem + ['Rateio alternativo: máximo de cada CNPJ'], None
    # rateio proporcional com maior resto, para a soma fechar no centavo [D-centavos]
    cents = int(valor * 100)
    base = {cn: cents * cont.get(cn, 0) // tot for cn in CEDRO}
    resto = cents - sum(base.values())
    for cn in sorted(CEDRO, key=lambda c: -(cents * cont.get(c, 0) % tot))[:resto]:
        base[cn] += 1
    itens = [(cn, 'Mensalidade (rateio)', 'vidas', cont.get(cn, 0), D('8.00'), D(base[cn]) / 100) for cn in CEDRO]
    mem.append('Cl. 6.3: rateio pelas vidas de cada CNPJ no dia do máximo: ' + ', '.join(f'{cn}={cont.get(cn,0)}' for cn in CEDRO))
    return itens, mem, None


FAIXAS_DELTA = [(5000, D('10.00')), (10000, D('9.00')), (None, D('8.00'))]

def delta(vig, pessoas, comp, faixa='volume'):
    """Cl. 7.2: mensalidade integral de toda vida ativa ao menos 1 dia no mês; cl. 7.1: tabela por quantidade."""
    ini, fim = mes(comp)
    vidas = {k for k, ints in vig.items() if k[1] == DELTA and sum(dias_no_mes(ints, ini, fim).values()) > 0}
    q = len(vidas)
    if faixa == 'volume':  # todas as vidas no preço da faixa alcançada [H-faixa]
        preco = next(p for lim, p in FAIXAS_DELTA if lim is None or q <= lim)
        return [(DELTA, 'Mensalidade', 'vidas', q, preco, r2(q * preco))], \
            [f'Cl. 7.2: {q} vidas ativas ao menos 1 dia em {comp}', f'Cl. 7.1 (faixa por volume): {q} x R$ {preco}'], vidas
    itens, rest, ant = [], q, 0
    for lim, p in FAIXAS_DELTA:
        n = min(rest, (lim - ant) if lim else rest)
        if n > 0: itens.append((DELTA, f'Faixa até {lim or "acima"}', 'vidas', n, p, r2(n * p)))
        rest -= n; ant = lim or ant
    return itens, [f'Cl. 7.1 (faixa progressiva): {q} vidas'], vidas


def estrela(vig, pessoas, comp):
    dia = dia26(comp)
    a = ativos(vig, ESTRELA, dia, pessoas)
    q = len(a)
    cobr = max(q, 500)
    mem = [f'Cl. 5.1: vidas da matriz e da filial em {dia.isoformat()} = {q}', f'Cl. 5.2: mínimo de 500 vidas -> cobradas {cobr}']
    return [(ESTRELA[0], 'Mensalidade', 'vidas', cobr, D('9.50'), r2(cobr * D('9.50')))], mem, a


def faro(vig, pessoas, comp, divisor='dias_do_mes'):
    """Cl. 4.2: pró-rata dia. Divisor = dias do mês [H-prorata] (alternativa: 30)."""
    ini, fim = mes(comp)
    n = (fim - ini).days + 1 if divisor == 'dias_do_mes' else 30
    total, vidas_dia, integrais, parciais = D(0), 0, 0, 0
    for k, ints in vig.items():
        if k[1] != FARO: continue
        dd = sum(dias_no_mes(ints, ini, fim).values())
        if dd == 0: continue
        dd = min(dd, n)
        vidas_dia += dd
        if dd >= (fim - ini).days + 1: integrais += 1
        else: parciais += 1
        total += D(11) * D(dd) / D(n)
    v = r2(total)
    return [(FARO, 'Mensalidade pró-rata', 'vidas-dia', vidas_dia, D('11.00'), v)], \
        [f'Cl. 4.2: {vidas_dia} vidas-dia / {n} dias x R$ 11,00 = R$ {v} ({integrais} vidas no mês cheio, {parciais} parciais)'], None
