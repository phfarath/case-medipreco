"""Recalcula cada competência pela regra do contrato em três visões e compara com o cobrado.
A = o que se sabia no instante da contagem (data_processamento <= contagem_em), regra do contrato.
B = tudo o que se sabe na extração (13/11), com as cargas anuladas excluídas.
B0 = como B, sem excluir as cargas anuladas (mostra a armadilha da reconstrução ingênua)."""
import sys, os, json; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from regras import *

ev, pessoas, empresas, vinc, notas = carregar()
anul = cargas_anuladas(ev)
ev_ok = [e for e in ev if e[0] not in anul]
print('Eventos anulados (pares carga+desfazer):', len(anul))

cobrado = defaultdict(lambda: D(0)); qtd = defaultdict(int); contagem = {}
for n in notas:
    cobrado[(n['cliente'], n['competencia'])] += D(str(n['valor_item']))
    qtd[(n['cliente'], n['competencia'])] += n['quantidade']
    contagem[(n['cliente'], n['competencia'])] = n['contagem_em']

FUN = {'Aurora Logística': aurora, 'Bravo Tecnologia': bravo, 'Grupo Cedro': cedro, 'Delta Benefícios': delta,
       'Estrela Indústria': estrela, 'Faro Serviços': faro}
cache = {}
def vig(K, base):
    key = (K, id(base))
    if key not in cache: cache[key] = vigencias(base, K)
    return cache[key]

linhas = []
for (cl, comp) in sorted(cobrado):
    K = contagem[(cl, comp)]
    out = {'cliente': cl, 'competencia': comp, 'cobrado': cobrado[(cl, comp)], 'qtd_cobrada': qtd[(cl, comp)]}
    for nome, KK, base in [('A', K, ev_ok), ('B', EXTRACAO, ev_ok), ('B0', EXTRACAO, ev)]:
        itens, mem, _ = FUN[cl](vig(KK, base), pessoas, comp)
        out[nome] = sum(i[5] for i in itens); out['q' + nome] = sum(i[3] for i in itens)
        if nome == 'B': out['memoria'] = mem; out['itens'] = [(i[0], i[1], i[2], i[3], str(i[4]), str(i[5])) for i in itens]
    linhas.append(out)

print(f"\n{'cliente':18} comp    | {'cobrado':>10} {'qtd':>5} | {'A (na contagem)':>15} {'qA':>5} | {'B (hoje)':>10} {'qB':>5} | {'B-cobrado':>10} | {'B0 ingênuo':>10}")
tot = defaultdict(lambda: D(0))
for o in linhas:
    print(f"{o['cliente']:18} {o['competencia']} | {o['cobrado']:>10} {o['qtd_cobrada']:>5} | {o['A']:>15} {o['qA']:>5} | {o['B']:>10} {o['qB']:>5} | {o['B']-o['cobrado']:>10} | {o['B0']:>10}")
    for k in ['cobrado', 'A', 'B', 'B0']: tot[k] += o[k]
print('TOTAL', {k: str(v) for k, v in tot.items()}, 'B-cobrado', tot['B'] - tot['cobrado'])
print()
for o in linhas:
    print(o['cliente'], o['competencia'], '|', ' ; '.join(o['memoria']))
os.makedirs(os.path.join(os.path.dirname(__file__), '..', 'saidas'), exist_ok=True)
json.dump(linhas, open(os.path.join(os.path.dirname(__file__), '..', 'saidas', 'recalculo.json'), 'w'), default=str, ensure_ascii=False, indent=1)
