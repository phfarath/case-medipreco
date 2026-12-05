"""Conciliação v2: decompõe cada linha de nota em componentes temporais e mostra divergência bruta e líquida.
Sinal: diferença = (valor da etapa seguinte) - (valor da etapa anterior). Positivo = cobrou de menos.
  C        cobrado
  P        processo reproduzido: foto em contagem_em, com a base de cálculo do contrato (titulares na Bravo)
  R_corte  regra do contrato com o conhecimento em contagem_em (nos contratos mensais, o resto do mês é ESTIMADO como 'nada muda')
  R_emis   regra do contrato com o conhecimento disponível na emissão (data_emissao 00:00) - o máximo legítimo sem retroativo
  R_hoje   regra do contrato com o conhecimento da extração (13/11)
Componentes: E_exec = P-C | D_metodo = R_corte-P | D_janela = R_emis-R_corte | D_retro = R_hoje-R_emis
Cada componente roda na grade de hipóteses do cliente; 'objetivo' = mesmo valor em toda a grade."""
import sys, os, json, itertools; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from regras_v2 import *
from collections import defaultdict

ev, pessoas, empresas, vinc, notas = carregar()
EXTR = EXTRACAO

linhas = defaultdict(lambda: {'C': D(0)})
for n in notas:
    if n['cliente'] == 'Aurora Logística': k = 'Base' if 'Base' in n['item'] else 'Plus'
    elif n['cliente'] == 'Grupo Cedro': k = n['cnpj_tomador']
    else: k = 'nota'
    L = linhas[(n['cliente'], n['competencia'], k)]
    L['C'] += D(str(n['valor_item'])); L['nota'] = n['nota_id']; L['contagem'] = n['contagem_em']
    L['emissao'] = n['data_emissao'] + ' 00:00:00'

def combos(cliente):
    g = GRADE[cliente]; ks = list(g)
    for vals in itertools.product(*[g[k] for k in ks]):
        h = dict(DEFAULT); h.update(dict(zip(ks, vals))); yield h

COMP = ['E_exec', 'D_metodo', 'D_janela', 'D_retro']
res = {}
memo = {}
def calc(fn, cl, comp, K, h=None):
    key = (fn, cl, comp, K, tuple(sorted(h.items())) if h else None)
    if key not in memo:
        memo[key] = processo(cl, comp, ev, K, pessoas) if fn == 'P' else regra(cl, comp, ev, K, pessoas, h)
    return memo[key]

for (cl, comp, k), L in sorted(linhas.items()):
    por_h = []
    for h in combos(cl):
        Kp = L['contagem']
        if h['corte'] == 'util_anterior': pass  # a contagem real já foi no útil anterior quando o 26 caiu no fim de semana
        P = calc('P', cl, comp, Kp)[k][2]
        Rc = calc('R', cl, comp, L['contagem'], h)[k][2]
        Re = calc('R', cl, comp, L['emissao'], h)[k][2]
        Rh = calc('R', cl, comp, EXTR, h)[k][2]
        por_h.append((h, dict(P=P, R_corte=Rc, R_emis=Re, R_hoje=Rh, E_exec=P - L['C'], D_metodo=Rc - P,
                               D_janela=Re - Rc, D_retro=Rh - Re)))
    dflt = next(v for h, v in por_h if all(h[x] == DEFAULT[x] for x in DEFAULT))
    rng = {c: (min(v[c] for _, v in por_h), max(v[c] for _, v in por_h)) for c in COMP + ['R_emis', 'R_hoje']}
    res[(cl, comp, k)] = dict(L, **dflt, faixa=rng)

def fmt(x): return f'{x:>10.2f}'
out = []
out.append('Linha (cliente comp chave nota) | C cobrado | E_exec | D_metodo | D_janela | (R_emis) | D_retro | (R_hoje)   [faixa de hipóteses quando varia]')
for (cl, comp, k), r in res.items():
    tag = []
    for c in COMP:
        lo, hi = r['faixa'][c]
        if lo != hi: tag.append(f'{c}∈[{lo:.2f};{hi:.2f}]')
    kk = k if len(k) < 6 else k[-8:]
    out.append(f"{cl[:12]:12} {comp} {kk:8} {r['nota']} | {fmt(r['C'])} | {fmt(r['E_exec'])} | {fmt(r['D_metodo'])} | {fmt(r['D_janela'])} | ({fmt(r['R_emis'])}) | {fmt(r['D_retro'])} | ({fmt(r['R_hoje'])})  " + ' '.join(tag))

def agrega(filtro=lambda key: True):
    s = {}
    for c in COMP + ['TOTAL_emis', 'TOTAL_hoje']:
        vals = []
        for key, r in res.items():
            if not filtro(key): continue
            v = r['R_emis'] - r['C'] if c == 'TOTAL_emis' else r['R_hoje'] - r['C'] if c == 'TOTAL_hoje' else r[c]
            vals.append(v)
        s[c] = dict(liquido=sum(vals), positivo=sum(v for v in vals if v > 0), negativo=sum(v for v in vals if v < 0),
                    bruto=sum(abs(v) for v in vals), linhas_afetadas=sum(1 for v in vals if v != 0))
    return s

out.append('\nAGREGADO (hipóteses-padrão: ' + ', '.join(f'{a}={b}' for a, b in DEFAULT.items()) + ')')
out.append('componente | líquido | a cobrar (+) | a devolver (-) | bruto |linhas| linhas afetadas')
for c, s in agrega().items():
    out.append(f"{c:10} | {s['liquido']:>10.2f} | {s['positivo']:>10.2f} | {s['negativo']:>10.2f} | {s['bruto']:>10.2f} | {s['linhas_afetadas']}")
out.append(f"Total cobrado: {sum(r['C'] for r in res.values()):.2f} | Σ R_emis: {sum(r['R_emis'] for r in res.values()):.2f} | Σ R_hoje: {sum(r['R_hoje'] for r in res.values()):.2f}")
out.append('\nPOR CLIENTE (líquido / bruto) de R_emis - C:')
for cl in CLIENTE_CNPJS:
    s = agrega(lambda key, cl=cl: key[0] == cl)
    out.append(f"  {cl:18} emissão: líq {s['TOTAL_emis']['liquido']:>10.2f} bruto {s['TOTAL_emis']['bruto']:>10.2f} | retro: líq {s['D_retro']['liquido']:>9.2f} bruto {s['D_retro']['bruto']:>9.2f}")
print('\n'.join(out))
here = os.path.dirname(os.path.abspath(__file__))
open(os.path.join(here, '..', 'saidas', 'conciliacao_v2.txt'), 'w').write('\n'.join(out) + '\n')
json.dump([dict(cliente=k[0], competencia=k[1], linha=k[2], **{a: (str(b) if isinstance(b, D) else b) for a, b in v.items() if a != 'faixa'},
                faixa={a: [str(x) for x in b] for a, b in v['faixa'].items()}) for k, v in res.items()],
          open(os.path.join(here, '..', 'saidas', 'conciliacao_v2.json'), 'w'), ensure_ascii=False, indent=1)

# --- Faixa por cliente: cada combinação de hipóteses vale para o cliente inteiro (cenários coerentes) ---
out2 = ['\nFAIXA POR CLIENTE (cenários coerentes de hipóteses): R_emis - C e R_hoje - C, líquido e bruto por linha']
tot_lo = defaultdict(D); tot_hi = defaultdict(D)
for cl in CLIENTE_CNPJS:
    cen = []
    for h in combos(cl):
        le, lh = [], []
        for (c2, comp, k), L in linhas.items():
            if c2 != cl: continue
            Re = calc('R', cl, comp, L['emissao'], h)[k][2]; Rh = calc('R', cl, comp, EXTR, h)[k][2]
            le.append(Re - L['C']); lh.append(Rh - L['C'])
        cen.append((h, sum(le), sum(abs(x) for x in le), sum(lh), sum(abs(x) for x in lh)))
    for i, nome in [(1, 'emis_liq'), (2, 'emis_bruto'), (3, 'hoje_liq'), (4, 'hoje_bruto')]:
        tot_lo[nome] += min(c[i] for c in cen); tot_hi[nome] += max(c[i] for c in cen)
    out2.append(f"  {cl:18} emissão líq [{min(c[1] for c in cen):>9.2f};{max(c[1] for c in cen):>9.2f}] bruto [{min(c[2] for c in cen):>9.2f};{max(c[2] for c in cen):>9.2f}]"
                f" | hoje líq [{min(c[3] for c in cen):>9.2f};{max(c[3] for c in cen):>9.2f}] bruto [{min(c[4] for c in cen):>9.2f};{max(c[4] for c in cen):>9.2f}]  ({len(cen)} cenários)")
out2.append('  TOTAL ' + ' | '.join(f"{n} [{tot_lo[n]:.2f};{tot_hi[n]:.2f}]" for n in tot_lo))
obj = [(key, c, r[c]) for key, r in res.items() for c in COMP if r['faixa'][c][0] == r['faixa'][c][1] and r[c] != 0]
out2.append('\nCOMPONENTES OBJETIVOS (mesmo valor em toda a grade de hipóteses do cliente, ≠ 0):')
for key, c, v in obj: out2.append(f"  {key[0][:12]} {key[1]} {key[2][-8:]} {res[key]['nota']} {c} = {v:.2f}")
print('\n'.join(out2))
open(os.path.join(here, '..', 'saidas', 'conciliacao_v2.txt'), 'a').write('\n'.join(out2) + '\n')
