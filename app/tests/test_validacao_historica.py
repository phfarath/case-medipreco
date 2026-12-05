"""Revisão do D3, ponto 6: cada linha é conferida na data que informa, contra o histórico antes e depois dela."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pytest

from api.ingestao import LinhaDoTempo, validar
from test_api import AURORA, ATIVO_PLUS, CNPJ_AURORA, csv, entrar, enviar, api, estado  # noqa: F401 (fixtures)

HOJE = date(2026, 11, 13)
C = "11.111.111/0001-11"


@dataclass
class E:
    pessoa_id: str
    cnpj: str
    informado_em: date
    tipo: str
    plano: str


@dataclass
class P:
    tipo: str


def linha(pessoa, tipo, data, plano="Base"):
    return {"pessoa_id": pessoa, "tipo_pessoa": "titular", "titular_id": "", "cnpj": C, "tipo_evento": tipo,
            "plano": plano, "data_informada": data}


def rodar(hist, *linhas, inicio=date(2026, 11, 1)):
    return validar(list(linhas), {C}, {"Base", "Plus"}, LinhaDoTempo(hist), {e.pessoa_id: P("titular") for e in hist},
                   HOJE, inicio)


# A entrou em 01/2025, saiu em 06/2025, voltou em 03/2026 (ativa hoje)
HIST = [E("A", C, date(2025, 1, 10), "entrada", "Base"), E("A", C, date(2025, 6, 30), "saida", "Base"),
        E("A", C, date(2026, 3, 1), "entrada", "Base")]


def test_data_futura_e_recusada():
    [r] = rodar([], linha("N", "entrada", "2026-11-14"))
    assert not r.ok and r.campo == "data_informada" and "futuro" in r.motivo


def test_entrada_retroativa_dentro_de_um_periodo_ativo():
    [r] = rodar(HIST, linha("A", "entrada", "2025-03-01"))
    assert not r.ok and "já estava ativa" in r.motivo and "01/03/2025" in r.motivo


def test_entrada_retroativa_que_sobrepoe_o_periodo_seguinte():
    """Hoje A está ativa, então a checagem antiga (estado atual) recusava por outro motivo; aqui a pessoa saiu em
    06/2025 e uma entrada em 09/2025 deixaria dois períodos abertos até a entrada de 03/2026."""
    [r] = rodar(HIST, linha("A", "entrada", "2025-09-01"))
    assert not r.ok and "já existe entrada em 01/03/2026" in r.motivo


def test_saida_anterior_a_entrada():
    [r] = rodar([E("B", C, date(2026, 10, 20), "entrada", "Base")], linha("B", "saida", "2026-10-05"))
    assert not r.ok and "anterior à entrada em 20/10/2026" in r.motivo


def test_saida_no_mesmo_arquivo_antes_da_entrada():
    a, b = rodar([], linha("N", "entrada", "2026-11-10"), linha("N", "saida", "2026-11-05"))
    assert a.ok and not b.ok and "anterior à entrada" in b.motivo


def test_saida_retroativa_que_deixaria_duas_saidas():
    [r] = rodar(HIST, linha("A", "saida", "2025-04-01"))          # já existe saída em 30/06/2025
    assert not r.ok and "duas saídas" in r.motivo


def test_saida_retroativa_valida_e_avisada():
    [r] = rodar(HIST, linha("A", "saida", "2026-10-15"))
    assert r.ok and r.aviso and "retroativo" in r.aviso and "11/2026" in r.aviso


def test_movimento_em_dia_nao_tem_aviso():
    [r] = rodar(HIST, linha("A", "saida", "2026-11-12"))
    assert r.ok and r.aviso is None


def test_reentrada_depois_da_saida_vale():
    [r] = rodar([E("B", C, date(2025, 1, 10), "entrada", "Base"), E("B", C, date(2025, 6, 30), "saida", "Base")],
                linha("B", "entrada", "2026-11-01"))
    assert r.ok


def test_api_devolve_avisos_e_recusa_futuro(api):
    rh = entrar(api, "rh.aurora")
    r = enviar(api, rh, csv(f"PH-001,titular,,{CNPJ_AURORA},entrada,Base,2026-10-20",
                            f"PH-002,titular,,{CNPJ_AURORA},entrada,Base,2026-12-01",
                            f"{ATIVO_PLUS},titular,,{CNPJ_AURORA},saida,Plus,2026-11-12")).json()
    assert r["aceitas"] == 2 and r["rejeitadas"] == 1
    assert "futuro" in r["rejeicoes"][0]["motivo"]
    assert r["avisos"] == [{"numero": 2, "aviso": r["avisos"][0]["aviso"]}] and "retroativo" in r["avisos"][0]["aviso"]
