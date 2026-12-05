"""Revisão do D3, ponto 5: quando a competência pode fechar, e pendência bloqueante impede fechar e aprovar."""
from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from api.app import criar_app
from api.servicos import Estado
from billing.base.repositorio import EXTRACAO
from billing.fechamento import ForaDaJanela, conferir_janela, janela

from test_api import AURORA, CNPJ_AURORA, Relogio, csv, entrar, enviar, escrita


@pytest.mark.parametrize("cliente,comp,abre", [
    ("Aurora Logística", "2026-11", datetime(2026, 11, 26)),     # foto do dia 26 da própria competência
    ("Bravo Tecnologia", "2026-12", datetime(2026, 11, 26)),     # pré-pago: foto do dia 26 do mês anterior
    ("Delta Benefícios", "2026-11", datetime(2026, 12, 1)),      # presença no mês: o mês precisa acabar
    ("Grupo Cedro", "2026-12", datetime(2027, 1, 1)),            # virada de ano
    ("Faro Serviços", "2026-10", datetime(2026, 11, 1)),
])
def test_janela_sai_do_tipo_de_contagem(contratos, cliente, comp, abre):
    j = janela(contratos[cliente], comp)
    assert j.abre_em == abre


def test_fora_da_janela_recusa(contratos):
    with pytest.raises(ForaDaJanela, match="01/12/2026"):
        conferir_janela(contratos["Delta Benefícios"], "2026-11", EXTRACAO)
    conferir_janela(contratos["Delta Benefícios"], "2026-10", EXTRACAO)


@pytest.fixture
def api(base_real, contratos, notas, conciliacao_real):
    e = Estado(base=base_real, contratos=contratos, notas=notas, conciliacao=conciliacao_real,
               relogio=Relogio(EXTRACAO), relogio_real=Relogio(datetime(2026, 12, 5, 12)))
    return TestClient(criar_app(e))


LOTE_RETRO = csv(*[f"PQ-{i:03d},titular,,{CNPJ_AURORA},entrada,Base,2025-01-10" for i in range(25)])


def test_quarentena_bloqueia_fechar_e_aprovar_ate_ser_liberada(api):
    op, bia, rh = entrar(api, "op.ana"), entrar(api, "aprov.bia"), entrar(api, "rh.aurora")
    f = api.post("/api/studio/fechamentos", headers=escrita(op),
                 json={"contrato_id": "CT-AURORA", "competencia": "2026-10"}).json()

    lote = enviar(api, rh, LOTE_RETRO).json()                            # chega entre propor e aprovar
    assert lote["status"] == "suspeito"
    r = api.post(f"/api/studio/fechamentos/{f['id']}/aprovar", headers=escrita(bia),
                 json={"hipoteses_assinadas": f["params_hipotese_assinados"]})
    assert r.status_code == 409 and "lote_suspeito" in r.json()["detail"]
    jan = api.get("/api/studio/fechamentos/janela/CT-AURORA/2026-10", headers=op).json()
    assert jan["aberta"] is True and len(jan["bloqueios"]) == 1

    # o RH confirmou que o arquivo está certo: a operação libera, o lote entra na base confirmada
    assert api.post(f"/api/studio/lotes/{lote['id']}/liberar", headers=escrita(rh), json={"motivo": "ok"}).status_code == 403
    r = api.post(f"/api/studio/lotes/{lote['id']}/liberar", headers=escrita(op), json={"motivo": "RH confirmou o arquivo"})
    assert r.status_code == 200 and r.json()["status"] == "confirmado"
    assert api.post(f"/api/studio/lotes/{lote['id']}/liberar", headers=escrita(op),
                    json={"motivo": "de novo"}).status_code == 409
    r = api.post(f"/api/studio/fechamentos/{f['id']}/aprovar", headers=escrita(bia),
                 json={"hipoteses_assinadas": f["params_hipotese_assinados"]})
    assert r.status_code == 200 and r.json()["status"] == "aprovado"


def test_contestacao_aberta_bloqueia_propor(api):
    op, rh = entrar(api, "op.ana"), entrar(api, "rh.aurora")
    linha = api.get(f"/api/orgs/{AURORA}/previa", headers=rh).json()[0]["apurado_ate_hoje"]["linhas"][0]["ref"]
    assert api.post("/api/contestacoes", headers=escrita(rh), json={"ref": linha, "motivo": "conferir"}).status_code == 201
    r = api.post("/api/studio/fechamentos", headers=escrita(op), json={"contrato_id": "CT-AURORA", "competencia": "2026-10"})
    assert r.status_code == 409 and "contestacao" in r.json()["detail"]
    # outra organização não é afetada
    r = api.post("/api/studio/fechamentos", headers=escrita(op), json={"contrato_id": "CT-DELTA", "competencia": "2026-10"})
    assert r.status_code == 201
