"""Verificação da demo publicada no AgentCore (D6). Roda na máquina do PH, com as credenciais dele, depois do deploy.

Não cria nada na AWS: só chama o que já existe. Três provas:
1. Contrato ponta a ponta pela URL pública (o mesmo `agentcore.contrato` do CI, agora com o AgentCore de verdade):
   o turno vem do Runtime, as ferramentas passam pelo Gateway e a resposta da Aurora sai com 737/718/NF-01306.
2. Gateway sem assinatura IAM: tem que ser recusado (401/403).
3. Gateway assinado por quem NÃO é o papel do Runtime (as credenciais de quem roda isto): com a Policy em ENFORCE,
   nenhuma ferramenta pode ser listada nem chamada. Em LOG_ONLY isto só é reportado (é o que o modo faz).

Uso (dentro de app/, com `pip install -r requirements.txt -r requirements-agentcore.txt`):
    MEDIPRECO_PORTAO_SENHA=... python -m agentcore.integracao --url https://... --gateway https://.../mcp \\
        --modo-politica ENFORCE
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import httpx

from . import contrato
from .gateway import AssinadorSigV4, ClienteGateway, ErroGateway, VERSAO_MCP


def gateway_sem_assinatura(url: str) -> tuple[bool, str]:
    corpo = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": VERSAO_MCP, "capabilities": {}, "clientInfo": {"name": "integracao"}}}
    r = httpx.post(url, json=corpo, headers={"accept": "application/json, text/event-stream"}, timeout=15)
    return r.status_code in (401, 403), f"HTTP {r.status_code}"


def gateway_com_outro_papel(url: str, regiao: str, modo: str) -> tuple[bool, str]:
    g = ClienteGateway(url, "medipreco", assinador=AssinadorSigV4(regiao), timeout_s=15)
    try:
        ferramentas = g.listar()
    except ErroGateway as ex:
        return True, f"listar recusado: {ex}"
    try:
        g.chamar("previa", {"bilhete": "x" * 40})
        chamou = "chamada passou do Gateway"
    except ErroGateway as ex:
        chamou = f"chamada recusada: {str(ex)[:120]}"
    except Exception as ex:                                     # noqa: BLE001  FerramentaNaoEncontrada etc.
        chamou = f"chamada recusada: {type(ex).__name__}"
    detalhe = f"ferramentas listadas: {ferramentas}; {chamou}"
    if modo == "ENFORCE":
        return not ferramentas and "passou" not in chamou, detalhe
    return True, detalhe + " (LOG_ONLY: a decisão fica só no log)"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True, help="URL pública da API (Lightsail)")
    ap.add_argument("--gateway", required=True, help="GatewayUrl (saída da pilha medipreco-agentcore)")
    ap.add_argument("--modo-politica", default="LOG_ONLY", choices=("LOG_ONLY", "ENFORCE"))
    ap.add_argument("--regiao", default=os.environ.get("AWS_REGION", "sa-east-1"))
    a = ap.parse_args()

    resultados = []
    print("== 1. contrato pela URL pública")
    resultados.append(("contrato ponta a ponta", contrato.main(a.url.rstrip("/")) == 0, "ver linhas acima"))
    print("== 2. Gateway sem assinatura")
    resultados.append(("Gateway recusa sem IAM", *gateway_sem_assinatura(a.gateway)))
    print("== 3. Gateway assinado por outro papel")
    resultados.append((f"Policy ({a.modo_politica}) barra quem não é o Runtime",
                       *gateway_com_outro_papel(a.gateway, a.regiao, a.modo_politica)))
    for nome, ok, det in resultados:
        print(f"{'OK   ' if ok else 'FALHA'} {nome}: {det}")
    print(json.dumps({"ok": all(ok for _, ok, _ in resultados)}))
    return 0 if all(ok for _, ok, _ in resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
