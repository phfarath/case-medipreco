"""D6: LLM pelo Amazon Bedrock (Converse API), opcional. Sem AWS aqui: o cliente do boto3 é um falso que
devolve o formato da Converse API; prova o caminho, não o modelo nem o preço."""
from __future__ import annotations

from billing.operacao.llm import ClienteBedrock, cliente_do_ambiente


class ConverseFalso:
    def __init__(self):
        self.pedidos = []

    def converse(self, **kw):
        self.pedidos.append(kw)
        return {"output": {"message": {"content": [{"reasoningContent": {}}, {"text": "olá"}]}},
                "usage": {"inputTokens": 100, "outputTokens": 10}, "stopReason": "end_turn"}


def test_cliente_bedrock_usa_o_id_configurado_e_registra_tokens(monkeypatch):
    f = ConverseFalso()
    r = ClienteBedrock("modelo-no-bedrock", cliente=f).completar("sis", "usr", max_tokens=50)
    assert (r.texto, r.tokens_entrada, r.tokens_saida, r.provedor, r.real) == ("olá", 100, 10, "bedrock", True)
    assert f.pedidos[0]["modelId"] == "modelo-no-bedrock" and f.pedidos[0]["inferenceConfig"] == {"maxTokens": 50}
    monkeypatch.setenv("MEDIPRECO_LLM_PROVEDOR", "bedrock")
    monkeypatch.delenv("MEDIPRECO_BEDROCK_MODELO", raising=False)
    assert cliente_do_ambiente() is None                   # sem id de modelo, nenhum LLM: regras e templates


def test_custo_bedrock_exige_tarifa_do_perfil_e_usage(monkeypatch):
    from decimal import Decimal
    cliente = ClienteBedrock("us.anthropic.claude-haiku-4-5-20251001-v1:0", cliente=ConverseFalso())
    r = cliente.completar("s", "u")
    assert r.modelo == cliente.modelo_bedrock and r.latencia_ms >= 0
    monkeypatch.delenv("MEDIPRECO_BEDROCK_USD_MTOK_ENTRADA", raising=False)
    assert r.custo_usd is None
    # Tarifas fictícias para verificar a fórmula, não são preços de produção.
    monkeypatch.setenv("MEDIPRECO_BEDROCK_USD_MTOK_ENTRADA", "2")
    monkeypatch.setenv("MEDIPRECO_BEDROCK_USD_MTOK_SAIDA", "3")
    assert r.custo_usd == Decimal("0.000230")
    cliente._c.converse = lambda **kw: {"output": {"message": {"content": [{"text": "ok"}]}}}
    sem_usage = cliente.completar("s", "u")
    assert sem_usage.tokens_entrada is sem_usage.tokens_saida is sem_usage.custo_usd is None
