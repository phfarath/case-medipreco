# Infra do D6: AgentCore na AWS (São Paulo)

Tudo aqui é para **você rodar na sua máquina, com a sua conta**. Nada foi provisionado durante o desenvolvimento.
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

## Passo a passo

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
