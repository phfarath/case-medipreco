#!/usr/bin/env bash
# Apaga tudo o que os passos 01 a 07 criaram. Pede para digitar "apagar".
source "$(dirname "$0")/comum.sh"
precisa aws
msg "Vai APAGAR na conta $(conta) ($AWS_REGION): pilhas $PILHA_API, $PILHA_AGENTCORE e $PILHA_BASE (com as imagens),"
echo "o segredo $SEGREDO (sem janela de recuperação) e os grupos de log /aws/bedrock-agentcore/*medipreco*."
read -r -p 'Digite "apagar" para continuar: ' r
[ "$r" = "apagar" ] || erro "cancelado, nada foi apagado"

for p in "$PILHA_API" "$PILHA_AGENTCORE" "$PILHA_BASE"; do
  if aws cloudformation describe-stacks --stack-name "$p" >/dev/null 2>&1; then
    msg "Apagando $p..."
    aws cloudformation delete-stack --stack-name "$p"
    aws cloudformation wait stack-delete-complete --stack-name "$p"
  fi
done
aws secretsmanager delete-secret --secret-id "$SEGREDO" --force-delete-without-recovery >/dev/null 2>&1 || true
for g in $(aws logs describe-log-groups --log-group-name-prefix /aws/bedrock-agentcore \
             --query 'logGroups[?contains(logGroupName,`medipreco`)].logGroupName' --output text); do
  aws logs delete-log-group --log-group-name "$g"
done
rm -f "$ESTADO"

msg "Conferência (tudo deve vir vazio):"
aws lightsail get-container-services --query 'containerServices[].containerServiceName' --output text 2>/dev/null || true
aws bedrock-agentcore-control list-agent-runtimes --query 'agentRuntimes[].agentRuntimeName' --output text 2>/dev/null || true
aws bedrock-agentcore-control list-gateways --query 'items[].name' --output text 2>/dev/null || true
aws cloudformation list-stacks --stack-status-filter DELETE_FAILED --query 'StackSummaries[].StackName' --output text
echo "O orçamento foi junto com a pilha base. Se algo acima não veio vazio, me mande a saída."
