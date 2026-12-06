#!/usr/bin/env bash
# Passo 3: cria o serviço de contêiner do Lightsail (ainda sem a API) para obter a URL HTTPS que o Gateway vai chamar.
source "$(dirname "$0")/comum.sh"
precisa aws
POT="${POTENCIA:-micro}"

confirmar "  - serviço de contêiner Lightsail medipreco-api ($POT, 1 nó)
  - repositório ECR medipreco-api" \
  "US\$ 10/mês (micro) ou US\$ 7 (nano), cobrado por hora desde já"
implantar "$PILHA_API" api.yaml Potencia="$POT"
URL="$(saida "$PILHA_API" Url)"; URL="${URL%/}"
estado_gravar API_URL "$URL"
msg "URL pública da API: $URL"
