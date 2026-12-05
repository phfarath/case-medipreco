"""Revisão do D4, ponto 3: o relógio do agente roda sem ninguém chamar o endpoint, sem duplicar avisos."""
from __future__ import annotations

import json
import time
from datetime import timedelta

from fastapi.testclient import TestClient

from api.agendador import Agendador, main
from api.app import criar_app
from test_agente import subir_carga_delta
from test_api import api, entrar, escrita, estado  # noqa: F401  (fixtures)


def test_uma_execucao_roda_o_tick_e_fica_registrada(estado):  # noqa: F811
    app = criar_app(estado)
    ag = app.state.agendador
    assert not ag.ativo                                            # nos testes, desligado por padrão
    r = ag.uma_vez()
    assert r["executado"] and r["resultado"] == {"lembretes": [], "escalonados": [], "previas": []}
    st = ag.status()
    assert st["execucoes"] == 1 and st["ultima_origem"] == "agendador" and st["arrendado_ate"] is None


def test_lembrete_sai_uma_vez_mesmo_com_ticks_repetidos_e_estado_lido_atrasado(api, estado):  # noqa: F811
    rh, _, conv = subir_carga_delta(api)
    ag = api.app.state.agendador
    estado.agora.t = estado.agora.t + timedelta(hours=25)        # passou o SLA de resposta do RH
    assert ag.uma_vez()["resultado"]["lembretes"] == [conv["id"]]
    # simula um segundo processo que leu a conversa antes do primeiro gravar o lembrete
    estado.loja.con.execute("UPDATE conversa SET lembretes=0 WHERE id=?", (conv["id"],))
    assert ag.uma_vez()["resultado"]["lembretes"] == []
    assert ag.uma_vez()["resultado"]["lembretes"] == []
    msgs = api.get(f"/api/conversas/{conv['id']}", headers=rh).json()["mensagens"]
    assert sum("continua em análise" in m["texto"] for m in msgs) == 1


def test_previa_pre_fechamento_uma_por_contrato_e_competencia(api, estado):  # noqa: F811
    from datetime import datetime
    ag = api.app.state.agendador
    estado.agora.t = datetime(2026, 11, 23, 8)
    primeira = ag.uma_vez()["resultado"]["previas"]
    assert primeira
    for _ in range(3):
        assert ag.uma_vez()["resultado"]["previas"] == []
    aurora = entrar(api, "rh.aurora")
    assert len([c for c in api.get("/api/conversas", headers=aurora).json() if c["workflow"] == "W4"]) == 1


def test_dois_processos_um_so_roda_por_vez(estado):  # noqa: F811
    app = criar_app(estado)
    a = app.state.agendador
    b = Agendador(app.state.agente, dono="outro-processo")
    assert b._arrendar()                                          # b começou e ainda não terminou
    r = a.uma_vez()
    assert r == {"executado": False, "motivo": "outro processo está rodando o tick"}
    assert a.status()["puladas"] == 1
    estado.agora_real.t = estado.agora_real.t + timedelta(minutes=6)   # o arrendamento de b expirou
    assert a.uma_vez()["executado"]


def test_erro_no_tick_fica_registrado_e_nao_derruba_o_laco(estado, monkeypatch):  # noqa: F811
    app = criar_app(estado)
    ag = app.state.agendador
    monkeypatch.setattr(app.state.agente, "tick", lambda: 1 / 0)
    r = ag.uma_vez()
    assert not r["executado"] and "ZeroDivisionError" in r["erro"]
    assert ag.status()["ultimo_erro"].startswith("ZeroDivisionError") and ag.status()["arrendado_ate"] is None


def test_agendador_liga_com_a_api_e_roda_sozinho(estado):  # noqa: F811
    app = criar_app(estado, agendador_segundos=0.05)
    with TestClient(app) as c:                                     # o `with` dispara o ciclo de vida do FastAPI
        op = entrar(c, "op.ana")
        for _ in range(50):
            st = c.get("/api/studio/agente/agendador", headers=op).json()
            if st["execucoes"] >= 2:
                break
            time.sleep(0.05)
        assert st["ativo"] and st["execucoes"] >= 2 and st["ultima_origem"] == "agendador"
        # o botão da operação passa pelo mesmo arrendamento e fica registrado como manual
        r = c.post("/api/studio/agente/tick", headers=escrita(op)).json()
        assert r["origem"] == "manual" or r.get("motivo")


def test_status_do_agendador_e_so_interno(api):  # noqa: F811
    assert api.get("/api/studio/agente/agendador", headers=entrar(api, "rh.aurora")).status_code == 404


def test_linha_de_comando_para_cron(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MEDIPRECO_DADOS", str(tmp_path))
    assert main(["--uma-vez"]) == 0
    saida = json.loads(capsys.readouterr().out)
    assert saida["executado"] and saida["origem"] == "cli"
    assert (tmp_path / "workspace.sqlite").exists()
