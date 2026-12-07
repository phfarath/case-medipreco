"""Servidor do contêiner no AgentCore Runtime (D6): 0.0.0.0:8080, GET /ping e POST /invocations.

Um pedido = um turno. O bilhete vem no pedido e vai em cada chamada de ferramenta; o contêiner não guarda nada
entre turnos (sem AgentCore Memory: o estado da conversa vive no banco da FastAPI). Rodar localmente:
`MEDIPRECO_GATEWAY_URL=http://localhost:9000/mcp MEDIPRECO_GATEWAY_AUTH=nenhuma uvicorn agentcore.servidor:app --port 8080`
"""
from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import Body, FastAPI
from fastapi.responses import JSONResponse

from api.turno import executar_turno
from billing.operacao.llm import cliente_do_ambiente

from .gateway import ClienteGateway, gateway_do_ambiente

log = logging.getLogger("medipreco.agentcore")
CAMPOS = {"versao", "org", "conversa", "texto", "agora", "workflow", "personalizar", "lote_conversa", "bilhete"}


def criar(gateway: ClienteGateway | None = None, llm: Any = None, usar_ambiente: bool = True) -> FastAPI:
    app = FastAPI(title="Medipreço: turno do agente no AgentCore Runtime", docs_url=None, redoc_url=None)
    estado = {"gateway": gateway, "llm": llm if llm is not None or not usar_ambiente else cliente_do_ambiente(),
              "ocupado": 0, "atualizado": int(time.time())}

    def gw() -> ClienteGateway:
        if estado["gateway"] is None:
            estado["gateway"] = gateway_do_ambiente()
        return estado["gateway"]

    @app.get("/ping")
    def ping() -> dict:
        return {"status": "HealthyBusy" if estado["ocupado"] else "Healthy", "time_of_last_update": estado["atualizado"]}

    @app.post("/invocations")
    def invocations(pedido: Any = Body(...)) -> JSONResponse:   # síncrono: roda em thread, /ping segue respondendo
        if not isinstance(pedido, dict) or set(pedido) - CAMPOS or not {"org", "texto", "agora", "bilhete"} <= set(pedido):
            return JSONResponse({"erro": "pedido fora do contrato"}, 400)
        estado["ocupado"] += 1
        try:
            g = gw()
            bilhete = pedido["bilhete"]
            r = executar_turno(pedido, lambda nome, args: g.chamar(nome, {**args, "bilhete": bilhete}), estado["llm"])
            # log sem texto da mensagem nem fatos: só o que serve para operar (LGPD, minimização)
            log.info("turno conversa=%s intencao=%s ferramentas=%d latencia_ms=%s", pedido.get("conversa"),
                     r["classificacao"]["intencao"], len(r["ferramentas"]), r["latencia_ms"])
            return JSONResponse(r)
        except Exception as ex:                       # noqa: BLE001  a FastAPI cai para o modo local
            log.warning("turno falhou: %s", type(ex).__name__)
            return JSONResponse({"erro": type(ex).__name__}, 500)
        finally:
            estado["ocupado"] -= 1
            estado["atualizado"] = int(time.time())

    return app


def _app_preguicosa() -> FastAPI:
    logging.basicConfig(level=logging.INFO)
    return criar()


app = _app_preguicosa()
