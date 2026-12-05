"""Valida o vínculo entre as 600 entradas de 07/10 e as 600 saídas de 09/10 na Delta (revisão v2).
Não anula nada: só junta as evidências que um humano usaria para confirmar (ou não) uma anulação."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import *
from collections import Counter
DELTA = '60.184.533/0001-10'
ev, pessoas, empresas, vinc, notas = carregar()
ent = [e for e in ev if e[2] == DELTA and e[3] == 'entrada' and e[5].startswith('2026-10-07')]
sai = [e for e in ev if e[2] == DELTA and e[3] == 'saida' and e[5].startswith('2026-10-09')]
pe, ps = {e[1] for e in ent}, {e[1] for e in sai}
print('1. Contagens: entradas', len(ent), 'pessoas', len(pe), '| saídas', len(sai), 'pessoas', len(ps))
print('   mesmo conjunto de pessoas?', pe == ps, '| só na entrada:', len(pe - ps), '| só na saída:', len(ps - pe))
print('   timestamps distintos das entradas:', sorted(Counter(e[5] for e in ent).items())[:5])
print('   timestamps distintos das saídas:', sorted(Counter(e[5] for e in sai).items())[:5])
print('   origem entradas:', Counter(e[7] for e in ent), '| origem saídas:', Counter(e[7] for e in sai))
print('   data_informada das saídas:', Counter(e[6][:10] for e in sai))
di = sorted(e[6][:10] for e in ent)
print('   data_informada das entradas: min', di[0], 'max', di[-1], '| antes de 2026-06-01:', sum(1 for x in di if x < '2026-06-01'),
      '| entre 06/2026 e 10/2026:', sum(1 for x in di if x >= '2026-06-01'))
print('2. Tipo das pessoas:', Counter(pessoas[p][0] for p in pe))
deps = [p for p in pe if pessoas[p][0] == 'dependente']
print('   dependentes cujo titular está no mesmo lote:', sum(1 for p in deps if pessoas[p][1] in pe), 'de', len(deps))
outros = Counter()
hist = {p: [] for p in pe}
for e in ev:
    if e[1] in pe:
        hist[e[1]].append(e)
        if e[2] != DELTA: outros[e[2]] += 1
print('3. Eventos dessas pessoas em outros CNPJs:', dict(outros) or 'nenhum')
n_ev = Counter(len(v) for v in hist.values())
print('   nº de eventos por pessoa (toda a base):', dict(n_ev))
antes = sum(1 for v in hist.values() if any(e[5] < '2026-10-07' for e in v))
depois = sum(1 for v in hist.values() if any(e[5] > '2026-10-09 23:59:59' for e in v))
print('   pessoas com evento antes de 07/10:', antes, '| com evento depois de 09/10:', depois)
# cadência da Delta: arquivos mensais
cad = Counter((e[5][:10], e[7]) for e in ev if e[2] == DELTA and e[5] >= '2026-06-01')
print('4. Dias com processamento na Delta desde 06/2026 (dia, origem: eventos):')
for k, v in sorted(cad.items()): print('   ', k, v)
# a entrada de 07/10 repete pessoas do arquivo de 05/10?
f05 = {e[1] for e in ev if e[2] == DELTA and e[5].startswith('2026-10-05')}
print('5. Pessoas do lote de 07/10 que estavam no arquivo de 05/10:', len(pe & f05))
ativos_antes = foto_sistema(ev, '2026-10-07 00:00:00')
print('   pessoas do lote já ativas na Delta antes da carga:', sum(1 for p in pe if (p, DELTA) in ativos_antes))
print('6. Efeito se NÃO anular, regra "ativo >= 1 dia" (vigência pela data_informada, conhecimento de hoje):')
vig = vigencias(ev)
for comp in ['2026-08', '2026-09', '2026-10']:
    ini, fim = mes(comp)
    n = sum(1 for p in pe if sum(dias_no_mes(vig.get((p, DELTA), []), ini, fim).values()) > 0)
    print('   ', comp, 'vidas do lote que entrariam na cobrança:', n)
