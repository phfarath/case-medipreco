"""D2: gera saidas/d2_conciliacao.txt e saidas/d2_fechamento_ajustes.txt e confere contra os scripts de investigação
(scripts/06_conciliacao_v2.py -> saidas/conciliacao_v2.json; scripts/07_bravo_compensacao.py -> saidas/bravo_compensacao.txt).
Sai com código 1 se algum valor divergir."""
import os

# Relatório de demonstração: segredos fixos do ambiente de teste, para que as referências opacas do arquivo
# gerado sejam as mesmas a cada execução. Em dev os segredos são sorteados por processo.
os.environ.setdefault("MEDIPRECO_AMBIENTE", "teste")

import json
import re
import sys
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path

from billing.ajustes import ServicoAjustes
from billing.base import EXTRACAO, carregar_base, carregar_notas
from billing.conciliacao import COMPONENTES, conciliar, registrar_no_rastreador
from billing.core import calcular, carregar_contratos, compensacao_bravo
from billing.core.contratos import carregar_clausulas
from billing.fechamento import Repositorio, ServicoFechamento
from billing.acesso import Escopo, organizacoes
from billing.rastreio import Rastreador

SAIDAS = Path(__file__).resolve().parents[1] / "saidas"
base, contratos, notas = carregar_base(), carregar_contratos(), carregar_notas()
falhas: list[str] = []


def confere(rotulo, nosso, deles):
    if D(str(nosso)) != D(str(deles)):
        falhas.append(f"{rotulo}: D2 {nosso} ≠ investigação {deles}")


# ---------------- 1. conciliação ----------------
# leitura com escopo explícito da equipe interna (todas as organizações listadas, sem curinga)
rast = Rastreador(contratos, base, notas, carregar_clausulas()).visao(
    Escopo("rodar_d2", frozenset(organizacoes(contratos)), sessao="rodar_d2"))
conc = conciliar(notas, contratos, base, registrar=rast.registrar)
registrar_no_rastreador(rast, conc, base, contratos)
v2 = {(x["cliente"], x["competencia"], x["linha"]): x for x in json.loads((SAIDAS / "conciliacao_v2.json").read_text())}
out = ["D2: conciliação das 28 linhas de nota (hipóteses padrão), conferida linha a linha com scripts/06", "",
       "linha | C | E_exec | D_metodo | D_janela | (R_emis) | D_retro | (R_hoje) | componentes objetivos | ref"]
for l in conc.linhas:
    n, x = l.nota, v2[(l.nota.cliente, l.nota.competencia, l.nota.chave)]
    for k in ("P", "R_corte", "R_emis", "R_hoje"):
        confere(f"{n.nota_id}/{n.chave} {k}", getattr(l, k), x[k])
    for k in COMPONENTES:
        confere(f"{n.nota_id}/{n.chave} {k}", l.componentes[k].valor, x[k])
    obj = [k for k, c in l.componentes.items() if c.valor and c.objetivo]
    out.append(f"{n.cliente[:12]:12} {n.competencia} {n.chave[-8:]:>8} {n.nota_id} | {l.C:>10} | "
               + " | ".join(f"{l.componentes[k].valor:>9}" for k in ("E_exec", "D_metodo", "D_janela"))
               + f" | ({l.R_emis:>9}) | {l.componentes['D_retro'].valor:>9} | ({l.R_hoje:>9}) | {','.join(obj) or '-'} | {l.ref}")
out += ["", "AGREGADO: componente | líquido | a cobrar | a devolver | bruto | linhas afetadas"]
esperado = {"E_exec": ("-2505.00", "2505.00"), "D_metodo": ("780.74", "2648.80"), "D_janela": ("-111.96", "212.60"),
            "D_retro": ("-5178.72", "9410.28"), "total_emissao": ("-1836.22", "5333.56"),
            "total_hoje": ("-7014.94", "13932.42")}   # saidas/conciliacao_v2.txt, bloco AGREGADO
for nome, (liq, bruto) in esperado.items():
    a = conc.agregado(nome)
    confere(f"agregado {nome} líquido", a.liquido, liq)
    confere(f"agregado {nome} bruto", a.bruto, bruto)
    out.append(f"{nome:13} | {a.liquido:>10} | {a.a_cobrar:>9} | {a.a_devolver:>10} | {a.bruto:>9} | {a.linhas_afetadas}")
t = conc.totais
for k, v in {"cobrado": "233561.50", "R_emis": "231725.28", "R_hoje": "226546.56"}.items():
    confere(f"Σ {k}", t[k], v)
out.append(f"Σ cobrado {t['cobrado']} | Σ R_emis {t['R_emis']} | Σ R_hoje {t['R_hoje']}")
out += ["", "Componentes objetivos (mesmo valor em toda a grade de hipóteses que afeta a linha):"]
out += [f"  {l.ref_componente(c.nome)}: {c.valor} -> {c.quem_resolve}" for l, c in conc.objetivos()]

# navegação de uma cobrança até cláusula, parâmetros, vidas e eventos (versão que o agente veria)
l = next(x for x in conc.linhas if x.nota.nota_id == "NF-01313")
comp = rast.resolver(l.ref_componente("D_retro"))
trilha = rast.para_agente(rast.caminho(comp["para"], max_vidas=2))
out += ["", f"Navegação: {l.ref_componente('D_retro')} -> {comp['para']} (versão para o agente, pessoas opacas)",
        json.dumps(trilha, ensure_ascii=False, indent=1, default=str)[:4000]]
(SAIDAS / "d2_conciliacao.txt").write_text("\n".join(out) + "\n", encoding="utf-8")

# ---------------- 2. fechamento e ajustes ----------------
relogio = iter(datetime(2026, 12, 5, 9, m) for m in range(60))
repo = Repositorio(":memory:")
fech = ServicoFechamento(repo, list(contratos.values()), relogio=lambda: next(relogio))
# nota de dezembro que vai receber a correção da Bravo (sintética: o kit termina em novembro)
nota_dez = {"nota_id": "NF-nova-bravo", "cliente": "Bravo Tecnologia", "tomador": "Bravo Tecnologia",
            "cnpj_tomador": contratos["Bravo Tecnologia"].cnpjs[0], "competencia": "2026-12",
            "data_emissao": "2026-11-27", "contagem_em": "2026-11-26 09:00:00", "item": "Mensalidade antecipada",
            "base_calculo": "titulares", "quantidade": 0, "valor_unitario": "0.00", "valor_item": "0.00",
            "observacao": "sintética"}
aj = ServicoAjustes(repo, contratos, fech, notas=notas + [nota_dez], relogio=lambda: next(relogio))
out = ["D2: fechamento congelado, ajustes com aprovação humana e compensação da Bravo (conferido com scripts/07)", ""]

f = fech.propor("CT-DELTA", 1, "2026-10", datetime(2026, 11, 2), base, "operacao")
f = fech.aprovar(f.id, "financeiro", f.params_hipotese_assinados)
rep = fech.reproduzir(f.id, base)
confere("Delta 2026-10 congelado", f.total, l.R_emis)
out += [f"{f.id}: {f.status}, total {f.total}, hipóteses assinadas {f.params_hipotese_assinados}",
        f"  hash_entrada {f.hash_entrada[:16]}… hash_resultado {f.hash_resultado[:16]}… hash_memoria {f.hash_memoria[:16]}…",
        f"  reproduzido com a mesma base: {rep.model_dump(mode='json')}"]
r = aj.propor_retroativo(f.id, EXTRACAO, base, "operacao")
confere("retroativo Delta 2026-10", r.valor, l.componentes["D_retro"].valor)
out += [f"{r.id} ({r.componente}): {r.valor} | {r.motivo} | hipóteses {r.hipoteses}",
        f"  de novo com o mesmo conhecimento: {aj.propor_retroativo(f.id, EXTRACAO, base, 'operacao').id}",
        f"  calcular de novo hoje: {calcular(contratos['Delta Benefícios'], '2026-10', EXTRACAO, base).total}", ""]

bravo = compensacao_bravo(contratos["Bravo Tecnologia"], "2026-09", base, 499, datetime(2026, 8, 27), datetime(2026, 10, 27))
parcelas = aj.propor_bravo(bravo, "NF-01187", "operacao")
repetidas = aj.propor_bravo(bravo, "NF-01187", "outra-pessoa")
saldo = aj.saldo("CT-BRAVO", "2026-09")
txt07 = (SAIDAS / "bravo_compensacao.txt").read_text()
m = re.search(r"Set/26: compensação 4.4 contra o antecipado DEVIDO.*?R\$ (-?[\d.]+)", txt07)
duplo = re.search(r"Set/26: compensação 4.4 calculada contra o COBRADO.*?R\$ (-?[\d.]+)", txt07)
confere("Bravo set saldo", saldo, m.group(1))
if saldo == D(duplo.group(1)):
    falhas.append("Bravo set: saldo igual ao da dupla devolução")
out += ["Bravo 2026-09 (NF-01187):"] + [f"  {p.id} ({p.componente}): {p.valor} | {p.motivo}" for p in parcelas]
out += [f"  repetir a proposta devolve {[p.id for p in repetidas]}",
        f"  saldo {saldo} (scripts/07: {m.group(1)}; dupla devolução seria {duplo.group(1)})"]
for p in parcelas:
    aj.aprovar(p.id, "financeiro", p.hipoteses)
aj.aplicar(parcelas[0].id, "NF-nova-bravo")
aj.registrar_no_rastreador(rast)
out += ["", "Ajuste visto pelo rastreador:", json.dumps(rast.resolver(parcelas[0].ref), ensure_ascii=False, indent=1, default=str)]
out += ["", "Conferência: " + ("OK, tudo bate com os scripts de investigação" if not falhas else "FALHOU")] + falhas
(SAIDAS / "d2_fechamento_ajustes.txt").write_text("\n".join(out) + "\n", encoding="utf-8")
print("\n".join(out[-1 - len(falhas):]))
sys.exit(1 if falhas else 0)
