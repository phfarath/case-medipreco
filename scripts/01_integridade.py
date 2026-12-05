"""Checa a integridade do log: o replay dos eventos reproduz vinculos? Há sequências impossíveis?"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import *
from collections import Counter, defaultdict

ev, pessoas, empresas, vinc, notas = carregar()
fim = foto_sistema(ev, '9999')
ativos_v = {k: v[1] for k, v in vinc.items() if v[0] == 1}
print('Replay (ordem de processamento) == vinculos ativos?', fim == ativos_v,
      '| ativos replay', len(fim), '| ativos vinculos', len(ativos_v))
diff = set(fim.items()) ^ set(ativos_v.items())
print('  divergências:', len(diff), list(diff)[:5])
print('  chaves sem evento:', len(set(vinc) - {(e[1], e[2]) for e in ev}))

# anomalias de sequência na ordem de processamento
st = {}; an = Counter(); ex = defaultdict(list)
for (eid, p, cn, tipo, pl, dp, di, orig) in ev:
    a = (p, cn) in st
    if tipo == 'entrada' and a: an['entrada_ja_ativo'] += 1; ex['entrada_ja_ativo'].append(eid)
    if tipo == 'saida' and not a: an['saida_inativo'] += 1; ex['saida_inativo'].append(eid)
    if tipo == 'troca_plano' and not a: an['troca_inativo'] += 1; ex['troca_inativo'].append(eid)
    if tipo == 'troca_plano' and a and st[(p, cn)] == pl: an['troca_mesmo_plano'] += 1
    if tipo == 'saida' and a and st[(p, cn)] != pl: an['saida_plano_diferente'] += 1
    if tipo in ('entrada', 'troca_plano'): st[(p, cn)] = pl
    else: st.pop((p, cn), None)
print('Anomalias de sequência:', dict(an), {k: v[:5] for k, v in ex.items()})

# ordem de processamento x ordem de data_informada (retroativos que "furam a fila")
por = defaultdict(list)
for e in ev: por[(e[1], e[2])].append(e)
inv = 0
for k, l in por.items():
    for x, y in zip(l, l[1:]):
        if y[6] < x[6]: inv += 1
print('Pares consecutivos (mesma pessoa/cnpj) com data_informada fora de ordem:', inv)

# dependente com plano diferente do titular / ativo sem titular ativo no mesmo cnpj (estado final)
dif, orf = [], []
for (p, cn), pl in fim.items():
    t, tit = pessoas[p]
    if t == 'dependente':
        if (tit, cn) not in fim: orf.append((p, tit, cn))
        elif fim[(tit, cn)] != pl: dif.append((p, tit, cn, pl, fim[(tit, cn)]))
print('Dependentes ativos sem titular ativo no mesmo CNPJ (hoje):', len(orf), orf[:3])
print('Dependentes com plano diferente do titular (hoje):', len(dif), dif[:3])

# pessoas em mais de um cnpj
multi = defaultdict(set)
for (p, cn) in vinc: multi[p].add(cn)
mm = Counter(tuple(sorted(empresas[c][1] for c in s)) for p, s in multi.items() if len(s) > 1)
print('Pessoas com vínculo em mais de um CNPJ:', sum(mm.values()), dict(mm))
both = [p for p, s in multi.items() if len([c for c in s if (p, c) in fim]) > 1]
print('Pessoas ativas em 2+ CNPJs ao mesmo tempo (hoje):', len(both), both[:5])
