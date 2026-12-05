"""Gera saidas/d1_motor.txt: cada contrato x competência, na emissão e hoje, com memória, hipóteses e hash."""
from datetime import datetime
from pathlib import Path

from billing.base import EXTRACAO, carregar_base, carregar_notas, pontuar_lotes
from billing.core import calcular, carregar_contratos, compensacao_bravo, diferenca
from billing.core.dinheiro import brl

base, contratos, notas = carregar_base(), carregar_contratos(), carregar_notas()
emissao = {}
for n in notas:
    emissao.setdefault((n["cliente"], n["competencia"]), datetime.fromisoformat(n["data_emissao"]))
out = ["D1: motor determinístico sobre a base do kit (hipóteses padrão do refinamento v2)", ""]
out.append("Lotes sinalizados pelo detector (só sinal; anular é ato humano):")
for s in pontuar_lotes(base.com_anulacoes([]))[:3]:
    out.append(f"  {s.lote_id}: {s.eventos} eventos, pontuação {s.pontuacao} {'SUSPEITO' if s.suspeito else ''} | " + "; ".join(s.motivos))
out.append(f"Anulações explícitas carregadas: {[a.anulacao_id for a in base.anulacoes]}")
out.append("")
for (cli, comp), K_em in sorted(emissao.items()):
    c = contratos[cli]
    em, hoje = calcular(c, comp, K_em, base), calcular(c, comp, EXTRACAO, base)
    aj = diferenca(em, hoje)
    out.append(f"## {cli} {comp}: emissão ({K_em:%d/%m}) {brl(em.total)} | hoje {brl(hoje.total)} | ajuste {brl(aj['total'])}")
    out += ["   " + m for m in hoje.memoria]
    out.append(f"   hash do resultado (hoje): {hoje.hash_resultado[:16]}… definitivo: {hoje.definitivo}")
    out.append("")
r = compensacao_bravo(contratos["Bravo Tecnologia"], "2026-09", base, 499, datetime(2026, 8, 27), datetime(2026, 10, 27))
out.append("## Bravo 2026-09, cl. 4.4 + correção de erro")
out += ["   " + m for m in r.memoria]
destino = Path(__file__).resolve().parents[1] / "saidas" / "d1_motor.txt"
destino.write_text("\n".join(out) + "\n", encoding="utf-8")
print("\n".join(out[:12])); print("...", destino)
