"""Reproduz cada nota emitida com a foto do sistema no instante contagem_em ("jeito de hoje")."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base import *
from collections import Counter

ev, pessoas, empresas, vinc, notas = carregar()
cnpjs_cliente = {}
for cn, (rs, cl) in empresas.items(): cnpjs_cliente.setdefault(cl, []).append(cn)

def contar(foto, cnpjs, base, plano=None):
    n = 0
    for (p, cn), pl in foto.items():
        if cn not in cnpjs: continue
        if plano and pl != plano: continue
        if base == 'titulares' and pessoas[p][0] != 'titular': continue
        n += 1
    return n

print('nota | cliente | tomador | comp | item | cobrado | foto_cnpj_tomador | foto_todos_cnpjs_cliente')
for n in notas:
    foto = foto_sistema(ev, n['contagem_em'])
    plano = None
    if 'Plano Base' in n['item']: plano = 'Base'
    if 'Plano Plus' in n['item']: plano = 'Plus'
    q1 = contar(foto, [n['cnpj_tomador']], n['base_calculo'], plano)
    q2 = contar(foto, cnpjs_cliente[n['cliente']], n['base_calculo'], plano)
    flag = '' if q1 == n['quantidade'] else '  <-- difere'
    print(n['nota_id'], n['cliente'][:12], n['tomador'][:22], n['competencia'], n['item'], n['quantidade'], q1, q2, flag)
