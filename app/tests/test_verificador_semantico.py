"""Revisão do D4, ponto 2: número certo com explicação errada também é recusado.

Cada caso usa só marcadores válidos (nenhum algarismo solto), então o verificador antigo deixava passar.
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from api.agente import Agente
from api.app import criar_app
from billing.operacao.fatos import Fato, Relacao, verificar
from billing.operacao.llm import ClienteRoteirizado
from test_agente import PERGUNTA_AURORA
from test_api import entrar, escrita, estado  # noqa: F401  (estado é fixture)

ORG = "ORG-AURORA"
C = "2026-10"


def fato(i, conceito, valor, unidade, comp=C, org=ORG):
    return Fato(i, conceito, valor, unidade, org, "teste", comp)


F = {
    "comp": fato("comp", "competencia", C, "competencia"),
    "cobradas": fato("cobradas", "vidas_cobradas", 737, "vidas"),
    "cliente": fato("cliente", "contagem_informada_cliente", 718, "vidas"),
    "dif_vidas": fato("dif_vidas", "diferenca_vidas", 19, "vidas"),
    "regra_hoje": fato("regra_hoje", "vidas_pela_regra_hoje", 723, "vidas"),
    "valor_cobrado": fato("valor_cobrado", "valor_cobrado", Decimal("6378.00"), "reais"),
    "valor_hoje": fato("valor_hoje", "valor_pela_regra_hoje", Decimal("6232.50"), "reais"),
    "dif_valor": fato("dif_valor", "diferenca_valor", Decimal("145.50"), "reais"),
    "antes": fato("antes", "saidas_antes_do_corte_informadas_depois", 14, "vidas"),
    "no_dia": fato("no_dia", "saidas_no_dia_do_corte", 2, "vidas"),
    "depois": fato("depois", "saidas_depois_do_corte", 3, "vidas"),
    "entradas_tardias": fato("entradas_tardias", "entradas", 0, "vidas"),
    "corte": fato("corte", "corte", "2026-10-26", "data"),
    "total_antes": fato("total_antes", "total_confirmado", Decimal("48760.00"), "reais"),
    "total_depois": fato("total_depois", "total_projecao", Decimal("49284.00"), "reais"),
    "set": fato("set", "vidas_cobradas", 730, "vidas", comp="2026-09"),
}
R = (Relacao("cobradas - cliente", "dif_vidas", (("cobradas", 1), ("cliente", -1))),
     Relacao("decomposição", "dif_vidas", (("antes", 1), ("no_dia", 1), ("depois", 1), ("entradas_tardias", -1))),
     Relacao("valor cobrado - regra", "dif_valor", (("valor_cobrado", 1), ("valor_hoje", -1))))


def v(texto, **kw):
    return verificar(texto, F, ORG, relacoes=R, **kw)


@pytest.mark.parametrize("texto", [
    "A nota de {f:comp} cobrou {f:cobradas}. A sua contagem de {f:cliente} é posterior, e a diferença de "
    "{f:dif_vidas} são saídas que chegaram depois.",
    "- {f:antes} saíram antes de {f:corte}.\n- {f:no_dia} saíram no próprio dia {f:corte}.\n"
    "- {f:depois} saíram depois de {f:corte}.",
    "Com o que se sabe hoje, a contagem correta seria {f:regra_hoje} ({f:valor_hoje} em vez de {f:valor_cobrado}).",
    "A diferença de {f:dif_valor} é um ajuste possível.",
    "Se ele estiver certo, {f:comp} passa de {f:total_antes} para {f:total_depois}.",
    "Hoje o valor confirmado de {f:comp} é {f:total_antes}.",
])
def test_explicacoes_certas_passam(texto):
    r = v(texto)
    assert r.ok, r.motivos


@pytest.mark.parametrize("texto, motivo", [
    # unidade
    ("A nota cobrou {f:valor_cobrado} vidas.", "unidade escrita"),
    ("A nota cobrou R$ {f:cobradas}.", "unidade escrita"),
    # rótulo trocado: quem contou o quê
    ("A sua contagem de {f:cobradas} é posterior à foto.", "rótulo"),
    ("A nota cobrou {f:cliente}.", "rótulo"),
    ("Hoje o valor confirmado é {f:total_depois}.", "rótulo"),
    ("A contagem correta seria {f:cobradas}.", "rótulo"),
    # direção da mudança e do "em vez de"
    ("Se ele estiver certo, o valor passa de {f:total_depois} para {f:total_antes}.", "de ... para"),
    ("Seriam {f:valor_cobrado} em vez de {f:valor_hoje}.", "em vez de"),
    # momento da saída em relação ao corte
    ("{f:antes} saíram depois de {f:corte}.", "saída antes"),
    ("{f:depois} saíram antes de {f:corte}.", "saída depois"),
    ("{f:no_dia} saíram e foram comunicadas tarde.", "nada sobre quando"),
    # competência
    ("Em {f:comp} a nota cobrou {f:cobradas}; em setembro, {f:set}.", "competências diferentes"),
    # relação entre valores
    ("A diferença entre {f:cobradas} e {f:regra_hoje} é {f:dif_vidas}.", "fora da relação"),
    ("A diferença entre {f:cobradas} e {f:regra_hoje} é de saídas tardias.", "sem relação declarada"),
])
def test_explicacoes_erradas_com_numeros_certos_sao_recusadas(texto, motivo):
    r = v(texto)
    assert not r.ok and any(motivo in m for m in r.motivos), r.motivos


def test_nome_de_outra_organizacao_e_recusado():
    r = v("Como na Bravo, a nota cobrou {f:cobradas}.", outras_orgs={"Bravo"})
    assert not r.ok and any("outra organização" in m for m in r.motivos)


def test_relacao_que_nao_fecha_impede_o_texto():
    errado = {**F, "dif_vidas": fato("dif_vidas", "diferenca_vidas", 20, "vidas")}
    r = verificar("A diferença é de {f:dif_vidas}.", errado, ORG, relacoes=R)
    assert not r.ok and any("não fecha" in m for m in r.motivos)


def test_diferenca_sem_relacao_declarada_nao_sai():
    r = verificar("A diferença é de {f:dif_vidas}.", F, ORG)
    assert not r.ok and any("sem relação declarada" in m for m in r.motivos)


def test_conceito_so_aceita_a_sua_unidade():
    with pytest.raises(ValueError):
        Fato("x", "vidas_cobradas", 737, "reais", ORG, "teste", C)
    with pytest.raises(ValueError):
        Fato("x", "total_confirmado", 1, "vidas", ORG, "teste", C)


def test_llm_com_numeros_certos_e_rotulos_trocados_cai_no_template(estado):  # noqa: F811
    trocado = ("A nota {f:nota} de {f:comp} cobrou {f:cliente}, contadas em {f:contagem_em}. A sua contagem de "
               "{f:cobradas} é posterior, e {f:antes} saíram depois de {f:corte}.")
    estado.agente = Agente(estado, llm=ClienteRoteirizado([trocado]))
    api = TestClient(criar_app(estado))
    rh, op = entrar(api, "rh.aurora"), entrar(api, "op.ana")
    r = api.post("/api/conversas", headers=escrita(rh), json={"texto": PERGUNTA_AURORA}).json()
    t = r["conversa"]["mensagens"][-1]["texto"]
    assert "cobrou 737 vidas" in t and "14 vidas saíram antes de 26/10/2026" in t
    msg = api.get(f"/api/conversas/{r['conversa']['id']}", headers=op).json()["mensagens"][-1]
    assert msg["dados"]["redacao"] == "template"
    ver = [c for c in api.get("/api/studio/agente/chamadas", headers=op).json() if c["tipo"] == "verificacao"]
    motivos = next(c for c in ver if not c["ok"])["resultado"]["motivos"]
    assert any("rótulo" in m for m in motivos) and any("saída antes" in m for m in motivos)

