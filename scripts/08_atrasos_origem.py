"""Atraso de informação (data_processamento - data_informada) por origem e por cliente, desde 01/06/2026.
Exclui o lote desfeito da Delta. Atraso em dias úteis (seg-sex, sem feriados)."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from regras import *
import statistics
from collections import defaultdict, Counter
ev, pessoas, empresas, vinc, notas = carregar()
anul = cargas_anuladas(ev)
def du(a, b):
    n, x = 0, a
    step = 1 if b >= a else -1
    while x != b:
        x += timedelta(days=step)
        if x.weekday() < 5: n += step
    return n
g = defaultdict(list); por_cli = defaultdict(Counter); cruz = defaultdict(lambda: defaultdict(list))
for e in ev:
    if e[5] < '2026-06-01' or e[0] in anul or e[3] == 'troca_plano': continue
    cl = empresas[e[2]][1]; dd = du(d(e[6]), d(e[5]))
    g[(e[7], e[3])].append(dd); por_cli[cl][e[7]] += 1; cruz[cl][e[7]].append(dd)
def resumo(v):
    v = sorted(v); n = len(v)
    return f"n={n:5} mediana={statistics.median(v):5.1f} p90={v[int(0.9*(n-1))]:4} >5du={sum(1 for x in v if x > 5)/n:6.1%} retro(>0)={sum(1 for x in v if x > 0)/n:6.1%} futuro(<0)={sum(1 for x in v if x < 0)/n:6.1%}"
out = ['Por origem e tipo (dias úteis entre a data informada e o processamento):']
for k in sorted(g): out.append(f'  {k[0]:18} {k[1]:8} ' + resumo(g[k]))
out.append('\nOrigem por cliente (nº de eventos):')
for cl, c in sorted(por_cli.items()): out.append(f'  {cl:18} {dict(c)}')
out.append('\nCliente x origem:')
for cl in sorted(cruz):
    for o, v in sorted(cruz[cl].items()): out.append(f'  {cl:18} {o:18} ' + resumo(v))
print('\n'.join(out)); open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'saidas', 'atrasos_origem.txt'), 'w').write('\n'.join(out) + '\n')
