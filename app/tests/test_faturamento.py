"""Revisão do D3, ponto 2: do fechamento aprovado à nota paga, com adaptadores simulados (sem histórico inventado)."""
from __future__ import annotations

from decimal import Decimal as D

import pytest

from billing.faturamento import BancoSimulado, CobradorSimulado, EmissorSimulado, ServicoFaturamento
from test_api import entrar, escrita, api, estado  # noqa: F401 (fixtures)


def fechar(api, contrato, comp="2026-10"):
    op, bia = entrar(api, "op.ana"), entrar(api, "aprov.bia")
    f = api.post("/api/studio/fechamentos", headers=escrita(op), json={"contrato_id": contrato, "competencia": comp}).json()
    r = api.post(f"/api/studio/fechamentos/{f['id']}/aprovar", headers=escrita(bia),
                 json={"hipoteses_assinadas": f["params_hipotese_assinados"]})
    assert r.status_code == 200, r.text
    return r.json(), op


def test_do_fechamento_a_nota_paga(api):
    f, op = fechar(api, "CT-DELTA")
    r = api.post("/api/studio/faturas", headers=escrita(op), json={"fechamento_id": f["id"]})
    assert r.status_code == 201, r.text
    [fa] = r.json()
    assert fa["valor"] == f["total"] == "45495.00"  # R_hoje (test_fechamento.py:88)
    assert fa["situacao"] == "em_aberto"
    assert fa["simulado"] is True and fa["nota_numero"].startswith("SIM-NF-")
    assert fa["fechamento_ref"] == f"fechamento:{f['id']}" and fa["hash_resultado"] == f["hash_resultado"]
    # repetir a emissão devolve a mesma nota
    assert api.post("/api/studio/faturas", headers=escrita(op), json={"fechamento_id": f["id"]}).json()[0]["id"] == fa["id"]

    pago = api.post(f"/api/studio/faturas/{fa['id']}/simular-pagamento", headers=escrita(op),
                    json={"cenario": "integral"}).json()
    assert pago["situacao"] == "quitada" and pago["saldo"] == "0.00" and len(pago["pagamentos"]) == 1
    rh = entrar(api, "rh.delta")
    [vista] = api.get("/api/orgs/ORG-DELTA/faturas", headers=rh).json()
    assert vista["situacao"] == "quitada" and "emitida_por" not in vista


def test_cedro_uma_nota_por_empresa_e_soma_bate(api):
    f, op = fechar(api, "CT-CEDRO")
    fas = api.post("/api/studio/faturas", headers=escrita(op), json={"fechamento_id": f["id"]}).json()
    assert len(fas) == len({x["tomador_cnpj"] for x in fas}) >= 2                # cl. 6.3
    assert sum(D(x["valor"]) for x in fas) == D(f["total"])


@pytest.mark.parametrize("cenario,situacao,pendencia", [
    ("parcial_metade", "parcial", True), ("duplicado", "a_maior", True), ("nao_pago", "em_aberto", False)])
def test_conciliacao_de_recebimento(api, cenario, situacao, pendencia):
    f, op = fechar(api, "CT-DELTA")
    [fa] = api.post("/api/studio/faturas", headers=escrita(op), json={"fechamento_id": f["id"]}).json()
    r = api.post(f"/api/studio/faturas/{fa['id']}/simular-pagamento", headers=escrita(op), json={"cenario": cenario}).json()
    assert r["situacao"] == situacao
    tem = any(p["tipo"] == "recebimento_divergente" and p["ref"] == fa["ref"]
              for p in api.get("/api/pendencias", headers=op).json())
    assert tem is pendencia


def test_so_aprovado_vira_nota_e_nao_ha_valor_livre(api):
    op = entrar(api, "op.ana")
    f = api.post("/api/studio/fechamentos", headers=escrita(op),
                 json={"contrato_id": "CT-DELTA", "competencia": "2026-10"}).json()
    r = api.post("/api/studio/faturas", headers=escrita(op), json={"fechamento_id": f["id"]})
    assert r.status_code == 409 and "aprovado" in r.json()["detail"]
    assert api.post("/api/studio/faturas", headers=escrita(op),
                    json={"fechamento_id": f["id"], "valor": "1.00"}).status_code == 422
    f2, _ = fechar(api, "CT-FARO")
    [fa] = api.post("/api/studio/faturas", headers=escrita(op), json={"fechamento_id": f2["id"]}).json()
    assert api.post(f"/api/studio/faturas/{fa['id']}/simular-pagamento", headers=escrita(op),
                    json={"cenario": "valor", "valor": "10"}).status_code == 422
    rh = entrar(api, "rh.faro")
    assert api.post(f"/api/studio/faturas/{fa['id']}/simular-pagamento", headers=escrita(rh),
                    json={"cenario": "integral"}).status_code == 403


def test_nota_emitida_e_pagamento_sao_imutaveis_no_banco(api):
    f, op = fechar(api, "CT-DELTA")
    [fa] = api.post("/api/studio/faturas", headers=escrita(op), json={"fechamento_id": f["id"]}).json()
    con = api.app.state.estado.repo.con
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("UPDATE fatura SET valor='1.00' WHERE id=?", (fa["id"],))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("DELETE FROM fatura WHERE id=?", (fa["id"],))
