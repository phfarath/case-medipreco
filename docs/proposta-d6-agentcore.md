# D6 (proposta): executar o agente no Amazon Bedrock AgentCore

Proposta anterior à publicação. A cota do Lightsail levou à hospedagem da API e do portal no Railway. A configuração publicada e os comandos atuais estão no [guia híbrido](../infra/README.md).

**Situação em 06/12/2026: implementada na branch `feat/d6-agentcore`, pronta para o deploy, nada provisionado.** O modo `aws_agentcore`, a infra em CloudFormation e os scripts de deploy (com custo e confirmação em cada passo) estão em [`../infra/README.md`](../infra/README.md). O texto abaixo é a proposta de 05/12/2026, mantida como estava; onde a implementação mudou algo (serviço de contêiner do Lightsail micro, portão com senha na demo publicada, Policy começando em LOG_ONLY), o diário registra como decisões D6-7 a D6-12.

**Situação original: proposta para decisão. Nenhum recurso foi provisionado, nenhuma conta ou credencial foi criada e nenhuma linha de código mudou.** Pesquisa feita em 05/12/2026 na documentação e nas páginas de preço oficiais da AWS e da Cloudflare (fontes no fim, com data). Cada afirmação diz se é **confirmada** (lida numa página oficial) ou **inferência** (conclusão nossa, a verificar).

## Resumo

- **Faz sentido e cabe sem refatorar.** O Billing Core, os workflows, o agendador, o verificador e as aprovações ficam onde estão. O AgentCore passa a executar o **turno de conversa** do agente (entender a mensagem, buscar os fatos pelas ferramentas, redigir), num modo novo `aws_agentcore`. O modo `local` continua o padrão, e o CI segue sem credencial da AWS.
- **Uso real, não decorativo:** o Runtime executa o turno; o Gateway expõe as quatro ferramentas de leitura que já existem e é por ele que o agente as chama; Identity autentica cada salto; Policy nega por padrão qualquer ferramenta fora da lista; Observability registra cada execução e cada chamada de ferramenta.
- **Runtime V2 em São Paulo: confirmado.** O anúncio de 12/11/2026 põe São Paulo entre as regiões onde a nova geração é o padrão, e a tabela de regiões marca V2 ARM64 e x86_64 como disponíveis em `sa-east-1`. Gateway, Identity, Policy e Observability também aparecem disponíveis lá.
- **Custo da parte AgentCore no volume da demo: alguns dólares por mês** (cálculo abaixo). O que pesa é a hospedagem da API (US$ 7 a 12 por mês num Lightsail). O crédito de entrada da AWS (US$ 100, mais até US$ 100 por uso) cobre meses nesse volume, se a conta for nova e o plano permitir AgentCore (não confirmado).
- **Recomendação de hospedagem: tudo na AWS em São Paulo**, com a Cloudflare opcional só para DNS e proteção. Levar FastAPI e banco para a Cloudflare obrigaria a trocar a camada de persistência (o SQLite em arquivo), que é exatamente o que você não quer mexer.
- **Medir o LLM de verdade** vira parte do D6: o mesmo benchmark de intenção (62 frases de desenvolvimento, 50 de reserva) rodando contra um modelo real, com cobertura, precisão das aceitas, ações erradas, custo e latência.

## 1. O que muda e o que não muda

Hoje o turno de conversa é todo local: `Agente.receber_mensagem` classifica (regras; LLM só se houver chave e a confiança ficar abaixo de 0,6), `_despachar` decide em código o que fazer, as `Ferramentas` montam os fatos e `_redigir` escreve por template (LLM opcional só reescreve o tom, conferido pelo verificador).

No modo `aws_agentcore`, só a parte "entender, buscar fatos, redigir" muda de lugar:

```
Portal ──► FastAPI (Billing Core, workflows, agendador, aprovações, SQLite)   ← não muda
              │  modo local: igual a hoje
              │  modo aws_agentcore:
              ▼
        AgentCore Runtime (turno do agente, V2, São Paulo)
              │  1. regras primeiro; LLM só se a confiança for baixa (Bedrock ou API da Anthropic)
              │  2. o CÓDIGO escolhe as ferramentas pela intenção (como hoje)
              ▼
        AgentCore Gateway (MCP) ── Policy: nega tudo que não for uma das 4 ferramentas de leitura
              │  saída autenticada (chave guardada pelo AgentCore Identity)
              ▼
        FastAPI /api/ferramentas/* (somente leitura, saída pela allowlist do agente)
              │
        resposta do Runtime: intenção, confiança, rascunho com marcadores {f:id}, fatos usados, tokens
              ▼
        FastAPI confere de novo com o verificador, decide a ação em código (_despachar) e grava
```

**Não muda:** `billing/` inteiro (motor, contratos, memória de cálculo, conciliação, fechamentos, ajustes), `api/agendador.py`, os workflows W2/W4/W9, a quarentena, as propostas e os quatro olhos, o verificador, os 884 testes.

**Decisão proposta (D6-1):** o Gateway não expõe nenhuma ferramenta que escreva. O Runtime devolve intenção e rascunho; quem prepara proposta, abre contestação ou passa para uma pessoa continua sendo o código da FastAPI. Assim nem um agente comprometido nem uma resposta errada do LLM consegue criar uma operação.

**Decisão proposta (D6-2):** o código escolhe as ferramentas pela intenção, como hoje. Um modo em que o LLM escolhe ferramentas (ainda só de leitura) pode ser um experimento medido depois, nunca o padrão.

## 2. Avaliação de cada peça

| Peça | Usamos? | Para quê | Confirmado na doc | Inferência / ponto aberto |
|---|---|---|---|---|
| **Runtime** | Sim | Executar o turno do agente sob demanda | Contêiner com `POST /invocations` e `GET /ping` na porta 8080; entrada autenticada por IAM (SigV4) ou OAuth (JWT); sessão de até 8 h, inatividade padrão de 15 min, timeout de pedido 15 min, payload até 100 MB; V2 com até 8 vCPU e 32 GB, início em menos de 2 s (P75) para imagem de 2 GB; CPU zera durante espera de I/O | A página do contrato HTTP ainda diz "ARM64 obrigatório", mas o anúncio de 29/11/2026 libera x86 no V2: vamos gerar a imagem para as duas. A página de endpoints não lista `sa-east-1` no plano de dados do Runtime, embora a tabela de regiões e o anúncio listem: conferir na CLI antes de provisionar |
| **Gateway** | Sim | Expor as ferramentas por MCP | Alvos OpenAPI, Smithy, Lambda, API Gateway e servidor MCP viram ferramentas MCP; entrada por JWT (OAuth), IAM (SigV4) ou sem autorização (só desenvolvimento); saída para alvo OpenAPI por chave de API, OAuth ou papel de serviço; até 100 alvos e 1.000 ferramentas por alvo | Usaremos um alvo **OpenAPI** gerado pela própria FastAPI. Alvo Lambda só aceita papel de serviço, então não serve para chamar nossa API |
| **Identity** | Sim | Autenticar cada salto sem segredo no código | Guarda credenciais de saída (segredo no Secrets Manager); sem custo adicional quando usado pelo Runtime ou pelo Gateway | Escolha dos saltos na seção 5 |
| **Policy** | Sim | Segunda trava, fora do código do agente | Cedar, motor ligado ao Gateway, avalia na fronteira do Gateway; nega por padrão em ENFORCE; `forbid` vence; modo LOG_ONLY registra sem bloquear; a política lê a ferramenta e os argumentos (`context.input`) | Começar em LOG_ONLY e passar a ENFORCE depois do teste negativo. A geração de política por linguagem natural usa inferência global a partir de São Paulo: escrevemos o Cedar à mão |
| **Observability** | Sim | Rastrear sessões, chamadas de ferramenta, tokens e latência | Runtime instrumentado com OpenTelemetry automaticamente; exige CloudWatch Transaction Search (uma vez por conta); métricas de Runtime, Gateway e Identity por padrão; rastreamento do Gateway liga por recurso; agentes fora do Runtime também podem enviar (ADOT) | Não gravar conteúdo de mensagem nos spans (dado de cliente). Nossa tabela `agente_chamada` continua sendo a auditoria de negócio; o CloudWatch é a operação |
| **Memory** | Não | — | — | Concordo: o estado operacional (conversas, atividades, workflows) já está persistido e auditado no banco; duplicar em outro lugar criaria duas fontes da verdade. O turno no Runtime não guarda estado entre chamadas |
| Evaluations | Não agora | — | A partir de 14/12/2026, pedidos de São Paulo podem ser processados em qualquer região comercial | Não usar com dado real; o benchmark próprio cobre a medição |

## 3. Custos (pergunta 1)

Preços oficiais lidos em 05/12/2026 (a página de preços do AgentCore é única, sem preço específico de São Paulo).

| Item | Preço oficial |
|---|---|
| Runtime V2 ARM, CPU | US$ 0,1276 por vCPU-hora (por segundo, mínimo de 1 s; CPU zera na espera de I/O) |
| Runtime V2 ARM, memória | US$ 0,0169 por GB-hora (a sessão inteira, até terminar; memória ociosa devolvida após 120 s no V2; mínimo de 128 MB) |
| Runtime V2 x86 | US$ 0,1505 por vCPU-hora e US$ 0,0199 por GB-hora |
| Gateway | US$ 0,005 por mil chamadas (ListTools, InvokeTool); busca semântica US$ 0,025 por mil; indexação US$ 0,02 por 100 ferramentas por mês |
| Identity | sem custo adicional pelo Runtime ou Gateway |
| Policy | US$ 0,000025 por pedido de autorização |
| Observability | preço do CloudWatch (não detalhado aqui; 1% dos traces indexado sem custo) |
| Lightsail (instância Linux) | US$ 7 por mês (1 GB, 2 vCPU, 40 GB SSD) ou US$ 12 (2 GB, 60 GB SSD); em São Paulo, metade da franquia de transferência |
| Claude Haiku 5.5 | US$ 0,10 / 0,50 por milhão de tokens na API da Anthropic (referência oficial, conferida em 05/12). **No Bedrock: não confirmado**; a página oficial não mostrou a linha da Anthropic e fontes de terceiros dão US$ 0,10–0,11 / 0,50–0,55 |

**Cenário demo (inferência, com premissas explícitas):** 1.000 turnos por mês; cada turno com 2 s de CPU ativa em 1 vCPU, sessão de 2 GB que dura até 150 s (30 s de trabalho mais 120 s até a memória ociosa ser devolvida, o pior caso sem encerrar a sessão); 4 chamadas de ferramenta e 1 ListTools; 2 chamadas ao LLM com 1.500 tokens de entrada e 300 de saída cada.

| Item | Conta | US$/mês |
|---|---|---|
| Runtime CPU | 1.000 × 2 s = 0,56 vCPU-h × 0,1276 | 0,07 |
| Runtime memória | 1.000 × 150 s × 2 GB = 83,3 GB-h × 0,0169 | 1,41 |
| Gateway | 5.000 chamadas × 0,005/mil | 0,03 |
| Policy | 4.000 autorizações × 0,000025 | 0,10 |
| LLM (Haiku 5.5, preço da API) | 3 M tokens entrada × 0,10 + 0,6 M saída × 0,50 | 0,60 |
| CloudWatch, ECR | não calculado com preço oficial; pequeno nesse volume | ~1 (estimativa) |
| **AgentCore + LLM** | | **~3** |
| Lightsail (API + SQLite) | | 7 a 12 |
| **Total** | | **~10 a 15** |

**Cenário piloto (inferência):** 20.000 turnos por mês, mesmas premissas: Runtime ~US$ 30, Gateway ~US$ 0,50, Policy ~US$ 2, LLM ~US$ 12, mais hospedagem. Encerrar a sessão ao fim do turno corta a maior parte do custo de memória.

**Medir o LLM** (seção 8) custa centavos: 112 frases × 3 repetições com Haiku 5.5 ≈ US$ 0,10; o mesmo com Sonnet 5.5 (US$ 2 / 10 na API) ≈ US$ 2.

## 4. Créditos gratuitos (pergunta 2)

- **Confirmado:** cliente novo recebe US$ 100 em créditos ao se cadastrar e pode ganhar mais US$ 100 usando serviços como EC2 e Bedrock; o plano gratuito vence em 6 meses ou quando os créditos acabam, o que vier primeiro; a página de preços do AgentCore repete "até US$ 200 em créditos" para clientes novos.
- **Não confirmado:** se o plano gratuito dá acesso ao AgentCore (a página diz que o plano pago dá "acesso a mais serviços" sem listar quais) e se os créditos continuam valendo ao migrar para o plano pago. Se o AgentCore exigir o plano pago, o custo acima é o que sai do bolso, e ainda é pequeno.
- **Depende de você:** os créditos são para conta nova. Se você já tem conta AWS, não contam.
- **Proposta:** alerta de orçamento (AWS Budgets) em US$ 10 e US$ 25 antes de qualquer recurso, e tudo marcado com uma tag do projeto para apagar de uma vez.

## 5. Segurança e autenticação das ferramentas (pergunta 4)

| Salto | Como autentica | Por quê |
|---|---|---|
| FastAPI → Runtime | IAM SigV4, credencial com permissão só de `InvokeAgentRuntime` naquele ARN | O Lightsail não tem papel de instância; a chave fica em variável de ambiente, com rotação. Em produção, EC2/ECS com papel elimina a chave |
| Runtime → Gateway | IAM SigV4 com o papel de execução do Runtime | Nenhum segredo no contêiner |
| Gateway → FastAPI | Chave de API guardada pelo AgentCore Identity, mais um **bilhete por turno**: HMAC assinado pela FastAPI com empresa, conversa e validade de 5 min, passado como argumento da ferramenta | A FastAPI recusa ferramenta sem bilhete válido ou com empresa diferente da do bilhete. Mantém o isolamento por empresa que já existe |
| Policy no Gateway | Cedar, nega por padrão; `permit` só para `previa`, `status_lote`, `explicar_contagem` e `pendencias` neste Gateway | Mesmo que alguém adicione um alvo novo ao Gateway, nada passa sem política explícita |

As rotas `/api/ferramentas/*` são novas, somente leitura, e respondem pela mesma allowlist do agente: sem CNPJ, sem `pessoa_id`, sem valores digitados. Nenhum corpo aceita valor em dinheiro, como no resto da API.

**LGPD (inferência a confirmar com o jurídico):** o Runtime e o LLM recebem só fatos agregados e o texto da mensagem do RH. Mensagem com indício de dado de saúde continua sem ir para modelo externo (a regra roda antes, na FastAPI). Em São Paulo, Policy (na geração por linguagem natural) e Evaluations usam inferência global: não usamos nenhum dos dois com dado real. Spans sem conteúdo de mensagem.

## 6. Determinismo e aprovações humanas (pergunta 5)

- **Valores:** só saem das ferramentas, que chamam o Billing Core. O rascunho do Runtime carrega números apenas por marcador `{f:id}`.
- **Verificação dupla:** o Runtime pode verificar para tentar de novo, mas **a verificação que vale é a da FastAPI**, com o mesmo `verificar()` de hoje. Se reprovar, vai o template.
- **Ações:** decididas por `_despachar` na FastAPI, em código. Anular lote, liberar lote, ajustar e fechar continuam exigindo proposta, solicitação e aprovação de outra pessoa.
- **Agendador e workflows:** continuam locais. Lembrete, escalonamento e pré-fechamento nunca dependem da AWS.
- **Auditoria:** cada turno grava em `agente_chamada` o modo (`local` ou `aws_agentcore`), o id da sessão do Runtime, as ferramentas chamadas, tokens, custo e latência, ligado ao trace do CloudWatch.

## 7. Esforço de adaptação (pergunta 3)

Tudo em arquivos novos ou num ponto de extensão; nenhum arquivo de `billing/` muda.

| Peça | O que é | Tamanho (inferência) |
|---|---|---|
| `api/ferramentas_http.py` | As 4 `Ferramentas` existentes como rotas REST de leitura, com bilhete por turno; o OpenAPI sai da FastAPI | ~150 linhas + testes |
| `api/executor_agente.py` | Interface `ExecutorTurno` com `Local` (o caminho de hoje) e `AgentCore` (boto3, `InvokeAgentRuntime`, timeout, disjuntor); `MEDIPRECO_MODO_AGENTE=local` por padrão | ~200 linhas + testes |
| Ponto de extensão em `api/agente.py` | `receber_mensagem` e `w10_explicar` pedem o turno ao executor; o resto igual | poucas linhas |
| `billing/operacao/llm.py` | `ClienteBedrock` (API Converse) ao lado do `ClienteAnthropic`, mesmo protocolo e mesmo registro de custo | ~60 linhas + testes |
| `agentcore/` | Contêiner do Runtime: `/invocations` e `/ping`, cliente MCP do Gateway, reaproveita `classificador.py`, `fatos.py` e os templates | ~300 linhas + Dockerfile |
| `infra/` | CDK ou Terraform: Runtime, Gateway com alvo OpenAPI, credencial no Identity, motor de Policy com o Cedar, Transaction Search, papéis IAM, orçamento | ~300 linhas |
| CI/CD | Job de contrato do contêiner (sem AWS) e workflow de deploy separado | 2 workflows |

**Estimativa:** de 2 a 3 dias de trabalho, sendo 1 só para infraestrutura e o primeiro deploy. Os 884 testes ficam como estão; entram testes novos do executor, das rotas de ferramenta e do contêiner.

## 8. Testar a integração de verdade e medir o LLM (perguntas 6 e 7)

**No CI de todo push (sem credencial da AWS):**
1. Os 884 testes e o roteiro E2E no modo `local`, como hoje.
2. Testes do executor `AgentCore` com o cliente boto3 simulado (sucesso, timeout, erro, resposta reprovada pelo verificador → template).
3. O contêiner do Runtime sobe no próprio runner (`docker run`), recebe `POST /invocations` com um Gateway falso (servidor MCP local) e um LLM roteirizado; confere o contrato e os fatos devolvidos.

**Deploy (workflow separado, `workflow_dispatch`, ambiente protegido com sua aprovação):**
- GitHub OIDC assume um papel IAM restrito (sem chave de longa duração no GitHub), constrói a imagem, envia ao ECR, atualiza o Runtime e o esquema do alvo do Gateway.

**Teste de integração real (job manual, depois do deploy, só com os dados fictícios do kit):**
1. Aurora "718 contra 737" e Delta "mandei errado" pelo modo `aws_agentcore`: os mesmos fatos e valores do modo `local`, e o verificador da FastAPI aprova.
2. O trace do CloudWatch mostra a sessão do Runtime e as chamadas de ferramenta no Gateway.
3. **Teste negativo de Policy:** com o motor em ENFORCE, o Runtime tenta uma ferramenta fora da lista e recebe negação; a negação aparece no log.
4. **Teste negativo de Identity:** chamada sem credencial ao Runtime e ao Gateway é recusada; bilhete de outra empresa é recusado pela FastAPI.
5. **Fallback:** nome de modelo inválido e Runtime inexistente: a resposta sai pelo modo local, marcada como tal.

**Medir o LLM real (o que falta desde o D4):** o mesmo benchmark de intenção (`app/bench/`) rodando com o cliente real, primeiro Haiku 5.5 e depois Sonnet 5.5, nos conjuntos de desenvolvimento e reserva, com 3 repetições: cobertura, precisão das aceitas, ações erradas, encaminhadas por dúvida, injeções aceitas, custo e latência por frase. Para o texto: taxa de aprovação do verificador nas reescritas e uma amostra lida por uma pessoa. O critério de adoção continua o do roadmap: mais cobertura sem mais ações erradas. O conjunto continua sintético, e isso vai escrito ao lado dos números.

## 9. Fallback (pergunta 8)

| Falha | O que acontece |
|---|---|
| AgentCore fora do ar, lento (orçamento de ~10 s por turno) ou recusando | O executor cai para o modo local no mesmo pedido; um disjuntor mantém o modo local por alguns minutos depois de falhas seguidas. A mensagem registra "turno local (AgentCore indisponível)" |
| LLM fora do ar ou recusando, dentro do Runtime | O Runtime devolve o rascunho por template, como hoje localmente |
| Resposta do Runtime reprovada pelo verificador da FastAPI | Vai o template local |
| AWS inteira fora | Billing Core, portal, agendador, workflows e aprovações seguem funcionando; só o turno roda local |

## 10. Onde hospedar (comparação)

| Opção | Como fica | A favor | Contra |
|---|---|---|---|
| **A. Sua proposta:** Cloudflare para web, FastAPI e banco; AgentCore; Bedrock | Portal estático na Cloudflare; FastAPI em Cloudflare Containers; banco em D1 ou Durable Objects | Proteção e CDN da Cloudflare; Workers Paid custa US$ 5/mês com franquias generosas | Nosso banco é um SQLite em arquivo com uma conexão, `BEGIN IMMEDIATE` e triggers de imutabilidade. Containers cobram disco provisionado, e o armazenamento durável na Cloudflare é D1 ou Durable Objects (inferência: o disco do contêiner não serve como banco). Exige reescrever `api/loja.py` e revalidar os triggers: é a refatoração que você quer evitar. Duas nuvens para operar |
| **B. Recomendada:** tudo na AWS em São Paulo | FastAPI + SQLite como estão, num contêiner num Lightsail (US$ 7–12/mês, disco persistente); AgentCore na mesma região; LLM pelo Bedrock se o Haiku 5.5 estiver disponível lá, senão pela API da Anthropic (já implementada) | Zero mudança na persistência; latência baixa entre API, Runtime e Gateway; uma conta, um orçamento; encaixa na infraestrutura que a Medipreço está adotando | Lightsail sem papel IAM (chave de escopo mínimo para invocar o Runtime); SQLite num único servidor (o que já está nas limitações do MVP) |
| C. B com a Cloudflare na frente | Como B, com DNS, TLS e WAF da Cloudflare no plano gratuito | Proteção da borda sem mexer na aplicação | Mais um painel; não muda custo nem arquitetura |
| D. AWS "de produção" | ECS Fargate ou App Runner com RDS Postgres | Papel IAM, escala, banco gerenciado | Mais caro e mais trabalho; troca SQLite por Postgres, que está na Fase 0 do roadmap, não no case. App Runner não lista preço para São Paulo |

**Sobre o LLM:** o Bedrock deixa tudo na conta AWS e encaixa na história da Medipreço. A disponibilidade do Haiku 5.5 em São Paulo (na região ou por inferência entre regiões) e o preço no Bedrock **não foram confirmados**. O código aceita os dois provedores pelo mesmo protocolo, então a escolha pode ficar para o primeiro deploy.

## 11. Decisões para você

1. Hospedagem: B (tudo na AWS em São Paulo), com ou sem a Cloudflare na frente (C).
2. Conta AWS: nova (créditos) ou existente; orçamento com alertas em US$ 10 e 25.
3. LLM no Runtime: Bedrock (se disponível em São Paulo) ou API da Anthropic.
4. Ordem: implementar primeiro o código e os testes (sem AWS, num branch), e só provisionar depois que você aprovar o diff e a conta.

## Fontes (lidas em 05/12/2026)

- Preços do AgentCore (atualizada em 01/12/2026): https://aws.amazon.com/bedrock/agentcore/pricing/
- Runtime de nova geração como padrão, com a lista de regiões (12/11/2026): https://aws.amazon.com/about-aws/whats-new/2026/11/new-agentcore-runtime-default/
- Runtime V2 com x86 (29/11/2026): https://aws.amazon.com/about-aws/whats-new/2026/11/agentcore-runtime-x86-support/
- Regiões e recursos do AgentCore: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-regions.html
- Endpoints e cotas: https://docs.aws.amazon.com/general/latest/gr/bedrock_agentcore.html
- Inferência entre regiões (Memory, Policy, Evaluations): https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/cross-region-inference.html
- Gateway: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway.md e https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-core-concepts.md
- Autenticação de saída do Gateway: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-outbound-auth.md
- Policy: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-getting-started.html
- Policy e interceptadores Lambda (blog da AWS, 01/06/2026): https://aws.amazon.com/blogs/machine-learning/secure-ai-agents-with-policy-and-lambda-interceptors-in-amazon-bedrock-agentcore-gateway/
- Runtime em VPC: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-vpc.html
- Contrato HTTP do Runtime: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-http-protocol-contract.md
- InvokeAgentRuntime: https://docs.aws.amazon.com/bedrock-agentcore/latest/APIReference/API_InvokeAgentRuntime.md
- Observability: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability-get-started.md e https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability-configure.md
- Créditos do Free Tier (16/07/2025): https://aws.amazon.com/about-aws/whats-new/2025/07/aws-free-tier-credits-month-free-plan/
- Preços do Bedrock (linha da Anthropic não carregou): https://aws.amazon.com/bedrock/pricing/
- Lightsail: https://aws.amazon.com/lightsail/pricing
- App Runner: https://aws.amazon.com/apprunner/pricing/
- Cloudflare Containers (atualizada em 13/11/2026): https://developers.cloudflare.com/containers/platform/pricing/
- Cloudflare Workers, D1 e Durable Objects (atualizada em 03/12/2026): https://developers.cloudflare.com/workers/platform/pricing/
- Preço do Haiku 5.5 no Bedrock, só terceiros e divergentes: https://www.llmreference.com/provider/aws-bedrock/claude-haiku-5-5 e https://aws-bedrock-explorer.com/
