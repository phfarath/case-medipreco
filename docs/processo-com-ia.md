# Como usamos IA: no processo e na solução

O case pede as duas coisas: como a IA entrou no nosso trabalho e, se ela faz parte da solução, onde e por quê. O registro completo, com todos os prompts do PH na íntegra, está em [`documentacao-processo.md`](../documentacao-processo.md). Esta página é o resumo.

## Quem fez o quê

- **PH** definiu a tese, escolheu as hipóteses padrão, revisou cada etapa pelo GitHub e mandou pontos de correção antes de liberar a seguinte.
- **Claude (Opus 5.5)**, no app Claude Duet: uma conversa principal recebia as mensagens do PH e passava o trabalho longo para uma sessão de trabalho num contêiner na nuvem (Python, Node, `pdftotext`, git, busca na web). Essa sessão leu os contratos, investigou a base, escreveu código, testes, documentos e este registro.
- **GitHub Actions** rodou o que o contêiner não conseguia: o navegador.

## O ciclo de cada etapa

1. O PH manda um prompt com a direção e os critérios (todos no diário, na íntegra).
2. A IA valida cada ponto contra o código e os documentos antes de mexer: nos três ciclos de revisão (10 pontos no D2, 12 no D3, 5 mais o CI no D4), todos os pontos se mostraram válidos e foram corrigidos com teste.
3. A IA implementa em commits atômicos, roda a suíte inteira e confere os números contra fontes independentes.
4. O registro separa **fatos** (o que está nos documentos ou saiu de um script), **hipóteses** (o que escolhemos porque o contrato não diz) e **decisões** (arquitetura).
5. O PH revisa no GitHub e decide se segue.

## A linha do tempo

| Etapa | Prompt do PH (resumo) | O que saiu |
|---|---|---|
| Análise v1 (03/12) | Documentar tudo; tese de "Billing Intelligence" em três camadas (determinística, decisão, agente), com a IA sem autoria sobre regra e dinheiro | `analise.md`: leitura dos 6 contratos, reprodução das notas, achados (Bravo cobrou 499 titulares contra 332; Aurora 737 contra 718 explicado por saídas atrasadas) |
| Refinamento v2 (04/12) | Aprofundar antes de codar: temporalidade, anulação da Delta, Bravo, conciliação bruta e líquida, LGPD, verificação de respostas | `refinamento-v2.md`: decisões DA-1 a DA-17 e o plano de 5 dias |
| D1 (05/12) | "Começar D1" | Base bitemporal, contratos em YAML, motor; diferencial contra o protótipo em 288 casos |
| D2 | Memória de cálculo navegável, decomposição de divergências, fechamentos congelados, ajustes com aprovação e idempotência | Conciliação idêntica aos scripts de investigação (o `rodar_d2.py` falha se divergir) |
| D3 | 10 pontos de revisão do D2; API e portal | API FastAPI, portal Next.js, escopo por empresa em toda leitura |
| D3.1 e D4 | 12 pontos de revisão do D3; agente operacional proativo | Quarentena, apurado x projeção, agente com workflows, benchmark |
| Revisão do D4 e D5 | CI com navegador; honestidade do benchmark; verificador semântico; agendador; onde há IA; funcionar sem chave | Este conjunto de documentos, o CI e as correções descritas no diário |

## Como a IA foi conferida

A regra foi: nenhum número entra num documento porque o modelo "achou". Toda contagem e todo valor saiu de um script ou do motor e foi conferido por um caminho independente:

- **Testes por cláusula** em bases pequenas montadas à mão, **propriedades** em bases aleatórias e **valores de ouro**.
- **Diferencial**: o motor do D1 comparado com o protótipo do v2 na base real (288 casos iguais).
- **Regressão financeira**: `rodar_d1.py` e `rodar_d2.py` regeram as saídas; o CI falha se qualquer uma mudar.
- **Navegador**: o roteiro E2E confere texto na tela em cada um dos 13 passos, não só se a página carregou.

## Onde a IA errou e como foi pego

Registrar o erro faz parte do processo. Alguns exemplos (detalhes no diário):

- **Rastreador do D2**: notas com mais de uma linha mostravam só a última. Pego ao escrever os testes da API no D3; corrigido com teste.
- **Métrica do benchmark do D4**: a primeira versão contava qualquer previsão como "ação errada" e misturava erro com encaminhamento para pessoa ("Naive Bayes 36% com 3 ações erradas"). O PH apontou; a métrica passou a contar só o que o agente aceitaria e executaria (cobertura, precisão das aceitas, ações erradas, encaminhadas por dúvida).
- **Verificador semântico**: o fim de frase incluía ":", que casava com o ":" dentro do marcador `{f:id}` e quebrava as janelas de rótulo; e "diferença entre A e B" rotulava A como diferença. Os dois pegos pelos próprios testes de frases erradas.
- **Navegador**: o contêiner não baixa navegador; em vez de contornar o bloqueio, o PH propôs o GitHub Actions e o roteiro passou a rodar lá.

## O que a IA não fez

- Não inventou regra de negócio: o que o contrato não diz virou hipótese marcada, com alternativas, para a Medipreço decidir.
- Não afirmou resultado que não mediu: LLM e Jev aparecem como "não medidos" no benchmark e nos documentos.
- Não contatou ninguém, não usou credencial nem dado de produção.

## IA dentro da solução: onde e por quê

A solução funciona inteira sem chave de API. A IA é opcional e entra em dois pontos, sempre com uma alternativa em código e sem decidir valor nem regra. A mesma tabela aparece no Studio (aba Agente), e cada mensagem da aba Conversas mostra se a intenção veio de regras ou de IA e se o texto é template ou foi reescrito.

| Interação | Quem faz | Usa IA? |
|---|---|---|
| Achar arquivo suspeito na chegada e pôr em quarentena | regras em código (tamanho, retroatividade, composição) | não |
| Calcular prévia, projeção, notas e memória de cálculo | Billing Core (código) | não |
| Decidir quando o agente fala: arquivo em análise, lembrete, escalonamento, pré-fechamento | workflows em código, disparados por evento ou pelo agendador | não |
| Entender a mensagem do RH (intenção) | regras primeiro; IA só com chave e quando as regras ficam abaixo de 0,6 de confiança; dado de saúde nunca vai para IA | opcional |
| Decidir o que fazer com a intenção | código: prepara a operação, abre contestação ou passa para uma pessoa | não |
| Escrever a resposta | template em código, com cada número vindo de um fato de ferramenta | não |
| Reescrever o tom da resposta | IA só com chave, no arquivo em análise e na explicação de cobrança; o verificador confere, senão vai o template | opcional |
| Anular arquivo, liberar arquivo, ajustar valor, fechar | pessoas, com quatro olhos | não |

**Por que tão pouco?** Porque o problema do case é de regra e de rastro, não de linguagem. O que faz a cobrança ficar certa é o motor determinístico com hipóteses explícitas; o que faz o cliente confiar é a memória de cálculo navegável. A IA ajuda onde há texto livre (entender o RH, escrever com o tom certo), e só vira padrão quando um conjunto real mostrar que ela aumenta a cobertura sem aumentar as ações erradas (ver `limitacoes-e-roadmap.md`, fase 3).

**Modelo e custo.** O caminho opcional direto da Anthropic usa o modelo lógico configurado no cliente local. No deploy híbrido, segundo o PH, o Runtime chamou Claude Haiku 4.5 via Bedrock. A nova telemetria grava o ID de inferência solicitado, os tokens devolvidos em usage e o tempo medido da chamada. Estimar custo no Bedrock exige as tarifas confirmadas do perfil e região. O benchmark local e o CI usam testes sem credenciais reais.

O Studio distingue a classificação por regras no Runtime de uma classificação por LLM. Na redação, a conversa registra consulta determinística, falta de cliente, personalização desligada, falha da chamada, rejeição no verificador ou aceitação. Uma resposta de template pode ter passado por uma tentativa de redação. Esses dados são prospectivos. O estado W2 proativo começa na API, enquanto W10 pode usar o redator do Runtime. [Guia de operação](../infra/README.md)
