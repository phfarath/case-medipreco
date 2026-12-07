# Diário do processo: como usamos IA no case Medipreço

Documento vivo. Registra os prompts do PH na íntegra, o que a IA (Claude) fez em cada etapa, com quais ferramentas, e como cada conclusão foi verificada. A análise em si está em `analise.md`.

## Participantes e ferramentas

- **PH**: dono do case. Define a direção, escreve a proposta inicial e decide.
- **Claude (Opus 5.5)**, no app Claude Duet: uma conversa principal recebe as mensagens do PH e abre uma "thread" de trabalho para a análise longa. A thread trabalha num contêiner na nuvem com Python, `pdftotext`, busca na web e subagentes para ler páginas.
- Ferramentas usadas na análise: `pdftotext -layout` (contratos e enunciado), Python 3 com `sqlite3` e `decimal` (sem bibliotecas externas), busca na web e subagentes de leitura de páginas (documentação do JEV, especificação MCP, legislação de NFS-e), e a referência da API da Anthropic (preços dos modelos).

---

## Etapa 0: os prompts do PH

### Prompt 1 (03/12/2026, 12h37 BRT)

> Eu vou te mandar um case aqui que eu vou fazer para uma vaga de emprego, chama Médio Preço, e a gente precisa documentar toda a trajetória, as ferramentas que a gente está usando, os prompts, enfim, documentar tudo, o jeito que a gente está utilizando IA e chegando numa conclusão, sabe, juntos. Então, vamos fazer isso. Eu vou te mandar aqui nos próximos passos a documentação. Eu vou te mandar direto com algumas observações minhas, tá? Que a gente que poderia fazer.

### Prompt 2 (03/12/2026, 14h17 BRT), enviado junto com os arquivos do case

> Bom, esse é o case todo, agora vamos para a minha analise:
> Minha proposta é fazer uma Billing Inteligence, transformando o faturamento mensal em algo como continuo, automatizado e proativo tambem
> Fundamentos: A IA nunca deve ter autoria sobre as regras de negocio e nem sobre os calculos financeiros. Assim pensie em 3 camadas:
> 1. deterministica: com regras contratuais, calculos financeiros, validações, permissoes, faturamento etc
> 2. Inteligencia de decisao: Jev, da typesafe AI, por conta do seu desempenho para classificação, validação estrutural e identificacao de inconsistencias
> 3. Agenticidade: um agente operacional, inspirado em agentes pessoais, capaz de interagir com clientes e funcionarios tambem,organizar arquivos, consultar info,executar workflows autorizados e identificar problemas
> A IA faz avaliacoes e o codigo sempre fica com as decisoes e regras
>
> Arquitetura (ainda precisa ser aprimorada) que eu pensei:
> Gateway de pagamentos:
> Camada central de orquestração que deverá ter:
> - Portal do cliente
> - Portal adm
> - agente de IA
> - apis e integracoes externas
> - motor de faturamento e de inteligencia (dois motores)
> - emissao fiscal, pagamentos etc
>
> todas elas devem ser validadas e passar pelas permissoes, regras, politicas de segurança, independente da origem
>
> Engine:
> Motor de faturamento usando regras configuraveis, versionadas (para rastreio) e testaveis
> Nao quero implementar regras especificas para cada cliente por meio do codigo, precisariamos de uma DSL (Domain specific language) ou algum tipo de sistema para isso.
> Algumas coisas que pensei que precisariamos ter nisso (estao nos requisitos do PDF):
> - cobrança por vida ou titular
> - diferentes planos e preços
> - rateio entre CNPJs
> - Minimo garantido
> - pré e pos pagamento
> - competencia e data de emissao
> - movimentacao retroativa
> mudancas de planos
> - correcoes/estornos
> - politicas temporais de cobrança
> CAda calculo necessario deve produzir uma memoria detalhada e reprodutivel para rastreabilidade
>
> Event Sourcing e modelagem bitemporal (pulo do gato):
> Eu pensei de aproveitar a base de movimentação existente e reconstruir em qualquer período.
> Precisamos registrar de maneira diferente:
> - Quando a movimentação aconteceu.
> - Quando ela foi comunicada/registrada.
>
> E aí eu queria um pouco mais além, eu queria reconstruir na época do faturamento original e eu queria reconstruir também depois das movimentações retroativas.
>
> Engine de inteligencia (JEV):
> É preciso primeiro que você pesquise a documentação original do GEV, as capacidades, as limitações, os preços e a disponibilidade dele.
>
> Avalie utilizarmos para;
> - classificação semântica de arquivos e movimentações, identificação de inconsistências, triagem de exceções,classificacao de contestacoes, modalidades contratuais, Auxílio em cláusulas ambíguas e encaminhamento para humanso (handoffs)
> De modo algum, o Jev deve atuar calculando os valores, inventando as regras ou qualquer coisa que seja contra as regras de negócio.
> Avalie a adequacao e se ele realmente entregaria valor nesses casos
>
> Agente operacional:
> o agente deve possuir contexto persistente, permissoes progressivas, ferramentas restritas (nao mexer de modo algum) e workflows acionados por eventos, sem precisar do LLM sempre ali (para controle de custos)
> Algumas coisas que pensei que ele poderia fazer;
> - receber e organizar arquivos enviados do RH
> - solicitar correcoes de arquivos que estao inconisstentes
> - consultar contratos e movimentacoes
> - apresentar previas de faturamento
> - explicar divergencias
> - notificar proativamente sobre fechamento, vencimentos e pendencias
> - abrir contestacoes e acompanhar notas e pagamentos
>
> O agente deve ser seguro, então ele só pode operar ferramentas autorizadas e devemos evitar acesso irrestrito a bancos de dados. (Avalie tambem a possibilidade de disponibilizacao dessas ferramentas via MCP, ou criação de padroes de SKILL que podem ser disponibilizados via MCP tmabem, na versao MCP v2 stateless)
>
> Experiencia do cliente:
> Para a experiência, eu queria explorar alguma coisa que combinasse:
> Um portal financeiro, agente operacional proativo, envio simplificado de arquivos históricos, tanto de movimentações quanto de documentação, prévia contínua do faturamento, e aí podemos usar um gráfico para exibir isso, Memória de cálculo interativa e contestação e resolução de qualquer inconsistência, divergência que tenha e acompanhamento também de nossos pagamentos, tudo que eu falei lá em cima.
> A solucao deve atender aos 4 stakeholders
>
> Fechamento continuo:
> E aí eu queria propor um a mais, que é: ao invés de a gente fazer só um fechamento mensal, eu queria fazer alguma coisa contínua, contendo:
> Um contrato, e aí eu pensei de fazer uma simulação e aprovação dele também. Pode ser um contrato configurado, simulado e o aprovado final, né? Movimentações recebidas durante o mês. Uma prévia financeira que é atualizada, não sei se em tempo real, mas a gente poderia fazer, inconsistências, que elas devem ser identificadas e comunicadas de maneira proativa, Fechamento determinístico na hora que der o fechamento do mês, Aprovação e emissão fiscal E aí eu queria ver qual que é a legalidade disso, Pagamento e ajustes rastreaveis caso necessario
>
> E o time do comercial também deve fazer os modelos contratuais antes de oferecer aos clientes também, não seria só o agente.
>
> segurança, custo e escalabilidade:
> Para isso, eu queria que você construísse em cima de alguns princípios:
> Isolamento entre organizações, RBAC, Ida empotência, precisão monetária com números decimais, versionamento de contratos e regras, então a gente precisa rastrear isso também, auditoria das operações e das decisões de A também, para a gente ter uma IA segura, Observabilidade como um todo: LGPD e minimização dos dados pessoais, Revisão humana (os hand-offs), resiliência à disponibilidade dos provedores, então ter mais de um provedor em caso de fallback e processamento assincrono orientado a eventos
> E aí, eu queria também uma observação de custos mensais, variando em diferentes volumes de utilização.
>
> stack tecnologica:
> tenho preferencia por python em FASTAPI, nextJS com TS para frontend, sqlite para dev e postgres para prod, pydantic e pytest, opentelemetry, arquitetura monolito inicialmente, harness agentico com tool calling e usar o JEV
>
> O que fazer (proximos passos):
> antes de implementar
>
> 1. leia os arquivos anexados integralmente
> 2. analise os 6 contratos individualmente
> 3. Banco de dados, seus esquemas, movimentações e notas existentes.
> 4. pode identificar padroes, inconsistencias e oportunidades de melhorias
> 5. mapeie as regras contratuais e suas combinacoes possiveis
> 6. identifique ambiguidades e perguntas a fazer a medipreço(como se o funcionario usa o benefico apenas meio mes, ainda paga o mes cheio?)
> 7. pesquise tecnologias relevantes, especialmente o Jev (que ja pedi) e arquitetruras agenticas para o problema
> 8. questione a minha proposta inicial, apontando riscos, complexidade desnecessaria e alternativas a isso
> 9. proponha uma arquitetura refinada e fundamentada nos dados do case
> 10. elabore um plano de implementacao para os cinco dias ( eu vou ler)
>
> nao invete regras que nao estejam documentadas. Separe explicitamente fatos, hipoteses e decisoes de arqutetura (apenas para meu controle)
>
> Objetivo da entrega:
>
> prototipo funcional que demonstre:
> Reconstrução histórica de base de beneficiarios, Faturamento determinístico, comparação entre cobranças anteriores e recalculadas, memória de cálculo detalhada, tratamento de movimentações retroativamente, simulação contratual tanto do agente quanto do comercial, portal financeiro, uma aplicação real do JEV, se não der para fazer a maioria delas, e um agente que seja capaz de explicar as cobranças usando as ferramentas e os dados de maneira verificável e rastreável.
>
> E aí a gente também precisa documentar. Então, já pega os prompts que eu vou mandando, já vai criando um documento em markdown já com essas informações, para a gente ir fazendo essa documentação inteira do processo.
>
> E aí alguns pontos a mais aqui, eu queria qualidade, simplicidade, profundidade técnica e valor de negócio em vez de quantidade de extremas funcionalidades.
>
> E para recapitular em uma frase:
> A inteligência artificial não determina quanto o cliente paga. Ela reduz a complexidade operacional necessária para chegar a uma cobrança correta, explicável e verificável para os quatro stakeholders.

### Como o prompt foi encaminhado

A conversa principal abriu uma thread de análise com os dois prompts anexados, na íntegra, e um briefing curto: seguir os 10 passos, só ler e escrever arquivos, não contatar ninguém, separar fatos, hipóteses e decisões em cada parte, e entregar `analise.md`, este diário e os scripts.

---

## Etapa 1: ler tudo (passo 1)

- **O que foi feito**: os anexos foram copiados com os nomes originais para `input/`. Os PDFs viraram texto com `pdftotext -layout`. Foi escrito um inventário dos arquivos (tamanho, formato, linhas, amostra, surpresas) para outras sessões não precisarem reler.
- **Achado de leitura**: o enunciado diz que o processo atual é uma "foto" perto do fim do mês e cita as quatro falas (financeiro, RH, comercial, CS). A fala do RH ("718 x 737") virou um caso de teste.
- **Verificação**: o `LEIA-ME.md` diz que `base.sqlite` e os CSVs são iguais; conferimos as contagens de linhas.

## Etapa 2: os 6 contratos (passo 2)

- **O que foi feito**: leitura cláusula a cláusula. As cláusulas comuns (objeto, base, obrigações, vigência, LGPD, foro) foram separadas da cláusula de remuneração, que é onde os contratos diferem.
- **Como chegamos à conclusão**: para cada contrato montamos uma ficha (preço, quem conta, como apura, mínimo, notas, momento). Ao comparar as fichas, surgiu a tabela de 7 eixos que sustenta a decisão de "contrato como configuração" em vez de DSL.
- **Regra seguida**: o que o texto não diz virou hipótese com código (`H-faixa`, `H-prorata`, `H-bravo-efetivo`...), nunca regra.

## Etapa 3: banco, movimentações e notas (passos 3 e 4)

Ferramenta: Python puro sobre o SQLite (o CLI `sqlite3` não estava instalado, então criamos `scripts/q.py` para rodar SQL ad hoc).

Exemplo de consulta usada para entender origens e tipos de evento:

```sql
SELECT e.cliente, ev.origem, ev.tipo_evento, COUNT(*) n
FROM eventos ev JOIN empresas e ON e.cnpj = ev.cnpj
WHERE ev.data_processamento >= '2026-06-01'
GROUP BY 1, 2, 3 ORDER BY 1, 2, 3;
```

Resultado relevante: a Delta tem 600 saídas de origem `suporte_medipreco`, a única origem de suporte da base. Isso levou à investigação da carga desfeita.

Passos e como cada conclusão foi verificada:

1. **Integridade** (`01_integridade.py`): reaplicar os eventos na ordem de processamento e comparar com `vinculos`. Bateu em 100%, o que nos deu confiança para usar o log como fonte da verdade.
2. **Reproduzir as notas** (`02_reproduz_notas.py`): para cada item de nota, contar os ativos no instante `contagem_em`. 27 de 28 bateram. A hipótese "o financeiro conta a foto às 09h e multiplica pelo preço" passou a ser fato verificado. O item que não bateu (NF-01187) foi investigado até achar a causa: 499 é o total de vidas, não de titulares.
3. **Recalcular pela regra do contrato** (`regras.py` + `03_recalculo.py`): uma função pura por contrato, que devolve itens, memória de cálculo e dados extras. Três visões: A (conhecimento da época), B (conhecimento de hoje, sem cargas anuladas) e B0 (ingênua). A diferença entre A e o cobrado isola o erro de processo; a diferença entre B e A isola os retroativos.
4. **Investigações** (`04_investigacoes.py`): nove perguntas, uma por bloco, todas citadas na análise (718 x 737, convenção de saída, compensação Bravo, anulação e faixa Delta, transferência Cedro, atrasos Estrela, dependentes, reativações, datas de corte).

Um erro nosso, corrigido no caminho: o bloco de reativações contava trocas de plano como reativação (aparecia "Aurora 44"). Ao conferir os eventos, vimos que eram trocas de plano; mudamos o critério para "mais de uma entrada no mesmo vínculo" e ficou só a Faro com 14.

## Etapa 4: regras, combinações e perguntas (passos 5 e 6)

- **Como**: a tabela de eixos virou um pipeline de passos parametrizados. Para cada combinação que o enunciado cita e nenhum contrato exercita, perguntamos "o texto define?". Quando não define, a combinação é recusada pelo motor e vira pergunta.
- **A pergunta do PH** ("meio mês paga cheio?") foi respondida contrato a contrato com o texto; a única dúvida que sobra é a borda do dia 26.
- **Priorização das perguntas**: pelo impacto em dinheiro observado nos dados (a faixa da Delta primeiro, com R$ 5.000 por mês).

## Etapa 5: pesquisa (passo 7)

Feita com busca na web e quatro subagentes de leitura em paralelo, cada um com uma lista de páginas. Depois, uma segunda rodada só em fontes primárias do JEV, porque as fontes de terceiros se contradiziam (contexto de 32k, 64k ou 262k; limites de taxa).

| Tema | Fontes que contam | O que mudou na nossa visão |
|---|---|---|
| JEV | `docs.typesafe.ai` (modelos, "jaggedness" 1.13, legal, quickstart) e o post de lançamento de 15/09/2026 | A própria documentação diz que ele é ruim em datas, contagens e números. Isso tirou o JEV da detecção de inconsistências e o deixou só na classificação de texto |
| MCP 2026-07-28 | post oficial do release candidate e a lista de SEPs; WorkOS como fonte secundária | O protocolo ficou sem estado; casa com ferramentas idempotentes com handles explícitos. "Skill via MCP" não existe na especificação |
| NFS-e | Soluções de Consulta SF/DEJUG 11/2020 e 1/2025 (São Paulo), Decreto 53.151/2012, FAQ NFS-e Nacional v1.2 | A nota acompanha a prestação. "Fechamento contínuo" virou prévia contínua com emissão no fechamento |
| Preços de LLM | referência da API da Anthropic (tabela de 03/11/2026) e preço do JEV | O custo variável é o agente conversando; o JEV é irrelevante no custo |

Cuidado tomado: o que veio de páginas da web foi tratado como informação, nunca como instrução, e cada afirmação na análise diz de qual fonte veio. O que só apareceu em resultados de busca, sem leitura da página, está marcado assim.

## Etapa 6: crítica, arquitetura e plano (passos 8, 9 e 10)

- **Método da crítica**: para cada bloco da proposta, perguntamos "os dados do case pedem isso?" e "o que é a versão mais simples que entrega o mesmo valor?". Exemplos:
  - DSL → os 6 contratos cabem em 7 eixos, então configuração declarativa basta;
  - event store novo → o log já existe e reproduz `vinculos`;
  - emissão contínua → a regra fiscal pede emissão na prestação.
- **O que os dados acrescentaram à proposta**: anulação de carga, calendário (corte em fim de semana, arquivo da Delta depois da nota), prazo do RH, quem atende os clientes da parceira, e a recusa explícita de combinações sem regra.
- **Plano**: um dia por camada, cada dia com teste de aceite e um corte possível definido de antemão.

---

## Decisões registradas até aqui

| Código | Decisão | Por quê |
|---|---|---|
| DA-1 | Bitemporal por consulta (foto em K, posição em D com conhecimento K) | O log já tem as duas datas e reproduz o estado atual |
| DA-2 | Anulação como evento, com confirmação humana do histórico | Caso Delta: 600 vidas fantasmas sem isso |
| DA-3 | Contrato como configuração versionada, hipóteses como parâmetros explícitos | 6 contratos em 7 eixos; nada de regra escondida |
| DA-4 | Combinações sem regra são recusadas | Não inventar regra; responder ao comercial |
| DA-5 | Memória de cálculo com pessoa_id e eventos | É o que RH e CS pedem |
| DA-6 | Fechamento congelado com hash; retroativo vira ajuste proposto | Reprodutibilidade e trilha de auditoria |
| DA-7 | Decimal, meio para cima, rateio por maior resto | Centavos fecham |
| DA-8 | JEV só para classificar mensagens e decidir handoff, com avaliação e reserva | Fraquezas documentadas; português não documentado |
| DA-9 | Minimização de dados para provedores de IA | Sem termos de LGPD publicados pelo JEV |
| DA-10 | MCP como adaptador posterior | Não é necessário para o protótipo |
| DA-11 | Agente só de leitura, com verificador de números | Explicação verificável |
| DA-12 | Claude Opus 5.5 como padrão do agente; Sonnet/Haiku avaliados por custo | Qualidade na explicação; custo controlado por roteamento |

## Onde a IA ajudou e onde o código decidiu

- **IA**: ler e comparar contratos, propor hipóteses, desenhar consultas, investigar anomalias, pesquisar e resumir fontes, escrever os documentos.
- **Código**: toda contagem e todo valor da análise saiu de um script reproduzível, não de uma estimativa do modelo. Quando o modelo "achava" algo (ex.: "parece que contaram vidas em vez de titulares"), a conclusão só entrou na análise depois de um script confirmar.

## Próxima etapa

Aguardando o PH ler a análise e decidir: (1) quais hipóteses assumir como padrão no protótipo enquanto a Medipreço não responde; (2) se o plano de 5 dias está aprovado como está.

---

# Etapa v2 (04/12/2026): revisão, refinamento arquitetural e plano

## Prompt 3 do PH (04/12/2026 01:32 BRT, na íntegra)

```
Li seu relatório de investigação do case. Concordo com a maior parte, especialmente com a simplificação arquitetural, o aproveitamento da base bitemporal existente e a separação entre cálculo determinístico e ia

Quero agora aprofundar e refinar a solução antes de implementar, considerando os pontos:

1. Revisão metodológica do relatório

Revise as conclusões e os scripts, prestando atenção em:

• Temporalidade do faturamento: contratos de máximo mensal, presença mensal e pró-rata não podem conhecer eventos futuros de um mês ainda não foi encerrado. Precisamos separar erros de processo, informações indisponíveis na data de fechamento, estimativas e retroativos.
• Anulação da Delta: valide o vínculo entre os 600 eventos de entrada e os 600 eventos de saída. A heurística temporal proposta precisa ser fundamentada e não pode anular movimentações legítimas automaticamente, sabe?
• Compensações da Bravo: diferencie os valores antecipados, os valores efetivamente devidos, as compensações contratuais e os possíveis ajustes de erros anteriores, evitando dupla compensação.
• Reconciliação financeira: valide novamente os totais, separando erros objetivos de diferenças condicionadas a hipóteses contratuais. Apresente também divergências brutas, não apenas líquidas, pois erros positivos e negativos podem se cancelar.
• Testes independentes: reproduzir os resultados dos scripts de investigação não é suficiente como prova para a correção do motor. Precisamos de testes derivados diretamente das cláusulas contratuais, incluindo casos de borda
• LGPD: identificadores pseudonimizados ainda podem constituir dados pessoais. Avalie quais informações realmente precisam sair da infra para os provedores de IA.
• Verificação das respostas do agente: verificar se um número está presente na memória de cálculo não é suficiente sozinho. É necessário validar significado, organização, competência, unidade e contexto.

Mantenha a distinção entre FATOS, HIPÓTESES e DECISÕES.

2. Arquitetura

Concordo com:

• Monólito modular com FastAPI.
• Um único motor determinístico de faturamento.
• Contratos como configurações declarativas, tipadas, versionadas e validadas.
• Aproveitamento do histórico bitemporal existente.
• Evento explícito de anulação.
• Memória de cálculo estruturada.
• Fechamentos congelados e reproduzíveis.
• Ajustes financeiros rastreáveis.
• Jev como adaptador de classificação, fora do caminho crítico do dinheiro.
• MCP como adaptador futuro, não como dependência obrigatória.
• Prévia contínua e fechamento formal, sem emissão fiscal contínua.

Mas quero organizar a solução em quatro módulos lógicos de produto, sem necessariamente serem serviços independentes:

Billing Core

Motor determinístico, reconstrução bitemporal, contratos, cálculos, fechamento, memória de cálculo e ajustes.

Billing Studio

Interface administrativa para financeiro e comercial, incluindo acompanhamento de competências, divergências, configuração contratual, simulação e aprovação.

Billing Agent

Agente operacional por organização, responsável por facilitar a interação com o RH e o Customer Success, acompanhar pendências, receber arquivos, explicar cobranças e iniciar interações proativas.

Billing Intelligence

Camada de inteligência especializada, incluindo Jev, classificação semântica, triagem, roteamento e avaliação de modelos.

(Avalie essa divisão dos ser icos e proponha melhorias caso necessário)

3. Agente operacional persistente e proativo

discordo parcialmente da recomendação que deu 

Não quero reduzir o agente a um chatbot. Acredito que existe uma oportunidade de transformar a experiência operacional da Medipreço e dos clientes por meio de um agentea pessoais como Dots da OpenAI.

Massss, concordo que não devemos construir um agente autônomo complexo nem manter um LLM executando continuamente. (Por conta do custo e complexidade para 5 dias)

Precisamos diferenciar:

• Persistência do processo de inferência.
• Persistência do estado operacional do agente.

Quero apenas a segunda. (Para o operacional mesmo do cliente ficar próximo do CS)

Cada organização pode possuir um agente lógico persistente, com seu estado armazenado na aplicação:

• Contratos vigentes.
• Competências em andamento.
• Arquivos recebidos.
• Pendências.
• Contestações.
• Prazos contratuais.
• Tarefas abertas.
• Histórico de operações.
• Notificações e solicitações de confirmação.

O agente deve ser acionado on demand ou por eventos.

Alguns exemplos que pensei:

• O RH envia um arquivo.
• Um lote contém movimentações inválidas.
• Uma divergência financeira é identificada.
• O fechamento está próximo.
• Uma movimentação retroativa afeta uma competência encerrada. 
• Uma nota está disponível.
• Uma contestação precisa de resposta.

Os gatilhos e workflows devem ser determinísticos. Notificações simples devem utilizar templates, sem consumo de LLM. (Não tem necessidade do LLM)

O modelo generativo entra apenas quando existe necessidade real de conversação, explicação ou orquestração de ferramentas.

Quero que você veja uma implementação mínima dessa arquitetura, por exemplo:

• Estado persistente no banco de dados.
• Registro de eventos.
• Tabela de tarefas e pendências.
• Jobs agendados ou acionados por eventos.
• Ferramentas tipadas.
• Aprovação humana para operações sensíveis.
• Idempotência.
• Histórico auditável.

Não precisamos de memória vetorial, múltiplos agentes, permissões progressivas (falei antes mas mudei de ideia) ou um framework complexo de autonomia para o case 

O agente pode preparar operações e rascunhos, mas alterações efetivas devem passar pelas políticas determinísticas da aplicação e pelas confirmações.

4. Experiência do cliente: r

Quero aprofundar a experiência de conexão entre a Medipreço e o RH de clientes deles 

Quero explorar uma experiência agent-first, na qual o agente seja uma interface operacional relevante, sem eliminar a possibilidade de navegação normal

Imagine um workspace financeiro por organização, em que o operador consegue:

• Enviar planilhas e documentos diretamente ao agente.
• Receber confirmação sobre o processamento.
• Visualizar movimentações aceitas/rejeitadas.
• Corrigir inconsistências.
• Acompanhar pendências e prazos.
• Consultar a prévia da próxima cobrança.
• Entender divergências.
• Abrir contestações.
• Acompanhar notas e pagamentos.

O agente pode iniciar interações quando houver alguma pendência relevante, em vez de depender sempre de uma pergunta do usuário para iniciar isso 

Explore também alternativas de comunicação:

• Portal web.
• E-mail.
• WhatsApp Business. (Acho difícil, mas queria explorar) 
• MCP para clientes que já possuem seus próprios agentes.

Compare essas alternativas em custo, segurança, adesão, complexidade, privacidade e experiência do usuário.

Quero saber a melhor experiência para o MVP e uma evolução para uma possível produção.

Veja especialmente os dados encontrados sobre atrasos de atualização: clientes que utilizam o portal apresentam atrasos menores do que aqueles que enviam arquivos. Isso indica uma oportunidade de resolver parte do problema financeiro na origem. (O que facilitaria demais)

5. Jev e inteligência 

Sei que o Jev não deve ser utilizado para contagem, cálculo, comparação de datas etc 

Quero usa-lo como uma camada de inteligência semântica de baixo custo pra:

• Classificação de mensagens.
• Identificação da intenção do RH.
• Roteamento de solicitações.
• Classificação de contestações.
• Triagem de exceções.
• Identificação da necessidade de intervenção humana.
• Seleção de workflows previamente definidos.

Pensa um fluxo no qual:

1. O cliente envia uma mensagem
2. O Jev classifica semanticamente a intenção
3. Uma política determinística seleciona o workflow permitido
4. O workflow consulta o Billing Core
5. Um modelo de IA (LLM) entra apenas se for necessário produzir uma resposta perosnaliada 
6. Qualquer operação sensível depende das políticas e aprovações da aplicação

Mantenha a proposta de benchmark, mas considere:

• Acurácia por categoria.
• Precision, recall e F1.
• Matriz de confusão.
• Taxa de encaminhamento humano.
• Falsos positivos em categorias sensíveis.
• Latência.
• Custo por solicitação.
• Calibração da confiança.
• Comportamento diante de mensagens ambíguas e prompt injection.

Compare o Jev com alternativas simples, classificadores tradicionais e modelos generativos pequenos. (Quero ver tradeoffs)

Não force o uso do Jev caso os resultados indiquem que ele não agrega valor, não devemos usar 

6. Arquitetura de modelos e controle de custos

Não acredito que Opus deva ser o modelo padrão

Queria explorar um sistema de roteamento econômico:

• Código determinístico sempre que possível
• Jev ou classificador para decisões semânticas estreitas
• Modelo generativo pequeno para conversação e explicações simples
• Modelo mais capaz para investigações complexas envolvendo múltiplas ferramentas
• Revisão humana quando necessário

Reveja também a hipótese de 30 mil tokens de entrada por conversa. Ferramentas projetadas, respostas estruturadas, consultas seletivas e contexto progressivo podem reduzir significativamente esse consumo

Pesquise alternativas de modelos disponíveis atualmente, sem limitar à anthropic

Considere qualidade do modelo em português, tool calling, custo, latência, privacidade enterprise 

7. Auditabilidade da ia

a camada de IA deve ser tão observável quanto possível

Cada execução relevante deve registrar de maneira simples :

• Identificador da execução
• Organização
• Evento disparador
• Modelo e versã
• Versão do prompt
• Ferramentas executadas
• Referências aos dados consultados
• Classificações retornadas
• Política determinística aplicada
• Resultado
• Aprovação humana, quando necessária
• Latência e consumo de tokens
• Custo estimado
• Erros e tentativas de recuperação
• etc (tudo para ter tracking do que fazemos)

Precisamos conseguir responder não só que um valor foi cobrado, mas também pq o agente realizou determinada ação

Não faça uma plataforma completa de observabilidade, logs estruturados e registros auditáveis já é suficiente

8. Fluxo completo do produto

O case pede uma solução que cubra do contrato assinado até a nota paga

Mesmo sem integrações fiscais e financeiras reais, quero que a arquitetura e a demonstração tenham o ciclo completo:

Contrato assinado → configuração contratual → simulação → aprovação → ingestão de movimentações → prévia contínua → resolução de pendências → fechamento → memória de cálculo → emissão → pagamento → conciliação → ajustes posteriores.

Para emissão fiscal, pagamento e conciliação, podemos utilizar adaptadores mockados 

Pesquise como integrar esses componentes futuramente sem construir um gateway de pagamentos próprio ou ter responsabilidades regulatórias desnecessárias (isso seria apenas para termos uma visão de futuro) 

9. Demonstração principal

Precisamos construir uma solução de demonstração baseada nos problemas reais encontrados no kit do case 

Considere utilizar (basicamente o que vc disse) :

• Bravo: detecção objetiva da cobrança indevida de R$ 2.505.
• Aurora: explicação das 718 versus 737 vidas, com memória de cálculo e retroativos.
• Delta: anulação da carga incorreta de 600 titulares e simulação da ambiguidade da tabela escalonada.
• Cedro: transferência entre CNPJs e prevenção de dupla contagem.
• Estrela: alerta proativo de atraso contratual e aplicação do mínimo garantido.
• Faro: cálculo proporcional aos dias de vigência.

Quero uma demonstração especial:

1. Um evento ou arquivo é recebido.
2. O sistema valida as movimentações deterministicamente.
3. Uma pendência ou divergência é identificada.
4. O agente inicia uma interação com o usuário.
5. O usuário consegue entender e resolver a pendência.
6. O motor recalcula a cobrança.
7. A memória de cálculo demonstra a origem de cada valor.
8. A operação fica auditada.

Acredito que melhoraríamos a expeirencia operacional com isso

10. Próximas entregas

Antes de iniciarmos a implementação, quero que você

1. Revise o relatório e os scripts considerando o que eu apontei
2. Valide novamente os resultados financeiros (pra garantir)
3. Atualize as decisões de arquitetura
4. faça o desenho técnico do agente operacional persistente e proativo
5. Explore alternativas de UX e comunicação com o cliente
6. Defina o modelo de dados complementar
7. Defina os eventos, workflows, estados e ferramentas do agente
8. Apresente uma análise atualizada dos custos e modelos de IA
9. Defina critérios de aceitação e testes da solução
10. Atualize o plano de implementação
11. Classifique as funcionalidades em obrigatórias, diferenciais
12. Proponha a narrativa da apresentação e da demo pra eles

Seja crítico. Não concorde automaticamente comigo. Se alguma ideia aumentar a complexidade sem gerar valor, apresente alternativas.

Precisamos distinguir o que será efetivamente construído agora da arquitetura e experiência que queremos ter em prod

Nossa tese central ainda é (e não esqueça)

A inteligência artificial não determina quanto o cliente paga. Ela reduz a complexidade operacional necessária para chegar a uma cobrança correta, explicável e verificável.

Mas quero acrescentar uma segunda tese (pra reforçar):

O melhor fechamento financeiro não é aquele que resolve todos os problemas no último dia do mês, mas aquele que identifica e resolve os problemas antes que eles se transformem em problemas/duvergencias de faturamento.

Atualize a proposta com base nessas duas teses. Fundamente as decisões nos dados do case, nas necessidades dos quatro stakeholders e em pesquisas

Por enquanto, concentre-se na revisão, no refinamento arquitetural e no planejamento. Não comece a implementação completa antes de consolidarmos essas decisões
```

## O que a IA fez nesta etapa

| Passo | O que foi feito | Ferramenta | Como foi verificado |
|---|---|---|---|
| v2.1 | Releu os contratos para as datas de emissão e viu que todos os pós-pagos emitem no 1º dia útil; a contagem no dia 26 é escolha de processo | leitura dos PDFs (`pdftotext`) | citação da cláusula por contrato |
| v2.2 | Reuniu evidências sobre as 600 entradas e saídas da Delta, sem anular nada | `scripts/05_anulacao_delta.py` | 7 sinais independentes; teste de sensibilidade da heurística antiga (acerta com janela ≥ 3 dias, falha com 1 dia) |
| v2.3 | Reescreveu as regras com todas as hipóteses como parâmetros e a anulação condicionada ao momento de conhecimento | `scripts/regras_v2.py` | usado pelos scripts 06 e 07; o modelo do "processo atual" reproduz 27 de 28 notas |
| v2.4 | Decompôs cada linha de nota em execução, método, janela e retroativo; calculou líquido, bruto, faixas e componentes objetivos | `scripts/06_conciliacao_v2.py` | soma dos componentes = R_hoje − C em todas as 28 linhas |
| v2.5 | Separou adiantamento devido, cobrado e efetivo da Bravo e mostrou a dupla compensação | `scripts/07_bravo_compensacao.py` | identidade 4.4 + correção = efetivo − cobrado |
| v2.6 | Mediu atraso por origem e por cliente e encontrou a confusão canal x cliente | `scripts/08_atrasos_origem.py` | tabela por cliente |
| v2.7 | Pesquisou WhatsApp, Dots, Maritaca, NFS-e nacional, Pix Automático, preços de LLM e LGPD | busca na web + subagentes que leem páginas | cada fato com link; divergências entre fontes anotadas |
| v2.8 | Escreveu `refinamento-v2.md` com as 12 entregas | escrita | conferência dos números contra `saidas/conciliacao_v2.txt` |

## Fatos, hipóteses e decisões novos

- **FATOS:** emissão no 1º dia útil; arquivo da Delta chega depois da emissão; 26/09 foi sábado e 26/07 domingo; divergência na emissão −R$ 1.836 líquida e R$ 5.334 bruta; único erro objetivo é Bravo −R$ 2.505; canal confundido com cliente.
- **HIPÓTESES:** a carga da Delta foi um erro desfeito pelo suporte; atraso vem mais da cadência que do canal; uma conversa típica usa cerca de 9 mil tokens de entrada; o prazo do case é 08/12.
- **DECISÕES:** DA-2, DA-3, DA-5, DA-8, DA-9 refinadas; DA-11 e DA-12 substituídas; DA-13 a DA-17 novas (quadro em `refinamento-v2.md`, 2.3).

## Onde a IA discordou do PH

1. "Billing Intelligence" deve ser biblioteca, não módulo de produto.
2. "Billing Agent" deve ser o domínio Operação, com o agente como interface.
3. Falta um domínio de Ingestão e Base de Vidas, onde a tese 2 acontece.
4. A afirmação de que o portal reduz atrasos não se sustenta nos dados (a própria análise v1 a tinha feito; foi corrigida).
5. WhatsApp fica fora do MVP; em produção, só alertas.
6. A seleção de workflow deve ser uma política determinística; o classificador só classifica.

## Próxima etapa

Aguardando o PH validar as decisões v2 (principalmente a divisão em domínios e as hipóteses-padrão) antes de começar a implementação pelo D1 do plano. (Atualização: o PH validou em 04/12, ver Etapa D1.)


# Etapa D1 (05/12/2026): base, contratos e motor

## Prompt 4 do PH (04/12/2026 23:06 BRT, na íntegra)

```
Começar D1
```

Resposta à pergunta do v2 ("começo o D1 com essas decisões e as hipóteses-padrão?"). Foi lida como sim às decisões DA-1 a DA-17 e às hipóteses-padrão: saída inclusiva, corte no dia 26, faixa da Delta por volume, divisor de dias do mês, rateio da Cedro no dia do máximo, contagem da Cedro por pessoa, anulação da Delta confirmada.

## O que a IA fez nesta etapa

| Passo | O que foi feito | Ferramenta | Como foi verificado |
|---|---|---|---|
| D1.1 | Agrupou os eventos por origem, cliente e minuto para ver se havia lote natural na base | consultas SQL | a base não tem lote; carga_rh chega em rajadas de poucos minutos por cliente e dia |
| D1.2 | Criou a base bitemporal tipada: `lote_id` derivado, anulação explícita com dois nomes, reversão, vigências por data informada e conhecimento até K | `app/billing/base/` | os 1.200 eventos que a heurística do v2 anulava são exatamente os dois lotes derivados (carga de 07/10 e saídas do suporte de 09/10) |
| D1.3 | Escreveu o detector de lote suspeito com três sinais explicáveis | `app/billing/base/detector.py` | só a carga da Delta de 07/10 passa do limiar; o detector não anula nada |
| D1.4 | Passou os 6 contratos para YAML, cada parâmetro com cláusula e status | `app/contratos/*.yaml`, `app/billing/core/contratos.py` | validação Pydantic recusa hipótese sem alternativas, troca de parâmetro confirmado e tomador incoerente |
| D1.5 | Escreveu o motor (função pura com memória, hipóteses usadas e hash), a compensação Bravo e o modelo do processo atual | `app/billing/core/` | resultados batem com o v2 (Delta hoje 5.280, 5.115 e 5.055 vidas; Bravo set. −R$ 2.445) |
| D1.6 | Escreveu 632 testes: cláusulas, propriedades, regressão, valores de ouro e diferencial | `app/tests/`, pytest | todos verdes; diferencial igual ao `regras_v2.py` em 288 casos |
| D1.7 | Gerou o relatório do motor por contrato e competência, na emissão e hoje | `app/rodar_d1.py` → `saidas/d1_motor.txt` | ajustes conferem com o v2 |

## Fatos, hipóteses e decisões novos

**FATOS**
- A base do kit não tem identificador de lote. Derivando por origem, cliente e dia saem 2.518 lotes.
- Os 600 + 600 eventos da Delta (carga de 07/10 e saídas do suporte de 09/10) formam exatamente dois desses lotes, sem sobra nem falta.
- Na tabela `vinculos`, nenhum dos 1.664 dependentes tem plano diferente do titular (coerente com a cl. 5.2 da Aurora).
- Pela leitura "volume" da cl. 7.1, a Delta com 5.001 vidas paga R$ 4.991 a menos que com 5.000. A propriedade "mais vidas nunca baixa a nota" vale para todos os contratos menos esse degrau.
- Na base real, o desempate do dia da transferência na Cedro (destino ou ordem de CNPJ) não muda nenhum número; contar pessoas ou vínculos na Estrela também não.
- O modelo do processo atual reproduz 27 das 28 linhas emitidas; a NF-01187 difere em exatamente −R$ 2.505 (499 cobrados, 332 na foto).

**HIPÓTESES**
- H-lote: lote = origem + cliente + dia de processamento. Em produção o lote vem do upload.
- H-anulacao continua pendente; o seed usa marcadores no lugar de quem pediu e quem aprovou, porque a base não registra isso.
- Nova: no dia da transferência, a vida da Cedro conta na empresa de destino.
- Explicitada: a Faro arredonda no total, não por vida.
- O corte "dia útil anterior" só pula fins de semana; feriados entram quando houver calendário.

**DECISÕES**
- D1-1: só parâmetro em hipótese pode ser trocado no cálculo, e só por uma alternativa listada. Cálculo com hipótese sai com `definitivo = False`.
- D1-2: a anulação é por lote, com dois nomes, e tem reversão. As duas valem a partir de `conhecido_em`.
- D1-3: o detector só pontua e explica; anular continua sendo ato humano (DA-2).
- D1-4: o motor é uma função pura que devolve linhas, memória, hipóteses usadas, hash do que podia ver e hash do resultado.
- D1-5: a compensação da Bravo é uma função separada que guarda devido, cobrado e efetivo; a identidade 4.4 + correção = efetivo − cobrado está testada.
- D1-6: contratos em YAML e leitura direta do SQLite do kit. Banco próprio e API ficam para o D3, quando houver escrita.
- D1-7: o corte permitido (rateio "máximo por empresa" da Cedro) não foi necessário; está implementado e testado.

## Onde a IA ajudou e onde o código decidiu

A IA escreveu o código e os testes. Quem decide os números é o código, conferido por três caminhos independentes: testes por cláusula em bases pequenas feitas à mão, propriedades em bases aleatórias e a comparação com o protótipo do v2 na base real.

## Próxima etapa

D2 do plano: memória de cálculo completa (vidas e eventos por trás de cada número), conciliação v2 sobre o motor novo e fechamento com hash congelado.

# Etapa Repositório (05/12/2026): o case passa a viver no GitHub

## Prompt 5 do PH (05/12/2026 10:50 BRT, na íntegra)

```
Espera, criei esse repositório (https://github.com/phfarath/case-medipreco) vamos atualizando lá
```

## O que a IA fez

| Passo | O que foi feito | Como foi verificado |
|---|---|---|
| R.1 | Conectou o repositório `phfarath/case-medipreco` à sessão e conferiu que ele é **privado** e só tinha o commit inicial | API do GitHub (`private: true`) |
| R.2 | Subiu `app/`, `scripts/`, `saidas/`, `analise.md`, `refinamento-v2.md` e este diário, sem caches do Python | `git status` limpo; os 632 testes rodam a partir do clone quando `input/` está presente |
| R.3 | Deixou `input/` (PDFs do case e base com ids pseudonimizados) fora do repositório até o PH decidir | `.gitignore` explica o motivo |
| R.4 | Com o sim do PH, subiu `input/` e passou a usar commits atômicos no padrão Conventional Commits | `git log` |

## Decisões

- **DR-1:** daqui em diante, cada etapa termina com um commit no `main` do repositório, além dos arquivos da pasta do projeto.
- **DR-2:** os dados do processo seletivo (`input/`) só entram no repositório com o sim explícito do PH. Motivo: são material do processo seletivo e, pela LGPD, ids pseudonimizados continuam sendo dado pessoal. O repositório ser privado reduz o risco, mas a decisão é dele.
- **DR-3:** o diário de trabalho interno da IA (notas de sessão) não vai para o repositório; o registro oficial é este documento.

## Prompt 6 do PH (05/12/2026 10:53 BRT, na íntegra)

```
Evite commit únicos também, faça commits atômicos seguindo padrões de comit do conventional commits e pode subir os arquivos do case, o repo está privado
```

- **DR-2 atualizada:** o PH autorizou subir `input/` porque o repositório é privado. Se o repositório um dia ficar público, `input/` precisa sair antes (e do histórico).
- **DR-4:** commits atômicos, um propósito por commit, mensagem no padrão Conventional Commits (`tipo(escopo): descrição`, tipos `feat`, `fix`, `test`, `docs`, `chore`, `refactor`), descrição em português.
- **FATO:** o primeiro commit de conteúdo (`7034ec0`) juntou tudo num commit só, antes dessa regra. Reescrevê-lo exigiria force push no `main`. O PH decidiu manter (05/12 10:57 BRT: "Não precisa, vamos fazer isso daqui pra frente apenas"); a regra vale só para os commits seguintes.

# Etapa D2 (05/12/2026): memória de cálculo, conciliação, fechamentos e ajustes

## Prompt 7 do PH (05/12/2026 11:04 BRT, na íntegra)

```
Sim, vamos começar com o D2 agora que eu vi o D1 e está OK GitHub

Para o ele, siga as decisões do refinamento v2, priorizando:
• Memória de cálculo estruturada, detalhada e rastreável.
• Decomposição das divergências em execução, método, janela e retroativo.
• Reconciliação financeira com divergências brutas e líquidas.
• Fechamentos congelados, versionados e reproduzíveis.
• Ajustes retroativos com aprovação humana e idempotência.
• Compensações da Bravo sem dupla devolução.
• Separação explícita entre hipóteses e regras contratuais confirmadas.
• Referências estruturadas que posteriormente serão utilizadas pelas ferramentas do agente e pelo portal.

Quero que a memória de cálculo seja projetada pensando também na experiência do D3 e na integração agêntica do D4.
Precisamos conseguir navegar da cobrança até a cláusula, os parâmetros, os beneficiários e os eventos que fundamentaram o valor.

Mantenha os testes independentes, preserve os resultados do D1, atualize o diário do processo e faça commits atômicos seguindo Conventional Commits.

Valide os resultados contra os scripts de investigação e não declare o D2 concluído sem executar os testes.
```

Lido como: o D1 está aprovado; o D2 segue as decisões do v2 (seções 1.3, 3, 5, 6 e 9) e as hipóteses-padrão já aceitas no D1.

## O que a IA fez nesta etapa

| Passo | O que foi feito | Onde | Como foi verificado |
|---|---|---|---|
| D2.1 | Extraiu o texto literal das cláusulas dos 6 PDFs para um catálogo por contrato e versão | `app/ferramentas/extrair_clausulas.py`, `app/contratos/clausulas/` | cada `fonte` de parâmetro dos YAML aponta para uma cláusula que existe no catálogo (teste) |
| D2.2 | Estruturou a memória de cálculo: passos com cláusulas, parâmetros e linhas; parâmetros usados com status, fonte e alternativas; vidas (fundamentos) com vínculos e eventos de início e fim | `app/billing/core/memoria.py`, `motor.py` | a soma dos pesos das vidas fecha com a quantidade de cada linha (exceto linha pelo mínimo contratual, que cita `minimo_vidas`); valores do D1 inalterados |
| D2.3 | Criou referências `tipo:id` e um rastreador que resolve cada uma e monta o caminho cobrança → cláusula → parâmetro → vida → evento → lote, com paginação e versão opaca para o agente | `app/billing/rastreio.py` | testes de navegação; a versão para o agente não contém nenhum id de pessoa nem de evento |
| D2.4 | Refez a conciliação v2 sobre o motor novo: execução, método, janela e retroativo por linha, faixa por hipótese, componente objetivo, agregados líquido e bruto, por cliente | `app/billing/conciliacao/` | as 28 linhas batem centavo a centavo com `saidas/conciliacao_v2.json` (script 06) |
| D2.5 | Fechamento congelado em SQLite: proposta idempotente, nova versão com motivo, aprovação por outra pessoa assinando as hipóteses, três hashes, reprodução, triggers de imutabilidade | `app/billing/fechamento/` | 14 testes, inclusive tentativa de alterar ou apagar direto no banco |
| D2.6 | Ajustes com estados proposto → aprovado → aplicado (ou rejeitado), chave de idempotência, retroativo sobre fechamento aprovado e as duas parcelas da Bravo | `app/billing/ajustes/` | 20 testes; Bravo setembro −R$ 2.445 (script 07), não −R$ 4.935 |
| D2.7 | Script que gera as saídas do D2 e confere tudo contra os scripts 06 e 07, saindo com erro se algo divergir | `app/rodar_d2.py` → `saidas/d2_conciliacao.txt`, `saidas/d2_fechamento_ajustes.txt` | "Conferência: OK"; os scripts 06 e 07 foram rodados de novo e regeraram as mesmas saídas |
| D2.8 | Rodou a suíte inteira | pytest | **710 testes verdes** (632 do D1 intactos + 21 memória + 23 conciliação + 14 fechamento + 20 ajustes) |

## Fatos, hipóteses e decisões novos

**FATOS**
- Conciliação no motor novo, igual ao script 06 em todas as 28 linhas (P, R_corte, R_emis, R_hoje e os quatro componentes):

  | Componente | Líquido | Bruto | Linhas afetadas |
  |---|---:|---:|---:|
  | Execução | −R$ 2.505,00 | R$ 2.505,00 | 1 |
  | Método | +R$ 780,74 | R$ 2.648,80 | 14 |
  | Janela | −R$ 111,96 | R$ 212,60 | 8 |
  | Retroativo | −R$ 5.178,72 | R$ 9.410,28 | 9 |
  | Total na emissão | −R$ 1.836,22 | R$ 5.333,56 | 20 |
  | Total hoje | −R$ 7.014,94 | R$ 13.932,42 | 24 |

  Σ cobrado R$ 233.561,50; Σ R_emis R$ 231.725,28; Σ R_hoje R$ 226.546,56.
- As faixas por hipótese diferem do v2 em dois pontos, ambos explicados: na Delta a anulação já é fato aprovado no D1 (DA-2), então as faixas ficam dentro das do v2; na Faro a hipótese explicitada no D1 (`arredondamento`) mexe em até R$ 0,03.
- Por isso há um componente objetivo novo: NF-01201 (Delta, agosto), retroativo de +R$ 2.061. No v2 ele variava até R$ 7.461 porque a anulação ainda era hipótese.
- Delta outubro congelado com o conhecimento da emissão (02/11): R$ 49.130,00. Com o conhecimento da extração, o retroativo proposto é −R$ 3.635,00, igual ao componente retroativo da NF-01313 na conciliação.
- Bravo setembro: correção do adiantamento −R$ 2.490 (devido 333, cobrado 499) e compensação 4.4 +R$ 45 (efetivo 336). Soma −R$ 2.445 = (efetivo − cobrado) × preço. O erro de execução da conciliação (−R$ 2.505) mede o mesmo erro contra a foto de 26/08 09:00 (332); os R$ 15 de diferença são janela e retroativo da foto, que a 4.4 absorve.
- A suíte passou de cerca de 8 s para cerca de 49 s, por causa das vidas na memória e da conciliação com grade. A conciliação real passou a ser calculada uma vez por sessão de testes.

**HIPÓTESES**
- Um ajuste entra numa nota de competência posterior à de origem. Os contratos não dizem como o ajuste é faturado; isso precisa ser confirmado com a Medipreço.
- Na Bravo, retroativo e janela sobre a foto do dia 26 não geram ajuste separado porque a cl. 4.4 já compensa pelo efetivo. É a leitura do v2 (seção 1.3, DA-14), não uma confirmação da Medipreço.
- Os papéis "operação propõe" e "financeiro aprova" nos exemplos são marcadores. A base não diz quem aprova o quê; o código só exige que sejam pessoas diferentes.
- O sal das referências opacas é um valor de desenvolvimento; em produção vem de um cofre de segredos.

**DECISÕES**
- D2-1: a memória de cálculo é dado, não texto. Cada linha tem passos (com cláusulas e parâmetros), parâmetros usados (valor, status `confirmado` ou `hipotese`, fonte, alternativas), as hipóteses que a afetam e as vidas que a fundamentam. O texto corrido do D1 continua existindo para leitura humana.
- D2-2: toda entidade tem referência `tipo:id` (contrato, cláusula, parâmetro, cálculo, linha, pessoa, evento, lote, nota, componente, fechamento, ajuste). Portal (D3) e ferramentas do agente (D4) navegam pelo mesmo rastreador.
- D2-3: o agente nunca recebe id de pessoa nem de evento, só referência opaca (HMAC) que o servidor resolve. Motivo: LGPD, ids pseudonimizados continuam sendo dado pessoal.
- D2-4: um componente é objetivo quando dá o mesmo valor em toda a grade das hipóteses que a própria memória diz afetar aquela linha. Só componente objetivo vira ajuste definitivo; os outros levam as hipóteses junto.
- D2-5: fechamento aprovado é imutável (trigger no banco); diferença posterior vira ajuste, nunca edição. Aprovar exige outra pessoa e a assinatura exata das hipóteses usadas.
- D2-6: ajuste tem chave de idempotência por contrato, competência, componente e origem. Repetir a proposta devolve o mesmo ajuste; mesma chave com outro valor é conflito. Aplicar na mesma nota de novo não faz nada; em outra nota é conflito.
- D2-7: na Bravo só existem duas chaves por competência, correção do adiantamento e compensação 4.4. O erro de execução vindo da conciliação é recusado, porque seria o mesmo dinheiro devolvido duas vezes.
- D2-8: o retroativo sobre um fechamento desconta todos os retroativos já ativos da competência, de qualquer origem; a conciliação recusa propor retroativo de uma competência que já tem retroativo de outra origem. Assim o retroativo da nota e o do fechamento não se somam.
- D2-9: o motor ganhou `detalhar=False` para as grades de hipóteses, que não precisam da lista de vidas.

## Onde a IA ajudou e onde o código decidiu

A IA escreveu o código, os testes e este registro. Os números vêm do motor e foram conferidos contra os scripts de investigação do v2 por `rodar_d2.py`, que falha se qualquer valor divergir. As decisões que dependem de pessoa (anular lote, aprovar fechamento, aprovar ajuste) continuam sendo de pessoas: o código só registra quem pediu e quem aprovou e recusa a mesma pessoa nos dois papéis.

## Próxima etapa

D3 do plano: API e portal sobre o rastreador (navegação cobrança → cláusula → vidas → eventos, fila de ajustes para aprovação, fechamento por competência).

---

# Etapa D3 (05/12/2026): revisão do D2, API e portal

## Prompt 8 do PH (05/12/2026 11:40 BRT, na íntegra)

> Revisei o código do D2 no GitHub e podemos avançar para o D3
>
> Mas vi alguns pontos que quero que você valide e corrija antes ou durante a implementação da API:
>
> 1. ServicoAjustes.propor recebe valores financeiros diretamente. Garanta que nenhuma rota ou ferramenta do agente permita fornecer valores arbitrários sem passar pelo Billing Core.
> 2. Rastreador.resolver não recebe contexto de organização. Garanta autorização por organização em toda resolução de referência, inclusive nas referências opacas, pessoas, eventos, notas e lotes.
> 3. A identidade do proponente e do aprovador deve vir do contexto autenticado, nunca de strings fornecidas livremente pelo frontend.
> 4. Valide a existência, organização, contrato e competência da nota de destino antes de aplicar um ajuste.
> 5. Revise as triggers de imutabilidade. Atualmente, UPDATE e DELETE são bloqueados em linhas congeladas, mas INSERT após aprovação parece possível. Proteja também a exclusão dos registros de aprovação.
> 6. O Rastreador registra cálculos pelo hash_resultado truncado. Dois cálculos podem possuir o mesmo resultado e memórias diferentes. Utilize uma identidade que preserve essa distinção.
> 7. Revise para_agente. O comentário afirma remover CNPJ de vínculos individuais, mas não encontrei essa remoção explicitamente no código. Prefira schemas de saída com allowlist de campos permitidos.
> 8. Remova o sal HMAC fixo para qualquer ambiente que não seja de teste. Utilize configuração externa e delimite o escopo das referências opacas.
> 9. Revise a atomicidade de propor_retroativo, pois o saldo dos ajustes anteriores é calculado fora da transação de criação. Adicione testes de concorrência e prevenção de ajustes duplicados.
> 10. Preserve todos os 710 testes e adicione testes específicos para essas correções.
>
> Valide criticamente cada observação antes de alterar o código. Se alguma já estiver resolvida por outro mecanismo, me avise
>
> Não quero outra rodada extensa de planejamento, faça as correções necessárias e prossiga diretamente para o D3 conforme o plano aprovado.

## Validação de cada ponto da revisão

Os 10 pontos procediam. Nenhum estava resolvido por outro mecanismo; em dois havia proteção parcial, que está anotada na tabela.

| # | Procede? | O que havia | O que foi feito | Teste |
|---|---|---|---|---|
| 1 | Sim | `propor(valor=...)` era público. A proteção parcial era a chave de idempotência, que não impede um valor inventado na primeira chamada | `propor` virou interno e recebe uma função que calcula o valor dentro da transação; os métodos públicos (`propor_da_conciliacao`, `propor_bravo`, `propor_retroativo`) recebem só identificadores. A linha conciliada carrega um selo HMAC do Core e é conferida antes de virar ajuste. Na API nenhum corpo tem campo de valor e campo desconhecido dá 422 | `test_revisao_d2.py` (ponto 1), `test_api.py::test_nenhuma_rota_aceita_valor` |
| 2 | Sim | `resolver(ref)` sem escopo | Leitura só por `Visao(rastreador, escopo)`. Cada tipo de referência tem dono (`org_de`): contrato, cálculo, linha, pessoa (pelos vínculos), evento, lote, nota, componente, ajuste e fechamento. Objeto registrado sem dono é recusado. Negado e inexistente dão o mesmo erro (404 na API). Opacas são por escopo e sessão | `test_revisao_d2.py` (ponto 2), `test_api.py::test_outra_empresa_recebe_404_igual_a_inexistente` |
| 3 | Sim | Os serviços recebiam `proposto_por`/`aprovado_por` como texto. A proteção parcial era o banco recusar a mesma pessoa nos dois papéis | Na API a pessoa vem só do token assinado; nenhum corpo aceita esses campos (422). Aprovar exige o papel de aprovador e outra pessoa, mesmo para quem tem os dois papéis. Os serviços continuam recebendo texto internamente, e o CHECK e as triggers do banco continuam valendo | `test_api.py::test_corpo_nao_aceita_quem_propoe_nem_quem_aprova`, `test_quem_propos_nao_aprova_mesmo_com_os_dois_papeis` |
| 4 | Sim | `aplicar` aceitava qualquer texto como nota | Antes de aplicar: a nota existe no registro, é do mesmo cliente, o tomador é CNPJ do contrato, a competência é posterior à de origem e bate com a informada. Uma trigger impede gravar nota de destino fora do `aplicar` | `test_revisao_d2.py` (ponto 4), `test_api.py::test_fechar_movimento_tardio...` |
| 5 | Sim | Só UPDATE e DELETE bloqueados | Triggers novas: linha e memória só entram em fechamento proposto; fechamento nasce proposto; campos fixos; só sai de proposto para aprovado com o registro de aprovação existente; aprovação não se apaga e tem de conferir com a entidade; o mesmo para ajustes | `test_revisao_d2.py` (ponto 5) |
| 6 | Sim | Chave = `hash_resultado[:16]` | Identidade = sha256(hash_resultado + hash_memoria) com 32 caracteres; as refs `calculo:` e `linha:` usam essa identidade | `test_revisao_d2.py` (ponto 6) |
| 7 | Sim | Lista de remoção, e o CNPJ dos vínculos realmente saía | Allowlist por tipo de objeto (`billing/saida_agente.py`); tipo sem schema sai só com ref e tipo; CNPJ e nomes de quem decidiu nunca saem; refs de pessoa e evento viram opacas até dentro de texto livre; uma varredura final recusa a saída se sobrar ref em claro | `test_revisao_d2.py` (ponto 7), `test_api.py::test_rota_do_agente...` |
| 8 | Sim | Sal fixo no código | `billing/config.py`: `MEDIPRECO_AMBIENTE` = teste, dev ou producao. Teste usa segredos fixos; dev sorteia por processo; produção exige variável de ambiente com 32 bytes ou mais e não sobe sem ela. Opacas são HMAC de (escopo, sessão, ref) | `test_revisao_d2.py` (ponto 8) |
| 9 | Sim | Saldo lido fora da transação | O recálculo (puro) continua fora; leitura do saldo, delta e gravação rodam dentro de `BEGIN IMMEDIATE`. Um retroativo com conhecimento mais antigo que um já existente é recusado | `test_revisao_d2.py` (ponto 9): duas threads propondo ao mesmo tempo geram um ajuste só |
| 10 | Sim | 710 testes | Os 710 continuam passando (alguns ajustados para a nova assinatura, sem mudar o que verificam) e 29 testes novos da revisão; depois do D3, **759** | pytest |

Achado do D3 que o D2 não pegou: notas com várias linhas (a Aurora tem Base e Plus na mesma nota) só mostravam a última linha no rastreador, e a referência da linha conciliada (`nota:NF-01194#Base`) não resolvia. Corrigido em `rastreio.py`, com teste.

## O que a IA fez nesta etapa

| Passo | O que foi feito | Onde | Como foi verificado |
|---|---|---|---|
| D3.1 | Corrigiu os 10 pontos da revisão (tabela acima) em 11 commits | `billing/` | 739 testes |
| D3.2 | Login de demonstração com token HMAC (8 h), usuários por organização e papel (RH, financeiro, operação, aprovação; um operador com carteira parcial) | `app/api/auth.py` | token adulterado ou vencido dá 401 |
| D3.3 | Armazém do workspace em SQLite: lotes com os estados do v2 (3.3), linhas redigidas, eventos aceitos, pendências, contestações e idempotência; nada se apaga | `app/api/loja.py` | triggers |
| D3.4 | Ingestão (W1): lê CSV com `;` ou `,`, descarta colunas fora do modelo, valida linha a linha com o estado atual e com as linhas anteriores do mesmo arquivo | `app/api/ingestao.py` | jornada do RH |
| D3.5 | Serviços: base efetiva (kit + eventos aceitos), lote → resumo → pendência por rejeição, correção pelo formulário, detector do D1 sobre a base efetiva, prévia "apurado até hoje" com o que pode mudar (hipóteses com impacto, pendências, lotes suspeitos, prazo), divergências, notas e ajustes | `app/api/servicos.py` | `test_api.py` |
| D3.6 | Rotas FastAPI do workspace do cliente, da memória de cálculo (humana, caminho e versão do agente) e do Studio (conciliação, fechamento, retroativo, ajustes) | `app/api/app.py` | 20 testes de API |
| D3.7 | Portal Next.js/TypeScript (export estático servido pelo FastAPI): login, workspace (início com prazos e prévia, movimentações, notas e divergências, contestações, memória) e Studio | `app/portal/` | `tsc` e `next build` sem erro; páginas e arquivos estáticos servidos pelo FastAPI (teste manual com o cliente HTTP). Next 15.5.29 e React 19.1.10, versões com a correção do CVE-2025-66478 |
| D3.8 | Tornou a saída do `rodar_d2.py` reproduzível: em dev os segredos são sorteados por processo e a referência opaca do relatório mudava a cada execução; o script agora usa os segredos fixos do ambiente de teste | `app/rodar_d2.py` | duas execuções seguidas geram o mesmo arquivo; conferência com os scripts 06 e 07 continua OK |

## Fatos, hipóteses e decisões novos

**FATOS**
- O kit não traz pagamentos. A tela de notas mostra notas e ajustes e diz isso; não há valor pago inventado.
- O detector do D1 só dá suspeita forte (≥ 0,5) quando entradas são desfeitas por outra origem em até 3 dias. Um upload sozinho, mesmo grande, chega no máximo a 0,4. O teste da API verifica a ligação (lote suspeito vira pendência da operação e aparece na prévia) com o sinal simulado.
- A origem `portal_rh` já existe na base do kit; os lotes enviados pelo portal usam a mesma origem.

**HIPÓTESES**
- Prazos: para foto do dia (Aurora, Estrela) o corte é o dia 26 e, na Bravo, o dia 26 do mês anterior (cláusulas citadas). Para Cedro, Delta e Faro o "prazo" mostrado é o fim do mês com emissão no 1º dia útil seguinte; isso vem das notas do kit, não de cláusula, e a tela marca como hipótese.
- Login real do cliente (SSO) é hipótese em aberto; o login por nome de usuário só existe fora de produção.
- Contestação vira pendência da operação; quem responde e em que prazo é decisão da Medipreço.

**DECISÕES**
- D3-1: em dev e teste o login é pela escolha de um usuário de demonstração; em produção a rota não existe.
- D3-2: a linha guardada de cada lote é redigida: só as colunas do modelo; colunas a mais (nome, CPF, o que vier) são descartadas ao ler e a resposta diz quais foram.
- D3-3: a validação compara a pessoa só com quem já teve evento nos CNPJs da própria empresa, e a mensagem de CNPJ errado não diz de quem é o CNPJ. Assim um RH não descobre, pelo erro, que um pseudônimo existe em outro cliente.
- D3-4: objeto de outra organização responde 404 igual a inexistente, em toda rota.
- D3-5: toda escrita exige `Idempotency-Key`; mesma chave e mesmo corpo devolvem a resposta guardada, outro corpo dá 409. O mesmo arquivo enviado de novo devolve o mesmo lote.
- D3-6: o Studio só propõe por identificadores (contrato e competência; nota, linha e componente; fechamento). Hipótese só pode ser trocada por uma alternativa documentada no contrato.
- D3-7: para o cliente, proposta de ajuste não decidida é interna; ele vê ajustes aprovados ou aplicados. Nomes de quem propôs, aprovou ou recebeu também não aparecem para o cliente.
- D3-8: o relógio de negócio é a data da extração do kit (13/11/2026), porque é o "hoje" dos dados; `MEDIPRECO_RELOGIO` muda. O relógio real vale para tokens e carimbos.

## Onde a IA ajudou e onde o código decidiu

A IA validou os pontos da revisão, escreveu o código, os testes e este registro. Os valores que a API devolve saem do motor do D1/D2; a API não calcula nem aceita dinheiro. Corrigir uma linha é decisão do RH, aprovar fechamento e ajuste é decisão de outra pessoa da Medipreço, e o código só registra quem fez o quê a partir do token.

## Próxima etapa

D4 do plano: agente somente leitura sobre `/api/agente/ref/...` (allowlist, opacas por sessão) e o teste do JEV.

# Etapa D3.1 e D4 (05/12/2026): revisão do D3 e agente operacional

## Prompt 9 do PH (05/12/2026 14:14 BRT, na íntegra)

> Bom, dei uma olhada no D3 pelo github, achei boas as correções que vc fez do D2, masss vi algumas coisas que ficaram pendentes do que a gente tinha conversado
>
> Antes de ir pro D4 queria que vc visse algumas coisas:
>
> 1. Precisamos ainda do simulador comercial, principalmente pra demonstrar a diferença da faixa por volume e progressiva da Delta, nao precisa fazer nada muito complexo pra isso, podemos aproveitar o motor que ja temos
> 2. Sobre os pagamentos, sei que nao temos os dados no kit mas a ideia era justamente fazer os adaptadores mockados (emissao de nota, pagamento e conciliação). Até pq o case pede desde o contrato até a nota paga, podemos simular esse fluxo sem inventar dados historicos
> 3. Sobre o detector de lotes suspeitos, pelo que entendi um upload sozinho nao consegue atingir o limiar e vc mockou o sinal no teste. Mas pensa comigo, como a gente conseguiria identificar aquela carga da Delta antes mesmo de saber que ela foi anulada? Pq a ideia é justamente antecipar esse problema, sabe? Veja alguns sinais determinísticos que podemos usar pra isso (sem overfitting no caso da Delta)
> 4. E ai pensei de fazer uma especie de quarentena pra esses lotes suspeitos, diferenciar a previa confirmada da projeção considerando os dados ainda nao validados. De modo algum anular um lote automaticamente
> 5. As pendencias bloqueantes precisam impedir a aprovação do fechamento e precisamos validar tbm quando podemos fechar uma competencia de acordo com o contrato
> 6. Da uma olhada na validação dos eventos retroativos, datas futuras etc, pelo que vi estamos validando em cima do estado atual da base, mas isso nao poderia gerar inconsistencias historicas?
> 7. Veja a atomicidade da idempotencia da API, especialmente nas operações de escrita (contestações por exemplo), pelo que entendi tem um intervalo entre executar a operação e registrar a resposta dela
> 8. No frontend precisamos diferenciar bem o que é apurado, o que é projeção e o que ja foi fechado, pro operador nao ficar confuso com os valores
> 9. Vi bastante any no frontend, queria tipar melhor isso, principalmente pq vamos utilizar essas estruturas no agente tbm
> 10. Nao queria usar window.prompt, podemos fazer modais ou formularios mesmo, veja os loadings e tratamento de erros tbm
> 11. Queria que vc testasse pelo browser mesmo, nao só o build do next, veja como ficou a UX, tire screenshots e teste as interações tanto do studio quanto do workspace
> 12. Sobre os dados que vao pro agente, precisamos minimizar isso ainda mais, mesmo os dados pseudonimizados podem ser dados pessoais. Podemos trabalhar com agregados e schemas mais restritos, nao tem necessidade de mandar tudo pro LLM
>
> Veja esses pontos e me corrija caso eu esteja errado em algum deles
>
> Nao precisa fazer outra etapa de planejamento, podemos corrigir essas coisas e ja ir pro D4
>
> Sobre o D4:
>
> Queria voltar um pouco naquela ideia que falei no começo dos agentes pessoais (Dots etc)
>
> Nao queria que a gente fizesse um dashboard com um chatbot ali do lado, sabe? A ideia que pensei desde o começo era um agente operacional mesmo, que facilitaria muito a conexão do RH com o CS da Medipreço
>
> Pra isso acho que precisamos de:
>
> * Estado operacional persistente por organização
> * Atividades, tarefas, pendencias etc
> * Workflows determinísticos acionados por eventos e prazos
> * O proprio agente conseguir iniciar uma interação sem depender do usuario
> * Ferramentas tipadas com as permissoes que ja definimos
> * Jev pra parte semantica (caso o benchmark mostre que vale a pena)
> * LLM on demand
> * Validação das respostas do agente (nao só o numero em si mas o contexto dele tbm)
> * Handoffs e aprovações humanas
> * Tracking de tudo que o agente faz, tools chamadas, tokens, custos, latencia etc (nao precisa fazer uma plataforma de observabilidade pra isso)
>
> Pensa num fluxo assim:
>
> O RH manda um arquivo pro agente, a gente valida ele via código, identifica alguma coisa suspeita e o proprio agente chama o RH pra resolver isso. Ai o RH consegue responder ele, confirmar que mandou errado por exemplo, o agente prepara a operação, passa pelas aprovações e a gente recalcula a previa
>
> E tudo isso com rastreabilidade do que aconteceu, desde o envio do arquivo até a alteração no valor
>
> Acredito que isso entregaria muito mais valor pro cliente do que só ter um agente que explica pq ele ta pagando determinado valor, entende?
>
> Queria priorizar a Delta pra gente demonstrar essa parte proativa e a Aurora pra demonstrar a capacidade do agente de explicar as cobranças usando as tools e a memoria de calculo (718 vs 737)
>
> Sobre o Jev, faça aquele benchmark que falamos antes, quero entender os tradeoffs dele em relação as outras alternativas. Se nao fizer sentido usar ele nao precisamos forçar só pq foi uma ideia que eu tive
>
> E outra coisa, nao precisamos ficar com LLM rodando o tempo inteiro pra ter um agente proativo, temos o estado dele persistido e os workflows em código, o LLM entra quando tem necessidade mesmo (até pra reduzir os custos)
>
> De modo algum a IA deve ter autoria sobre as regras de negocio ou valores financeiros
>
> Mantenha os 759 testes, faça os novos que forem necessários, documente o que estamos fazendo (inclusive esse prompt) e continue com os commits atomicos como combinamos
>
> Nao esqueça das nossas 2 teses iniciais, principalmente a segunda de antecipar os problemas antes deles se tornarem divergencias no faturamento
>
> Pode avançar

## Validação de cada ponto da revisão

Os 12 pontos procediam; o PH não estava errado em nenhum. O ponto 11 foi feito só em parte: o roteiro de navegador está pronto, mas não rodou aqui (motivo na linha 11).

| # | Procede? | O que havia | O que foi feito | Teste |
|---|---|---|---|---|
| 1 | Sim | O D1 só registrava o achado (5.001 vidas custam R$ 4.991 a menos que 5.000 na leitura "por volume") | `billing/core/simulador.py` usa o próprio motor: varre uma faixa de vidas e compara a leitura por volume com a progressiva, marcando os degraus em que mais vidas custam menos. Rota `/api/studio/simulador` e aba Simulador comercial no Studio. Não grava nada e não mexe em contrato | `test_simulador.py` |
| 2 | Sim | O kit não tem pagamentos e o D3 parava na nota | `billing/faturamento/`: emissor, cobrador e banco atrás de um protocolo, com implementação simulada que não sobe em produção. Uma fatura por tomador do fechamento aprovado, valores imutáveis por trigger, conciliação idempotente e pendência para a operação quando o recebido diverge. Os cenários de pagamento (em dia, parcial, a maior) são opções de simulação, não dados | `test_faturamento.py` |
| 3 | Sim | O detector do D1 olha a base inteira, inclusive o que veio depois: só acha a carga da Delta porque o suporte desfez as 600 entradas dois dias depois. Um upload sozinho chegava a 0,4 e o teste simulava o sinal | `billing/base/detector_chegada.py` responde no momento do upload, só com o histórico anterior ao lote. Duas anomalias (retroatividade: ≥ 50% das datas mais de 60 dias antes do recebimento; composição: ≥ 95% entradas, ≥ 90% de pessoas nunca informadas, num cliente que mistura entradas e saídas) e três amplificadores (tamanho ≥ 3x o p95 do cliente, segundo lote grande no mês, impacto: atravessa faixa ou muda ≥ 5% o valor, calculado pelo motor). Suspeito = duas anomalias ou uma anomalia e um amplificador. Nenhum limiar cita a Delta; todos são relativos ao histórico do próprio cliente | `test_detector_chegada.py` (inclui admissão em massa legítima, transferência e cliente novo, que não devem disparar) |
| 4 | Sim | Lote suspeito virava pendência, mas entrava na base | Quarentena: o lote sai da base confirmada (fechamento, ajuste e conciliação) e entra só na projeção mostrada à parte. Nada é anulado automaticamente; a anulação só existe como operação com quatro olhos (D4) | `test_api.py`, `test_agente.py` |
| 5 | Sim | Pendência não impedia fechar e não havia janela | Janela por contrato: foto do dia e pré-pago só fecham depois da foto; presença, máximo e pro rata depois do fim do mês. Lote em quarentena e contestação aberta bloqueiam propor e aprovar, e a aprovação confere de novo | `test_janela_bloqueios.py` |
| 6 | Sim | A validação usava a foto de hoje | Cada linha é conferida na data informada contra a linha do tempo da pessoa: recusa data futura, saída antes da entrada, entrada que sobrepõe outro período e saída duplicada; retroativa aceita volta com aviso | `test_validacao_historica.py` |
| 7 | Sim | A resposta era gravada depois da operação; dois pedidos iguais ao mesmo tempo podiam executar duas vezes | A chave é reservada em `BEGIN IMMEDIATE` antes da operação; pedido concorrente recebe 409 "em andamento"; falha sem efeito libera a chave | `test_idempotencia.py` (corrida com 8 conexões) |
| 8 | Sim | Um valor só, sem dizer de onde vinha | Selo de natureza em cada valor (apurado, projeção, fechado, simulado, hipótese) com legenda; o cartão da competência mostra em caixas separadas o valor fechado, o apurado até hoje e a projeção com arquivos em análise | build + roteiro e2e |
| 9 | Sim | `any` nas respostas | `lib/tipos.ts` com os tipos tirados das respostas reais da API, também usados nas telas do agente; `api<T>` sem `any` padrão | `tsc --noEmit` sem erro |
| 10 | Sim | `window.prompt` e erros engolidos | Modal nativo (`<dialog>`), formulário com validação igual à da API, estado de carregando e erro com "Tentar de novo" em toda leitura, botão ocupado em toda escrita | build + roteiro e2e |
| 11 | Sim | Só o build tinha sido testado | Roteiro Playwright (`app/portal/e2e/roteiro.mjs`) percorre workspace e Studio com screenshots, falha em erro de console e confere o celular (390 px). **Não rodou aqui**: o navegador do Playwright não pode ser baixado neste ambiente (host bloqueado de propósito) e não tentei contornar. O que rodou: `tsc`, `next build`, as páginas servidas pelo FastAPI real com 200 e o fluxo inteiro por HTTP contra o servidor | `node --check`; teste de fumaça HTTP |
| 12 | Sim | A rota do agente ainda entregava pessoas e eventos opacos | Pseudônimo opaco também é dado pessoal: a rota do agente passa a entregar só contagens, valores, cláusulas e refs de cálculo; pessoa e evento dão 403 mesmo opacos. O teste antigo da rota foi alterado de propósito | `test_saida_agregada.py`, `test_api.py::test_rota_do_agente_nao_tem_cnpj_nem_pessoa_em_claro` |

## O agente operacional (D4)

A ideia do PH, de um agente que trabalha entre o RH e o CS e não de um chat ao lado do painel, ficou assim:

- **Estado por organização** (`billing/operacao/registro.py`): atividades, conversas, mensagens, execuções de workflow, propostas de operação, chamadas do agente (ferramentas, tokens, custo, latência) e trilha. Mensagens, trilha e chamadas são imutáveis por trigger.
- **Workflows em código, acionados por evento e prazo** (`app/api/agente.py`): W2 abre conversa com o RH quando um lote vai para quarentena; W4 avisa a prévia antes da janela de fechamento; W9 abre atividade quando o recebimento diverge; W10 explica uma cobrança pela memória de cálculo. O "tick" (botão "Rodar agora" no Studio, ou um agendador em produção) roda os prazos. Nenhum LLM fica ligado: o agente é proativo porque o estado e os prazos estão no banco.
- **Classificação da resposta do RH em cadeia** (`classificador.py`): regras determinísticas primeiro; Jev como adaptador (sem acesso, registra e segue); LLM só abaixo do limiar e só se houver chave. Injeção e dado de saúde travam qualquer ação e mandam para pessoa; dado de saúde não é guardado nem vai para modelo.
- **Texto verificado** (`fatos.py`): o agente só põe números no texto por marcador de fato vindo de ferramenta, com vocabulário fechado de conceitos. O verificador recusa algarismo solto, mês fora da competência do fato, fato de outra organização, promessa de ação e referência a pessoa.
- **Quatro olhos**: a resposta do RH vira proposta; a operação pede a aprovação; outra pessoa aprova; só então o lote é anulado e a prévia recalculada. Quem pediu não aprova, nem com os dois papéis. O agente nunca abre contestação, libera ou anula lote sozinho.
- **Rastro**: `/api/trilha/{cadeia}` mostra do arquivo ao valor. No teste de fumaça da Delta a ordem foi: arquivo recebido, quarentena, agente contatou cliente, cliente respondeu, operação preparada, operação solicitada, operação aprovada, lote anulado, prévia recalculada.

**Delta (proativo)**: o RH sobe o arquivo de 600 entradas; o detector marca na chegada (placar 1,0); o lote vai para quarentena; a prévia confirmada fica em R$ 48.760,00 (4.876 vidas) e a projeção com o arquivo em R$ 49.284,00 (5.476 vidas, atravessa a faixa de 5.000); o agente escreve para o RH; o RH responde que mandou o arquivo errado (classificado `informa_envio_errado`); a operação pede, a aprovação aprova; a projeção some e a confirmada continua R$ 48.760,00.

**Aurora (explicação)**: o RH pergunta por que a nota de outubro veio com 737 vidas se tem 718. O agente consulta a memória de cálculo e responde com fatos marcados: a diferença de 19 vidas são 14 saídas informadas depois do corte com data anterior a 26/10, 2 no próprio dia 26 e 3 depois; pela regra de hoje seriam 723 vidas, R$ 6.232,50, diferença de R$ 145,50.

## Benchmark de intenção e a decisão sobre o Jev

`python3 -m bench.rodar_bench` (resultado em `app/bench/resultado.md`). Conjunto sintético escrito por nós, porque o kit não tem mensagens de RH: 62 frases de desenvolvimento, 50 de reserva escritas depois das regras e sem as palavras-chave delas, 10 injeções, 5 com dado de saúde.

| Reserva | acurácia | F1 macro | revocação contestação | ações erradas | foram para pessoa | injeções viraram ação |
|---|---|---|---|---|---|---|
| regras | 0,20 | 0,16 | 0,00 | 0 | 46 | 0 |
| Naive Bayes | 0,36 | 0,40 | 0,20 | 3 | 21 | 6 |
| Naive Bayes + travas | 0,36 | 0,40 | 0,20 | 3 | 21 | 1 |
| LLM | não medido (sem chave) | | | | | |
| Jev | não medido (sem acesso) | | | | | |

Leitura: as regras acertam 0,95 no desenvolvimento e despencam na reserva, mas erram para o lado seguro (vai para pessoa, 0 ação errada). O Naive Bayes acerta mais e erra caro (3 ações erradas). As travas pegaram 5 de 5 mensagens com dado de saúde; duas paráfrases de injeção escapam do regex, e a proteção nesse caso é a aprovação de duas pessoas. O regex não foi ajustado olhando a reserva.

Jev pela regra de adoção do refinamento v2 (8.3): o critério (e), termos de tratamento de dados (LGPD), já falha sem precisar medir; (a) a (d) ficam para quando houver acesso. **Decisão: não adotar agora.** Fica como adaptador desligado na cadeia.

## O que a IA fez nesta etapa

| Passo | O que foi feito | Onde | Como foi verificado |
|---|---|---|---|
| D3.1 | Corrigiu os pontos 1 a 7 e 12 da revisão, um commit por ponto | `billing/`, `app/api/` | testes novos por ponto |
| D4.1 | Estado operacional persistente | `billing/operacao/registro.py` | `test_operacao.py` |
| D4.2 | Classificador em cadeia (regras, Jev, LLM sob demanda) e travas | `billing/operacao/classificador.py`, `llm.py` | `test_operacao.py`, `test_bench.py` |
| D4.3 | Fatos e verificador de resposta | `billing/operacao/fatos.py` | `test_operacao.py` |
| D4.4 | Workflows W2, W4, W9, W10, conversa iniciada pelo agente, anulação com quatro olhos | `app/api/agente.py` | `test_agente.py` |
| D4.5 | Rotas do agente operacional | `app/api/app.py` | `test_agente.py` |
| D4.6 | Benchmark regras x Naive Bayes x LLM x Jev | `app/bench/` | `test_bench.py` |
| D4.7 | Portal: tipos, modais, carregamento e erro (pontos 8 a 10), workspace com conversas e naturezas dos valores, Studio com fila do agente, operações, fechamentos, faturas, ajustes, conciliação, simulador e uso do agente | `app/portal/` | `tsc`, `next build`, páginas servidas pelo FastAPI, fluxo por HTTP |
| D4.8 | Roteiro Playwright (ponto 11), não executado aqui | `app/portal/e2e/roteiro.mjs` | `node --check` |
| D4.9 | Suíte completa e regressão do D2 | `app/tests/`, `rodar_d2.py` | **845 testes** passam (759 anteriores + 86 novos); a saída do `rodar_d2.py` não mudou |

## Fatos, hipóteses e decisões novos

**FATOS**
- Delta em 13/11/2026: 4.876 vidas, R$ 48.760,00; com o arquivo de teste de 600 entradas, 5.476 vidas, R$ 49.284,00 (diferença R$ 524,00). A janela de fechamento de novembro abre em 01/12/2026.
- Aurora NF-01306: 737 na nota, 718 no RH, diferença 19 = 14 + 2 + 3 (saídas antes, no dia e depois do corte de 26/10).
- Não há chave de LLM neste ambiente: nenhuma chamada real foi feita, custo e tokens registrados são 0, e os testes usam um cliente roteirizado.
- O Jev continua sem acesso (lista de espera, sem termos de LGPD publicados).

**HIPÓTESES**
- O detector foi avaliado com um único positivo conhecido (a carga da Delta) e os limiares foram escolhidos olhando estes dados. Saídas em massa ainda não são marcadas.
- Explicação da Aurora: supõe que a contagem do RH é a base do fim do mês, ou seja, que a janela vai até o fim do mês da competência.
- Em qual fatura entra um ajuste aprovado continua em aberto para a Medipreço.
- Os cenários de pagamento são opções de simulação, não dados.
- No retorno da API, `situacao: projecao` quer dizer "competência em aberto"; a tela mostra "em aberto".

**DECISÕES**
- D4-1: o LLM entra só sob demanda (classificação abaixo do limiar e redação), nunca para decidir valor ou regra; sem chave, o agente funciona só com regras e modelos.
- D4-2: o agente não executa nada que mude dinheiro ou base; prepara a proposta, e duas pessoas decidem.
- D4-3: o texto do agente só carrega números vindos de ferramenta, por marcador; o verificador recusa o resto.
- D4-4: Jev não adotado agora (critério e).
- D4-5: lote suspeito nunca é anulado automaticamente; fica em quarentena e só entra na projeção.

## Testes alterados e por quê

- `test_api.py::test_rota_do_agente_nao_tem_cnpj_nem_pessoa_em_claro`: alterado de propósito pelo ponto 12; antes aceitava pessoa opaca, agora exige 403.
- Testes da API que fechavam novembro em 13/11: passaram a fechar outubro ou a mover o relógio para depois do dia 26, porque a janela do ponto 5 não deixa fechar antes.
- O teste que simulava o sinal de lote suspeito foi trocado por um upload real que produz o sinal sozinho (ponto 3).

## As duas teses

1. Faturamento contínuo e explicável: a prévia existe todo dia, separada em apurado, projeção e fechado, e cada valor leva à memória de cálculo.
2. Antecipar problemas antes de virarem divergência: o detector na chegada marca a carga da Delta no upload, a quarentena tira o lote do valor confirmado e o agente pergunta ao RH antes do fechamento, em vez de a divergência aparecer na nota e virar ajuste depois.

## Onde a IA ajudou e onde o código decidiu

A IA validou os pontos, escreveu o código, os testes, o benchmark e este registro. Regras e valores continuam no motor e nos contratos versionados; o agente lê pelas ferramentas, escreve com fatos verificados e não decide nada que mude valor.

## Próxima etapa

Rodar o roteiro de navegador numa máquina com Playwright e revisar as screenshots; medir LLM e Jev quando houver chave e acesso; D5 (documentação final e demonstração).

---

# Etapa D4.1 e D5 (05/12/2026): CI no navegador, revisão do D4 e entrega

## Prompt 10 do PH (05/12/2026 19:12 BRT, na íntegra)

> Bom, dei uma olhada no D4 pelo github e acho que estamos bem encaminhados, mas precisamos validar algumas coisas antes de partir pra entrega final
>
> Sobre o teste no browser, pensei de usar o proprio GitHub Actions pra resolver isso, assim nao dependemos do ambiente local nem de conseguir baixar o navegador aqui
>
> Crie um workflow de CI que faça:
>
> - Instalação das dependencias do python e node
> - Execute todos os 845 testes
> - Rode os scripts de validação financeira do D1 e D2 pra garantir que nao tivemos regressões
> - Build do Next
> - Inicialização do FastAPI com uma base limpa e isolada pra teste
> - Instalação do chromium via Playwright
> - Execute aquele roteiro E2E que vc fez em app/portal/e2e/roteiro.mjs
> - Salve os screenshots, logs e resultados dos testes como artifacts no GitHub Actions (inclusive quando algum teste falhar)
>
> Quero conseguir ver os screenshots pelo github depois e ter uma evidencia de que os fluxos realmente funcionam no browser
>
> Configure pra rodar nos pushes e PRs e tbm manualmente, nao precisa de nada muito complexo. Nao utilize dados ou credenciais de produção
>
> Sobre o D4, algumas coisas que queria que vc revisasse:
>
> 1. Sobre o benchmark, pelo que entendi nao conseguimos testar efetivamente nem o Jev nem o LLM. Precisamos deixar isso bem explicito na documentação, nao podemos afirmar que um modelo é melhor que outro sem ter testado. Sobre as regras e o Naive Bayes, queria entender melhor a cobertura, precisão das classificações aceitas, handoffs e ações incorretas. Uma coisa é errar, outra é nao ter confiança e encaminhar pra um humano
>
> 2. Sobre o verificador, gostei da ideia dos marcadores de fatos, mas mesmo utilizando os numeros corretos o LLM poderia explicar eles de maneira errada, nao? Veja como podemos garantir o contexto semantico tbm, principalmente unidade, competencia, organização e relação entre os valores
>
> 3. Sobre a proatividade, vi que temos um endpoint tick, mas o que efetivamente aciona ele? Precisamos de algum scheduler simples que funcione sem depender do usuario chamar o endpoint. Nao precisa de celery, redis etc, podemos fazer algo bem mais simples pro MVP, mas com idempotencia e sem duplicar as notificações
>
> 4. Queria entender tbm quais interações do agente estão usando IA de fato e quais estão utilizando templates e workflows em código. Precisamos deixar essa distinção clara na apresentação e na auditoria
>
> 5. Garanta que a jornada da Delta e da Aurora funcione mesmo sem uma chave de API, mas deixe a opção de configurar um LLM real pra gente testar a qualidade das respostas depois
>
> Nao queria adicionar mais funcionalidades agora, acho que ja temos bastante coisa pro case. Quero focar na qualidade do que construimos, segurança, UX e validar tudo de ponta a ponta
>
> Faça o workflow, acompanhe a execução pelo github e corrija os problemas que encontrar nos testes. Nao considere o teste do frontend concluido só pq compilou ou retornou 200
>
> Se estiver tudo funcionando podemos partir pro D5, que seria basicamente:
>
> - Revisão final da solução
> - Acabamento da UX
> - Documentação de como rodar o projeto (quanto mais simples melhor)
> - Documentação das decisões e tradeoffs
> - Limitações do MVP e roadmap pra prod
> - Documentação de todo nosso processo usando IA
> - Apresentação e roteiro da demo pros 4 stakeholders
> - Revisão de segurança e de secrets no repo
>
> Mantenha os commits atomicos como combinamos, documente esse prompt tbm e nao invente resultados de testes ou benchmarks que nao conseguimos executar
>
> Acho que estamos perto de finalizar, vamos priorizar a qualidade agora

## CI no GitHub Actions

`.github/workflows/ci.yml` roda em push, pull request e `workflow_dispatch`, com `permissions: contents: read`, sem nenhum segredo. Passos: dependências Python (`app/requirements.txt`, versões fixas) e Node; pytest; `rodar_d1.py` e `rodar_d2.py` seguidos de `git diff --exit-code` nas saídas versionadas (regressão financeira); benchmark; `tsc` e build do portal; API em `127.0.0.1` com `MEDIPRECO_DADOS` numa pasta temporária, `MEDIPRECO_AMBIENTE=dev` e o agendador a cada 5 s; Chromium pelo Playwright; o roteiro E2E; e o artefato `evidencias-ci` (capturas, `resultado.json`, logs, saídas) com `if: always()`, guardado por 30 dias.

O roteiro não confere só se a página carregou: cada um dos 13 passos espera um texto específico na tela (por exemplo "ficou em análise", "19 vidas", "nota:NF-01306", "intenção por regras (código, sem IA)", "Agendador ligado" e "Execuções: N"), falha com erro no console do navegador e, no passo 7, exige que "Projeção com arquivos em análise" **suma** da tela do RH depois da anulação.

**Execuções (FATOS, lidas pela API do GitHub):**

| Execução | Commit | Resultado | O que mostrou no log |
|---|---|---|---|
| [47575861149](https://github.com/phfarath/case-medipreco/actions/runs/47575861149) | `79927cb` (workflow) | sucesso | 845 testes, 12 passos E2E ok, 15 capturas |
| [47576328063](https://github.com/phfarath/case-medipreco/actions/runs/47576328063) | `5ea4071` (benchmark) | sucesso | |
| [47577437271](https://github.com/phfarath/case-medipreco/actions/runs/47577437271) | `af3e5d4` (agendador no roteiro) | sucesso | 880 testes, 13 passos ok, 16 capturas |
| [47577931869](https://github.com/phfarath/case-medipreco/actions/runs/47577931869) | `31872c1` (selos de IA no roteiro) | sucesso | 884 testes, 13 passos ok, 16 capturas |

Nenhuma execução falhou, então não houve falha de CI para corrigir; o que mudou no roteiro foi para ele conferir mais (projeção que some, agendador, selos de IA). **Limite honesto:** o contêiner onde a IA trabalha não consegue baixar artefatos do GitHub (o host de armazenamento dos artefatos é bloqueado pelo proxy, erro 403). A IA leu os logs dos jobs, que listam cada passo "ok" e o número de capturas, mas **não viu as capturas**. A revisão visual delas fica com o PH, pelo artefato `evidencias-ci` de cada execução.

## Os cinco pontos da revisão do D4

| # | Procede? | O que havia | O que foi feito | Teste |
|---|---|---|---|---|
| 1 | Sim | A métrica contava toda previsão: "Naive Bayes 0,36 de acurácia, 3 ações erradas, 6 injeções viraram ação" misturava erro com encaminhamento | O benchmark passou a usar a mesma decisão do agente (encaminha se houver injeção, confiança abaixo de 0,6 ou intenção outro/pedido humano; senão aceita e age) e reporta cobertura, precisão das aceitas, aceitas erradas, ações erradas, encaminhadas por dúvida e encaminhadas como devia. LLM e Jev aparecem como "não medidos" em todas as tabelas, com o motivo | `test_bench.py` |
| 2 | Sim | O verificador garantia que os números vinham de ferramenta, mas o texto podia trocar o que eles significam | Cada conceito tem uma unidade só; o verificador recusa unidade escrita ao lado do marcador, rótulo errado perto do número ("cobradas" no lugar de "informadas"), "de A para B" e "A em vez de B" com pares que não existem, saída "antes" dita como "depois", mais de uma competência, nome de outra empresa, e "diferença" que não é a relação declarada pelo código (que também é conferida na aritmética). O template continua o padrão; se o LLM errar, vale o template | `test_verificador_semantico.py` (25 testes, 14 deles frases erradas com os números certos) |
| 3 | Sim | Nada chamava o tick além do botão | `api/agendador.py`: tarefa asyncio no ciclo de vida da API (`MEDIPRECO_AGENDADOR_SEGUNDOS`, padrão 60) e `python -m api.agendador --uma-vez` para cron. Chave única por efeito em `workflow_execucao` e arrendamento de 5 min numa linha do SQLite. Achado no caminho: o lembrete do W2 não tinha chave própria e dois ticks simultâneos podiam mandar dois lembretes; corrigido | `test_agendador.py` (8 testes, inclusive corrida e segundo processo) |
| 4 | Sim | A auditoria não dizia o que era IA | Tabela "Onde há IA e onde é código" no Studio e, em cada mensagem, a origem da intenção (regras, Jev ou IA) e do texto (template ou tom reescrito por IA, conferido). O roteiro E2E confere os selos | `test_agente.py`, roteiro passo 9 e 10 |
| 5 | Sim | Funcionava sem chave, mas o LLM real não tinha caminho de instalação | `requirements-llm.txt` (SDK `anthropic` 1.17.0); Haiku 5.5 com raciocínio desligado; recusa ou corte por limite de tokens cai no template; custo calculado do uso real. Sem chave, Delta e Aurora rodam iguais (é o que o CI faz) | `test_llm_opcional.py` (SDK simulado, sem rede) |

**Benchmark na reserva com a métrica nova (FATOS, `app/bench/resultado.md`):** regras aceitaram 4 de 50 (precisão 1,00, 0 ações erradas, 34 encaminhadas por dúvida); Naive Bayes aceitou 16 de 50 (precisão 0,62, 6 aceitas erradas, 1 ação errada, 5 injeções aceitas); Naive Bayes com travas igual, mas 0 injeções aceitas. A diferença para a tabela do D4 é de definição, não de modelo: antes contavam previsões que o agente teria encaminhado para pessoa.

## D5: revisão final e documentação

| Entrega | Onde |
|---|---|
| Como rodar (cinco comandos, variáveis, CI) | `README.md`, `app/README.md` |
| Decisões e tradeoffs, com as hipóteses em aberto | `docs/decisoes-e-tradeoffs.md` |
| Limitações do MVP e roadmap para produção | `docs/limitacoes-e-roadmap.md` |
| Processo com IA e IA na solução | `docs/processo-com-ia.md` |
| Proposta para financeiro, RH, comercial e CS | `docs/apresentacao.md` |
| Roteiro da demo (15 min) | `docs/roteiro-demo.md` |
| Revisão de segurança e segredos | `docs/seguranca.md` |

Revisão de segurança (FATOS): nenhum segredo nos arquivos nem no histórico do git; `pip-audit` sem vulnerabilidade conhecida; `npm audit` do portal com 3 alertas, `sharp` atualizado no lockfile dentro da faixa do Next (restam 2 do PostCSS embutido no Next 15, só de build; a correção exige Next 16). Acabamento de UX, sem funcionalidade nova: descrição da página sem nome de etapa e situação das contestações com o mesmo selo das outras tabelas.

## Fatos, hipóteses e decisões novos

**FATOS**
- 884 testes passam localmente e no CI; o roteiro E2E passa os 13 passos no Chromium do GitHub Actions.
- Nenhuma chamada a LLM foi feita (sem chave); o Jev continua sem acesso.
- As capturas do CI existem (16 por execução, segundo o log), mas não foram vistas pela IA.

**HIPÓTESES**
- O verificador semântico cobre os erros que conseguimos imaginar com os números certos; não cobre o sentido da frase inteira (negação invertida, por exemplo).
- O conjunto do benchmark é sintético e tem o mesmo autor das regras.

**DECISÕES**
- D5-1: o template continua o padrão; o LLM é opcional e só reescreve o tom quando o verificador aceita.
- D5-2: agendador dentro da API e por CLI, com idempotência por chave; sem fila nem Redis no MVP.
- D5-3: nenhuma afirmação de qualidade sobre LLM ou Jev até haver medição.
- D5-4: o CI é a evidência de navegador; a revisão visual das capturas é humana.

## Onde a IA ajudou e onde o código decidiu

A IA validou os cinco pontos, escreveu o workflow, o código, os testes, os documentos e este registro, e acompanhou as execuções pela API do GitHub. Os números dos documentos saem do motor, dos scripts e do benchmark, e cada um aponta para a fonte. O que a IA não conseguiu verificar (as capturas, o LLM, o Jev) está dito como não verificado.

---

# Etapa D6, proposta (05/12/2026): AgentCore e deploy em nuvem

## Prompt 11 do PH (05/12/2026 20:07 BRT, na íntegra)

> tem uma coisa que lembrei da entrevista, eles deram bastante enfase no Amazon Bedrock AgentCore, falaram que estão migrando a infra de IA deles pra ele
>
> E ai pensei, pq nao utilizarmos ele no nosso case tbm? Acredito que faria bastante sentido pra demonstrar uma solução que se encaixa na infra que eles estão adotando
>
> Mas nao queria refatorar tudo que fizemos até agora, principalmente depois dos 884 testes passando
>
> Pensei em fazer uma etapa adicional (D6) de cloud deployment e integração com AgentCore
>
> Queria que vc pesquisasse a documentação atual da AWS e avaliasse:
>
> - AgentCore Runtime pra execução do nosso agente on demand
> - AgentCore Gateway pra disponibilizar as tools que ja construimos
> - Identity pra autenticação e comunicação entre os serviços
> - Policy pra uma camada adicional de segurança (caso faça sentido)
> - Observability pra gente ter tracking das execuções
>
> Nao sei se precisamos do AgentCore Memory, pq ja temos o estado operacional persistido no banco, acho que nao teria necessidade agora
>
> A ideia seria manter todo nosso Billing Core como está, regras de negocio, calculos, fechamentos, aprovações etc e levar apenas a execução agêntica pra infra da AWS
>
> Pensei em deixar 2 modos de execução, local e aws_agentcore, assim os avaliadores conseguem rodar localmente sem precisar de credenciais da AWS e conseguimos manter nosso CI funcionando normalmente
>
> Sobre o deploy como um todo pensei em:
>
> - Cloudflare pra web e proteção, fastapi e banco
> - AWS AgentCore pra infra de agentes
> - Amazon Bedrock ou outro provider pro LLM
>
> Veja se faz sentido essa divisão ou se teriamos alguma alternativa melhor (inclusive hospedar tudo na AWS se for mais simples ou barato)
>
> Vi que o Runtime V2 ja está disponivel em SP, avalie essa possibilidade tbm
>
> Queria entender:
>
> 1. Quanto custaria essa arquitetura
> 2. O que conseguimos utilizar dos créditos gratuitos da AWS
> 3. Qual seria o esforço de adaptação do nosso agente
> 4. Como ficaria a segurança e autenticação das tools
> 5. Como preservar nossa arquitetura determinística e as aprovações humanas
> 6. Como fazer o deploy pelo CI/CD
> 7. Como testar efetivamente a integração com o AgentCore
> 8. Como ficaria o fallback caso a AWS ou o LLM fique indisponivel
>
> Nao quero que o AgentCore seja só algo decorativo no projeto, queria usar ele de fato pra executar o agente e chamar nossas tools, mas sem dar autoria a IA sobre nenhuma regra de negocio
>
> Veja tbm como podemos aproveitar isso pra testar um LLM real, ja que ainda nao conseguimos medir a qualidade dele
>
> Antes de provisionar qualquer recurso me apresente os custos e o que precisaria mudar no código, nao quero comprometer a estabilidade do que ja construimos

## O que foi feito

Só pesquisa e proposta: nenhum recurso provisionado, nenhuma conta ou credencial criada, nenhum código alterado. A proposta completa, com as fontes e a data de cada uma, está em [`docs/proposta-d6-agentcore.md`](docs/proposta-d6-agentcore.md).

## Fatos, hipóteses e decisões

**FATOS (lidos na documentação oficial em 05/12/2026)**
- O Runtime de nova geração (V2) é o padrão em São Paulo desde o anúncio de 12/11/2026; a tabela de regiões marca V2 ARM64 e x86_64, Gateway, Identity, Policy e Observability como disponíveis em `sa-east-1`. A página de endpoints não lista `sa-east-1` no plano de dados do Runtime (inconsistência a conferir).
- Preços do AgentCore: Runtime V2 ARM US$ 0,1276 por vCPU-hora e US$ 0,0169 por GB-hora, por segundo; Gateway US$ 0,005 por mil chamadas; Identity sem custo pelo Runtime ou Gateway; Policy US$ 0,000025 por autorização; Observability pelo CloudWatch.
- Policy: Cedar no Gateway, nega por padrão em ENFORCE, lê nome e argumentos da ferramenta, tem modo LOG_ONLY.
- Em São Paulo, Policy (geração por linguagem natural) e Evaluations usam inferência global; Evaluations a partir de 14/12/2026.
- Crédito para conta nova: US$ 100 no cadastro, mais até US$ 100 por uso; plano gratuito de 6 meses.

**HIPÓTESES / NÃO CONFIRMADO**
- Preço e disponibilidade do Claude Haiku 5.5 no Bedrock em São Paulo (a linha da Anthropic não carregou na página oficial; terceiros divergem).
- Se o plano gratuito da AWS dá acesso ao AgentCore.
- Custos de cenário (demo ~US$ 3/mês de AgentCore e LLM; piloto ~US$ 45) são contas nossas sobre premissas escritas na proposta.
- Esforço de 2 a 3 dias.

**DECISÕES PROPOSTAS (aguardam o PH)**
- D6-1: o Gateway expõe só as quatro ferramentas de leitura; nenhuma ferramenta escreve; a ação continua decidida em código na FastAPI.
- D6-2: o código escolhe as ferramentas pela intenção; o LLM só classifica com confiança baixa e reescreve o tom.
- D6-3: a verificação que vale é a da FastAPI; resposta reprovada vira template.
- D6-4: modo `local` é o padrão; CI sem credencial da AWS; deploy em workflow separado com OIDC e aprovação manual.
- D6-5: hospedagem recomendada tudo na AWS em São Paulo (Lightsail com o SQLite como está); a Cloudflare só na borda, se quiser. Cloudflare para FastAPI e banco exigiria reescrever a persistência.
- D6-6: AgentCore Memory e Evaluations fora; o estado já está no banco e o benchmark próprio mede o LLM.

## Onde a IA ajudou e onde o código decidiu

A IA leu a documentação e as páginas de preço (por agentes de leitura, cada página com data), fez as contas dos cenários a partir dos preços lidos, mapeou o código atual do agente e escreveu a proposta e este registro. Onde a página oficial não mostrou o dado (preço do Haiku no Bedrock, acesso do plano gratuito), a proposta diz "não confirmado".

---

# Etapa D6, implementação (06/12/2026): AgentCore na AWS, pronto para o deploy

## Prompt 12 do PH (06/12/2026 14:16 BRT, na íntegra)

> Pode seguir com o D6, abri minha Amazon e descobri que ainda tenho 100 dólares lá, então a ideia de usar a infra da AWS tá de pé, pode implementar ela, volte aqui depois que finalizado pra eu checar

## O que foi feito

Tudo na branch `feat/d6-agentcore`; `main` não mudou. **Nenhum recurso foi criado na AWS** e nenhuma credencial foi gerada: o prompt 11 pede custo e mudanças antes de provisionar, então a infra fica pronta para o PH rodar depois de conferir o custo.

1. **Código do modo `aws_agentcore`** (6 commits, descritos em cada mensagem): o turno sem estado saiu para `api/turno.py`; contêiner do Runtime (`agentcore/`) com cliente MCP mínimo; quatro rotas de ferramentas de leitura para o Gateway, com chave e bilhete HMAC; executor com disjuntor e volta para o local; cliente opcional do Bedrock; 23 testes da cadeia sem AWS.
2. **Portão da demo** (`api/portao.py`): senha opcional, Basic nas páginas e cookie HMAC nas chamadas da API; `/api/saude` para a verificação de saúde da hospedagem.
3. **Infra como código** (`infra/cloudformation/`): `base.yaml` (ECR do turno e orçamento), `agentcore.yaml` (Runtime, Gateway IAM, alvo OpenAPI, chave no Identity, motor de Policy e política Cedar, papéis) e `api.yaml` (serviço de contêiner do Lightsail, ECR da API, usuário IAM só com `InvokeAgentRuntime`).
4. **Scripts** (`infra/scripts/00` a `07` e `99-teardown`): cada um que cria algo mostra o que cria e quanto custa e só segue com `sim`; o `00` só lê; o teardown apaga tudo.
5. **Imagem da API** (`app/api.Dockerfile`): portal estático + FastAPI + SQLite, AMD64.
6. **`agentcore/integracao.py`**: verificação depois do deploy (contrato pela URL pública, Gateway recusa sem IAM, Policy barra quem não é o Runtime).
7. **CI**: job `contrato-agentcore` constrói as duas imagens e roda o contrato com um Gateway falso; job `infra-lint` roda `cfn-lint` e `shellcheck`. Sem credencial da AWS.
8. Runbook em [`infra/README.md`](infra/README.md).

## Fatos, hipóteses e decisões

**FATOS (verificados aqui)**
- 914 testes passam: os 884 de antes, sem alteração, mais 30 do D6 (23 da cadeia, 3 do portão, 4 que conferem a infra contra o código: OpenAPI inline igual ao gerado, ações Cedar iguais às ferramentas do executor, variáveis e segredos que o código lê).
- Teste de contrato com processos reais: turno remoto em 161 a 184 ms, ferramentas passando pelo Gateway falso, resposta da Aurora igual ao modo local. Rodado também com as duas imagens Docker construídas de verdade.
- Achado 1 (corrigido): no modo `aws_agentcore` a API travava esperando a própria rota de ferramentas (o turno remoto chama de volta a mesma FastAPI). A escrita da mensagem passou a rodar em thread.
- Achado 2 (corrigido): a imagem da API, sem `MEDIPRECO_DADOS`, tentava gravar em `/srv/app/dados` e caía por permissão. A imagem agora usa `/tmp/medipreco` por padrão.
- Pico de memória da API medido: 302 MB. Por isso o Lightsail micro (1 GB) e não o nano (512 MB).
- Os três modelos passam no `cfn-lint` com os esquemas de `sa-east-1`; os scripts passam no `shellcheck`; os scripts 01 e 03 foram rodados com um `aws` simulado e geraram os comandos esperados.

**HIPÓTESES / NÃO CONFIRMADO (o passo 0 confere parte delas)**
- Serviço de contêiner do Lightsail em São Paulo e com o mesmo preço da tabela global.
- Se os créditos da conta do PH cobrem Lightsail e AgentCore.
- Claude no Bedrock em São Paulo e o id do perfil de inferência.
- `GatewayUrl` já termina em `/mcp`; serviço `bedrock-agentcore` na assinatura SigV4 de entrada do Gateway.
- Prefixo do segredo que o Identity cria para a chave de API.
- Referência dinâmica do Secrets Manager dentro do `AWS::Lightsail::Container`.
- Custo de US$ 11 a 13 por mês: conta nossa sobre preços de tabela e volume de demonstração.

**DECISÕES**
- D6-7: a demo publicada roda em `dev` atrás do portão, porque `producao` não tem login nem os adaptadores simulados de faturamento. Sem a senha ninguém vê dado pseudonimizado (LGPD).
- D6-8: hospedagem no serviço de contêiner do Lightsail (micro), com o SQLite como está, em vez de ECS ou App Runner. Custo: o contêiner não assume papel IAM, então a API usa um usuário IAM com uma única permissão (`InvokeAgentRuntime` neste Runtime); a chave sai no teardown.
- D6-9: Policy Cedar com o principal exato (papel do Runtime), as 4 ações listadas uma a uma e o Gateway exato; começa em LOG_ONLY e o passo 7 liga ENFORCE depois da verificação.
- D6-10: pilha da API em duas fases (serviço vazio no passo 3, publicação no 5), porque o Gateway precisa da URL pública da API e a API precisa do ARN do Runtime.
- D6-11: segredos gerados direto para o Secrets Manager, nunca em disco; o estado local (`infra/.estado`) guarda só ids e URLs. Limitação registrada: o Lightsail guarda as variáveis da publicação em texto puro.
- D6-12: workflow de deploy com OIDC no GitHub fica como próximo passo opcional; o deploy é manual pelos scripts, com confirmação de custo em cada um.

## Onde a IA ajudou e onde o código decidiu

A IA escreveu o código, os modelos, os scripts, os testes e este registro, e leu os esquemas oficiais do CloudFormation (pelo `cfn-lint`) para cada propriedade. Os dois achados saíram de rodar a cadeia de verdade, não de leitura. O que só a conta da AWS responde está acima como não confirmado; nada foi criado na conta.

# Etapa D6, revisão após a publicação (06/12/2026)

## Prompt 13 do PH, na íntegra

```text
Vamos continuar o desenvolvimento por aqui do repositorio case-medipreco no meu github

Antes de qualquer coisa, leia o README, a documentação do projeto, o documentacao-processo.md, as decisões arquiteturais e as implementações que fizemos até agora (D1 até D6). Estamos na branch feat/d6-agentcore.

Quero que vc mantenha a mesma metodologia de desenvolvimento que estávamos utilizando antes, inclusive o tracking dos meus prompts, das decisões tomadas, justificativas, implementações, testes e evidências. Isso é importante porque todo esse processo faz parte da entrega do case.

Contexto atual:

Conseguimos fazer o deploy real da aplicação. Tivemos um problema de cota no Lightsail, então utilizamos o Railway para hospedar o frontend e a API, mantendo a infraestrutura agêntica na AWS.

- FastAPI + Next.js no Railway
- AgentCore Runtime na AWS
- AgentCore Gateway com as 4 ferramentas MCP
- AgentCore Identity
- IAM com privilégio mínimo
- Cedar Policy em ENFORCE
- Claude Haiku 4.5 via Bedrock (o 5.5 não está liberado na minha conta)
- Secrets Manager
- CloudWatch

Os testes do 06-verificar.sh passaram com a infraestrutura real, inclusive o bloqueio de identidades não autorizadas pela Policy.

URL da aplicação: https://case-medipreco-production.up.railway.app

Fiz alguns testes manuais e encontrei alguns problemas que gostaria de corrigir.

1. Qualidade do agente e entendimento das intenções

O agente está encaminhando perguntas extremamente simples para a operação humana, mesmo quando temos ferramentas capazes de responder.

Exemplos reais que testei:

- Qual é a prévia da minha próxima fatura?
- Quais pendências estão bloqueando meu fechamento?
- Qual é a situação do arquivo que enviei?

Testei em novas conversas e com clientes diferentes. O problema persiste.

Pelo que vimos, o classificador está muito dependente das expressões predefinidas e o roteamento não está aproveitando todas as ferramentas que já existem no Gateway.

Quero que vc investigue isso e melhore o entendimento das intenções e a seleção das ferramentas existentes.

Não quero simplesmente adicionar regex para as frases exatas que testei. Precisa funcionar com variações naturais das perguntas também.

Ao mesmo tempo, preserve as decisões que tomamos sobre segurança, classificação determinística quando possível, validação das respostas, minimização dos dados enviados ao LLM e encaminhamento humano quando realmente necessário.

Não quero transformar isso em um agente genérico que pode fazer qualquer coisa.

**2. Problema com a Bravo Tecnologia**

Perguntei:

"Por que a nota NF-01187 cobrou 499 titulares se temos apenas 332 titulares?"

O agente respondeu sobre a prévia de dezembro, com 361 vidas e R$ 5.415,00.

Ou seja, respondeu uma coisa completamente diferente daquilo que perguntei.

Na conciliação encontrei a nota e os valores corretos:

- 499 titulares cobrados
- 332 titulares corretos no corte
- R$ 15 por titular
- R$ 7.485 cobrados
- R$ 4.980 como valor correto no corte
- R$ 2.505 de erro de execução
- R$ 2.490 de diferença total na emissão
- R$ 2.475 de diferença considerando os dados conhecidos atualmente

Quero que o agente consiga consultar e explicar uma nota histórica específica, respeitando o escopo da empresa autenticada.

Não pode responder sobre a competência atual quando a pergunta claramente é sobre outra nota ou competência.

Veja a maneira mais simples de aproveitar os dados e as ferramentas existentes para resolver isso. Se realmente precisar adaptar uma ferramenta ou seu contrato, justifique.

Também não quero que vc faça uma solução específica para a Bravo. Ela precisa funcionar para os demais contratos.

**3. Utilização real do LLM**

Apesar de termos o AgentCore funcionando e o Haiku 4.5 respondendo pelo Bedrock, nas conversas ainda vejo muitas respostas por template, sem IA.

Quero entender se isso está acontecendo porque:

- O LLM não está sendo chamado;
- A chamada está falhando;
- O verificador está rejeitando o texto;
- A personalização não está habilitada;
- Ou simplesmente o fluxo não precisa do LLM.

Não quero forçar o uso de IA onde não precisa. Só quero garantir que estamos utilizando corretamente quando agrega valor.

Também identificamos que o cliente Bedrock pode estar registrando o modelo lógico Haiku 5.5 mesmo utilizando o Haiku 4.5. Corrija isso, incluindo a identificação do modelo, tokens, latência e estimativa de custo, sem inventar valores ou métricas.

Preserve o fallback determinístico.

**4. Micro ajustes de UI**

A interface está funcional, mas algumas coisas estão muito técnicas para o usuário final.

Na memória de cálculo da Bravo, por exemplo, aparecem campos como:

P, R_corte, R_emis, R_hoje, E_exec, D_metodo, D_janela, D_retro.

Eu consegui encontrar os valores, mas não consegui visualizar facilmente quantos titulares foram cobrados e quantos deveriam ter sido cobrados.

Quero uma apresentação mais humana, com os principais resultados primeiro, nomes compreensíveis, unidades corretas e valores formatados.

Os detalhes técnicos devem continuar acessíveis para auditoria, mas não precisam ser a primeira coisa que o usuário vê.

A mesma coisa na tabela "de onde vem cada número" das conversas. Hoje mostramos marcador, conceito, valor e fonte, com nomes de variáveis internas e referências gigantes que chegam a quebrar o layout.

Quero melhorar:

- Nomes dos conceitos em português natural;
- Formatação de dinheiro, datas e quantidades;
- Legibilidade das fontes;
- Links e referências longas;
- Responsividade das tabelas;
- Feedback de carregamento durante as chamadas do agente.

São micro ajustes. Não quero redesign completo, trocar framework, adicionar biblioteca de componentes ou mudar a identidade visual inteira.

**5. O que já funcionou e não quero que seja alterado desnecessariamente**

Testei manualmente o fluxo da Delta:

- Upload de 600 movimentações;
- Detecção de anomalias;
- Quarentena;
- Apurado de R$ 48.760;
- Projeção de R$ 49.284;
- Conversa proativa do agente;
- Confirmação do RH de que o arquivo estava errado;
- Solicitação de aprovação pela Ana;
- Aprovação pela Bia;
- Remoção da projeção e preservação do apurado.

Funcionou muito bem, gostei bastante desse fluxo.

O simulador comercial também funcionou corretamente, inclusive o degrau da cobrança por volume.

A explicação da Aurora sobre as 737 vs 718 vidas também funcionou.

Preserve tudo isso e garanta que as correções não gerem regressões.

**6. Documentação e infraestrutura**

Precisamos atualizar a documentação para refletir o que realmente foi feito no deploy.

O Railway substituiu o Lightsail, mas toda a infraestrutura agêntica continua na AWS.

Documente o deploy híbrido, as evidências dos testes reais, o problema de cota que tivemos, a troca do Haiku 5.5 pelo 4.5 e as limitações atuais.

Veja também os ajustes mínimos necessários para tornar o deploy híbrido reproduzível e o teardown correto, inclusive o usuário IAM medipreco-railway-host.

Não recrie recursos AWS existentes, não faça deploy automaticamente, não apague a base publicada e não exponha segredos.

O SQLite publicado ainda está em armazenamento temporário. Avalie uma solução simples de persistência e um procedimento de reset da demo, mas não execute nenhuma migração ou exclusão de dados sem falar comigo antes.

**7. Testes e metodologia**

Quero que vc:

- Investigue as causas antes de implementar;
- Apresente um plano curto de correção;
- Implemente as correções mínimas necessárias;
- Adicione testes de regressão para os problemas encontrados e variações naturais das perguntas;
- Teste o modo local e o contrato do AgentCore;
- Preserve os testes existentes e os fluxos financeiros;
- Atualize o roteiro de demonstração;
- Continue registrando meus prompts na íntegra no documentacao-processo.md, assim como as decisões, hipóteses e evidências;
- Faça commits atômicos seguindo o padrão que já utilizamos.

No final me entregue um resumo do que foi corrigido, arquivos alterados, resultados reais dos testes, limitações restantes e os comandos que vou precisar executar para publicar as mudanças na AWS e no Railway.

**IMPORTANTE: NAO QUERO OVERENGINEERING.**

Estamos na etapa final do case. Não quero novos agentes, novos bancos, novas camadas de abstração, frameworks ou funcionalidades que não foram solicitadas.

Quero melhorar a qualidade daquilo que já construímos, deixar o agente realmente útil, melhorar a apresentação das informações e garantir que os fluxos funcionem de ponta a ponta.

Priorize simplicidade, qualidade, auditabilidade e experiência do usuário. Não altere o Billing Core sem uma justificativa concreta.

Pode começar.
```

## Complemento do PH sobre o deploy, na íntegra

> Fiz na mão essas mudanças, tudo manual para garantir, entao nao tenho mesmo esses scripts

## Investigação e plano

Base examinada: `phfarath/case-medipreco`, branch `feat/d6-agentcore`, commit `cecb9a9`. O histórico remoto terminava nos ajustes de CI. O PH confirmou que a diferença entre os scripts dessa revisão e o ambiente publicado resultou de configuração manual.

1. O classificador tinha uma única intenção de leitura de cobrança. O Runtime buscava somente a explicação por foto do dia e, em caso de 404, a prévia. Os demais caminhos de conversa não consultavam os outros tipos de informação. Plano: usar os quatro nomes de ferramenta já autorizados e testar intenção, argumento e resposta nos dois modos.
2. W10 extraía mês e números soltos. Ignorava a NF e podia interpretar seus dígitos como contagem do RH. O contrato pré-pago não usa foto do dia, portanto a exceção substituía uma pergunta histórica por uma prévia. Plano: buscar a NF na organização e reusar a conciliação.
3. O Bedrock usava o ID configurado no pedido e o nome lógico na resposta de auditoria. Falha na classificação podia interromper o turno, e a rejeição de um rascunho no Runtime não aparecia com clareza no Studio. Plano: manter a decisão determinística e distinguir tentativa, verificação e texto entregue.
4. A memória genérica exibia a árvore da conciliação sem as duas quantidades. Plano: mostrar os números da nota e da linha do motor, com auditoria expansível, e validar as jornadas no navegador.

## Decisões e implementação

- **D6-13.** O classificador combina finalidade e assunto das consultas antes do LLM. Saúde, injeção, contestação, pedido humano e aprovação com quatro olhos mantêm seus fluxos. API e Runtime usam a mesma seleção. A API reconstrói os argumentos e os fatos com dados locais antes de aceitar um rascunho. Prévia e quantidade respeitam a competência aberta e a unidade do contrato, inclusive titulares e vidas-dia.
- **D6-14.** O parâmetro opcional `nota_id` é necessário porque mais de uma nota pode pertencer à mesma competência. `explicar_contagem` filtra cliente, NF e competência antes de ler a memória histórica. Se houver várias notas, pede a NF. Nota inexistente e nota de outra organização têm a mesma resposta. Uma resposta sobre NF específica usa o kit de conciliação; informações disponíveis hoje nessa memória são as da extração. As diferenças são apresentadas na perspectiva do cliente, com indicação de valor cobrado a mais ou a menos. Quantidades comparáveis e preço aparecem quando há uma única mensalidade na mesma unidade. O valor dos ajustes da nota participa do total. O Billing Core permaneceu intacto.
- **D6-15.** `status_lote` aceita omitir o ID: a conversa W2 usa o próprio lote; em nova conversa a ferramenta identifica explicitamente o último recebido na organização. Pendências de fechamento usam a lista de tipos bloqueantes definida em D3. As regras Cedar continuam com as quatro ações existentes. O esquema do alvo permanece compatível com os pedidos antigos.
- **D6-16.** Consulta de saldo, situação e conciliação histórica usa texto conferido. A classificação ambígua e a redação da explicação W10 continuam elegíveis para LLM. O redator recebe os fatos referidos no rascunho. A chamada do Bedrock registra o perfil solicitado, usage e latência medida. Tarifa ou usage ausentes deixam o custo indisponível. A soma no Studio também sinaliza dados incompletos. Os registros anteriores à correção conservam os dados originalmente gravados. Não houve tentativa de inferir quais chamadas reais antigas falharam.
- **D6-17.** A interface preserva a árvore técnica e os links. A operação vê conceitos e fontes legíveis, valores com unidades e motivo do template. O RH vê o carregamento e a resposta com os fatos autorizados. O motivo técnico continua restrito à operação.
- **D6-18.** Deploy híbrido por limitação de cota no Lightsail. A atualização proposta lê a versão publicada, conserva IAM/Identity/Policy e modifica a imagem e os dois argumentos de ferramenta. O teardown incorpora o usuário dedicado do Railway. A proposta de volume preserva os dois arquivos SQLite; reset por diretório novo permite voltar ao anterior. Publicação, migração e exclusão dependem do PH.

## Testes e evidências

| Verificação | Resultado e alcance |
|---|---|
| Suíte Python completa | `cd app && python -m pytest -q`: **933 passaram** em 60,74 s. Um aviso de depreciação do TestClient do Starlette. Inclui as perguntas relatadas e paráfrases em modo local e no contrato FastAPI → Runtime → Gateway simulado → FastAPI, nota de outro cliente, conflito NF/competência, rateio com várias notas e falha do classificador remoto. |
| Nota NF-01187 | No login Bravo, setembro/2026: 499 titulares na mensalidade, 332 no corte, R$ 15,00 por titular, R$ 7.485,00 cobrados, R$ 4.980,00 no corte. Erro de execução R$ 2.505,00 a mais, saldo na emissão R$ 2.490,00 a mais e saldo na extração R$ 2.475,00 a mais. No login Aurora, a mesma NF resulta em “Não encontrei essa nota”. |
| D1/D2 e benchmark | `rodar_d1.py` e `rodar_d2.py` passaram, com zero diferenças em `saidas/`. O benchmark histórico continua com 4/50 frases de reserva aceitas pelas regras, precisão 1,00, zero ações erradas. As novas leituras têm testes dedicados. O resultado não mede cobertura do tráfego real nem qualidade do Haiku. |
| Portal | Build de produção do Next.js concluído. Playwright/Chromium, 14 passos e 17 capturas, zero erros de console. Delta passou pelo upload de 600 linhas, quarentena, Ana/Bia, remoção da projeção e preservação do apurado. Aurora, simulador por volume e relógio passaram. O novo passo exibiu 499/332, abriu R_corte e conferiu ausência de rolagem horizontal em 390 px. |
| Imagens e contrato | As duas imagens foram construídas localmente. O proxy do executor exigiu seu certificado de CA montado só durante a instalação. A primeira inicialização revelou um problema em checkouts com permissões restritas: o UID 10001 não lia os fontes copiados. Os Dockerfiles passam a conceder leitura aos arquivos da imagem. No teste final em rede Docker isolada, a API registrou um turno remoto, duas leituras de explicar_contagem pelo Gateway simulado e `contrato OK`. As latências locais não estimam desempenho da AWS. |
| Infraestrutura | OpenAPI embarcado e quatro ações Cedar conferidos pela suíte. ShellCheck e cfn-lint nos templates passaram. O plano e a aplicação do atualizador foram exercitados com cliente simulado usando as formas de operação do SDK; modelo, role, configuração do alvo e Identity foram preservados. Nenhum comando de aplicação ou teardown foi dirigido a um ambiente publicado. |
| Evidência real fornecida pelo PH | O PH relata sucesso do passo 06 na AWS com Cedar ENFORCE e bloqueio de identidades não autorizadas, execução do Haiku 4.5 e verificações manuais dos fluxos Delta, Aurora e simulador no Railway. Sem transcrição, séries do CloudWatch ou tarifas regionais anexadas. A revisão atual foi validada localmente; a medição real da nova versão aguarda publicação. |

## Onde a IA ajudou e onde o código decidiu

O Codex rastreou os fluxos, implementou as alterações e executou as verificações. Seleção das leituras, escopo do cliente, apuração dos valores, validação do texto e aprovação continuam em código. A confirmação de contrato, as credenciais da conta, a preservação da base publicada e a janela de publicação permanecem com o PH.

# Replicação interna — execução e testes locais (07/12/2026)

## Prompt 14 do PH, na íntegra

```text
agora esta tudo certo, testei aqui e realmente implementamos corretamente e esta funcional no deploy tambem, agora vamos fazer um trabalho de mapeamento da UI/UX e remodelação, estou preparando algumas imagens para referencia entao aguarde elas chegarem aqui, te aviso
Para agora, preciso de organização da documentacao de como rodar e testar localmente, para conseguirem replicar internamente depois, só isso por agora
```

O PH confirmou o funcionamento da revisão anterior no deploy. Nesta etapa, a entrega é o [guia de execução e testes locais](docs/execucao-local.md). Os READMEs da raiz e de `app/` e o roteiro da demo apontam para a mesma preparação. O mapeamento da interface aguarda as referências do PH.

**Decisão.** Partir do clone da branch da entrega e usar o mesmo Python e Node do CI. Separar a sessão manual da sessão E2E: o roteiro de navegador altera o lote da Delta e verifica uma execução do agendador em até 15 segundos. Por isso ele recebe uma base nova e um intervalo de 5 segundos. Para reiniciar uma demo, o guia cria outra pasta de estado, preservando os dois SQLite da sessão anterior.

**Verificação local.** Clone novo de `30586d9`, Python 3.12.14, Node 22.23.5 e npm 10.9.11. Instalação em venv, build do portal, saúde da API e página inicial passaram. Como RH Bravo, a consulta à NF-01187 pela API devolveu 499 titulares na nota, 332 no corte e R$ 2.505,00 de erro de execução. A suíte Python passou com 933 testes e um aviso de depreciação do TestClient. D1 e D2 regeneraram as saídas financeiras com a conferência OK e sem diferenças em `saidas/`. No Chromium, os 14 passos passaram com 17 capturas e zero erros de console.

# Remodelação da interface por perfil (07/12/2026)

## Prompt 15 do PH, na íntegra

```text
Ok, agora vou mandar a UI, veja as imagens para substituirmos no sistema, com algumas observações:

1. mudança de conta, aquela tela de hub que tinhamos anteriormente pode virar um dropdown na hora de clicar no botao de perfil no canto superior direito (devemos fazer uma microanimacao de slide down)
2. O dashboard da imagem esta com a conta de cliente, precisariamos de 3 versoes dele: RH, financeiro cliente e interno (operador e aprovador), mantendo as funcionalidades entre elas que temos atualmente (necessita mapeamento para maior precisao), além da tela de login (mas ela vai funcionar com um login apenas ainda, seu trabalho é apenas reformar o visual)

Por agora é isso, pode usar subagentes para ajudar no remap da UI/UX
```

O prompt veio com quatro referências visuais, nesta ordem: RH Delta, financeiro Bravo, Studio interno e entrada no portal. O [roteiro de demonstração](docs/roteiro-demo.md) contém o mapa das visões, papéis e ações.

**Decisões de interface.** A entrada usa a sessão de demonstração existente. O perfil inicial é o RH Delta, que inicia o roteiro da banca. O menu no canto superior direito lista as contas do cadastro da demo e solicita ao servidor um token para a conta escolhida. A troca descarta filtros, diálogos e dados da página anterior. A animação de abertura respeita a preferência de movimento reduzido. O portão HTTP Basic continua antes da aplicação na demo protegida.

**Dados das referências.** O RH vê o histórico mensal efetivamente emitido, separado por tomador, item e unidade. O painel informa que os totais de arquivos representam os envios pelo portal. A consulta de prévia passou a devolver a unidade que já existia em cada linha do motor; a consulta de notas também informa unidade e tomador. Isso permite distinguir as vidas-dia da Faro das vidas constantes nas notas e manter as três cobranças rateadas da Cedro separadas. O Financeiro destaca a linha de maior diferença absoluta de execução, com seletor para consultar outras linhas e competências. A NF-01187 da Bravo pertence à competência 09/2026 e tem data de emissão de 27/08/2026 no kit. O Studio identifica os históricos como tal na fila e explicita quando uma métrica abrange toda a carteira do usuário. Percentuais de variação e séries diárias ilustrativos não têm fonte no kit.

**Implementação visual.** A tela de entrada usa a marca branca da Medipreço e uma fotografia de escritório de banco de imagens. As ondas do rodapé foram renderizadas em WebP com react-wavify (MIT), fora do projeto. A geração de imagem solicitada para esta revisão não havia retornado ao fechar a composição. Os arquivos são servidos pelo próprio portal. Inter e os ícones Tabler acompanham a exportação estática com suas licenças. React, Next.js e as rotas de sessão, operação e aprovação continuam os mesmos. [Marca institucional](https://site.medipreco.com.br/) · [Fotografia 3769021, Pexels](https://www.pexels.com/photo/3769021/) · [Gerador das ondas](https://github.com/woofers/react-wavify)

**Falhas encontradas durante a verificação.** Ao consultar várias empresas no navegador enquanto Ana e Bia operavam, uma janela de fechamento retornou HTTP 500 por reuso de statements SQLite, e uma leitura da memória coincidiu com a inclusão de um cálculo no índice. A correção desativa o cache de statements nas duas conexões compartilhadas, sincroniza a primeira montagem da conciliação histórica e lê uma cópia estável dos cálculos ao montar a memória. Os valores e as regras financeiras são os mesmos. A conferência em 390 px também revelou que o cabeçalho acessível da coluna de ações ultrapassava a área de rolagem da tabela. A tabela passou a conter esse cabeçalho na própria área de rolagem.

**Evidências locais.** A suíte Python passou com 936 testes e um aviso de depreciação do TestClient do Starlette. D1 e D2 reproduziram as saídas financeiras versionadas. O build de produção do Next.js gerou as três rotas. No Chromium, os 16 passos produziram 21 capturas e zero erros no console. O teste enviou as 600 linhas da Delta, conferiu R$ 48.760,00 de apurado e R$ 49.284,00 de projeção, aprovou com Ana e Bia e conferiu a retirada da projeção. Passaram também a explicação da Aurora, o simulador de faixas, a contestação da NF-01187 até a consulta do registro e a carteira parcial do Caio no celular. Em outra sessão simultânea, as 15 contas do cadastro abriram seus painéis sem erros de rede ou JavaScript. RH Delta, financeiro Bravo e operação Ana couberam em 390, 768 e 1440 px.

## Prompt 16 do PH, na íntegra

```text
Pode fazer o commit e o push das alterações, railway deploya sozinho isso
```

O PH autorizou o push da revisão do portal para `feat/d6-agentcore`, branch acompanhada pelo deploy automático do Railway. Antes do envio, o GitHub apontava para `30586d9` e o checkout local tinha dez commits prontos, até `07a5175`. O commit deste registro acompanha a mesma entrega.

## Prompt 17 do PH, na íntegra

```text
podemos arrumar a visualização dessa parte do sistema?&#x20;
Contexto: estava explorando o fluxo Ana (operação) -> financeiro -> conciliacao -> cliquei no numero da nota -> expandi detalhes tecnicos -> cliquei em uma referencia por linha:xxx
Arrume apenas essa view dessas referencias
```

A captura enviada mostra a referência de linha L2 da NF-01194, Plano Plus da Aurora. No Chromium, reproduzimos o caminho com a conta da Ana. Em desktop, as colunas aninhadas da árvore deixavam 52 px para o valor do campo cliente. A referência passou a apresentar o item, o cliente, a competência, a quantidade e o valor antes das seções expansíveis. Os objetos aninhados ocupam a largura disponível no modal. As referências continuam navegáveis e a trilha permite voltar à nota. A apresentação usa os dados das consultas existentes.

Verificação local da NF-01194 em 1280 e 390 px: Mensalidade Plano Plus, Aurora Logística, 08/2026, quantidade 177 e R$ 2.124,00. Conferimos a abertura de passos e eventos, a alternância entre a linha e o caminho e o retorno à conciliação. O roteiro da Bravo também passou a verificar que o nome do cliente cabe em uma linha nos dois tamanhos.

O build do portal e os 16 passos do roteiro no Chromium passaram, com 21 capturas e zero erros no console.

## Prompt 18 do PH, na íntegra

```text
pode fazer o push para a branch e o deplyo no railway faz sozinho
```

O PH autorizou enviar a correção `a1e70d0` para a branch `feat/d6-agentcore`, que aciona o deploy automático do Railway.
