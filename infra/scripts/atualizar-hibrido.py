"""Atualiza a imagem e o OpenAPI existentes. Sem --aplicar, apenas lê a configuração."""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import time

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "app"))
from api.ferramentas_http import openapi_ferramentas


def aguardar(ler):
    for _ in range(120):
        estado = ler()["status"]
        if estado == "READY":
            return
        if estado not in ("UPDATING", "CREATING", "SYNCHRONIZING"):
            raise SystemExit(f"Atualização interrompida: {estado}")
        time.sleep(5)
    raise SystemExit("Tempo de espera esgotado. Confira o estado antes de repetir.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aplicar", action="store_true")
    args = parser.parse_args()
    cliente = boto3.client("bedrock-agentcore-control", region_name=os.environ["AWS_REGION"])
    gid, tid = os.environ["GATEWAY_ID"], os.environ["TARGET_ID"]
    runtime_id, imagem = os.environ["RUNTIME_ID"], os.environ["IMAGEM_RUNTIME"]
    gateway = cliente.get_gateway(gatewayIdentifier=gid)
    alvo_id = {"gatewayIdentifier": gid, "targetId": tid}
    runtime = cliente.get_agent_runtime(agentRuntimeId=runtime_id)
    alvo = cliente.get_gateway_target(**alvo_id)
    if gateway["policyEngineConfiguration"]["mode"] != "ENFORCE":
        raise SystemExit("Confira a Policy do Gateway selecionado.")
    if runtime["status"] != "READY" or alvo["status"] != "READY":
        raise SystemExit("Aguarde o Runtime e o alvo ficarem READY.")
    env = runtime["environmentVariables"]
    if (env["MEDIPRECO_GATEWAY_URL"].rstrip("/") != gateway["gatewayUrl"].rstrip("/") or
            env.get("MEDIPRECO_GATEWAY_ALVO", "medipreco") != alvo["name"]):
        raise SystemExit("O alvo selecionado não corresponde ao Runtime.")
    anterior = runtime["agentRuntimeArtifact"]["containerConfiguration"]["containerUri"]
    if imagem.rsplit(":", 1)[0] != anterior.rsplit(":", 1)[0]:
        raise SystemExit("Use o mesmo repositório ECR da imagem publicada.")
    url = os.environ["MEDIPRECO_API_PUBLICA"].rstrip("/")
    spec = openapi_ferramentas(url)
    esquema = alvo["targetConfiguration"]["mcp"]["openApiSchema"]
    publicado = json.loads(esquema["inlinePayload"])
    if publicado["servers"][0]["url"].rstrip("/") != url or set(publicado["paths"]) != set(spec["paths"]):
        raise SystemExit("Confira a URL e as quatro rotas do alvo publicado.")
    novo = deepcopy(publicado)
    def corpo(doc, nome):
        post = doc["paths"]["/api/ferramentas/" + nome]["post"]
        return post["requestBody"]["content"]["application/json"]["schema"]

    lote = corpo(novo, "status_lote")
    lote["required"] = [k for k in lote["required"] if k != "lote_id"]
    nota = corpo(novo, "explicar_contagem")
    nota["properties"]["nota_id"] = corpo(spec, "explicar_contagem")["properties"]["nota_id"]
    print(f"Runtime {runtime_id}: {anterior} → {imagem}. Alvo {tid}: OpenAPI para {url}.")
    if not args.aplicar:
        return

    def campos_atualizaveis(operacao, atual):
        campos = cliente.meta.service_model.operation_model(operacao).input_shape.members
        return {k: atual[k] for k in campos if k in atual}

    if publicado != novo:
        esquema["inlinePayload"] = json.dumps(novo, ensure_ascii=False)
        pedido = campos_atualizaveis("UpdateGatewayTarget", alvo)
        cliente.update_gateway_target(**{**pedido, **alvo_id})
        aguardar(lambda: cliente.get_gateway_target(**alvo_id))
    if imagem != anterior:
        runtime["agentRuntimeArtifact"]["containerConfiguration"]["containerUri"] = imagem
        cliente.update_agent_runtime(**campos_atualizaveis("UpdateAgentRuntime", runtime))
        aguardar(lambda: cliente.get_agent_runtime(agentRuntimeId=runtime_id))


if __name__ == "__main__":
    main()
