# Decisões e tradeoffs

Cada decisão diz o que escolhemos, o que ficou de fora e o preço da escolha. O histórico completo (com quando e por que cada uma mudou) está em `refinamento-v2.md` (DA-1 a DA-17) e no diário (`documentacao-processo.md`, decisões D1-x a D4-x).

## 1. O dinheiro é código determinístico; a IA nunca calcula

**Escolha.** Um motor puro (`billing/core/motor.py`) recebe contrato, competência, data de conhecimento e base, e devolve linhas, memória de cálculo, hipóteses usadas e um hash do resultado. Decimal, meio para cima, rateio por maior resto (DA-7).

**De fora.** LLM lendo o contrato e calculando; planilha com fórmulas.

**Preço.** Um contrato com uma regra de forma nova (por exemplo, coparticipação) exige código e teste novos, não só configuração. Aceitamos: cobrança errada custa mais que uma semana de desenvolvimento por modelo novo, e o comercial passa a saber antes de vender se o motor já cobra aquilo (simulador).

## 2. Contrato como configuração versionada, com status por parâmetro

**Escolha.** Cada contrato é um YAML (`app/contratos/`) onde cada parâmetro cita a cláusula e diz se é `confirmado` (está escrito) ou `hipotese` (o contrato não diz; escolhemos um padrão e listamos as alternativas). Trocar um parâmetro confirmado dá erro; um cálculo que usou qualquer hipótese sai como `definitivo = False` (DA-3, D1-1).

**De fora.** Uma DSL própria de regras (expressiva, mas mais uma linguagem para manter e auditar) e regras escondidas no código.

**Preço.** O YAML não descreve regra nova sozinho: ele parametriza regras que o motor já conhece. As hipóteses em aberto continuam sendo perguntas para a Medipreço (lista abaixo), não decisões nossas.

## 3. O "vídeo" e não a "foto": base bitemporal por consulta

**Escolha.** Todo evento guarda quando aconteceu (`data_informada`) e quando ficamos sabendo (`data_processamento`). O motor responde "quem estava ativo no dia X, sabendo o que sabíamos no instante Y" (DA-1). É isso que separa erro de execução de retroativo legítimo.

**De fora.** Recontar a foto do dia de corte, como hoje.

**Preço.** Consultas mais caras que a foto; resolvido com o cálculo por competência e cache no fechamento.

## 4. Fechamento congelado; diferença posterior vira ajuste com quatro olhos

**Escolha.** O fechamento aprovado é imutável (triggers no SQLite, inclusive contra INSERT depois da aprovação e DELETE do registro de aprovação). O que muda depois vira ajuste proposto por uma pessoa e aprovado por outra, com chave de idempotência (DA-6, D2-5, D2-6).

**De fora.** Reemitir a nota; editar o fechamento.

**Preço.** Mais um passo humano por ajuste. Em troca, toda nota é reproduzível e toda mudança tem autor e motivo.

## 5. Toda divergência é decomposta antes de virar ação

**Escolha.** Cada linha de nota é comparada com o que a regra manda e a diferença é quebrada em erro de execução, diferença de método, janela entre contagem e emissão e retroativo (DA-13). Só erro de execução objetivo vira proposta de correção; método e janela são escolhas de processo; retroativo é ajuste, não erro.

**De fora.** Um único "valor correto x valor cobrado".

**Preço.** Mais complexidade na conciliação. É o que permite dizer, por exemplo, que na NF-01187 da Bravo há R$ 2.505 de erro de execução (499 titulares cobrados contra 332) e R$ 30 que não são erro.

## 6. Prévia contínua: apurado separado de projeção, lote suspeito em quarentena

**Escolha.** O cliente vê o mês se formando (apurado até hoje e projeção). Um arquivo com sinais de erro (por exemplo, 600 entradas com data de 2025) fica em quarentena na chegada e entra só na projeção. Anular é sempre ato humano, com dois nomes e reversível (DA-2, D4-5).

**De fora.** Anular automaticamente o que parece errado; deixar o erro entrar e corrigir depois da nota.

**Preço.** Um lote legítimo pode esperar liberação da operação. Preferimos isso a uma nota inflada ou a uma anulação indevida.

## 7. O agente é estado no banco e workflows em código; o LLM só conversa

**Escolha.** O agente operacional (`api/agente.py`) guarda estado por organização, dispara workflows por evento e prazo (W2 lote suspeito, com lembrete e escalonamento; W4 prévia antes do fechamento; W9 recebimento conciliado; W10 explicação de cobrança) e escreve ao cliente sem ninguém pedir. Ele só lê por ferramentas tipadas e prepara propostas; executar exige a operação pedir e outra pessoa aprovar (DA-16, D4-1, D4-2).

**De fora.** Um agente autônomo com ferramentas de escrita; um chatbot que só responde.

**Preço.** Menos "mágica": cada intenção nova é um workflow novo em código. Em troca, dá para testar cada caminho e auditar o que foi feito.

## 8. Texto com números só por marcador, conferido por um verificador

**Escolha.** O texto ao cliente cita números por marcador (`{f:id}`) que só o código preenche. O verificador recusa número que não veio de ferramenta, unidade trocada, rótulo trocado ("cobradas" no lugar de "informadas"), competência ou empresa errada e relação entre valores que não fecha (por exemplo, uma "diferença" que não é a subtração declarada). Se recusar, vale o template (DA-11, D4-3, revisão do D4).

**De fora.** Confiar no modelo; conferir só se os números aparecem.

**Preço.** O verificador garante números, unidades, rótulos e relações, não o sentido da frase inteira (uma negação invertida passaria). Por isso o padrão é o template, e o LLM é opcional.

## 9. Intenção por regras primeiro; Naive Bayes, LLM e Jev só se o benchmark justificar

**Escolha.** A cadeia é regras, depois Jev, depois LLM, com limiar 0,6; abaixo disso a mensagem vai para uma pessoa. Dado de saúde nunca vai para modelo externo.

**O que medimos.** No conjunto de reserva (50 frases sintéticas, escritas por nós), as regras aceitaram 4 de 50 com precisão 1,00 e nenhuma ação errada; o Naive Bayes aceitou 16 de 50 com precisão 0,62 e 1 ação errada. LLM e Jev não foram medidos (sem chave; Jev em lista de espera). Detalhes em `app/bench/resultado.md`.

**Decisão.** Regras no MVP: cobertura baixa, mas o que o agente não sabe vai para uma pessoa, e isso é trabalho manual, não erro. Jev não adotado: falha o critério de termos de tratamento de dados (LGPD) antes de qualquer medição (D4-4). Não afirmamos que um modelo é melhor que outro.

## 10. Agendador simples, sem fila nem Redis

**Escolha.** Uma tarefa asyncio dentro da API chama o relógio do agente a cada `MEDIPRECO_AGENDADOR_SEGUNDOS`; fora da API, `python -m api.agendador --uma-vez` serve para cron. Duas travas contra duplicidade: cada efeito só acontece depois de gravar uma chave única em `workflow_execucao`, e um arrendamento de 5 minutos numa linha do SQLite deixa um processo por vez.

**De fora.** Celery, Redis, filas.

**Preço.** Não escala para muitos workers nem tem reprocessamento com backoff. Para o volume do MVP basta, e a idempotência por chave continua valendo com qualquer orquestrador depois.

## 11. LGPD desde o primeiro dia

**Escolha.** Ids pseudonimizados são dado pessoal. O agente nunca recebe id de pessoa ou evento, só referência opaca (HMAC por escopo) que o servidor resolve (D2-3); a saída para o agente passa por lista de campos permitidos; colunas a mais numa planilha (nome, CPF) são descartadas na leitura (D3-2); objeto de outra empresa responde 404 igual a inexistente (D3-4).

**Preço.** Depurar fica menos direto (é preciso resolver referências). Vale.

## 12. Monolito, SQLite no desenvolvimento, sistemas externos simulados

**Escolha.** Um monolito Python (FastAPI) servindo também o portal estático (Next.js). SQLite no MVP; o desenho assume Postgres em produção. Emissão de nota, cobrança e banco são adaptadores simulados que se identificam como simulados e ficam desligados em produção.

**Preço.** Não emitimos NFS-e de verdade (depende de prefeitura e contador) e a concorrência do SQLite é limitada (ver `limitacoes-e-roadmap.md`).

## 13. Canal do MVP: workspace web

**Escolha.** O cliente fala com o agente no workspace web; e-mail como aviso. WhatsApp fica para produção, só como alerta (DA-17).

**Preço.** Menos alcance no MVP; em troca, autenticação e rastro ficam no mesmo lugar.

## Hipóteses em aberto (perguntas para a Medipreço)

Padrões que escolhemos porque o contrato não diz. Todos estão no YAML como `hipotese`, com as alternativas, e o motor recalcula com qualquer uma.

| Contrato | Pergunta | Padrão usado |
|---|---|---|
| Todos | Quem sai no dia da apuração conta naquele dia? | conta (`inclusiva`) |
| Aurora, Bravo, Estrela | Dia 26 em fim de semana: conta no 26 ou no dia útil anterior? | no dia 26 |
| Bravo | "Efetivamente ativos no mês" (cl. 4.4): no dia 26, em algum dia ou pró-rata? | no dia 26 |
| Cedro | Pessoa transferida entre CNPJs conta uma vez? De qual dia é o rateio? Em que empresa conta no dia da transferência? | uma vez; dia do máximo; destino |
| Delta | A faixa vale para todas as vidas ou só para as que excedem? | por volume (com o degrau: 5.001 vidas custam R$ 4.991 menos que 5.000) |
| Faro | Divisor do pró-rata: dias do mês ou 30? Arredonda por vida ou no total? | dias do mês; no total |
| Processo | Em qual nota entra um ajuste? Quem aprova cada etapa? Quem responde contestação? Qual a base que o RH da Aurora usa para contar? | em aberto |

## 14. Revisão após a publicação

A mesma função escolhe as consultas no Runtime e na reconferência da API. O Gateway conserva quatro operações. O ID da NF virou filtro opcional de explicar_contagem e o ID do lote passou a ser opcional em status_lote: em uma conversa W2 vale o lote em discussão, em uma consulta sem referência vale o último recebido pela organização. NFs diferentes da mesma competência pedem identificação. A conciliação existente fornece os valores históricos. As consultas correntes seguem o apurado e a projeção da base efetiva. A API confere argumentos e fatos de novo antes de redigir. O custo é repetir a leitura, com isolamento e rastro verificáveis.
