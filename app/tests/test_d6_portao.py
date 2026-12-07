"""D6: portão da demo publicada. Desligado sem MEDIPRECO_PORTAO_SENHA; ligado, nada passa sem ele."""
from __future__ import annotations

import base64

import pytest
from fastapi.testclient import TestClient

from api.app import criar_app
from api.portao import COOKIE, PortaoMalConfigurado, valor_do_cookie
from test_api import entrar, estado  # noqa: F401

SENHA = "senha-do-portao-de-teste-123"


def basic(u: str, s: str) -> dict:
    return {"Authorization": "Basic " + base64.b64encode(f"{u}:{s}".encode()).decode()}


def test_sem_senha_o_portao_nao_existe(estado, monkeypatch):  # noqa: F811
    monkeypatch.delenv("MEDIPRECO_PORTAO_SENHA", raising=False)
    api = TestClient(criar_app(estado))
    assert api.app.state.portao is False
    assert api.get("/api/saude").json() == {"ok": True}
    entrar(api, "rh.aurora")                                   # o login de demonstração segue igual


def test_senha_curta_falha_na_partida(estado, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MEDIPRECO_PORTAO_SENHA", "curta")
    with pytest.raises(PortaoMalConfigurado):
        criar_app(estado)


def test_portao_fecha_api_e_paginas_e_abre_com_basic_e_cookie(estado, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MEDIPRECO_PORTAO_SENHA", SENHA)
    monkeypatch.setenv("MEDIPRECO_CHAVE_FERRAMENTAS", "chave-de-ferramentas-de-teste-com-32-bytes!!")
    api = TestClient(criar_app(estado))
    assert api.app.state.portao is True

    # livres: saúde da hospedagem e ferramentas do Gateway (que têm chave própria)
    assert api.get("/api/saude").status_code == 200
    r = api.post("/api/ferramentas/previa", json={"bilhete": "b" * 30},
                 headers={"X-Medipreco-Chave-Ferramentas": "chave-de-ferramentas-de-teste-com-32-bytes!!"})
    assert r.status_code == 401 and "bilhete" in r.json()["detail"]          # quem barrou foi o bilhete, não o portão

    # fechado: API e páginas
    assert api.post("/api/sessao", json={"usuario": "rh.aurora"}).status_code == 401
    r = api.get("/")
    assert r.status_code == 401 and r.headers["www-authenticate"].startswith("Basic")
    assert api.get("/", headers=basic("medipreco", "errada-errada-errada")).status_code == 401
    assert api.get("/", headers=basic("outro", SENHA)).status_code == 401

    # Basic certo numa página: entrega o cookie (HMAC, não a senha) e a API passa a responder
    r = api.get("/", headers=basic("medipreco", SENHA))
    assert r.status_code != 401
    assert api.cookies.get(COOKIE) == valor_do_cookie(SENHA) and SENHA not in r.headers.get("set-cookie", "")
    h = entrar(api, "rh.aurora")
    assert api.get("/api/eu", headers=h).status_code == 200

    # Basic direto na API não basta (o portal manda Bearer); scripts usam o cabeçalho com a senha
    api.cookies.clear()
    assert api.get("/api/eu", headers=h).status_code == 401
    assert api.get("/api/eu", headers={**h, "X-Medipreco-Portao": SENHA}).status_code == 200
    assert api.get("/api/eu", headers={**h, "X-Medipreco-Portao": "quase-" + SENHA}).status_code == 401
    api.cookies.set(COOKIE, "forjado")
    assert api.get("/api/eu", headers=h).status_code == 401
