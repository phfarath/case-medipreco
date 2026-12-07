#!/usr/bin/env bash
# Apaga tudo o que os passos 01 a 07 criaram. Pede para digitar "apagar".
source "$(dirname "$0")/comum.sh"
precisa aws
msg "Vai APAGAR na conta $(conta) ($AWS_REGION): pilhas $PILHA_API, $PILHA_AGENTCORE e $PILHA_BASE (com as imagens),"
echo "o segredo $SEGREDO (sem janela de recuperação) e os grupos de log /aws/bedrock-agentcore/*medipreco*."
echo "Inclui as chaves, políticas e o usuário IAM medipreco-railway-host. O serviço e o volume Railway têm ciclo próprio."
read -r -p 'Digite "apagar" para continuar: ' r
[ "$r" = "apagar" ] || erro "cancelado, nada foi apagado"

usuario=medipreco-railway-host
if encontrado=$(aws iam get-user --user-name "$usuario" --query User.UserName --output text 2>&1); then
  chaves=$(aws iam list-access-keys --user-name "$usuario" --query 'AccessKeyMetadata[].AccessKeyId' --output text)
  for chave in $chaves; do aws iam delete-access-key --user-name "$usuario" --access-key-id "$chave"; done
  politicas=$(aws iam list-user-policies --user-name "$usuario" --query 'PolicyNames[]' --output text)
  for politica in $politicas; do aws iam delete-user-policy --user-name "$usuario" --policy-name "$politica"; done
  anexos=$(aws iam list-attached-user-policies --user-name "$usuario" --query 'AttachedPolicies[].PolicyArn' --output text)
  for arn in $anexos; do aws iam detach-user-policy --user-name "$usuario" --policy-arn "$arn"; done
  aws iam delete-user --user-name "$usuario"
elif [[ "$encontrado" != *NoSuchEntity* ]]; then
  erro "não foi possível conferir o usuário IAM"
fi

for p in "$PILHA_API" "$PILHA_AGENTCORE" "$PILHA_BASE"; do
  if pilha=$(aws cloudformation describe-stacks --stack-name "$p" --query 'Stacks[0].StackName' --output text 2>&1); then
    msg "Apagando $p..."
    aws cloudformation delete-stack --stack-name "$p"
    aws cloudformation wait stack-delete-complete --stack-name "$p"
  elif [[ "$pilha" != *"does not exist"* ]]; then
    erro "não foi possível consultar a pilha $p"
  fi
done
aws secretsmanager delete-secret --secret-id "$SEGREDO" --force-delete-without-recovery >/dev/null
grupos=$(aws logs describe-log-groups --log-group-name-prefix /aws/bedrock-agentcore \
             --query 'logGroups[?contains(logGroupName,`/medipreco_turno-`)].logGroupName' --output text)
for g in $grupos; do
  aws logs delete-log-group --log-group-name "$g"
done
rm -f "$ESTADO"

msg "Conferência (tudo deve vir vazio):"
aws lightsail get-container-services --query 'containerServices[].containerServiceName' --output text 2>/dev/null || true
aws bedrock-agentcore-control list-agent-runtimes --query 'agentRuntimes[].agentRuntimeName' --output text 2>/dev/null || true
aws bedrock-agentcore-control list-gateways --query 'items[].name' --output text 2>/dev/null || true
aws cloudformation list-stacks --stack-status-filter DELETE_FAILED --query 'StackSummaries[].StackName' --output text
echo "Confira também os recursos criados manualmente e o Railway conforme infra/README.md."
