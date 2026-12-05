"""Configuração dos contratos: cada parâmetro tem fonte e status; hipótese não passa por confirmado."""
import pytest
from pydantic import ValidationError

from billing.core.contratos import ContratoVersao


def test_seis_contratos_carregam(contratos):
    assert set(contratos) == {"Aurora Logística", "Bravo Tecnologia", "Delta Benefícios", "Estrela Indústria",
                              "Faro Serviços", "Grupo Cedro"}


def test_todo_parametro_tem_fonte_e_status(contratos):
    for c in contratos.values():
        for nome, p in c.params.items():
            assert p.fonte, (c.contrato_id, nome)
            assert p.status in ("confirmado", "hipotese")


def test_nao_troca_parametro_confirmado(contratos):
    with pytest.raises(ValueError, match="confirmado"):
        contratos["Aurora Logística"].com_hipoteses({"dia_apuracao": 25})


def test_nao_aceita_valor_fora_das_alternativas(contratos):
    with pytest.raises(ValueError, match="alternativas"):
        contratos["Delta Benefícios"].com_hipoteses({"faixa": "inventada"})


def test_calculo_com_hipotese_nao_e_definitivo(contratos, sint):
    from billing.core import calcular
    from conftest import AURORA, dt
    b = sint.ev("p1", AURORA, "entrada", "2026-10-01").base()
    assert calcular(contratos["Aurora Logística"], "2026-10", dt("2026-11-01"), b).definitivo is False


def test_hipotese_sem_alternativas_e_recusada(contratos):
    d = contratos["Faro Serviços"].model_dump()
    d["params"]["divisor"]["alternativas"] = None
    with pytest.raises(ValidationError):
        ContratoVersao(**d)


def test_nota_unica_exige_um_tomador(contratos):
    d = contratos["Estrela Indústria"].model_dump()
    d["tomadores"] = [{"cnpj": c} for c in d["cnpjs"]]
    with pytest.raises(ValidationError, match="nota única"):
        ContratoVersao(**d)
