"""Cliente MCP mínimo do AgentCore Gateway (D6).

JSON-RPC 2.0 sobre HTTP (Streamable HTTP): `initialize`, `notifications/initialized` e `tools/call`. A resposta
pode vir como JSON ou como SSE (`text/event-stream`); os dois são lidos. O nome da ferramenta no Gateway é
`<alvo>___<operationId>` (três sublinhados).

Autenticação de entrada no Gateway: AWS_IAM (SigV4 com a role de execução do Runtime, serviço
`bedrock-agentcore`). `MEDIPRECO_GATEWAY_AUTH=nenhuma` desliga a assinatura para o Gateway falso dos testes.
O bilhete do turno vai como argumento em toda chamada; o Gateway o repassa à FastAPI sem ler.
"""
from __future__ import annotations

import itertools
import json
import os
from typing import Any

import httpx

from api.turno import FerramentaNaoEncontrada

VERSAO_MCP = "2025-06-18"


class ErroGateway(RuntimeError):
    pass


def _ler(resp: httpx.Response) -> dict:
    tipo = resp.headers.get("content-type", "")
    if "text/event-stream" in tipo:
        ultimo = None
        for linha in resp.text.splitlines():
            if linha.startswith("data:"):
                ultimo = json.loads(linha[5:].strip())
        if ultimo is None:
            raise ErroGateway("SSE sem mensagem")
        return ultimo
    return resp.json() if resp.content else {}


class AssinadorSigV4:
    """Assina com as credenciais da role de execução (botocore). Só existe no modo AWS."""

    def __init__(self, regiao: str, servico: str = "bedrock-agentcore"):
        import boto3
        from botocore.auth import SigV4Auth
        self._sessao, self._SigV4Auth, self.regiao, self.servico = boto3.Session(), SigV4Auth, regiao, servico

    def __call__(self, metodo: str, url: str, corpo: bytes, cab: dict) -> dict:
        from botocore.awsrequest import AWSRequest
        req = AWSRequest(method=metodo, url=url, data=corpo, headers=cab)
        cred = self._sessao.get_credentials().get_frozen_credentials()
        self._SigV4Auth(cred, self.servico, self.regiao).add_auth(req)
        return dict(req.headers.items())


class ClienteGateway:
    def __init__(self, url: str, alvo: str, http: httpx.Client | None = None, assinador: Any = None,
                 timeout_s: float = 8.0):
        self.url, self.alvo, self.assinador = url, alvo, assinador
        self.http = http or httpx.Client(timeout=timeout_s)
        self._ids = itertools.count(1)
        self._sessao: str | None = None
        self._iniciado = False

    def _post(self, msg: dict) -> dict:
        corpo = json.dumps(msg).encode()
        cab = {"content-type": "application/json", "accept": "application/json, text/event-stream",
               "mcp-protocol-version": VERSAO_MCP}
        if self._sessao:
            cab["mcp-session-id"] = self._sessao
        if self.assinador is not None:
            cab = self.assinador("POST", self.url, corpo, cab)
        r = self.http.post(self.url, content=corpo, headers=cab)
        if r.status_code >= 400:
            raise ErroGateway(f"Gateway HTTP {r.status_code}")
        self._sessao = r.headers.get("mcp-session-id", self._sessao)
        return _ler(r) if "id" in msg else {}

    def _rpc(self, metodo: str, params: dict) -> dict:
        d = self._post({"jsonrpc": "2.0", "id": next(self._ids), "method": metodo, "params": params})
        if "error" in d:
            raise ErroGateway(f"MCP {metodo}: {d['error'].get('code')} {str(d['error'].get('message'))[:120]}")
        return d.get("result", {})

    def iniciar(self) -> None:
        if self._iniciado:
            return
        self._rpc("initialize", {"protocolVersion": VERSAO_MCP, "capabilities": {},
                                 "clientInfo": {"name": "medipreco-runtime", "version": "1"}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self._iniciado = True

    def listar(self) -> list[str]:
        self.iniciar()
        return [t["name"] for t in self._rpc("tools/list", {}).get("tools", [])]

    def chamar(self, operacao: str, argumentos: dict) -> dict:
        self.iniciar()
        res = self._rpc("tools/call", {"name": f"{self.alvo}___{operacao}", "arguments": argumentos})
        texto = "".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        if res.get("isError"):
            # HIPÓTESE (a confirmar no teste de integração): o alvo OpenAPI devolve o status HTTP no texto do erro
            if "404" in texto or "não encontrado" in texto.lower() or "not found" in texto.lower():
                raise FerramentaNaoEncontrada(operacao)
            raise ErroGateway(f"ferramenta {operacao} falhou")
        dados = res.get("structuredContent")
        if not (isinstance(dados, dict) and "fatos" in dados):
            dados = json.loads(texto)
        if not isinstance(dados, dict) or not {"dados", "fatos"} <= set(dados):
            raise ErroGateway(f"ferramenta {operacao}: resposta fora do formato")
        return dados


def gateway_do_ambiente() -> ClienteGateway:
    url, alvo = os.environ["MEDIPRECO_GATEWAY_URL"], os.environ.get("MEDIPRECO_GATEWAY_ALVO", "medipreco")
    assinador = None
    if os.environ.get("MEDIPRECO_GATEWAY_AUTH", "sigv4") == "sigv4":
        assinador = AssinadorSigV4(os.environ["AWS_REGION"])
    return ClienteGateway(url, alvo, assinador=assinador)
