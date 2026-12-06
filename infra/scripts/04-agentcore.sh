#!/usr/bin/env bash
# Passo 4: Runtime + Gateway + Identity + Policy (LOG_ONLY). Uso: ./04-agentcore.sh [id-do-modelo-bedrock]
source "$(dirname "$0")/comum.sh"
precisa aws
IMG="$(estado_ler IMAGEM_RUNTIME)"; URL="$(estado_ler API_URL)"
[ -n "$IMG" ] || erro "rode o 02-imagem-runtime.sh antes"
[ -n "$URL" ] || erro "rode o 03-api-servico.sh antes"
MODELO="${1:-}"; MODO="$(estado_ler MODO_POLITICA)"; MODO="${MODO:-LOG_ONLY}"

confirmar "  - Runtime medipreco_turno ($IMG)
  - Gateway medipreco-gateway (AWS_IAM) com o alvo OpenAPI -> $URL/api/ferramentas/*
  - chave da API no AgentCore Identity, motor de Policy medipreco_politica ($MODO) e a política Cedar
  - papéis IAM medipreco-agentcore-runtime e medipreco-agentcore-gateway
  - LLM no Runtime: ${MODELO:-nenhum (templates verificados)}" \
  "parado não custa; por uso: Runtime por segundo de CPU ativa e memória, Gateway US\$ 0,005 a cada mil chamadas, \
Policy US\$ 0,000025 por decisão, + US\$ 0,40/mês do segredo da chave. Demo: menos de US\$ 2/mês"
implantar "$PILHA_AGENTCORE" agentcore.yaml ImagemRuntime="$IMG" ApiPublicUrl="$URL" PolicyMode="$MODO" \
  ModeloBedrock="$MODELO"
estado_gravar MODELO_BEDROCK "$MODELO"
estado_gravar MODO_POLITICA "$MODO"
msg "Runtime: $(saida "$PILHA_AGENTCORE" RuntimeArn)"
echo "Gateway: $(saida "$PILHA_AGENTCORE" GatewayUrl)"
