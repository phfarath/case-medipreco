"""Bravo (pré-pago): separa antecipado cobrado, antecipado devido, efetivamente devido, compensação da cl. 4.4
e correção de erro, para mostrar onde mora o risco de compensar duas vezes."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from regras import *
ev, pessoas, empresas, vinc, notas = carregar()
evb = [e for e in ev if e[2] == BRAVO]
nb = {n['competencia']: n for n in notas if n['cliente'] == 'Bravo Tecnologia'}
comps = ['2026-08', '2026-09', '2026-10', '2026-11']
def tit26(K, y, m):
    V = vigencias(evb, K); return sum(1 for k in ativos_no_dia(V, date(y, m, 26)) if pessoas[k[0]][0] == 'titular')
out = ['comp | nota | cobrado q | antecipado devido q (cl.4.3, conhecimento na emissão) | erro de execução R$ | K usado p/ efetivo | efetivo dia26 / algum dia / pró-rata | comp. 4.4 R$ (dia26 / algum dia / pró-rata) | nota que deveria compensar']
for i, comp in enumerate(comps):
    n = nb[comp]; y, m = map(int, comp.split('-')); yy, mm = (y, m - 1)
    ant = tit26(n['data_emissao'] + ' 00:00:00', yy, mm)
    err = (D(ant) - D(n['quantidade'])) * 15
    # 1ª nota emitida depois do fim do mês M = nota da competência M+2 (emitida dia 27 de M+1)
    if i + 2 < len(comps): Kc, alvo = nb[comps[i + 2]]['data_emissao'] + ' 00:00:00', nb[comps[i + 2]]['nota_id'] + ' (já emitida, sem a linha)'
    else: Kc, alvo = EXTRACAO, 'nota emitida em 27/' + ('11' if comp == '2026-10' else '12') + ' (futura)'
    ini, fim = mes(comp)
    if Kc[:10] <= fim.isoformat():
        out.append(f"{comp} | {n['nota_id']} | {n['quantidade']} | {ant} | {err:.2f} | mês ainda não terminou na extração: efetivo não apurável | - | {alvo}"); continue
    V = vigencias(evb, Kc)
    ef = [bravo_efetivo(V, pessoas, comp, c) for c in ['dia26', 'algum_dia', 'pro_rata']]
    c44 = [((e - ant) * 15).quantize(D('0.01')) for e in ef]
    out.append(f"{comp} | {n['nota_id']} | {n['quantidade']} | {ant} | {err:.2f} | {Kc[:10]} | {ef[0]} / {ef[1]} / {ef[2]:.2f} | {c44[0]} / {c44[1]} / {c44[2]} | {alvo}")
out.append('')
n9 = nb['2026-09']; ant9 = tit26(n9['data_emissao'] + ' 00:00:00', 2026, 8)
V = vigencias(evb, nb['2026-11']['data_emissao'] + ' 00:00:00'); ef9 = bravo_efetivo(V, pessoas, '2026-09', 'dia26')
certo = (ef9 - ant9) * 15 + (ant9 - n9['quantidade']) * 15
duplo = (ef9 - n9['quantidade']) * 15 + (ant9 - n9['quantidade']) * 15
out.append(f"Set/26: compensação 4.4 contra o antecipado DEVIDO ({ant9}) + correção do erro = R$ {certo:.2f} (igual a efetivo - cobrado = R$ {(ef9 - n9['quantidade']) * 15:.2f}).")
out.append(f"Set/26: compensação 4.4 calculada contra o COBRADO ({n9['quantidade']}) + correção do erro à parte = R$ {duplo:.2f}  <-- devolve o erro de R$ 2.505 duas vezes.")
out.append('Linhas de compensação existentes nas notas da Bravo: ' + str([x['item'] for x in notas if x['cliente'] == 'Bravo Tecnologia']))
print('\n'.join(out)); open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'saidas', 'bravo_compensacao.txt'), 'w').write('\n'.join(out) + '\n')
