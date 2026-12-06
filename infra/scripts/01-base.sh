#!/usr/bin/env bash
# Passo 1: segredos + ECR do turno + orçamento. Uso: ./01-base.sh seu@email [teto_usd]
source "$(dirname "$0")/comum.sh"
precisa aws python3
EMAIL="${1:-}"; TETO="${2:-25}"
[ -n "$EMAIL" ] || erro "uso: $0 seu@email [teto_usd]"

confirmar "  - segredo $SEGREDO (gerado aqui, nunca gravado em disco)
  - repositório ECR medipreco-turno
  - orçamento medipreco-d6 de US\$ $TETO/mês com alertas para $EMAIL" \
  "≈ US\$ 0,40/mês (segredo) + centavos de ECR. O orçamento é grátis."

if aws secretsmanager describe-secret --secret-id "$SEGREDO" >/dev/null 2>&1; then
  echo "Segredo $SEGREDO já existe: mantido (os valores não mudam entre execuções)."
else
  python3 - <<'PY' | aws secretsmanager create-secret --name "$SEGREDO" --description "Medipreco D6" \
      --tags Key=projeto,Value=medipreco-d6 --secret-string file:///dev/stdin --query ARN --output text
import json, secrets
nomes = ["chave_ferramentas", "segredo_bilhete", "sal_opaco", "segredo_selo", "segredo_tokens"]
d = {n: secrets.token_urlsafe(48) for n in nomes}
d["portao_senha"] = secrets.token_urlsafe(18)
print(json.dumps(d))
PY
fi

implantar "$PILHA_BASE" base.yaml EmailAlerta="$EMAIL" LimiteMensalUSD="$TETO"
msg "Pronto. Confirme a inscrição no email que a AWS manda para $EMAIL (alertas do orçamento)."
echo "Repositório: $(saida "$PILHA_BASE" RepoTurnoUri)"
