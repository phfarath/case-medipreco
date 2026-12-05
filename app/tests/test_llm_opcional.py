"""Revisão do D4, ponto 5: sem chave tudo funciona por template; com chave, o cliente real é opcional.

Nenhum teste aqui chama a API de verdade (não há chave neste ambiente). O SDK é substituído por um módulo falso
que só registra os parâmetros enviados: prova o que mandamos, não a qualidade da resposta.
"""
from __future__ import annotations

import sys
import types
from types import SimpleNamespace

from billing.operacao import llm
from billing.operacao.llm import ClienteAnthropic, cliente_do_ambiente


def sdk_falso(monkeypatch, stop_reason="end_turn", texto="ok"):
    pedidos = []

    class Mensagens:
        def create(self, **kw):
            pedidos.append(kw)
            return SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=texto)],
                                   usage=SimpleNamespace(input_tokens=120, output_tokens=40))

    class Anthropic:
        def __init__(self, api_key):
            self.messages = Mensagens()

    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=Anthropic))
    return pedidos


def test_sem_chave_nao_ha_cliente(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert cliente_do_ambiente() is None


def test_com_chave_e_sem_sdk_tambem_nao_ha_cliente(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "chave-de-teste")
    monkeypatch.setitem(sys.modules, "anthropic", None)          # import falha como se não estivesse instalado
    assert cliente_do_ambiente() is None


def test_haiku_vai_sem_pensamento_e_com_custo_pelos_tokens_devolvidos(monkeypatch):
    pedidos = sdk_falso(monkeypatch)
    r = ClienteAnthropic("chave-de-teste").completar("sistema", "pedido", llm.MODELO_PEQUENO, max_tokens=500)
    assert pedidos[0]["thinking"] == {"type": "disabled"} and pedidos[0]["max_tokens"] == 500
    assert r.real and r.texto == "ok" and (r.tokens_entrada, r.tokens_saida) == (120, 40)
    assert str(r.custo_usd) == str(llm.custo(llm.MODELO_PEQUENO, 120, 40))


def test_recusa_ou_corte_vira_texto_vazio_e_o_template_assume(monkeypatch):
    for motivo in ("refusal", "max_tokens"):
        sdk_falso(monkeypatch, stop_reason=motivo, texto="meio texto")
        assert ClienteAnthropic("chave-de-teste").completar("s", "p").texto == ""
