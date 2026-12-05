"""Revisão do D3, ponto 7: a Idempotency-Key é reservada antes de a operação rodar.

O teste de corrida usa duas conexões (como dois processos do servidor) sobre o mesmo arquivo SQLite.
"""
from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient

from api.app import criar_app
from api.loja import Loja
from api.servicos import Estado


def test_corrida_entre_dois_processos_so_um_ganha_a_chave(tmp_path):
    caminho = tmp_path / "w.sqlite"
    Loja(caminho)
    resultados, barreira = [], threading.Barrier(8)

    def tenta():
        loja = Loja(caminho)                      # cada "processo" com a sua conexão
        barreira.wait()
        resultados.append(loja.reservar("rh.aurora", "/api/contestacoes", "k-1", "h", "2026-12-05T12:00:00")[0])

    ts = [threading.Thread(target=tenta) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(resultados) == ["nova"] + ["repetida"] * 7


def test_reserva_em_andamento_conflito_e_liberacao():
    loja = Loja()
    assert loja.reservar("u", "/r", "k", "h1", "t")[0] == "nova"
    sit, (st, corpo) = loja.reservar("u", "/r", "k", "h1", "t")
    assert sit == "repetida" and st == 409 and "em andamento" in corpo["detail"]
    assert loja.reservar("u", "/r", "k", "h2", "t")[1][0] == 409              # outro corpo
    loja.liberar("u", "/r", "k")
    assert loja.reservar("u", "/r", "k", "h1", "t")[0] == "nova"              # falhou sem efeito: livre de novo
    loja.concluir("u", "/r", "k", 201, {"id": "X"})
    assert loja.reservar("u", "/r", "k", "h1", "t") == ("repetida", (201, {"id": "X"}))


@pytest.fixture
def api(base_real, contratos, notas, conciliacao_real):
    return TestClient(criar_app(Estado(base=base_real, contratos=contratos, notas=notas, conciliacao=conciliacao_real)))


def _entrar(api, u):
    return {"Authorization": "Bearer " + api.post("/api/sessao", json={"usuario": u}).json()["token"]}


def test_contestacao_com_a_chave_em_andamento_nao_cria_outra(api):
    rh = _entrar(api, "rh.aurora")
    est = api.app.state.estado
    est.loja.reservar("rh.aurora", "/api/contestacoes", "k-par", "outro-processo-ainda-rodando", "t")
    ref = api.get("/api/orgs/ORG-AURORA/previa", headers=rh).json()[0]["apurado_ate_hoje"]["linhas"][0]["ref"]
    r = api.post("/api/contestacoes", headers={**rh, "Idempotency-Key": "k-par"},
                 json={"ref": ref, "motivo": "conferir a quantidade"})
    assert r.status_code == 409
    assert est.loja.um("SELECT COUNT(*) AS n FROM contestacao")["n"] == 0


def test_erro_de_validacao_libera_a_chave(api):
    rh = _entrar(api, "rh.aurora")
    h = {**rh, "Idempotency-Key": "k-erro"}
    r1 = api.post("/api/contestacoes", headers=h, json={"ref": "nota:NF-NAO-EXISTE", "motivo": "conferir"})
    assert r1.status_code == 404
    ref = api.get("/api/orgs/ORG-AURORA/previa", headers=rh).json()[0]["apurado_ate_hoje"]["linhas"][0]["ref"]
    r2 = api.post("/api/contestacoes", headers=h, json={"ref": ref, "motivo": "conferir"})
    assert r2.status_code == 201                    # o erro não teve efeito: a chave ficou livre para o pedido certo
    r3 = api.post("/api/contestacoes", headers={**rh, "Idempotency-Key": "k-erro-2"},
                  json={"ref": "nota:NF-NAO-EXISTE", "motivo": "conferir"})
    r4 = api.post("/api/contestacoes", headers={**rh, "Idempotency-Key": "k-erro-2"},
                  json={"ref": "nota:NF-NAO-EXISTE", "motivo": "conferir"})
    assert r3.status_code == r4.status_code == 404 and "Idempotent-Replay" not in r4.headers
