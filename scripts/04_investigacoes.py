"""Investigações pontuais que sustentam a análise (cada bloco responde uma pergunta)."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from regras import *
from collections import Counter

ev, pessoas, empresas, vinc, notas = carregar()
anul = cargas_anuladas(ev); ev_ok = [e for e in ev if e[0] not in anul]
VB = vigencias(ev_ok); VBx = vigencias(ev_ok, saida_inclusiva=False)

print('== 1. RH da Aurora: "baixei a base no dia 31 e deu 718; vocês cobraram 737"')
f31 = foto_sistema(ev, '2026-10-31 23:59:59'); f26 = foto_sistema(ev, '2026-10-26 09:00:00')
a31 = [k for k in f31 if k[1] == AURORA]; a26 = [k for k in f26 if k[1] == AURORA]
print('  foto sistema 26/10 09h (contagem):', len(a26), '| foto sistema 31/10 fim do dia:', len(a31))
saiu = set(a26) - set(a31); entrou = set(a31) - set(a26)
print('  saíram entre a contagem e o dia 31:', len(saiu), '| entraram:', len(entrou))
ev_s = [e for e in ev if (e[1], e[2]) in saiu and e[3] == 'saida' and '2026-10-26 09' < e[5] <= '2026-10-31 99']
print('  data_informada dessas saídas:', sorted(Counter(e[6] for e in ev_s).items()))
print('  posição real no dia 26 (com o que se sabe hoje):', len(ativos_no_dia({k: v for k, v in VB.items() if k[1] == AURORA}, date(2026, 10, 26))),
      '| com saída exclusiva:', len(ativos_no_dia({k: v for k, v in VBx.items() if k[1] == AURORA}, date(2026, 10, 26))))
print('  exemplos de pessoa_id que saíram com data <= 26/10 e foram cobradas:', sorted(e[1] for e in ev_s if e[6] <= '2026-10-26')[:5])

print('\n== 2. Sensibilidade à convenção da data de saída (inclusiva x exclusiva), contagem no dia 26')
for cl, cn in [('Aurora', [AURORA]), ('Estrela', ESTRELA)]:
    for comp in ['2026-08', '2026-09', '2026-10']:
        i = len(ativos_no_dia({k: v for k, v in VB.items() if k[1] in cn}, dia26(comp)))
        x = len(ativos_no_dia({k: v for k, v in VBx.items() if k[1] in cn}, dia26(comp)))
        print(f'  {cl} {comp}: inclusiva {i} | exclusiva {x}')

print('\n== 3. Bravo: vidas x titulares e compensação da cl. 4.4 (nunca aplicada nas notas)')
for comp in ['2026-08', '2026-09', '2026-10']:
    pre, _, _ = bravo(VB, pessoas, comp)
    cob = sum(D(str(n['quantidade'])) for n in notas if n['cliente'] == 'Bravo Tecnologia' and n['competencia'] == comp)
    ef = {c: bravo_efetivo(VB, pessoas, comp, c) for c in ['dia26', 'algum_dia', 'pro_rata']}
    print(f"  {comp}: cobrado antecipado {cob} | devido antecipado {pre[0][3]} | efetivo dia26 {ef['dia26']} | algum dia {ef['algum_dia']} | pró-rata {ef['pro_rata']:.2f}"
          f" | ajuste (dia26 - cobrado) = R$ {(ef['dia26'] - cob) * 15}")
print('  linhas de compensação nas notas da Bravo:', [n['item'] for n in notas if n['cliente'] == 'Bravo Tecnologia'])

print('\n== 4. Delta: carga desfeita de 600 titulares e efeito da faixa')
print('  eventos anulados:', len(anul), '| pessoas:', len({e[1] for e in ev if e[0] in anul}))
for comp in ['2026-08', '2026-09', '2026-10']:
    iv, _, s = delta(VB, pessoas, comp, 'volume'); ip, _, _ = delta(VB, pessoas, comp, 'progressiva')
    q = len(s); ini, fim = mes(comp)
    print(f'  {comp}: vidas >=1 dia {q} | volume R$ {iv[0][5]} | progressiva R$ {sum(i[5] for i in ip)}'
          f' | "penhasco": 5000 vidas = R$ 50000.00 vs 5001 vidas = R$ 45009.00')
    foto = foto_sistema(ev, [n for n in notas if n['cliente'] == 'Delta Benefícios' and n['competencia'] == comp][0]['contagem_em'])
    print(f'     ativos no dia 26 (foto) {sum(1 for k in foto if k[1]==DELTA)} | ativos no último dia do mês (hoje) {len(ativos_no_dia({k:v for k,v in VB.items() if k[1]==DELTA}, fim))}')
dp = Counter(e[5][:10] for e in ev if e[2] == DELTA and e[5] >= '2026-06-01' and e[0] not in anul)
print('  dias de processamento da Delta (>=50 eventos):', sorted((k, v) for k, v in dp.items() if v >= 50))

print('\n== 5. Grupo Cedro: transferência Lojas Sul -> Distribuição em out/26 e contagem por vínculo x pessoa')
sub = {k: v for k, v in VB.items() if k[1] in CEDRO}
for dia in [date(2026, 10, 12), date(2026, 10, 13), date(2026, 10, 14)]:
    a = ativos_no_dia(sub, dia)
    print(f'  {dia}: vínculos ativos {len(a)} | pessoas distintas {len({p for p, _ in a})}')
ini, fim = mes('2026-10'); mx_v = 0; dd = ini
while dd <= fim: mx_v = max(mx_v, len(ativos_no_dia(sub, dd))); dd += timedelta(days=1)
print('  máximo de out/26 contando vínculos:', mx_v, '(contando pessoas: ver 03_recalculo)')
for comp in ['2026-08', '2026-09', '2026-10']:
    it, _, _ = cedro(VB, pessoas, comp, 'maximo_por_empresa')
    print(f'  {comp} alternativa "máximo de cada CNPJ": ' + ', '.join(f'{i[3]}' for i in it), '= R$', sum(i[5] for i in it))

print('\n== 6. Estrela: atrasos frente ao prazo de 5 dias úteis (cl. 5.3) e efeito no dia 26')
late = [e for e in ev if e[2] in ESTRELA and e[5] >= '2026-06-01' and (d(e[5]) - d(e[6])).days > 7]
print('  eventos informados com mais de 7 dias corridos de atraso (aprox. > 5 dias úteis):', len(late), 'de',
      sum(1 for e in ev if e[2] in ESTRELA and e[5] >= '2026-06-01'))
for comp in ['2026-08', '2026-09', '2026-10']:
    K = [n for n in notas if n['cliente'] == 'Estrela Indústria' and n['competencia'] == comp][0]['contagem_em']
    A = vigencias(ev_ok, K)
    qa = len(ativos_no_dia({k: v for k, v in A.items() if k[1] in ESTRELA}, dia26(comp)))
    qb = len(ativos_no_dia({k: v for k, v in VB.items() if k[1] in ESTRELA}, dia26(comp)))
    print(f'  {comp}: dia 26 com o que se sabia na contagem {qa} | com o que se sabe hoje {qb}')
fil = {k for k in foto_sistema(ev, '2026-10-26 09:00:00') if k[1] == ESTRELA[1]}
print('  vidas da filial na foto de 26/10:', len(fil), '(somadas à matriz na nota única, como manda a cl. 5.1)')

print('\n== 7. Dependentes: plano diferente do titular ou ativo sem titular ativo, nos dias de apuração')
for comp in ['2026-08', '2026-09', '2026-10']:
    a = ativos_no_dia(VB, dia26(comp)); orf = dif = 0; ex = []
    for (p, cn), pl in a.items():
        t, tit = pessoas[p]
        if t != 'dependente': continue
        if (tit, cn) not in a: orf += 1; ex.append(p)
        elif a[(tit, cn)] != pl: dif += 1
    print(f'  {comp}: dependentes sem titular ativo {orf} | plano diferente do titular {dif} | ex. {ex[:3]}')

print('\n== 8. Reativações e entradas com data informada antiga (fora as cargas anuladas)')
ent = Counter((e[1], e[2]) for e in ev_ok if e[3] == 'entrada')
re = Counter(empresas[k[1]][1] for k, n in ent.items() if n > 1)
print('  vínculos reativados (mais de uma entrada):', dict(re), '| ex.:', [k[0] for k, n in ent.items() if n > 1][:3])

print('\n== 9. Contagem feita antes do dia contratual (fim de semana) — eventos perdidos')
for n in notas:
    if n['item'] in ('Mensalidade Plano Plus',): continue
    if n['contagem_em'][8:10] != '26':
        print(f"  {n['nota_id']} {n['cliente']} comp {n['competencia']}: contagem em {n['contagem_em']} (contrato pede dia 26)")
