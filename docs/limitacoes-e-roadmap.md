# Limitações do MVP e caminho até produção

O MVP prova a ideia ponta a ponta com os dados do kit. Esta página diz o que ele **não** prova e o que falta para cobrar um cliente de verdade com ele.

## O que não foi validado

| Item | Situação | Por quê |
|---|---|---|
| LLM na classificação de intenção | **não medido** | Sem `ANTHROPIC_API_KEY` neste ambiente nenhuma chamada foi feita. O código está pronto (`requirements-llm.txt`), mas não há número de qualidade nem de custo real |
| Jev | **não medido** | Sem acesso (lista de espera) e sem termos de tratamento de dados publicados; o critério de LGPD já impede a adoção antes de medir |
| Benchmark de intenção | **conjunto sintético** | 62 frases de desenvolvimento e 50 de reserva escritas por nós; o kit não tem mensagens reais de RH. Regras e frases têm o mesmo autor, então o desenvolvimento é um teto otimista. Não é estimativa de produção |
| Qualidade do texto com LLM | **não avaliada** | Sem chave. O verificador recusa número, unidade, rótulo, competência, empresa e relação errados, mas não garante o sentido da frase inteira (uma negação invertida passaria). Por isso o padrão é o template |
| Fluxos no navegador | **verificados no CI**, capturas conferidas por texto | O roteiro E2E roda no GitHub Actions e cada passo confere texto visível na tela. As capturas ficam no artefato `evidencias-ci`; quem escreveu o roteiro não conseguiu baixá-las do ambiente onde trabalhou (o host de download dos artefatos é bloqueado lá), então a revisão visual delas é do time |
| Hipóteses de contrato | **em aberto** | 16 parâmetros (em 6 contratos) que os contratos não definem (lista em `decisoes-e-tradeoffs.md`). O motor recalcula com qualquer alternativa, mas a escolha é da Medipreço |
| Números de produção | **inexistentes** | Tudo roda sobre o kit fictício, com o "hoje" fixo em 13/11/2026 |

## Limitações técnicas conhecidas

**Demo publicada.** O PH verificou a integração com o AgentCore e o Haiku 4.5 via Bedrock e a recusa de identidades não autorizadas em ENFORCE. Identificação do modelo e métricas corrigidas valem para chamadas novas. Não foi medida a qualidade média do modelo nas conversas de produção. Os dois SQLite ainda estão no disco temporário do Railway. A proposta de volume, backup e reset requer aprovação. [Procedimento](../infra/README.md)

**Dados e concorrência.** SQLite com uma conexão compartilhada (`check_same_thread=False`) e transações `BEGIN IMMEDIATE`. Funciona para um processo e o volume do MVP; com vários workers ou carga alta, trocar por Postgres. O isolamento por empresa é feito na aplicação (toda leitura passa pelo escopo), não por política no banco.

**Agendador.** Uma tarefa asyncio na API, ou cron chamando `python -m api.agendador --uma-vez`. Não tem reprocessamento com espera crescente nem fila. Se um tick passar de 5 minutos, o arrendamento expira e outro processo pode começar; a chave única por efeito ainda impede mensagem duplicada.

**Autenticação.** Login de demonstração (só fora de produção; em produção a rota não existe). Token HMAC de 8 horas guardado em `sessionStorage`; sair limpa o navegador, mas o servidor não revoga o token antes de expirar. Não há SSO, limite de requisições nem bloqueio por tentativas.

**Upload.** O limite de 5 MB é conferido depois de ler o arquivo na memória; em produção o limite tem de vir antes (proxy reverso ou leitura em blocos).

**Detecção de dado de saúde.** Por expressões regulares; pega os casos do conjunto (5 de 5), mas não é garantia. Mensagem marcada não vai para modelo externo e vai para uma pessoa.

**Sistemas externos.** Emissão de NFS-e, cobrança e banco são simulados (`billing/faturamento/adaptadores.py`) e se identificam como tal.

**Dependências.** O build do portal usa uma versão do PostCSS com alertas de segurança que só somem com o Next 16 (troca de versão principal). Ele roda só no build, sobre o nosso próprio CSS, e não vai para o navegador; ver `seguranca.md`. As ações do GitHub (`checkout@v4`, `setup-python@v5`, `setup-node@v4`) avisam que o Node 20 está sendo descontinuado; ainda funcionam.

**Observabilidade.** O uso do agente (ferramentas, tokens, custo, latência) fica no banco e aparece no Studio. Não há OpenTelemetry, alertas nem painel de operação.

**Interface.** O workspace foi testado em 390 px de largura e no desktop; não houve auditoria de acessibilidade.

## Caminho até produção

### Fase 0: antes do primeiro cliente real

1. Responder as hipóteses de contrato com a Medipreço (financeiro e jurídico) e marcar cada parâmetro como `confirmado`.
2. Definir o processo: quem aprova fechamento e ajuste, em qual nota entra um ajuste, quem responde contestação, prazos de cada cliente.
3. Postgres com migrações versionadas; o isolamento por empresa também no banco.
4. Login pelo provedor de identidade da Medipreço e dos clientes; revogação de sessão; limite de requisições.
5. Segredos num cofre (`MEDIPRECO_SAL_OPACO`, `MEDIPRECO_SEGREDO_TOKENS`, `MEDIPRECO_SEGREDO_SELO`); a aplicação já se recusa a subir em produção sem eles.
6. LGPD: base legal, política de retenção e exclusão, registro de operações, contrato com qualquer provedor de modelo que vá receber texto.
7. Deploy com backup e restauração testada.

### Fase 1: piloto em paralelo (2 a 3 meses)

O sistema calcula junto com a planilha de hoje, sem emitir nada. Todo mês a conciliação compara as duas e cada diferença é explicada (execução, método, janela ou retroativo). Critério para seguir: nenhuma diferença de execução sem explicação em dois fechamentos seguidos.

### Fase 2: o sistema emite

1. Adaptador real de NFS-e (com o contador), cobrança e conciliação bancária.
2. Fechamento pelo sistema, com quatro olhos, e o cliente vendo a prévia contínua.
3. OpenTelemetry, alertas e painel de operação.
4. Agendador numa infraestrutura de jobs (a idempotência por chave continua igual).

### Fase 3: IA onde o número mostrar que vale

1. Montar um conjunto de avaliação com mensagens reais, anonimizadas e com base legal.
2. Medir LLM (e o Jev, se publicar termos de tratamento de dados) contra as regras: cobertura, precisão das aceitas e ações erradas, além de custo e latência.
3. Adotar só se aumentar a cobertura sem aumentar as ações erradas. Mesmo adotado, o modelo continua sem decidir valor nem regra.
4. Canais além do workspace (e-mail, WhatsApp só como alerta).
