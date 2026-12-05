"""Revisão do D3, ponto 3: detector que decide na chegada do lote, só com o histórico anterior.

Avaliação honesta: a base tem UM caso positivo conhecido (a carga da Delta de 07/10/2026). Os testes medem que ele
é pego sem olhar o futuro e que os outros 2.516 lotes de cliente não são marcados; não medem recall em geral.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime

import pytest

from billing.base import BaseVidas
from billing.base.detector_chegada import (HistoricoCliente, Impacto, avaliar_base, avaliar_chegada)

DELTA = "carga_rh:Delta Benefícios:2026-10-07"


@pytest.fixture(scope="module")
def avaliacoes(base_real):
    return avaliar_base(base_real)


def test_so_a_carga_delta_e_suspeita_no_historico_inteiro(avaliacoes):
    suspeitos = [a.lote_id for a in avaliacoes if a.suspeito]
    assert suspeitos == [DELTA]
    assert len(avaliacoes) == 2517                     # lotes de cliente; o lote do suporte não passa pelo detector
    assert all(not a.lote_id.startswith("suporte_medipreco") for a in avaliacoes)


def test_carga_delta_tem_os_dois_sinais_de_anomalia(avaliacoes):
    a = next(a for a in avaliacoes if a.lote_id == DELTA)
    assert a.anomalias == ["retroatividade", "composicao"]
    assert a.amplificadores == ["tamanho", "repeticao"]
    assert a.medidas["fracao_retroativa"] == 1.0 and a.medidas["fracao_novas"] == 1.0


def test_sem_olhar_o_futuro(base_real):
    """A mesma avaliação sai de uma base cortada antes da reversão do suporte (09/10): nada depois do lote conta."""
    corte = datetime(2026, 10, 7, 23, 59)
    passado = BaseVidas([e for e in base_real.eventos if e.processado_em <= corte], base_real.pessoas,
                        base_real.cliente_do_cnpj, [], [])
    a = next(a for a in avaliar_base(passado) if a.lote_id == DELTA)
    assert a.suspeito and a.anomalias == ["retroatividade", "composicao"]


def test_nenhum_sinal_sozinho_decide(avaliacoes):
    """Lote grande (crescimento da Delta, transferências do Cedro) tem amplificador e nenhuma anomalia."""
    combos = Counter(tuple(k for k, v in a.sinais.items() if v) for a in avaliacoes if not a.suspeito)
    assert set(combos) == {(), ("tamanho",), ("tamanho", "repeticao")}


@pytest.mark.parametrize("tirar", ["retroatividade", "composicao"])
def test_uma_anomalia_mais_um_amplificador_ainda_pega(avaliacoes, tirar):
    """Ablação: a carga Delta continua suspeita sem qualquer um dos dois sinais de anomalia."""
    import copy
    a = copy.deepcopy(next(a for a in avaliacoes if a.lote_id == DELTA))
    a.sinais = {**a.sinais, tirar: False}
    assert a.suspeito


@dataclass
class Ev:
    pessoa_id: str
    tipo: str
    informado_em: date


def _hist(entradas=60, saidas=40, lotes=12, tam=3, pessoas=()):
    h = HistoricoCliente()
    h.tamanhos = [tam] * lotes
    h.tipos = Counter({"entrada": entradas, "saida": saidas})
    h.pessoas = set(pessoas)
    return h


AGORA = datetime(2026, 11, 13, 10)


def test_transferencia_de_pessoas_conhecidas_nao_e_composicao_anomala():
    conhecidas = [f"P{i}" for i in range(30)]
    evs = [Ev(p, "entrada", date(2026, 11, 10)) for p in conhecidas]
    a = avaliar_chegada("L", "X", evs, AGORA, _hist(pessoas=conhecidas))
    assert not a.sinais["composicao"] and not a.suspeito


def test_admissao_em_massa_de_gente_nova_e_em_dia_so_e_grande():
    evs = [Ev(f"N{i}", "entrada", date(2026, 11, 10)) for i in range(30)]
    a = avaliar_chegada("L", "X", evs, AGORA, _hist(entradas=100, saidas=0))   # cliente que só admite
    assert a.anomalias == [] and a.amplificadores == ["tamanho"] and not a.suspeito


def test_retroativo_que_cruza_faixa_e_suspeito_mesmo_pequeno():
    evs = [Ev(f"N{i}", "entrada", date(2025, 1, 10)) for i in range(12)]
    imp = Impacto(4995, 5007, "49950.00", "45063.00", cruza_faixa=True)
    a = avaliar_chegada("L", "X", evs, AGORA, _hist(tam=10), imp)
    assert a.anomalias == ["retroatividade"] and a.amplificadores == ["impacto"] and a.suspeito
    assert any("atravessando uma faixa de preço" in m for m in a.motivos)


def test_retroativo_sozinho_e_pequeno_nao_e_suspeito():
    evs = [Ev(f"N{i}", "saida", date(2025, 1, 10)) for i in range(12)]
    a = avaliar_chegada("L", "X", evs, AGORA, _hist(tam=10), Impacto(100, 88, "1000.00", "990.00", False))
    assert a.anomalias == ["retroatividade"] and not a.suspeito
