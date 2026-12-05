"""Revisão do D3, ponto 12: o agente recebe agregados, nunca vidas, nem opacas."""
from __future__ import annotations

import json

import pytest

from billing.saida_agente import TipoNaoAgregado, VazamentoNaSaida, filtrar_agregado
from conftest import AURORA, escopo_total
from test_revisao_d2 import rast_base  # noqa: F401 (fixture)


def test_linha_e_caminho_saem_so_com_contagens(rast_base, contratos, base_real):
    v = rast_base.visao(escopo_total(contratos))
    c = rast_base.calc_aurora
    linha = filtrar_agregado(v.resolver(c.ref_linha("L1"), limite=5))
    cam = filtrar_agregado(v.caminho(c.ref_linha("L1"), max_vidas=3))
    assert "itens" not in linha["fundamentos"] and linha["fundamentos"]["total"] > 0
    assert set(cam["vidas"]) == {"total"}
    pessoas = {e.pessoa_id for e in base_real.eventos if e.cnpj == AURORA}
    for carga in (linha, cam):
        txt = json.dumps(carga, ensure_ascii=False)
        assert "opaca:" not in txt and "pessoa:" not in txt and "evento:" not in txt and "cnpj" not in txt
        assert not any(p in txt for p in pessoas)


def test_pessoa_e_evento_nao_saem_nem_opacos(rast_base, contratos, base_real):
    v = rast_base.visao(escopo_total(contratos))
    ev = next(e for e in base_real.eventos if e.cnpj == AURORA)
    for ref in (f"pessoa:{ev.pessoa_id}", f"evento:{ev.evento_id}"):
        with pytest.raises(TipoNaoAgregado):
            filtrar_agregado(v.resolver(ref))


def test_pseudonimo_em_texto_livre_some_e_chave_de_dicionario_e_barrada(rast_base, contratos, base_real):
    v = rast_base.visao(escopo_total(contratos))
    ev = next(e for e in base_real.eventos if e.cnpj == AURORA)
    out = filtrar_agregado({"ref": "nota:x", "tipo": "nota", "observacao": f"ver pessoa:{ev.pessoa_id} e {ev.pessoa_id}"})
    assert ev.pessoa_id not in out["observacao"] and "opaca" not in out["observacao"]
    with pytest.raises(VazamentoNaSaida):
        filtrar_agregado({"ref": "parametro:x", "tipo": "parametro", "valor": {f"pessoa:{ev.pessoa_id}": 1}})
