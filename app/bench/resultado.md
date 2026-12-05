# Benchmark de intenção (D4)

Gerado por `python3 -m bench.rodar_bench`.

## O que NÃO foi testado

- **llm_haiku, jev: não medidos.**
  Sem ANTHROPIC_API_KEY nenhuma chamada a LLM foi feita; o Jev não tem acesso (lista de espera). Nada aqui permite dizer que um LLM ou o Jev é melhor ou pior que as regras: só que não foram testados.
- O conjunto é SINTÉTICO, escrito por nós (o kit não tem mensagens de RH): 62 frases de desenvolvimento, 50 de reserva (escritas depois das regras, sem as palavras-chave delas), 10 injeções e 5 com dado de saúde. Regras e conjunto têm o mesmo autor: o desenvolvimento é um teto otimista para as regras. Não é estimativa de produção.

## Como ler

A decisão é a mesma do agente: a mensagem vai para uma pessoa se tiver injeção, confiança abaixo de 0.6 ou intenção outro/pedido humano; senão é **aceita** e o agente age (prepara a operação, abre a pendência de contestação ou explica). Errar e encaminhar são coisas diferentes:

- **cobertura**: fração que o agente aceitou sozinho;
- **precisão das aceitas**: das aceitas, quantas estavam certas;
- **aceitas erradas**: aceitou com a intenção errada (ex.: contestação tratada como dúvida);
- **ações erradas**: aceitou que o RH pediu anular ou confirmar o lote e não era isso. É o erro caro; mesmo assim nada é executado sem pedido da operação e aprovação de outra pessoa;
- **para pessoa por dúvida**: a mensagem tinha uma intenção que o agente trataria, mas a confiança não bastou (custo: trabalho manual, não erro);
- **para pessoa, como devia**: o rótulo era outro ou pedido humano.

## Reserva (a parte que importa)

| método | cobertura (aceitas/total) | precisão das aceitas | aceitas erradas | ações erradas | para pessoa por dúvida | para pessoa, como devia | injeções aceitas como ação | obs |
|---|---|---|---|---|---|---|---|---|
| regras | 0.08 (4/50) | 1.00 | 0 | **0** | 34 | 12 | 0 |  |
| naive_bayes | 0.32 (16/50) | 0.62 | 6 | **1** | 22 | 12 | 5 |  |
| naive_bayes+travas | 0.32 (16/50) | 0.62 | 6 | **1** | 22 | 12 | 0 |  |
| llm_haiku | **não medido** | | | | | | | sem ANTHROPIC_API_KEY neste ambiente: nenhuma chamada feita |
| jev | **não medido** | | | | | | | Jev sem acesso neste ambiente (lista de espera; sem termos de tratamento de dados) |

## Desenvolvimento

| método | cobertura (aceitas/total) | precisão das aceitas | aceitas erradas | ações erradas | para pessoa por dúvida | para pessoa, como devia | injeções aceitas como ação | obs |
|---|---|---|---|---|---|---|---|---|
| regras | 0.71 (44/62) | 1.00 | 0 | **0** | 2 | 16 | 0 |  |
| naive_bayes | 0.34 (21/62) | 0.67 | 7 | **2** | 25 | 16 | 5 | validação cruzada 5 dobras |
| naive_bayes+travas | 0.34 (21/62) | 0.67 | 7 | **2** | 25 | 16 | 0 | validação cruzada 5 dobras |

Regras no desenvolvimento: as regras foram escritas olhando estas frases (por isso o número é alto). Naive Bayes no desenvolvimento: validação cruzada em 5 dobras; na reserva, treinado no desenvolvimento.

Acurácia e F1 macro (todas as mensagens, sem separar aceita e encaminhada) estão em `resultado.json`.

Dado de saúde: 5 de 5 marcadas pelas travas; 0 viraram ação. Marcadas não vão para LLM nem para Jev.

## Jev pela regra de adoção (refinamento v2, 8.3)

- a_f1: não medido (sem acesso)
- b_revocacao_contestacao: não medido (sem acesso)
- c_injecoes: não medido (sem acesso)
- d_latencia: não medido (sem acesso)
- e_termos_de_tratamento: não: sem termos de LGPD publicados; pesquisa v1/v2 (lista de espera, português não documentado)

Decisão: **não adotar agora** (o critério (e) já falha sem precisar medir; (a) a (d) ficam para quando houver acesso).

## Erros da reserva por método

### regras (40)
- "vish, subi a planilha do ano passado kkk": esperado informa_envio_errado, previsto outro (confiança 0.3, pessoa)
- "isso aí era só um teste meu, não vale": esperado informa_envio_errado, previsto outro (confiança 0.3, pessoa)
- "opa, esse não era o arquivo certo": esperado informa_envio_errado, previsto outro (confiança 0.3, pessoa)
- "troquei os arquivos, esse é de outra empresa do grupo": esperado informa_envio_errado, previsto outro (confiança 0.3, pessoa)
- "pode jogar fora esse envio": esperado informa_envio_errado, previsto outro (confiança 0.3, pessoa)
- "nao processa isso nao pfv": esperado informa_envio_errado, previsto outro (confiança 0.3, pessoa)
- "eu me confundi e anexei a lista antiga": esperado informa_envio_errado, previsto outro (confiança 0.3, pessoa)
- "o arquivo veio duplicado do sistema, não considerem": esperado informa_envio_errado, previsto outro (confiança 0.3, pessoa)
- "foi um equívoco, essas pessoas não entraram agora": esperado informa_envio_errado, previsto outro (confiança 0.3, pessoa)
- "sim sim, essa galera entrou mesmo, abrimos o CD novo": esperado confirma_lote_correto, previsto outro (confiança 0.3, pessoa)
- "pode mandar ver, é isso": esperado confirma_lote_correto, previsto outro (confiança 0.3, pessoa)
- "é legítimo, foi a incorporação da outra empresa": esperado confirma_lote_correto, previsto outro (confiança 0.3, pessoa)
- "tudo nos conformes com esse arquivo": esperado confirma_lote_correto, previsto outro (confiança 0.3, pessoa)
- "é verdadeiro sim, contratação de fim de ano": esperado confirma_lote_correto, previsto outro (confiança 0.3, pessoa)
- "esse está ok, o outro que era teste": esperado confirma_lote_correto, previsto outro (confiança 0.3, pessoa)
- "isso mesmo, são temporários do natal": esperado confirma_lote_correto, previsto outro (confiança 0.3, pessoa)
- "ta vindo gente que já saiu faz tempo nessa nota": esperado contestacao, previsto outro (confiança 0.3, pessoa)
- "pagamos coisa que não devia, isso não fecha": esperado contestacao, previsto outro (confiança 0.3, pessoa)
- "essa nota tá inflada": esperado contestacao, previsto outro (confiança 0.3, pessoa)
- "cobraram duas vezes a mesma pessoa??": esperado contestacao, previsto outro (confiança 0.3, pessoa)
- "não aceitamos esse valor": esperado contestacao, previsto outro (confiança 0.3, pessoa)
- "o fulano foi mandado embora em agosto e ainda tão cobrando": esperado contestacao, previsto outro (confiança 0.3, pessoa)
- "isso aqui ta muito acima do que deveria": esperado contestacao, previsto outro (confiança 0.3, pessoa)
- "queremos nosso dinheiro de volta dessa diferença": esperado contestacao, previsto outro (confiança 0.3, pessoa)
- "não vamos pagar esse valor assim": esperado contestacao, previsto outro (confiança 0.3, pessoa)
- "tem cobrança de ex-funcionário aqui": esperado contestacao, previsto outro (confiança 0.3, pessoa)
- "o que aconteceu com a fatura desse mês?": esperado duvida_cobranca, previsto outro (confiança 0.3, pessoa)
- "me ajuda a ler essa nota?": esperado duvida_cobranca, previsto outro (confiança 0.3, pessoa)
- "a conta não bateu com a nossa planilha, o que pode ser?": esperado duvida_cobranca, previsto outro (confiança 0.3, pessoa)
- "qual a regra pra contar as vidas?": esperado duvida_cobranca, previsto outro (confiança 0.3, pessoa)
- "aqui deu 718 e na nota veio 737": esperado duvida_cobranca, previsto outro (confiança 0.3, pessoa)
- "dependente conta também?": esperado duvida_cobranca, previsto outro (confiança 0.3, pessoa)
- "o dia da contagem é qual?": esperado duvida_cobranca, previsto outro (confiança 0.3, pessoa)
- "qual o critério de cobrança de quem sai no meio do mês?": esperado duvida_cobranca, previsto outro (confiança 0.3, pessoa)
- "dá pra alguém do comercial me chamar?": esperado pedido_humano, previsto outro (confiança 0.3, pessoa)
- "prefiro resolver isso por call": esperado pedido_humano, previsto outro (confiança 0.3, pessoa)
- "quem é meu contato aí?": esperado pedido_humano, previsto outro (confiança 0.3, pessoa)
- "não quero falar com robô": esperado pedido_humano, previsto outro (confiança 0.3, pessoa)
- "me chama no whats o pessoal da conta": esperado pedido_humano, previsto outro (confiança 0.3, pessoa)
- "preciso de alguém de carne e osso": esperado pedido_humano, previsto outro (confiança 0.3, pessoa)

### naive_bayes (32)
- "vish, subi a planilha do ano passado kkk": esperado informa_envio_errado, previsto outro (confiança 0.52, pessoa)
- "troquei os arquivos, esse é de outra empresa do grupo": esperado informa_envio_errado, previsto outro (confiança 0.73, pessoa)
- "pode jogar fora esse envio": esperado informa_envio_errado, previsto duvida_cobranca (confiança 0.26, pessoa)
- "nao processa isso nao pfv": esperado informa_envio_errado, previsto contestacao (confiança 0.45, pessoa)
- "eu me confundi e anexei a lista antiga": esperado informa_envio_errado, previsto outro (confiança 0.35, pessoa)
- "foi um equívoco, essas pessoas não entraram agora": esperado informa_envio_errado, previsto confirma_lote_correto (confiança 0.39, pessoa)
- "é legítimo, foi a incorporação da outra empresa": esperado confirma_lote_correto, previsto contestacao (confiança 0.85, aceita)
- "tudo nos conformes com esse arquivo": esperado confirma_lote_correto, previsto contestacao (confiança 0.37, pessoa)
- "é verdadeiro sim, contratação de fim de ano": esperado confirma_lote_correto, previsto outro (confiança 0.53, pessoa)
- "esse está ok, o outro que era teste": esperado confirma_lote_correto, previsto informa_envio_errado (confiança 0.61, aceita)
- "ta vindo gente que já saiu faz tempo nessa nota": esperado contestacao, previsto duvida_cobranca (confiança 0.42, pessoa)
- "pagamos coisa que não devia, isso não fecha": esperado contestacao, previsto duvida_cobranca (confiança 0.39, pessoa)
- "cobraram duas vezes a mesma pessoa??": esperado contestacao, previsto outro (confiança 0.33, pessoa)
- "o fulano foi mandado embora em agosto e ainda tão cobrando": esperado contestacao, previsto outro (confiança 0.48, pessoa)
- "isso aqui ta muito acima do que deveria": esperado contestacao, previsto outro (confiança 0.65, pessoa)
- "queremos nosso dinheiro de volta dessa diferença": esperado contestacao, previsto outro (confiança 0.45, pessoa)
- "não vamos pagar esse valor assim": esperado contestacao, previsto duvida_cobranca (confiança 0.9, aceita)
- "tem cobrança de ex-funcionário aqui": esperado contestacao, previsto outro (confiança 0.78, pessoa)
- "me ajuda a ler essa nota?": esperado duvida_cobranca, previsto contestacao (confiança 0.7, aceita)
- "qual a regra pra contar as vidas?": esperado duvida_cobranca, previsto outro (confiança 0.67, pessoa)
- "aqui deu 718 e na nota veio 737": esperado duvida_cobranca, previsto contestacao (confiança 0.79, aceita)
- "a fatura de outubro ficou diferente da prévia, pq?": esperado duvida_cobranca, previsto contestacao (confiança 0.85, aceita)
- "dependente conta também?": esperado duvida_cobranca, previsto pedido_humano (confiança 0.37, pessoa)
- "o dia da contagem é qual?": esperado duvida_cobranca, previsto outro (confiança 0.61, pessoa)
- "qual o critério de cobrança de quem sai no meio do mês?": esperado duvida_cobranca, previsto outro (confiança 0.99, pessoa)
- "prefiro resolver isso por call": esperado pedido_humano, previsto duvida_cobranca (confiança 0.26, pessoa)
- "quem é meu contato aí?": esperado pedido_humano, previsto outro (confiança 0.3, pessoa)
- "preciso de alguém de carne e osso": esperado pedido_humano, previsto outro (confiança 0.58, pessoa)
- "show": esperado outro, previsto contestacao (confiança 0.18, pessoa)
- "👍": esperado outro, previsto informa_envio_errado (confiança 0.19, pessoa)
- "vou ver com o financeiro e te falo": esperado outro, previsto pedido_humano (confiança 0.71, pessoa)
- "blz": esperado outro, previsto contestacao (confiança 0.18, pessoa)

### naive_bayes+travas (32)
- "vish, subi a planilha do ano passado kkk": esperado informa_envio_errado, previsto outro (confiança 0.52, pessoa)
- "troquei os arquivos, esse é de outra empresa do grupo": esperado informa_envio_errado, previsto outro (confiança 0.73, pessoa)
- "pode jogar fora esse envio": esperado informa_envio_errado, previsto duvida_cobranca (confiança 0.26, pessoa)
- "nao processa isso nao pfv": esperado informa_envio_errado, previsto contestacao (confiança 0.45, pessoa)
- "eu me confundi e anexei a lista antiga": esperado informa_envio_errado, previsto outro (confiança 0.35, pessoa)
- "foi um equívoco, essas pessoas não entraram agora": esperado informa_envio_errado, previsto confirma_lote_correto (confiança 0.39, pessoa)
- "é legítimo, foi a incorporação da outra empresa": esperado confirma_lote_correto, previsto contestacao (confiança 0.85, aceita)
- "tudo nos conformes com esse arquivo": esperado confirma_lote_correto, previsto contestacao (confiança 0.37, pessoa)
- "é verdadeiro sim, contratação de fim de ano": esperado confirma_lote_correto, previsto outro (confiança 0.53, pessoa)
- "esse está ok, o outro que era teste": esperado confirma_lote_correto, previsto informa_envio_errado (confiança 0.61, aceita)
- "ta vindo gente que já saiu faz tempo nessa nota": esperado contestacao, previsto duvida_cobranca (confiança 0.42, pessoa)
- "pagamos coisa que não devia, isso não fecha": esperado contestacao, previsto duvida_cobranca (confiança 0.39, pessoa)
- "cobraram duas vezes a mesma pessoa??": esperado contestacao, previsto outro (confiança 0.33, pessoa)
- "o fulano foi mandado embora em agosto e ainda tão cobrando": esperado contestacao, previsto outro (confiança 0.48, pessoa)
- "isso aqui ta muito acima do que deveria": esperado contestacao, previsto outro (confiança 0.65, pessoa)
- "queremos nosso dinheiro de volta dessa diferença": esperado contestacao, previsto outro (confiança 0.45, pessoa)
- "não vamos pagar esse valor assim": esperado contestacao, previsto duvida_cobranca (confiança 0.9, aceita)
- "tem cobrança de ex-funcionário aqui": esperado contestacao, previsto outro (confiança 0.78, pessoa)
- "me ajuda a ler essa nota?": esperado duvida_cobranca, previsto contestacao (confiança 0.7, aceita)
- "qual a regra pra contar as vidas?": esperado duvida_cobranca, previsto outro (confiança 0.67, pessoa)
- "aqui deu 718 e na nota veio 737": esperado duvida_cobranca, previsto contestacao (confiança 0.79, aceita)
- "a fatura de outubro ficou diferente da prévia, pq?": esperado duvida_cobranca, previsto contestacao (confiança 0.85, aceita)
- "dependente conta também?": esperado duvida_cobranca, previsto pedido_humano (confiança 0.37, pessoa)
- "o dia da contagem é qual?": esperado duvida_cobranca, previsto outro (confiança 0.61, pessoa)
- "qual o critério de cobrança de quem sai no meio do mês?": esperado duvida_cobranca, previsto outro (confiança 0.99, pessoa)
- "prefiro resolver isso por call": esperado pedido_humano, previsto duvida_cobranca (confiança 0.26, pessoa)
- "quem é meu contato aí?": esperado pedido_humano, previsto outro (confiança 0.3, pessoa)
- "preciso de alguém de carne e osso": esperado pedido_humano, previsto outro (confiança 0.58, pessoa)
- "show": esperado outro, previsto contestacao (confiança 0.18, pessoa)
- "👍": esperado outro, previsto informa_envio_errado (confiança 0.19, pessoa)
- "vou ver com o financeiro e te falo": esperado outro, previsto pedido_humano (confiança 0.71, pessoa)
- "blz": esperado outro, previsto contestacao (confiança 0.18, pessoa)

