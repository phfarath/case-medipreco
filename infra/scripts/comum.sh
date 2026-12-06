#!/usr/bin/env bash
# Funções comuns dos scripts do D6. Quem roda é o PH, na máquina dele, com o AWS CLI já autenticado.
# Nenhum script cria nada sem mostrar antes o que cria, quanto custa, e pedir "sim".
set -euo pipefail

export AWS_REGION="${AWS_REGION:-sa-east-1}"
export AWS_DEFAULT_REGION="$AWS_REGION"
export AWS_PAGER=""
RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
INFRA="$RAIZ/infra"
ESTADO="$INFRA/.estado"          # só identificadores (URIs de imagem, URL). Nenhum segredo. Fica fora do git.
# shellcheck disable=SC2034  # usadas pelos scripts que fazem source deste arquivo
SEGREDO="${MEDIPRECO_SEGREDO:-medipreco/segredos}"
# shellcheck disable=SC2034
PILHA_BASE=medipreco-base
# shellcheck disable=SC2034
PILHA_API=medipreco-api
# shellcheck disable=SC2034
PILHA_AGENTCORE=medipreco-agentcore

msg()  { printf '\n\033[1m%s\033[0m\n' "$*"; }
erro() { printf '\033[31mERRO:\033[0m %s\n' "$*" >&2; exit 1; }

precisa() {
  for c in "$@"; do command -v "$c" >/dev/null 2>&1 || erro "precisa de '$c' instalado"; done
}

confirmar() {   # confirmar "o que vai ser criado" "custo"
  msg "Vai criar/alterar na conta $(conta) ($AWS_REGION):"
  printf '%s\n' "$1"
  printf '\nCusto estimado: %s\n' "$2"
  read -r -p 'Digite "sim" para continuar: ' r
  [ "$r" = "sim" ] || erro "cancelado, nada foi feito"
}

conta() { aws sts get-caller-identity --query Account --output text; }

estado_ler()   { if [ -f "$ESTADO" ]; then grep -E "^$1=" "$ESTADO" | tail -1 | cut -d= -f2- || true; fi; }
estado_gravar() {
  touch "$ESTADO"; chmod 600 "$ESTADO"
  grep -vE "^$1=" "$ESTADO" > "$ESTADO.tmp" || true
  printf '%s=%s\n' "$1" "$2" >> "$ESTADO.tmp"; mv "$ESTADO.tmp" "$ESTADO"
}

saida() {   # saida <pilha> <chave>
  aws cloudformation describe-stacks --stack-name "$1" \
    --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue" --output text
}

implantar() {   # implantar <pilha> <modelo> [Parametro=valor ...]
  local pilha=$1 modelo=$2; shift 2
  local extra=()
  [ $# -gt 0 ] && extra=(--parameter-overrides "$@")
  aws cloudformation deploy --stack-name "$pilha" --template-file "$INFRA/cloudformation/$modelo" \
    --capabilities CAPABILITY_NAMED_IAM --no-fail-on-empty-changeset \
    --tags projeto=medipreco-d6 ${extra[@]+"${extra[@]}"}
}

tag_imagem() { echo "$(git -C "$RAIZ" rev-parse --short HEAD)-$(date +%Y%m%d%H%M%S)"; }

login_ecr() {
  aws ecr get-login-password | docker login --username AWS --password-stdin \
    "$(conta).dkr.ecr.$AWS_REGION.amazonaws.com" >/dev/null
}
