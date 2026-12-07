"""Gateway MCP falso para testes e para o contrato no CI (D6). NÃO é o AgentCore Gateway.

Imita o que importa do Gateway com alvo OpenAPI: `initialize`, `tools/list` com nomes `<alvo>___<operationId>`,
`tools/call` repassando os argumentos como corpo JSON para a rota da FastAPI, com a chave de ferramentas no
cabeçalho (o papel do AgentCore Identity), e o filtro de política (só as ferramentas permitidas aparecem e podem
ser chamadas, como a política Cedar faz). Erro HTTP da rota vira `isError` com o status no texto.

Rodar: `MEDIPRECO_API_URL=http://localhost:8000 MEDIPRECO_CHAVE_FERRAMENTAS=... uvicorn agentcore.gateway_falso:app --port 9000`
"""
from __future__ import annotations

import json
import os
from typing import Any

import httpx
from fastapi import Body, FastAPI

from api.ferramentas_http import CABECALHO_CHAVE

OPERACOES = ("previa", "status_lote", "explicar_contagem", "pendencias")


def criar(api: httpx.Client, chave: str, alvo: str = "medipreco",
          permitidas: frozenset[str] = frozenset(OPERACOES)) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None)
    app.state.chamadas = []

    def resposta(id_: Any, result: dict | None = None, erro: tuple[int, str] | None = None) -> dict:
        if erro:
            return {"jsonrpc": "2.0", "id": id_, "error": {"code": erro[0], "message": erro[1]}}
        return {"jsonrpc": "2.0", "id": id_, "result": result}

    @app.post("/mcp")
    def mcp(msg: dict = Body(...)) -> Any:
        metodo, id_ = msg.get("method"), msg.get("id")
        if id_ is None:                                   # notificação
            return {}
        if metodo == "initialize":
            return resposta(id_, {"protocolVersion": msg["params"]["protocolVersion"], "capabilities": {"tools": {}},
                                  "serverInfo": {"name": "gateway-falso", "version": "1"}})
        if metodo == "tools/list":
            return resposta(id_, {"tools": [{"name": f"{alvo}___{o}", "inputSchema": {"type": "object"}}
                                            for o in OPERACOES if o in permitidas]})
        if metodo == "tools/call":
            nome = msg["params"]["name"]
            op = nome.removeprefix(f"{alvo}___")
            if not nome.startswith(f"{alvo}___") or op not in OPERACOES or op not in permitidas:
                return resposta(id_, erro=(-32002, "acesso negado pela política"))
            app.state.chamadas.append(op)
            r = api.post(f"/api/ferramentas/{op}", json=msg["params"].get("arguments", {}),
                         headers={CABECALHO_CHAVE: chave})
            if r.status_code >= 400:
                return resposta(id_, {"isError": True, "content": [{"type": "text",
                                                                    "text": f"HTTP {r.status_code}"}]})
            return resposta(id_, {"isError": False, "content": [{"type": "text", "text": json.dumps(r.json())}]})
        return resposta(id_, erro=(-32601, f"método {metodo}"))

    return app


def _do_ambiente() -> FastAPI:
    url = os.environ.get("MEDIPRECO_API_URL", "http://localhost:8000")
    return criar(httpx.Client(base_url=url, timeout=10), os.environ.get("MEDIPRECO_CHAVE_FERRAMENTAS", ""))


app = _do_ambiente()
