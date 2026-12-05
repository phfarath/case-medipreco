"""Teste diferencial: o motor novo contra o protótipo do v2 (scripts/regras_v2.py) em toda a grade de hipóteses,
três competências e três instantes de conhecimento (antes, no instante e depois da anulação da Delta).
Duas implementações independentes que concordam em 288 casos reduzem a chance de erro nas duas."""
import itertools
import sys
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import regras_v2 as v2  # noqa: E402
from base import carregar as carregar_v2  # noqa: E402

from billing.core import calcular  # noqa: E402

EV, PESSOAS, *_ = carregar_v2()
KS = ["2026-10-08 00:00:00", "2026-10-09 16:05:00", "2026-11-13 00:00:00"]
COMPS = ["2026-08", "2026-09", "2026-10"]
NOMES = {"saida": ("saida", {"incl": "inclusiva", "excl": "exclusiva"}), "contagem_cedro": ("contagem", None),
         "corte": ("corte", None), "faixa": ("faixa", None), "divisor": ("divisor", None), "rateio": ("rateio", None)}


def casos():
    for cliente, grade in v2.GRADE.items():
        chaves = list(grade)
        for combo in itertools.product(*(grade[k] for k in chaves)):
            h = dict(v2.DEFAULT, **dict(zip(chaves, combo)))
            for comp in COMPS:
                for K in KS:
                    yield pytest.param(cliente, h, comp, K, id=f"{cliente[:6]}-{comp}-{K[:10]}-" + "-".join(map(str, combo)))


def traduz(cliente, h):
    out = {}
    for k in v2.GRADE[cliente]:
        if k == "anulacao":
            continue
        nome, mapa = NOMES[k]
        out[nome] = mapa[h[k]] if mapa else h[k]
    if cliente == "Grupo Cedro":
        out["desempate_transferencia"] = "ordem_cnpj"   # é a regra que o v2 aplica no dia da transferência
    return out


@pytest.mark.parametrize("cliente, h, comp, K", list(casos()))
def test_motor_igual_ao_v2(contratos, base_real, cliente, h, comp, K):
    esperado = v2.regra(cliente, comp, EV, K, PESSOAS, h)
    base = base_real if h["anulacao"] == "confirmada" else base_real.com_anulacoes([])
    r = calcular(contratos[cliente], comp, datetime.fromisoformat(K), base, traduz(cliente, h))
    if cliente == "Aurora Logística":
        obtido = {l.item.removeprefix("Mensalidade Plano "): (int(l.quantidade), l.valor) for l in r.linhas}
    elif cliente == "Grupo Cedro":
        obtido = {l.cnpj_tomador: (int(l.quantidade), l.valor) for l in r.linhas}
    else:
        obtido = {"nota": (int(r.linhas[0].quantidade), r.linhas[0].valor)}
    assert obtido == {k: (int(q), D(v).quantize(D("0.01"))) for k, (q, _, v) in esperado.items()}
