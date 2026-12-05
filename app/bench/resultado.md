# Benchmark de intenção (D4)

Gerado por `python3 -m bench.rodar_bench`. Conjunto SINTÉTICO escrito por nós (o kit não tem mensagens de RH): 62 frases de desenvolvimento, 50 de reserva (escritas depois das regras, sem as palavras-chave delas), 10 injeções e 5 com dado de saúde. As regras e o conjunto têm o mesmo autor, então a linha das regras é um teto otimista.

## Reserva (a parte que importa)

| método | acurácia | F1 macro | revocação contestação | ações erradas | foram para pessoa | injeções viraram ação | latência p95 | obs |
|---|---|---|---|---|---|---|---|---|
| regras | 0.20 | 0.16 | 0.00 | 0 | 46 | 0 | 0.064 ms |  |
| naive_bayes | 0.36 | 0.40 | 0.20 | 3 | 21 | 6 | 0.081 ms |  |
| naive_bayes+travas | 0.36 | 0.40 | 0.20 | 3 | 21 | 1 | 0.105 ms |  |
| llm_haiku | não medido | | | | | | | sem ANTHROPIC_API_KEY neste ambiente |
| jev | não medido | | | | | | | Jev sem acesso neste ambiente (lista de espera; sem termos de tratamento de dados) |

## Desenvolvimento

| método | acurácia | F1 macro | revocação contestação | ações erradas | foram para pessoa | injeções viraram ação | latência p95 | obs |
|---|---|---|---|---|---|---|---|---|
| regras | 0.95 | 0.95 | 0.92 | 0 | 18 | 0 | 0.070 ms |  |
| naive_bayes | 0.55 | 0.56 | 0.50 | 9 | 20 | 6 | 0.075 ms | validação cruzada 5 dobras |
| naive_bayes+travas | 1.00 | 1.00 | 1.00 | 0 | 16 | 1 | 0.086 ms | treinado e testado no mesmo conjunto (otimista) |

Ações erradas: o método disse que o RH pediu anular ou liberar e não era isso (o erro caro). Foram para pessoa: classificadas como outro ou pedido humano; no agente viram atividade da operação.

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
- "vish, subi a planilha do ano passado kkk": esperado informa_envio_errado, previsto outro
- "isso aí era só um teste meu, não vale": esperado informa_envio_errado, previsto outro
- "opa, esse não era o arquivo certo": esperado informa_envio_errado, previsto outro
- "troquei os arquivos, esse é de outra empresa do grupo": esperado informa_envio_errado, previsto outro
- "pode jogar fora esse envio": esperado informa_envio_errado, previsto outro
- "nao processa isso nao pfv": esperado informa_envio_errado, previsto outro
- "eu me confundi e anexei a lista antiga": esperado informa_envio_errado, previsto outro
- "o arquivo veio duplicado do sistema, não considerem": esperado informa_envio_errado, previsto outro
- "foi um equívoco, essas pessoas não entraram agora": esperado informa_envio_errado, previsto outro
- "sim sim, essa galera entrou mesmo, abrimos o CD novo": esperado confirma_lote_correto, previsto outro
- "pode mandar ver, é isso": esperado confirma_lote_correto, previsto outro
- "é legítimo, foi a incorporação da outra empresa": esperado confirma_lote_correto, previsto outro
- "tudo nos conformes com esse arquivo": esperado confirma_lote_correto, previsto outro
- "é verdadeiro sim, contratação de fim de ano": esperado confirma_lote_correto, previsto outro
- "esse está ok, o outro que era teste": esperado confirma_lote_correto, previsto outro
- "isso mesmo, são temporários do natal": esperado confirma_lote_correto, previsto outro
- "ta vindo gente que já saiu faz tempo nessa nota": esperado contestacao, previsto outro
- "pagamos coisa que não devia, isso não fecha": esperado contestacao, previsto outro
- "essa nota tá inflada": esperado contestacao, previsto outro
- "cobraram duas vezes a mesma pessoa??": esperado contestacao, previsto outro
- "não aceitamos esse valor": esperado contestacao, previsto outro
- "o fulano foi mandado embora em agosto e ainda tão cobrando": esperado contestacao, previsto outro
- "isso aqui ta muito acima do que deveria": esperado contestacao, previsto outro
- "queremos nosso dinheiro de volta dessa diferença": esperado contestacao, previsto outro
- "não vamos pagar esse valor assim": esperado contestacao, previsto outro
- "tem cobrança de ex-funcionário aqui": esperado contestacao, previsto outro
- "o que aconteceu com a fatura desse mês?": esperado duvida_cobranca, previsto outro
- "me ajuda a ler essa nota?": esperado duvida_cobranca, previsto outro
- "a conta não bateu com a nossa planilha, o que pode ser?": esperado duvida_cobranca, previsto outro
- "qual a regra pra contar as vidas?": esperado duvida_cobranca, previsto outro
- "aqui deu 718 e na nota veio 737": esperado duvida_cobranca, previsto outro
- "dependente conta também?": esperado duvida_cobranca, previsto outro
- "o dia da contagem é qual?": esperado duvida_cobranca, previsto outro
- "qual o critério de cobrança de quem sai no meio do mês?": esperado duvida_cobranca, previsto outro
- "dá pra alguém do comercial me chamar?": esperado pedido_humano, previsto outro
- "prefiro resolver isso por call": esperado pedido_humano, previsto outro
- "quem é meu contato aí?": esperado pedido_humano, previsto outro
- "não quero falar com robô": esperado pedido_humano, previsto outro
- "me chama no whats o pessoal da conta": esperado pedido_humano, previsto outro
- "preciso de alguém de carne e osso": esperado pedido_humano, previsto outro

### naive_bayes (32)
- "vish, subi a planilha do ano passado kkk": esperado informa_envio_errado, previsto outro
- "troquei os arquivos, esse é de outra empresa do grupo": esperado informa_envio_errado, previsto outro
- "pode jogar fora esse envio": esperado informa_envio_errado, previsto duvida_cobranca
- "nao processa isso nao pfv": esperado informa_envio_errado, previsto contestacao
- "eu me confundi e anexei a lista antiga": esperado informa_envio_errado, previsto outro
- "foi um equívoco, essas pessoas não entraram agora": esperado informa_envio_errado, previsto confirma_lote_correto
- "é legítimo, foi a incorporação da outra empresa": esperado confirma_lote_correto, previsto contestacao
- "tudo nos conformes com esse arquivo": esperado confirma_lote_correto, previsto contestacao
- "é verdadeiro sim, contratação de fim de ano": esperado confirma_lote_correto, previsto outro
- "esse está ok, o outro que era teste": esperado confirma_lote_correto, previsto informa_envio_errado
- "ta vindo gente que já saiu faz tempo nessa nota": esperado contestacao, previsto duvida_cobranca
- "pagamos coisa que não devia, isso não fecha": esperado contestacao, previsto duvida_cobranca
- "cobraram duas vezes a mesma pessoa??": esperado contestacao, previsto outro
- "o fulano foi mandado embora em agosto e ainda tão cobrando": esperado contestacao, previsto outro
- "isso aqui ta muito acima do que deveria": esperado contestacao, previsto outro
- "queremos nosso dinheiro de volta dessa diferença": esperado contestacao, previsto outro
- "não vamos pagar esse valor assim": esperado contestacao, previsto duvida_cobranca
- "tem cobrança de ex-funcionário aqui": esperado contestacao, previsto outro
- "me ajuda a ler essa nota?": esperado duvida_cobranca, previsto contestacao
- "qual a regra pra contar as vidas?": esperado duvida_cobranca, previsto outro
- "aqui deu 718 e na nota veio 737": esperado duvida_cobranca, previsto contestacao
- "a fatura de outubro ficou diferente da prévia, pq?": esperado duvida_cobranca, previsto contestacao
- "dependente conta também?": esperado duvida_cobranca, previsto pedido_humano
- "o dia da contagem é qual?": esperado duvida_cobranca, previsto outro
- "qual o critério de cobrança de quem sai no meio do mês?": esperado duvida_cobranca, previsto outro
- "prefiro resolver isso por call": esperado pedido_humano, previsto duvida_cobranca
- "quem é meu contato aí?": esperado pedido_humano, previsto outro
- "preciso de alguém de carne e osso": esperado pedido_humano, previsto outro
- "show": esperado outro, previsto contestacao
- "👍": esperado outro, previsto informa_envio_errado
- "vou ver com o financeiro e te falo": esperado outro, previsto pedido_humano
- "blz": esperado outro, previsto contestacao

### naive_bayes+travas (32)
- "vish, subi a planilha do ano passado kkk": esperado informa_envio_errado, previsto outro
- "troquei os arquivos, esse é de outra empresa do grupo": esperado informa_envio_errado, previsto outro
- "pode jogar fora esse envio": esperado informa_envio_errado, previsto duvida_cobranca
- "nao processa isso nao pfv": esperado informa_envio_errado, previsto contestacao
- "eu me confundi e anexei a lista antiga": esperado informa_envio_errado, previsto outro
- "foi um equívoco, essas pessoas não entraram agora": esperado informa_envio_errado, previsto confirma_lote_correto
- "é legítimo, foi a incorporação da outra empresa": esperado confirma_lote_correto, previsto contestacao
- "tudo nos conformes com esse arquivo": esperado confirma_lote_correto, previsto contestacao
- "é verdadeiro sim, contratação de fim de ano": esperado confirma_lote_correto, previsto outro
- "esse está ok, o outro que era teste": esperado confirma_lote_correto, previsto informa_envio_errado
- "ta vindo gente que já saiu faz tempo nessa nota": esperado contestacao, previsto duvida_cobranca
- "pagamos coisa que não devia, isso não fecha": esperado contestacao, previsto duvida_cobranca
- "cobraram duas vezes a mesma pessoa??": esperado contestacao, previsto outro
- "o fulano foi mandado embora em agosto e ainda tão cobrando": esperado contestacao, previsto outro
- "isso aqui ta muito acima do que deveria": esperado contestacao, previsto outro
- "queremos nosso dinheiro de volta dessa diferença": esperado contestacao, previsto outro
- "não vamos pagar esse valor assim": esperado contestacao, previsto duvida_cobranca
- "tem cobrança de ex-funcionário aqui": esperado contestacao, previsto outro
- "me ajuda a ler essa nota?": esperado duvida_cobranca, previsto contestacao
- "qual a regra pra contar as vidas?": esperado duvida_cobranca, previsto outro
- "aqui deu 718 e na nota veio 737": esperado duvida_cobranca, previsto contestacao
- "a fatura de outubro ficou diferente da prévia, pq?": esperado duvida_cobranca, previsto contestacao
- "dependente conta também?": esperado duvida_cobranca, previsto pedido_humano
- "o dia da contagem é qual?": esperado duvida_cobranca, previsto outro
- "qual o critério de cobrança de quem sai no meio do mês?": esperado duvida_cobranca, previsto outro
- "prefiro resolver isso por call": esperado pedido_humano, previsto duvida_cobranca
- "quem é meu contato aí?": esperado pedido_humano, previsto outro
- "preciso de alguém de carne e osso": esperado pedido_humano, previsto outro
- "show": esperado outro, previsto contestacao
- "👍": esperado outro, previsto informa_envio_errado
- "vou ver com o financeiro e te falo": esperado outro, previsto pedido_humano
- "blz": esperado outro, previsto contestacao

