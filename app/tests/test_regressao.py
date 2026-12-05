"""Regressão e valores de ouro sobre a base real do kit (refinamento v2, seção 9.3)."""
from datetime import datetime
from decimal import Decimal as D

import pytest

from billing.base import EXTRACAO, pontuar_lotes
from billing.core import calcular, compensacao_bravo, reproduzir_nota


def test_reproduz_27_de_28_linhas_e_a_bravo_de_setembro_diverge_2505(contratos, base_real, notas):
    r = [reproduzir_nota(n, contratos[n["cliente"]], base_real) for n in notas]
    assert len(r) == 28
    erradas = [x for x in r if x["diferenca"] != 0]
    assert [x["nota_id"] for x in erradas] == ["NF-01187"]
    assert (erradas[0]["cobrado_q"], erradas[0]["reproduzido_q"]) == (499, 332)
    assert erradas[0]["diferenca"] == D("-2505.00")


@pytest.mark.parametrize("comp, com_anulacao, sem_anulacao", [
    ("2026-08", 5280, 5880), ("2026-09", 5115, 5715), ("2026-10", 5055, 5655)])
def test_delta_hoje_com_e_sem_anulacao(contratos, base_real, comp, com_anulacao, sem_anulacao):
    c = contratos["Delta Benefícios"]
    assert calcular(c, comp, EXTRACAO, base_real).linha().quantidade == com_anulacao
    assert calcular(c, comp, EXTRACAO, base_real.com_anulacoes([])).linha().quantidade == sem_anulacao


def test_anulacao_delta_so_vale_depois_de_conhecida(contratos, base_real):
    c = contratos["Delta Benefícios"]
    antes = calcular(c, "2026-10", datetime(2026, 10, 9, 16, 4), base_real)
    depois = calcular(c, "2026-10", datetime(2026, 10, 9, 16, 5), base_real)
    assert antes.lotes_anulados == [] and len(depois.lotes_anulados) == 2
    assert antes.linha().quantidade - depois.linha().quantidade == 600


def test_bravo_setembro_compensa_uma_vez_so(contratos, base_real):
    r = compensacao_bravo(contratos["Bravo Tecnologia"], "2026-09", base_real, cobrado=499,
                          emissao_em=datetime(2026, 8, 27), efetivo_em=datetime(2026, 10, 27))
    assert (r.devido, r.efetivo) == (333, 336)
    assert r.correcao_erro == D("-2490.00") and r.compensacao_44 == D("45.00")
    assert r.total == D("-2445.00")
    duplo = (r.efetivo - r.cobrado) * r.preco + r.correcao_erro       # 4.4 contra o cobrado: erro devolvido 2x
    assert duplo == D("-4935.00") and duplo != r.total


def test_detector_aponta_so_a_carga_delta_e_nao_anula_nada(base_real):
    sem = base_real.com_anulacoes([])
    suspeitos = [s for s in pontuar_lotes(sem) if s.suspeito]
    assert [s.lote_id for s in suspeitos] == ["carga_rh:Delta Benefícios:2026-10-07"]
    assert suspeitos[0].revertido == 1.0
    assert sem.lotes_anulados(EXTRACAO) == set()          # sinalizar não é anular (DA-2)


def test_calculo_traz_memoria_e_hipoteses(contratos, base_real):
    r = calcular(contratos["Grupo Cedro"], "2026-10", EXTRACAO, base_real)
    assert any("cl. 6.2" in m for m in r.memoria) and any("cl. 6.3" in m for m in r.memoria)
    assert r.hipoteses_usadas == {"contagem": "pessoas", "desempate_transferencia": "destino",
                                  "rateio": "dia_do_maximo", "saida": "inclusiva"}
