#!/usr/bin/env bash
# Passo 7: liga a Policy em ENFORCE (nega tudo que a política Cedar não permite). Rode o 06 de novo depois.
source "$(dirname "$0")/comum.sh"
precisa aws
IMG="$(estado_ler IMAGEM_RUNTIME)"; URL="$(estado_ler API_URL)"; MODELO="$(estado_ler MODELO_BEDROCK)"
confirmar "  - Gateway medipreco-gateway: Policy de LOG_ONLY para ENFORCE" "nenhum custo novo"
implantar "$PILHA_AGENTCORE" agentcore.yaml ImagemRuntime="$IMG" ApiPublicUrl="$URL" PolicyMode=ENFORCE \
  ModeloBedrock="$MODELO"
estado_gravar MODO_POLITICA ENFORCE
msg "Policy em ENFORCE. Agora: ./06-verificar.sh"
