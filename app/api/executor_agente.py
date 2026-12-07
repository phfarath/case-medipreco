"""Executor do turno no Amazon Bedrock AgentCore Runtime (D6).

Dois modos, escolhidos por ambiente (`MEDIPRECO_MODO_AGENTE`):

- `local` (padrão): nada muda; o `Agente` classifica e redige dentro da FastAPI, como no D4/D5. É o modo do CI.
- `aws_agentcore`: a FastAPI pede o turno ao Runtime (`InvokeAgentRuntime`). O Runtime classifica, chama as
  ferramentas de leitura pelo Gateway e devolve um rascunho. A FastAPI continua dona de tudo que importa:
  junta os sinais de risco dela (injeção, dado de saúde) à classificação remota, reaplica as travas, decide a ação
  em código, recalcula os fatos com as entradas que o Runtime usou e confere o texto contra ESSES fatos.

Qualquer falha do Runtime (sem credencial, rede, timeout, resposta fora do contrato, disjuntor aberto) vira
`AgentCoreIndisponivel` e o turno segue no modo local. A conversa nunca fica sem resposta por causa da nuvem.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from billing.operacao.classificador import INTENCOES, LIMIAR_CONFIANCA, Classificacao, _travas, sinais_de_risco

from .turno import VERSAO_CONTRATO

MODOS = ("local", "aws_agentcore")
FERRAMENTAS_REMOTAS = {"previa", "status_lote", "explicar_contagem", "pendencias"}
_COMPETENCIA = re.compile(r"^20\d\d-(0[1-9]|1[0-2])$")


class AgentCoreIndisponivel(RuntimeError):
    """O Runtime não respondeu, respondeu fora do contrato ou o disjuntor está aberto. O turno segue local."""


class ConfiguracaoAusente(RuntimeError):
    pass


@dataclass
class TurnoRemoto:
    classificacao: Classificacao                      # já mesclada com os sinais locais e as travas
    ferramentas: list[dict]
    rascunho: dict | None
    llm: list[dict]
    latencia_ms: float                                # medida na FastAPI (ida e volta)
    latencia_runtime_ms: float                        # declarada pelo Runtime
    sessao: str
    bruto: dict = field(repr=False, default_factory=dict)


class Disjuntor:
    """Depois de `limite` falhas seguidas, para de chamar por `pausa_s`. Evita pagar timeout a cada mensagem."""

    def __init__(self, limite: int = 3, pausa_s: float = 300, relogio: Callable[[], float] = time.monotonic):
        self.limite, self.pausa_s, self.relogio = limite, pausa_s, relogio
        self.falhas, self.aberto_ate = 0, 0.0
        self._lock = threading.Lock()

    def permite(self) -> bool:
        with self._lock:
            return self.relogio() >= self.aberto_ate

    def sucesso(self) -> None:
        with self._lock:
            self.falhas = 0

    def falha(self) -> None:
        with self._lock:
            self.falhas += 1
            if self.falhas >= self.limite:
                self.aberto_ate, self.falhas = self.relogio() + self.pausa_s, 0


# =====================================================================================================================
# Contrato da resposta do Runtime (validação estrita: o que não bate vira AgentCoreIndisponivel)
# =====================================================================================================================
def _exige(cond: bool, motivo: str) -> None:
    if not cond:
        raise AgentCoreIndisponivel(f"resposta do Runtime fora do contrato: {motivo}")


def validar_resposta(d: Any) -> dict:
    _exige(isinstance(d, dict), "não é objeto")
    _exige(d.get("versao") == VERSAO_CONTRATO, f"versão {d.get('versao')!r}")
    c = d.get("classificacao")
    _exige(isinstance(c, dict), "classificacao")
    _exige(c.get("intencao") in INTENCOES, f"intenção {c.get('intencao')!r}")
    _exige(isinstance(c.get("confianca"), (int, float)) and 0 <= c["confianca"] <= 1, "confiança")
    _exige(isinstance(c.get("metodo"), str) and len(c["metodo"]) <= 80, "método")
    _exige(isinstance(c.get("flags", {}), dict) and all(isinstance(v, bool) for v in c.get("flags", {}).values()),
           "flags")
    fs = d.get("ferramentas", [])
    _exige(isinstance(fs, list) and len(fs) <= 6, "ferramentas")
    for f in fs:
        _exige(isinstance(f, dict) and f.get("nome") in FERRAMENTAS_REMOTAS, f"ferramenta {f!r:.80}")
        _exige(isinstance(f.get("entrada", {}), dict) and isinstance(f.get("ok"), bool), "ferramenta: campos")
    r = d.get("rascunho")
    if r is not None:
        _exige(isinstance(r, dict) and r.get("chave") in ("explicacao", "previa_atual", "previa", "pendencias", "status_lote"), "rascunho: chave")
        _exige(isinstance(r.get("texto"), str) and 0 < len(r["texto"]) <= 4000, "rascunho: texto")
        _exige(isinstance(r.get("metodo"), str) and len(r["metodo"]) <= 80, "rascunho: método")
        _exige(isinstance(r.get("entrada", {}), dict), "rascunho: entrada")
    usos = d.get("llm", [])
    _exige(isinstance(usos, list) and len(usos) <= 6, "llm")
    for u in usos:
        _exige(isinstance(u, dict) and u.get("uso") in ("classificacao", "redacao"), "llm: uso")
        _exige(isinstance(u.get("tokens_entrada", 0), int) and isinstance(u.get("tokens_saida", 0), int), "llm: tokens")
    return d


def mesclar_classificacao(c: dict, texto: str) -> Classificacao:
    """A classificação remota é uma opinião. Os sinais de risco da FastAPI entram por OU e as travas valem de novo:
    um Runtime comprometido não consegue apagar o aviso de injeção nem transformar dado de saúde em ação."""
    flags = {k: bool(v) for k, v in c.get("flags", {}).items() if k in ("injecao", "dado_saude", "ambigua")}
    for k, v in sinais_de_risco(texto).items():
        flags[k] = flags.get(k, False) or v
    conf = float(c["confianca"])
    flags["ambigua"] = flags.get("ambigua", False) or conf < LIMIAR_CONFIANCA
    return _travas(Classificacao(c["intencao"], round(conf, 2), f"aws_agentcore:{c['metodo']}", flags))


def entrada_w10_valida(entrada: dict, texto: str, numeros: list[int]) -> bool:
    """O que o Runtime pode ter escolhido como entrada da ferramenta do W10. Só competência bem formada e uma
    contagem que o RH realmente escreveu na mensagem; qualquer outra coisa é descartada e o W10 roda local."""
    if set(entrada) - {"competencia", "contagem_cliente"}:
        return False
    comp, cli = entrada.get("competencia"), entrada.get("contagem_cliente")
    if comp is not None and not (isinstance(comp, str) and _COMPETENCIA.match(comp)):
        return False
    return cli is None or (isinstance(cli, int) and not isinstance(cli, bool) and cli in numeros)


# =====================================================================================================================
# Cliente do Runtime
# =====================================================================================================================
class ExecutorAgentCore:
    def __init__(self, arn: str, regiao: str, cliente: Any = None, timeout_s: float = 10.0,
                 disjuntor: Disjuntor | None = None):
        self.arn, self.regiao, self.timeout_s = arn, regiao, timeout_s
        self.disjuntor = disjuntor or Disjuntor()
        self._cliente = cliente

    @property
    def cliente(self) -> Any:
        if self._cliente is None:                               # boto3 só é exigido no modo aws_agentcore
            import boto3
            from botocore.config import Config
            self._cliente = boto3.client(
                "bedrock-agentcore", region_name=self.regiao,
                config=Config(connect_timeout=3, read_timeout=self.timeout_s, retries={"max_attempts": 1}))
        return self._cliente

    def turno(self, pedido: dict, texto: str) -> TurnoRemoto:
        if not self.disjuntor.permite():
            raise AgentCoreIndisponivel("disjuntor aberto")
        sessao = f"medipreco-{pedido['conversa']}-{uuid.uuid4().hex}"[:256]   # 33 a 256 caracteres
        t0 = time.perf_counter()
        try:
            resp = self.cliente.invoke_agent_runtime(
                agentRuntimeArn=self.arn, runtimeSessionId=sessao, contentType="application/json",
                accept="application/json", payload=json.dumps(pedido, ensure_ascii=False).encode())
            corpo = resp["response"]
            bruto = corpo.read() if hasattr(corpo, "read") else corpo
            d = validar_resposta(json.loads(bruto))
        except AgentCoreIndisponivel:
            self.disjuntor.falha()
            raise
        except Exception as ex:                                  # noqa: BLE001  rede, credencial, JSON, timeout
            self.disjuntor.falha()
            raise AgentCoreIndisponivel(type(ex).__name__) from ex
        self.disjuntor.sucesso()
        return TurnoRemoto(mesclar_classificacao(d["classificacao"], texto), d.get("ferramentas", []), d.get("rascunho"),
                           d.get("llm", []), (time.perf_counter() - t0) * 1000, float(d.get("latencia_ms", 0)), sessao, d)


class ClienteRuntimeHttp:
    """Só para o teste de contrato (CI e máquina local): fala com o contêiner do Runtime direto por HTTP, com a
    mesma assinatura do boto3. Proibido em produção, onde o caminho é sempre InvokeAgentRuntime com IAM."""

    def __init__(self, url: str, timeout_s: float = 10.0):
        import httpx
        self.url, self._http = url.rstrip("/"), httpx.Client(timeout=timeout_s)

    def invoke_agent_runtime(self, agentRuntimeArn: str, runtimeSessionId: str, payload: bytes, **_kw) -> dict:
        import io
        r = self._http.post(f"{self.url}/invocations", content=payload,
                            headers={"content-type": "application/json",
                                     "x-amzn-bedrock-agentcore-runtime-session-id": runtimeSessionId})
        r.raise_for_status()
        return {"response": io.BytesIO(r.content), "statusCode": r.status_code}


def modo_do_ambiente() -> str:
    m = os.environ.get("MEDIPRECO_MODO_AGENTE", "local")
    if m not in MODOS:
        raise ConfiguracaoAusente(f"MEDIPRECO_MODO_AGENTE={m!r}; use um de {MODOS}")
    return m


def executor_do_ambiente() -> ExecutorAgentCore | None:
    if modo_do_ambiente() == "local":
        return None
    url = os.environ.get("MEDIPRECO_AGENTCORE_URL")
    if url:
        from billing import config
        if config.ambiente() == "producao":
            raise ConfiguracaoAusente("MEDIPRECO_AGENTCORE_URL é só para teste de contrato; em produção use o ARN")
        return ExecutorAgentCore("contrato-local", "local", cliente=ClienteRuntimeHttp(url))
    arn, regiao = os.environ.get("MEDIPRECO_AGENTCORE_RUNTIME_ARN"), os.environ.get("AWS_REGION")
    if not arn or not regiao:
        raise ConfiguracaoAusente("modo aws_agentcore exige MEDIPRECO_AGENTCORE_RUNTIME_ARN e AWS_REGION")
    return ExecutorAgentCore(arn, regiao, timeout_s=float(os.environ.get("MEDIPRECO_AGENTCORE_TIMEOUT_S", "10")))
