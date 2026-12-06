#!/usr/bin/env bash
# Passo 0: só LÊ a conta. Não cria nada e não custa nada. Mostra o plano, o custo e o que falta na máquina.
source "$(dirname "$0")/comum.sh"
precisa aws docker git python3

msg "Conta e região"
aws sts get-caller-identity --query '{conta:Account,quem:Arn}' --output table
echo "Região: $AWS_REGION"

msg "Lightsail (serviço de contêiner) nesta região"
if aws lightsail get-container-service-powers --query 'powers[?name==`micro`].[name,price,ramSizeInGb,cpuCount]' \
     --output table 2>/dev/null; then
  echo "OK: dá para criar o serviço de contêiner aqui."
else
  echo "ATENÇÃO: o serviço de contêiner do Lightsail não respondeu em $AWS_REGION. Não siga; me avise."
fi

msg "AgentCore nesta região"
if aws bedrock-agentcore-control list-agent-runtimes --max-results 1 >/dev/null 2>&1; then
  echo "OK: AgentCore responde em $AWS_REGION."
else
  echo "ATENÇÃO: o AgentCore não respondeu (CLI antiga ou região sem o serviço). Atualize o AWS CLI v2 e rode de novo."
fi

msg "Modelos Anthropic no Bedrock (opcional, só se for medir o LLM)"
aws bedrock list-inference-profiles --query 'inferenceProfileSummaries[?contains(inferenceProfileId,`anthropic`)].inferenceProfileId' \
  --output text 2>/dev/null | tr '\t' '\n' | head -20 || echo "(sem permissão para listar; dá para pular)"

msg "Docker com buildx (o Runtime é ARM64; a API é AMD64)"
docker buildx version || erro "instale/ative o docker buildx"

cat <<'PLANO'

== O que os passos criam ==
 01-base.sh        segredo medipreco/segredos (Secrets Manager), repositório ECR medipreco-turno, orçamento com
                   alerta por email (40% e 100% do teto, e previsão de 100%)
 02-imagem-runtime construir e enviar a imagem do turno (ARM64) ao ECR
 03-api-servico.sh serviço de contêiner do Lightsail medipreco-api (micro, 1 GB) e repositório ECR medipreco-api.
                   A cobrança do Lightsail começa aqui, mesmo antes de publicar a API
 04-agentcore.sh   Runtime, Gateway (IAM), alvo OpenAPI com as 4 ferramentas, chave no Identity,
                   motor de Policy (LOG_ONLY) com a política Cedar, papéis IAM
 05-api.sh         imagem da API (AMD64), usuário IAM medipreco-api-host (só InvokeAgentRuntime) e a publicação
 06-verificar.sh   contrato pela URL pública + testes negativos do Gateway (não cria nada)
 07-enforce.sh     liga a Policy em ENFORCE (sem custo novo)
 99-teardown.sh    apaga tudo acima

== Custo estimado por mês, volume de demonstração (US$) ==
 Lightsail contêiner micro .................. 10,00  (preço da tabela global; São Paulo não confirmado)
 Secrets Manager (2 segredos) ............... 0,80  (o nosso + o que o Identity cria para a chave)
 ECR (≈ 0,6 GB de imagens) .................. 0,10
 AgentCore Runtime (centenas de turnos) ..... < 1,00  (cobra só CPU ativa e memória por segundo)
 Gateway + Policy ........................... < 0,05
 CloudWatch (logs e métricas) ............... < 0,50
 Bedrock LLM (opcional) ..................... < 1,00 em demo
 Orçamento (AWS Budgets) .................... 0,00  (os 2 primeiros são grátis)
 TOTAL ...................................... ≈ 11 a 13 por mês, proporcional aos dias. 99-teardown zera.
PLANO
