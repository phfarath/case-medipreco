#!/usr/bin/env bash
# Passo 6: verifica a demo publicada. Não cria nada. Precisa do Python com as dependências da app instaladas.
source "$(dirname "$0")/comum.sh"
precisa aws python3
URL="${MEDIPRECO_API_PUBLICA:-$(estado_ler API_URL)}"
GW="${MEDIPRECO_GATEWAY_URL:-$(saida "$PILHA_AGENTCORE" GatewayUrl)}"
[ -n "$URL" ] && [ -n "$GW" ] || erro "informe a URL da API e do Gateway"
MODO="${MEDIPRECO_POLICY_MODE:-$(estado_ler MODO_POLITICA)}"; MODO="${MODO:-LOG_ONLY}"
MEDIPRECO_PORTAO_SENHA="$(aws secretsmanager get-secret-value --secret-id "$SEGREDO" --query SecretString --output text \
  | python3 -c 'import json,sys;print(json.load(sys.stdin)["portao_senha"])')"
export MEDIPRECO_PORTAO_SENHA
cd "$RAIZ/app" && python3 -m agentcore.integracao --url "$URL" --gateway "$GW" --modo-politica "$MODO"
