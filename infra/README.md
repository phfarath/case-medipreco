# Publicação da demo híbrida

O Railway serve o portal Next.js exportado e a API FastAPI na mesma imagem. A limitação de cota impediu a hospedagem no Lightsail. Na AWS ficaram o Runtime ARM64, o Gateway com quatro ferramentas MCP de leitura, o Identity, o IAM, a Policy Cedar em ENFORCE, o Secrets Manager, o CloudWatch e o Claude Haiku 4.5 via Bedrock. A conta não tinha acesso ao Haiku 5.5. O PH informou que fez estes ajustes manualmente e que o 06-verificar.sh passou na infraestrutura real, inclusive a recusa da outra identidade. Não há log sanitizado nem cópia do template aplicado para comparar a configuração da conta. [Abrir a demo](https://case-medipreco-production.up.railway.app)

### Configuração do serviço

No serviço Railway existente, use a raiz do repositório como contexto, Dockerfile `app/api.Dockerfile` (variável `RAILWAY_DOCKERFILE_PATH`), porta pública de destino 8000 e health check `/api/saude`. Mantenha uma réplica e um worker. O Runtime chama a URL HTTPS dessa mesma API pelo alvo OpenAPI. O nome do alvo fica em `MEDIPRECO_GATEWAY_ALVO`.

| Local | Configuração |
|---|---|
| Railway | `MEDIPRECO_AMBIENTE=dev` para o login demo atrás do portão, `MEDIPRECO_MODO_AGENTE=aws_agentcore`, `AWS_REGION`, `MEDIPRECO_AGENTCORE_RUNTIME_ARN` e o diretório `MEDIPRECO_DADOS`. |
| Segredos do Railway | Configurar pelo painel seguro `AWS_ACCESS_KEY_ID` e `AWS_SECRET_ACCESS_KEY` do usuário dedicado. A política do usuário `medipreco-railway-host` permite somente `bedrock-agentcore:InvokeAgentRuntime` no ARN do Runtime da demo (e qualificador do endpoint usado, se aplicável). Preservar os valores publicados de `MEDIPRECO_PORTAO_SENHA`, `MEDIPRECO_CHAVE_FERRAMENTAS`, `MEDIPRECO_SEGREDO_BILHETE`, `MEDIPRECO_SAL_OPACO`, `MEDIPRECO_SEGREDO_SELO` e `MEDIPRECO_SEGREDO_TOKENS`. Correspondem aos campos de mesmo nome sem o prefixo, em minúsculas, no segredo da demo. |
| Runtime | `MEDIPRECO_LLM_PROVEDOR=bedrock`, `MEDIPRECO_BEDROCK_MODELO` igual ao ID real habilitado do modelo/perfil 4.5, URL do Gateway e alvo já publicados. A role existente acessa o perfil e seus modelos de destino. A credencial do alvo permanece no Identity. |
| Custo | Para estimar o valor em USD, configurar no Runtime `MEDIPRECO_BEDROCK_USD_MTOK_ENTRADA` e `MEDIPRECO_BEDROCK_USD_MTOK_SAIDA` com as tarifas confirmadas por milhão de tokens do perfil/região. Sem as duas tarifas ou sem usage, o Studio mostra custo indisponível. Registros antigos conservam o rótulo de modelo gravado na ocasião. |

### Antes de qualquer publicação no Railway

O disco atual é temporário. Um novo deployment pode perder **workspace.sqlite** (arquivos, conversas e atividades) e **fechamentos.sqlite** (fechamentos e ajustes). Faça uma janela sem escritas, incluindo o agendador, e exporte uma cópia consistente de ambos para fora do contêiner antes de qualquer troca, inclusive antes de anexar um volume. Mantenha o processo atual disponível até confirmar as cópias. Use a API de backup do SQLite ou uma cópia a frio com todos os arquivos auxiliares. Abra cada cópia, confira `PRAGMA integrity_check`, contagens e a última conversa/fechamento conhecidos.

**Proposta sujeita à aprovação do PH.** Anexar um volume Railway a `/data`, liberar escrita ao UID 10001 da imagem, restaurar as duas cópias em um subdiretório e apontar `MEDIPRECO_DADOS` para ele. Confirmar as mesmas contagens antes e depois de reiniciar. Em caso de falha, recuperar a partir do backup externo validado. Para resetar a demo após aprovação, parar escritas, preservar o diretório anterior e selecionar um diretório novo e vazio no mesmo volume. O kit imutável em `/srv/input` inicializa a demo. Reverter o caminho restaura a sessão anterior. Nenhuma dessas operações foi executada nesta revisão.

### Atualizar os recursos que já existem

Da raiz da branch, em uma máquina com AWS CLI v2, Docker buildx ARM64, Railway CLI autenticada e Python 3.12+. Configure a região real. Confirme a conta e identifique o Runtime, o Gateway e o alvo pelo nome. Os comandos de consulta abaixo retornam apenas identificadores.

```bash
export AWS_REGION='<região do deploy>'
aws sts get-caller-identity --query Account --output text
aws bedrock-agentcore-control list-agent-runtimes --query 'agentRuntimes[].[agentRuntimeName,agentRuntimeId]'
aws bedrock-agentcore-control list-gateways --query 'items[].[name,gatewayId]'
export RUNTIME_ID='<id do Runtime>' GATEWAY_ID='<id do Gateway>'
aws bedrock-agentcore-control list-gateway-targets --gateway-identifier "$GATEWAY_ID" --query 'items[].[name,targetId]'
export TARGET_ID='<id do alvo>'
export MEDIPRECO_API_PUBLICA=https://case-medipreco-production.up.railway.app
export MEDIPRECO_GATEWAY_URL="$(aws bedrock-agentcore-control get-gateway --gateway-identifier "$GATEWAY_ID" --query gatewayUrl --output text)"
export MEDIPRECO_POLICY_MODE=ENFORCE
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r app/requirements.txt -r app/requirements-agentcore.txt
infra/scripts/02-imagem-runtime.sh
export IMAGEM_RUNTIME="$(sed -n 's/^IMAGEM_RUNTIME=//p' infra/.estado)"
python infra/scripts/atualizar-hibrido.py
```

O último comando confere o alvo, o repositório da imagem, a URL e o modo da Policy usando leituras. O atualizador suporta o alvo OpenAPI inline da demo. Mantém os campos de configuração lidos do serviço, inclusive modelo e credencial do alvo. Interrompa a atualização se a conta tiver outro formato de alvo ou endpoint fixado em versão antiga. Se esses recursos forem gerenciados por CloudFormation, incorpore a imagem e o contrato OpenAPI ao template efetivamente aplicado e revise o change set para evitar divergência entre pilha e serviço.

**Publicar somente após a preservação dos dados.** Vincule a CLI Railway ao projeto e ao serviço existentes e confira o contexto. Publique a API primeiro, para que aceite os novos argumentos opcionais vindos do Gateway. Depois aplique as mudanças de imagem e schema na AWS. Os passos 01, 03, 04, 05 e 07 do roteiro Lightsail ficam fora desta atualização.

```bash
railway status
railway up --service '<serviço existente>' --environment production
railway deployment list --service '<serviço existente>' --environment production
curl -fsS "$MEDIPRECO_API_PUBLICA/api/saude"
python infra/scripts/atualizar-hibrido.py --aplicar
infra/scripts/06-verificar.sh
```

Aguarde SUCCESS no Railway. O passo 06 usa a senha via Secrets Manager e abre uma conversa de teste na demo. No Studio, confira a chamada do Runtime e as ferramentas da **mesma conversa**, os fatos verificados e o motivo da redação. Repita as consultas Bravo e Delta do roteiro. Para rollback, mantenha a imagem anterior, o schema do alvo e o deployment Railway anterior identificados. A troca do executável requer preservar os dois bancos.

### Encerrar a demo

Com autorização para desmontar, preservar os dados, retirar o serviço Railway do ar e revogar as credenciais. O script interativo `infra/scripts/99-teardown.sh` remove as chaves, políticas inline e vínculos a políticas do usuário dedicado e o usuário, depois as pilhas da demo, o segredo e logs previstos. Conferir no IAM eventuais políticas gerenciadas dedicadas que foram desanexadas. No Railway, serviço, volume e backups são recursos separados, com remoção e cobrança próprias. Para recursos AWS criados manualmente fora das pilhas, inventariar pelos IDs antes de desmontar: remover a política Cedar e o alvo antes do Gateway e motor, o Runtime e endpoints, a credencial do Identity, roles dedicadas, ECR, orçamento, segredos e grupos de logs do case. Conferir os recursos restantes nas duas plataformas antes de considerar o teardown concluído.

---

## Referência histórica da alternativa Lightsail

Esta seção descreve a proposta anterior à publicação e serve para interpretar as pilhas e os scripts legados.
Cada script que cria algo mostra o que vai criar e o custo, e só segue se você digitar `sim`.
`99-teardown.sh` apaga tudo.

## Como fica

```
navegador ──Basic+cookie──▶ Lightsail (contêiner micro): FastAPI + portal + SQLite   ◀── portão com senha
                                │  InvokeAgentRuntime (usuário IAM só com essa permissão)
                                ▼
                     AgentCore Runtime medipreco_turno (contêiner do turno, ARM64, sem Billing Core)
                                │  MCP assinado com SigV4 pelo papel do Runtime
                                ▼
                     AgentCore Gateway (IAM) ── Policy Cedar: só o papel do Runtime, só 4 ferramentas
                                │  chave de API do Identity no cabeçalho + bilhete HMAC do turno
                                ▼
                     POST /api/ferramentas/* na mesma FastAPI (leitura; nada escreve)
```

A FastAPI continua dona da decisão: ela junta os sinais, decide a ação em código, recalcula os fatos e confere o
rascunho que voltou do Runtime. Se o Runtime falhar (timeout, resposta fora do contrato, disjuntor aberto), o turno
roda local. Detalhes e motivos em [`../docs/proposta-d6-agentcore.md`](../docs/proposta-d6-agentcore.md).

## Modos

| Variável | `local` (padrão) | `aws_agentcore` |
|---|---|---|
| `MEDIPRECO_MODO_AGENTE` | não precisa | `aws_agentcore` |
| `MEDIPRECO_AGENTCORE_RUNTIME_ARN` | — | ARN do Runtime (saída da pilha) |
| `MEDIPRECO_AGENTCORE_TIMEOUT_S` | — | padrão 10 |
| `MEDIPRECO_CHAVE_FERRAMENTAS` | — | liga as rotas `/api/ferramentas/*` (≥ 32 bytes) |
| `MEDIPRECO_PORTAO_SENHA` | — | liga o portão da demo (≥ 16 caracteres) |
| `MEDIPRECO_AGENTCORE_URL` | — | **só teste de contrato**: fala HTTP direto com um contêiner do turno, sem AWS |

Sem nenhuma dessas variáveis, nada muda em relação ao D5. O CI roda sem credencial da AWS: o job
`contrato-agentcore` constrói as duas imagens e testa a cadeia com um Gateway falso; o job `infra-lint` passa
`cfn-lint` e `shellcheck`.

## O que você precisa na máquina

- AWS CLI v2 recente (com `bedrock-agentcore-control`), logado na conta (`aws sts get-caller-identity` funciona).
- Docker com `buildx` (o Runtime é ARM64 e a API é AMD64; o buildx emula a outra arquitetura).
- `git`, `python3` e, para o passo 6, `pip install -r app/requirements.txt -r app/requirements-agentcore.txt`.
- Região: `sa-east-1` por padrão (`export AWS_REGION=...` para mudar).

## Passo a passo da alternativa Lightsail

Rode da raiz do repositório.

| Passo | Comando | O que faz | Custo |
|---|---|---|---|
| 0 | `infra/scripts/00-plano.sh` | **Só lê.** Confere conta, Lightsail e AgentCore na região, modelos no Bedrock, buildx. Imprime o plano e a tabela de custo | zero |
| 1 | `infra/scripts/01-base.sh voce@email.com 25` | Segredo `medipreco/segredos` (6 chaves geradas na hora, nunca gravadas em disco), ECR `medipreco-turno`, orçamento com alerta por email | ~US$ 0,40/mês |
| 2 | `infra/scripts/02-imagem-runtime.sh` | Constrói e envia a imagem do turno (ARM64) | centavos |
| 3 | `infra/scripts/03-api-servico.sh` | Serviço de contêiner Lightsail `medipreco-api` (micro) e ECR `medipreco-api`. **A cobrança do Lightsail começa aqui** | US$ 10/mês |
| 4 | `infra/scripts/04-agentcore.sh` | Runtime, Gateway (IAM), alvo OpenAPI, chave no Identity, Policy em LOG_ONLY, papéis IAM. Opcional: `04-agentcore.sh <id-do-modelo>` liga o LLM no Bedrock | < US$ 1/mês |
| 5 | `infra/scripts/05-api.sh` | Imagem da API (AMD64), usuário IAM só com `InvokeAgentRuntime`, publica e espera ficar RUNNING | — |
| 6 | `infra/scripts/06-verificar.sh` | Contrato pela URL pública + Gateway recusa sem IAM + Policy barra quem não é o Runtime | zero |
| 7 | `infra/scripts/07-enforce.sh` e de novo o 6 | Policy em ENFORCE | zero |
| 99 | `infra/scripts/99-teardown.sh` | Apaga as 3 pilhas, o segredo (sem janela de recuperação) e os logs; lista o que sobrar | zera |

**Total estimado: US$ 11 a 13 por mês**, proporcional aos dias. Uma demo de uma semana fica perto de US$ 3. O teto
do orçamento (passo 1) manda email a 40% e 100% do valor e quando a previsão passa de 100%. O orçamento só avisa;
quem para a cobrança é o teardown.

O estado entre passos (ids e URLs, nada secreto) fica em `infra/.estado`, que o git ignora.

### Acessar a demo

O passo 5 imprime a URL e o comando para ler a senha do portão:

```
aws secretsmanager get-secret-value --secret-id medipreco/segredos --query SecretString --output text \
  | python3 -c "import json,sys; print(json.load(sys.stdin)['portao_senha'])"
```

Usuário `medipreco`. Depois do portão, o login é o de demonstração do D3 (escolher um usuário).

### Medir um LLM real

1. No console do Bedrock em São Paulo, habilite o acesso ao modelo (Anthropic) e anote o id do perfil de inferência
   que o passo 0 listou.
2. `infra/scripts/04-agentcore.sh <id>` redistribui o Runtime com `MEDIPRECO_LLM_PROVEDOR=bedrock`.
3. Para o benchmark (sem o Runtime), na sua máquina:
   `cd app && MEDIPRECO_LLM_PROVEDOR=bedrock MEDIPRECO_BEDROCK_MODELO=<id> python -m bench.rodar_bench`.
   Tokens vêm da resposta do Bedrock; o custo é estimativa.

### Observabilidade

Os logs do Runtime ficam em `/aws/bedrock-agentcore/runtimes/...` no CloudWatch. Os traços aparecem no painel GenAI
Observability do CloudWatch depois que o Transaction Search é ligado uma vez na conta (`aws xray update-trace-segment-destination --destination CloudWatchLogs`); não está nos scripts porque é uma configuração da conta inteira.

## Segurança

- **Portão.** Em `producao` a API não tem login (o SSO do cliente é hipótese em aberto) nem os adaptadores simulados
  de faturamento, então a demo publicada roda em `dev` atrás do portão. Ninguém vê dado pseudonimizado sem a senha.
- **Segredos.** Gerados no passo 1 direto para o Secrets Manager, sem passar por disco. O CloudFormation os resolve
  na publicação. Limitação conhecida: o Lightsail guarda as variáveis de ambiente da publicação em texto puro na
  configuração do serviço; quem tem acesso de leitura ao Lightsail na conta vê os valores.
- **Chave IAM de longa duração.** O contêiner do Lightsail não assume papel, então a API usa um usuário IAM com uma
  única permissão (`InvokeAgentRuntime` neste Runtime). A chave sai no teardown. Trocar por papel exigiria ECS/App Runner
  (mais caro).
- **Gateway.** Entrada só com IAM; a Policy Cedar permite ao papel do Runtime as 4 ferramentas de leitura e mais nada.
  As rotas de ferramentas ainda exigem a chave do Identity e o bilhete HMAC do turno (de onde sai a organização).
- Dado de saúde não sai da FastAPI; a saída das ferramentas é varrida contra pseudônimo e CNPJ.

## Não confirmado (conferir no passo 0 ou na primeira execução)

- Serviço de contêiner do Lightsail em `sa-east-1` e o mesmo preço da tabela global (o Lightsail chegou a São Paulo
  em 06/12/2026).
- Se os créditos da sua conta cobrem Lightsail e AgentCore.
- Claude no Bedrock em São Paulo e o id do perfil de inferência.
- `GatewayUrl` já termina em `/mcp`; nome de serviço `bedrock-agentcore` na assinatura SigV4 do Gateway.
- Prefixo `bedrock-agentcore-identity` do segredo que o Identity cria para a chave (permissão do papel do Gateway).
- Referência dinâmica do Secrets Manager dentro das variáveis do `AWS::Lightsail::Container`.

Se algum passo falhar, a pilha do CloudFormation volta sozinha ao estado anterior; mande o erro e eu ajusto o modelo.
