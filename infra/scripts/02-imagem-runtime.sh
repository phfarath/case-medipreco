#!/usr/bin/env bash
# Passo 2: constrói o contêiner do turno (ARM64, exigência do Runtime) e envia ao ECR.
source "$(dirname "$0")/comum.sh"
precisa aws docker git
REPO="$(aws ecr describe-repositories --repository-names medipreco-turno --query 'repositories[0].repositoryUri' --output text)"
IMG="$REPO:$(tag_imagem)"

confirmar "  - imagem $IMG (≈ 150 MB)" "centavos por mês de armazenamento no ECR"
login_ecr
docker buildx build --platform linux/arm64 -f "$RAIZ/app/agentcore/Dockerfile" -t "$IMG" --push "$RAIZ/app"
estado_gravar IMAGEM_RUNTIME "$IMG"
msg "Imagem do turno: $IMG"
