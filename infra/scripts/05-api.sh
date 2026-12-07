#!/usr/bin/env bash
# Passo 5: constrói a imagem da API (AMD64, com o portal) e publica no Lightsail ligada ao Runtime.
source "$(dirname "$0")/comum.sh"
precisa aws docker git
REPO="$(saida "$PILHA_API" RepoApiUri)"; [ -n "$REPO" ] || erro "rode o 03-api-servico.sh antes"
ARN="$(saida "$PILHA_AGENTCORE" RuntimeArn)"; [ -n "$ARN" ] || erro "rode o 04-agentcore.sh antes"
IMG="$REPO:$(tag_imagem)"; POT="${POTENCIA:-micro}"

confirmar "  - imagem $IMG (≈ 400 MB)
  - usuário IAM medipreco-api-host com chave de acesso (só bedrock-agentcore:InvokeAgentRuntime neste Runtime)
  - publicação da API no serviço medipreco-api, modo aws_agentcore, com o portão de senha ligado" \
  "sem custo novo além do Lightsail já criado (+ centavos de ECR)"
login_ecr
docker buildx build --platform linux/amd64 -f "$RAIZ/app/api.Dockerfile" -t "$IMG" --push "$RAIZ"
implantar "$PILHA_API" api.yaml ImagemApi="$IMG" RuntimeArn="$ARN" Potencia="$POT"
estado_gravar IMAGEM_API "$IMG"

msg "Esperando a publicação ficar ativa (alguns minutos)..."
for _ in $(seq 1 60); do
  st="$(aws lightsail get-container-services --service-name medipreco-api --query 'containerServices[0].state' --output text)"
  [ "$st" = "RUNNING" ] && break; sleep 10
done
URL="$(estado_ler API_URL)"
msg "API: $URL  (estado: $st)"
echo "Usuário do portão: medipreco. Senha:"
echo "  aws secretsmanager get-secret-value --secret-id $SEGREDO --query SecretString --output text | python3 -c 'import json,sys;print(json.load(sys.stdin)[\"portao_senha\"])'"
