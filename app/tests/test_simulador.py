"""Revisão do D3, ponto 1: simulador comercial da Delta (faixa por volume x progressiva).

Os números esperados saem da cl. 7.1 escrita à mão (R$10 até 5.000, R$9 até 10.000, R$8 acima), não do motor.
"""
from __future__ import annotations

from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from api.app import criar_app
from billing.core.simulador import SemFaixa, simular


@pytest.fixture
def delta(contratos):
    return contratos["Delta Benefícios"]


def total(s, q, alt):
    return next(p.totais[alt] for p in s.pontos if p.quantidade == q)


def test_leituras_da_clausula_vem_do_contrato(delta):
    s = simular(delta, 0, 0)
    assert s.alternativas == ["volume", "progressiva"] and s.valor_usado == "volume"
    assert s.status == "hipotese" and "7.1" in s.fonte


@pytest.mark.parametrize("q,volume,progressiva", [
    (4913, "49130.00", "49130.00"),            # Delta out/2026 sem a carga anulada (fechamento do D2)
    (5000, "50000.00", "50000.00"),
    (5001, "45009.00", "50009.00"),            # degrau: 5.001 vidas custam R$ 4.991 menos que 5.000 por volume
    (5513, "49617.00", "54617.00"),            # out/2026 se a carga de 600 tivesse ficado
    (10001, "80008.00", "95008.00"),
])
def test_totais_por_leitura(delta, q, volume, progressiva):
    s = simular(delta, q, q)
    assert total(s, q, "volume") == D(volume)
    assert total(s, q, "progressiva") == D(progressiva)
    assert s.pontos[0].diferenca == D(volume) - D(progressiva)


def test_degrau_por_volume_e_ate_onde_ele_vai(delta):
    s = simular(delta, 0, 0)
    d5k = s.degraus["volume"][0]
    assert (d5k.limite, d5k.total_no_limite, d5k.total_logo_depois) == (5000, D("50000.00"), D("45009.00"))
    # 5.556 x 9 = 50.004 > 50.000: entre 5.001 e 5.555 vidas o cliente paga menos que com 5.000
    assert d5k.volta_a_passar_em == 5556 and d5k.vidas_mais_baratas == 555
    assert s.degraus["volume"][1].volta_a_passar_em == 11251          # 11.251 x 8 = 90.008 > 90.000
    assert all(d.volta_a_passar_em is None for d in s.degraus["progressiva"])   # progressiva não tem degrau


def test_progressiva_nunca_diminui_com_mais_vidas(delta):
    s = simular(delta, 0, 12000, 37)
    tot = [p.totais["progressiva"] for p in s.pontos]
    assert tot == sorted(tot)


def test_limites_de_entrada(delta, contratos):
    with pytest.raises(ValueError):
        simular(delta, 10, 5)
    with pytest.raises(ValueError):
        simular(delta, 0, 100000, 1)
    sem = next(c for c in contratos.values() if "faixas" not in c.params)
    with pytest.raises(SemFaixa):
        simular(sem, 0, 10)


def test_rota_do_studio(base_real, contratos, notas, conciliacao_real):
    from api.servicos import Estado
    est = Estado(base=base_real, contratos=contratos, notas=notas, conciliacao=conciliacao_real)
    api = TestClient(criar_app(est))
    tok = lambda u: {"Authorization": "Bearer " + api.post("/api/sessao", json={"usuario": u}).json()["token"]}
    cid = contratos["Delta Benefícios"].contrato_id
    r = api.get(f"/api/studio/simulador/{cid}?de=5000&ate=5001&passo=1&extras=5513", headers=tok("op.ana"))
    assert r.status_code == 200, r.text
    j = r.json()
    assert [p["quantidade"] for p in j["pontos"]] == [5000, 5001, 5513] and "nada aqui é cobrado" in j["aviso"]
    # o RH não vê o Studio; e não existe parâmetro de preço para mandar
    assert api.get(f"/api/studio/simulador/{cid}", headers=tok("rh.delta")).status_code == 404
    assert api.get(f"/api/studio/simulador/{cid}?ate=999999&passo=1", headers=tok("op.ana")).status_code == 422
