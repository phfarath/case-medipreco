"""Cliente de LLM sob demanda (D4).

Só existe cliente real quando há chave (ANTHROPIC_API_KEY) e o SDK instalado; sem isso o agente funciona do
mesmo jeito, com classificação por regras e respostas por template. Nos testes entra um cliente roteirizado,
que devolve respostas escritas no teste e contagens de tokens declaradas no teste: ele existe para exercitar
o verificador e o registro, NÃO é medida de custo.

Preços (USD por milhão de tokens, entrada/saída) conferidos em 05/12/2026 na referência de modelos da API
(Haiku 5.5: US$ 0,10 / 0,50 para pedidos de até 100 mil tokens, que é sempre o nosso caso; Sonnet 5.5: 2 / 10;
Opus 5.5: 4 / 20). O custo de cada chamada é calculado com os tokens que a API devolve (`usage`), nunca estimado.

Como ligar um LLM real (revisão do D4, ponto 5): `pip install -r requirements-llm.txt` e ANTHROPIC_API_KEY no
ambiente. Sem a chave, nada muda para o usuário: classificação por regras, texto por template.

D6: o mesmo modelo também pode vir do Amazon Bedrock (`MEDIPRECO_LLM_PROVEDOR=bedrock` e o id do modelo no
Bedrock em `MEDIPRECO_BEDROCK_MODELO`, que não tem padrão: o id e a disponibilidade na região são conferidos na
conta antes do deploy). Os tokens vêm da resposta do Bedrock; o custo registrado é estimado apenas quando as tarifas do perfil estão configuradas e a linha leva `provedor="bedrock"`.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Callable, Protocol

PRECOS_USD_MTOK: dict[str, tuple[Decimal, Decimal]] = {
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
    "claude-sonnet-5-5": (Decimal("2"), Decimal("10")),
    "claude-opus-5-5": (Decimal("4"), Decimal("20")),
}
MODELO_PEQUENO = "claude-haiku-5-5"


def custo(modelo: str, tokens_entrada: int, tokens_saida: int) -> Decimal:
    pe, ps = PRECOS_USD_MTOK.get(modelo, (Decimal(0), Decimal(0)))
    return (pe * tokens_entrada + ps * tokens_saida) / Decimal(1_000_000)


@dataclass(frozen=True)
class RespostaLLM:
    texto: str
    modelo: str
    tokens_entrada: int | None
    tokens_saida: int | None
    latencia_ms: float
    real: bool                      # False = cliente roteirizado de teste
    provedor: str = "anthropic"     # anthropic | bedrock (D6) | roteirizado

    @property
    def custo_usd(self) -> Decimal | None:
        if self.tokens_entrada is None or self.tokens_saida is None:
            return None
        if self.provedor == "bedrock":
            try:
                entrada, saida = (Decimal(os.environ["MEDIPRECO_BEDROCK_USD_MTOK_" + lado])
                                  for lado in ("ENTRADA", "SAIDA"))
            except (KeyError, InvalidOperation):
                return None
            if not all(p.is_finite() and p > 0 for p in (entrada, saida)):
                return None
            return (self.tokens_entrada * entrada + self.tokens_saida * saida) / Decimal(1_000_000)
        return custo(self.modelo, self.tokens_entrada, self.tokens_saida) if self.real else Decimal(0)

    def metricas(self) -> dict:
        valor = self.custo_usd
        return {"modelo": self.modelo, "tokens_entrada": self.tokens_entrada, "tokens_saida": self.tokens_saida,
                "custo_usd": str(valor) if valor is not None else None, "latencia_ms": round(self.latencia_ms, 3)}


class ClienteLLM(Protocol):
    def completar(self, sistema: str, usuario: str, modelo: str = MODELO_PEQUENO, max_tokens: int = 400) -> RespostaLLM: ...


class ClienteAnthropic:
    """Messages API pelo SDK oficial. Uma chamada por pedido, sem ferramentas: o LLM não chama nada."""

    def __init__(self, chave: str | None = None):
        import anthropic                                     # só importa quando há chave
        self._c = anthropic.Anthropic(api_key=chave or os.environ["ANTHROPIC_API_KEY"])

    def completar(self, sistema: str, usuario: str, modelo: str = MODELO_PEQUENO, max_tokens: int = 400) -> RespostaLLM:
        t0 = time.perf_counter()
        # Reescrever o tom e classificar uma frase não pedem raciocínio longo: no Haiku 5.5 o pensamento vem ligado
        # por padrão e pode gastar o max_tokens antes do texto, então desligamos (aceito no esforço padrão).
        extra = {"thinking": {"type": "disabled"}} if modelo.startswith("claude-haiku") else {}
        r = self._c.messages.create(model=modelo, max_tokens=max_tokens, system=sistema,
                                    messages=[{"role": "user", "content": usuario}], **extra)
        # recusa ou corte por tamanho: devolve vazio, o verificador reprova e vai o template
        texto = "" if r.stop_reason in ("refusal", "max_tokens") else "".join(
            b.text for b in r.content if b.type == "text")
        return RespostaLLM(texto, modelo, r.usage.input_tokens, r.usage.output_tokens,
                           (time.perf_counter() - t0) * 1000, real=True)


class ClienteBedrock:
    """Converse API do Amazon Bedrock (D6). Mesma interface; o modelo lógico (ex.: claude-haiku-5-5) vira o id
    configurado em MEDIPRECO_BEDROCK_MODELO. Sem ferramentas: o LLM não chama nada."""

    def __init__(self, modelo_bedrock: str, regiao: str | None = None, cliente=None):
        self.modelo_bedrock = modelo_bedrock
        if cliente is None:
            import boto3                                         # só importa no provedor bedrock
            cliente = boto3.client("bedrock-runtime", region_name=regiao or os.environ.get("AWS_REGION"))
        self._c = cliente

    def completar(self, sistema: str, usuario: str, modelo: str = MODELO_PEQUENO, max_tokens: int = 400) -> RespostaLLM:
        t0 = time.perf_counter()
        r = self._c.converse(modelId=self.modelo_bedrock, system=[{"text": sistema}],
                             messages=[{"role": "user", "content": [{"text": usuario}]}],
                             inferenceConfig={"maxTokens": max_tokens})
        texto = "" if r.get("stopReason") in ("max_tokens", "content_filtered", "guardrail_intervened") else "".join(
            b.get("text", "") for b in r["output"]["message"]["content"])
        u = r.get("usage", {})
        return RespostaLLM(texto, self.modelo_bedrock, u.get("inputTokens"), u.get("outputTokens"),
                           (time.perf_counter() - t0) * 1000, real=True, provedor="bedrock")


class ClienteRoteirizado:
    """Para testes: cada chamada consome a próxima resposta (texto ou função do pedido)."""

    def __init__(self, respostas: list[str | Callable[[str, str], str]], tokens: tuple[int, int] = (0, 0)):
        self.respostas = list(respostas)
        self.tokens = tokens
        self.pedidos: list[tuple[str, str]] = []

    def completar(self, sistema: str, usuario: str, modelo: str = MODELO_PEQUENO, max_tokens: int = 400) -> RespostaLLM:
        self.pedidos.append((sistema, usuario))
        r = self.respostas.pop(0)
        texto = r(sistema, usuario) if callable(r) else r
        return RespostaLLM(texto, modelo, self.tokens[0], self.tokens[1], 0.0, real=False, provedor="roteirizado")


def cliente_do_ambiente() -> ClienteLLM | None:
    """`MEDIPRECO_LLM_PROVEDOR`: anthropic (padrão, precisa de ANTHROPIC_API_KEY) ou bedrock (D6). Sem o que o
    provedor pede, devolve None e tudo segue por regras e templates."""
    if os.environ.get("MEDIPRECO_LLM_PROVEDOR", "anthropic") == "bedrock":
        modelo = os.environ.get("MEDIPRECO_BEDROCK_MODELO")
        if not modelo:
            return None
        try:
            return ClienteBedrock(modelo)
        except ImportError:
            return None
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    try:
        return ClienteAnthropic()
    except ImportError:
        return None
