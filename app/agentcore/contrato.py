"""Teste de contrato do D6 com processos de verdade (CI e máquina local), sem AWS.

Sobe-se antes, cada um no seu processo:
  API       MEDIPRECO_MODO_AGENTE=aws_agentcore MEDIPRECO_AGENTCORE_URL=http://127.0.0.1:8080
            MEDIPRECO_CHAVE_FERRAMENTAS=... uvicorn api.app:app --port 8000
  Gateway   MEDIPRECO_API_URL=http://127.0.0.1:8000 MEDIPRECO_CHAVE_FERRAMENTAS=... uvicorn agentcore.gateway_falso:app --port 9000
  Runtime   o contêiner (docker run --network host ...) ou uvicorn agentcore.servidor:app --port 8080, com
            MEDIPRECO_GATEWAY_URL=http://127.0.0.1:9000/mcp MEDIPRECO_GATEWAY_AUTH=nenhuma

Depois: `python -m agentcore.contrato http://127.0.0.1:8000`. Sai com código 1 se algo do contrato falhar.
Contra a demo publicada (com o portão ligado), exporte MEDIPRECO_PORTAO_SENHA antes: vai no X-Medipreco-Portao.
"""
from __future__ import annotations

import os
import sys
import uuid

import httpx

PERGUNTA = "Por que a fatura de outubro veio com 737 vidas se aqui na nossa base a gente tem 718?"


def main(base: str) -> int:
    senha = os.environ.get("MEDIPRECO_PORTAO_SENHA")
    c = httpx.Client(base_url=base, timeout=30, headers={"X-Medipreco-Portao": senha} if senha else None)

    def entrar(u: str) -> dict:
        r = c.post("/api/sessao", json={"usuario": u})
        r.raise_for_status()
        return {"Authorization": f"Bearer {r.json()['token']}"}

    rh, op = entrar("rh.aurora"), entrar("op.ana")
    r = c.post("/api/conversas", json={"texto": PERGUNTA}, headers={**rh, "Idempotency-Key": uuid.uuid4().hex})
    r.raise_for_status()
    d = r.json()
    falhas = []
    texto = d["conversa"]["mensagens"][-1]["texto"]
    if not d["classificacao"]["metodo"].startswith("aws_agentcore:"):
        falhas.append(f"classificação não veio do Runtime: {d['classificacao']['metodo']}")
    for trecho in ("737 vidas", "718 vidas", "NF-01306"):
        if trecho not in texto:
            falhas.append(f"resposta sem '{trecho}'")
    msgs = c.get(f"/api/conversas/{d['conversa']['id']}", headers=op).json()["mensagens"]
    if msgs[0].get("dados", {}).get("turno") != "aws_agentcore":
        falhas.append(f"turno = {msgs[0].get('dados', {}).get('turno')!r}")
    ch = c.get("/api/studio/agente/chamadas", headers=op).json()
    gw = [x for x in ch if x["workflow"] == "aws_agentcore_gateway" and x["conversa_id"] == d["conversa"]["id"]]
    if not gw or not all(x["ok"] for x in gw):
        falhas.append(f"ferramentas pelo Gateway: {[(x['nome'], x['ok']) for x in gw]}")
    rt = [x for x in ch if x["metodo"] == "aws_agentcore:runtime" and x["conversa_id"] == d["conversa"]["id"]]
    print(f"turno remoto: {len(rt)} chamada(s), latência {rt[0]['latencia_ms'] if rt else '-'} ms; "
          f"ferramentas pelo Gateway: {[x['nome'] for x in gw]}")
    for f in falhas:
        print("FALHA:", f)
    print("contrato OK" if not falhas else "contrato QUEBRADO")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"))
