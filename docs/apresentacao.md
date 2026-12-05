# Medipreço: cobrar pelo mês inteiro, com cada número explicável

Proposta para o financeiro, o RH do cliente, o comercial e o Customer Success. Cada seção cabe num slide; os números saem dos scripts e do motor deste repositório (fonte entre parênteses).

---

## 1. O problema em uma frase

Hoje a cobrança é **uma foto da base no dia de corte**, aplicada com uma planilha a contratos que pedem outras coisas. O sistema já guarda **o vídeo do mês inteiro** (cada entrada, saída e troca, com a data em que aconteceu e a data em que ficamos sabendo), mas ninguém cobra a partir dele.

---

## 2. O que os dados mostram (trimestre ago a out/2026)

- **A regra aplicada nem sempre é a do contrato.** 27 de 28 itens de nota batem com a foto do dia de corte, mas só 3 dos 6 contratos cobram pela foto. Cedro pede o máximo do mês, Delta pede toda vida ativa ao menos um dia, Faro pede pró-rata. (`analise.md`, script 02)
- **Um erro de execução de R$ 2.505.** A NF-01187 da Bravo cobrou 499 titulares; eram 332 (o contrato cobra só titular). (`saidas/d2_conciliacao.txt`)
- **O "718 contra 737" do RH tem resposta exata.** Aurora, outubro: das 19 vidas, 14 saíram antes do dia 26 mas foram avisadas depois da contagem (R$ 145,50 cobrados a mais com o que se sabe hoje), 2 saíram no próprio dia 26 e 3 saíram depois (cobrança correta pelo contrato). (`analise.md`, teste `test_aurora_718_contra_737...`)
- **Um arquivo errado quase vira cobrança.** A Delta subiu 600 titulares errados em 07/10 e o suporte desfez com 600 saídas; sem tratar isso como anulação, a reconstrução inventa 600 vidas por mês. (`saidas/anulacao_delta.txt`)
- **Contratos têm buracos.** 16 parâmetros não estão definidos nos contratos. Na Delta, pela leitura "faixa por volume", 5.001 vidas custam R$ 4.991 menos que 5.000. (`app/contratos/`, `test_propriedades.py`)

---

## 3. A proposta

Quatro peças, do contrato assinado à nota paga:

1. **Base de vidas e ingestão.** O RH sobe arquivo ou mexe no portal; cada linha vira evento com data informada e data de processamento. Arquivo com cara de erro fica em quarentena na chegada.
2. **Billing Core.** Contrato como configuração versionada (cada parâmetro cita a cláusula e diz se é confirmado ou hipótese) e um motor determinístico que calcula o mês com o que se sabe em qualquer instante.
3. **Memória de cálculo, conciliação e fechamento.** Todo valor navega até a cláusula, o parâmetro, as vidas e os eventos. Toda divergência é decomposta (erro de execução, método, janela, retroativo). O fechamento é congelado e aprovado por duas pessoas; o que muda depois vira ajuste, nunca edição.
4. **Agente operacional.** Escreve ao cliente sem esperar pergunta (arquivo em análise, lembrete, prévia antes do fechamento), explica a cobrança citando a memória de cálculo e prepara operações para pessoas aprovarem.

**A IA não decide quanto o cliente paga.** Ela é opcional e entra só em dois pontos de texto (entender a mensagem do RH quando as regras não têm confiança e reescrever o tom), sempre conferida. Tudo funciona sem chave de API. (`processo-com-ia.md`)

---

## 4. Financeiro: "Levo uns dois dias para fechar o mês... se eu erro uma linha, ninguém percebe até o cliente reclamar"

**O que muda.**
- A prévia é contínua: o mês se forma todo dia, e o fechamento vira conferência, não montagem.
- O que bloqueia o fechamento aparece antes da janela (arquivo em quarentena, pendência aberta), e a janela de cada contrato é respeitada.
- O erro de linha não passa calado: a conciliação compara cada nota com a regra e separa erro de execução de escolha de processo.
- Fechar e ajustar exigem duas pessoas; nenhuma tela aceita digitar valor.

**Na demo.** Studio: conciliação com a NF-01187 decomposta; janela de fechamento de outubro abrindo e pedindo quatro olhos; a de novembro ainda fechada.

---

## 5. RH do cliente: "Baixei a nossa base no dia 31 e deu 718. Vocês cobraram 737"

**O que muda.**
- O RH vê o apurado até hoje e a projeção, separados, antes da nota.
- Pergunta em português e recebe a resposta com os números da memória de cálculo: quantas saíram antes, no dia e depois do corte, e quanto isso dá em reais. O que é hipótese é dito como hipótese.
- Se mandou um arquivo errado, o agente percebe na chegada e pergunta antes de cobrar.

**Na demo.** `rh.aurora` pergunta "por que 737 se temos 718?" e recebe a explicação; `rh.delta` sobe 600 entradas com data de 2025, o lote fica em quarentena e o agente escreve sem ninguém pedir.

---

## 6. Comercial: "Fico na dúvida se vamos conseguir cobrar antes de prometer"

**O que muda.**
- Os seis modelos do kit (por titular, dois planos, faixa, nota por CNPJ, mínimo, pró-rata) são configuração do mesmo motor.
- O simulador mostra o efeito de uma escolha antes de assinar: por exemplo, faixa por volume contra progressiva na Delta, com o degrau dos 5.000.
- Um modelo que o motor ainda não cobra é recusado de forma explícita: o comercial sabe antes de prometer.

**Na demo.** Simulador comercial da Delta.

---

## 7. Customer Success: "Não consigo mostrar de onde veio o número"

**O que muda.**
- Cada número da nota tem um caminho clicável: cobrança, cláusula, parâmetro, vidas, eventos, arquivo de origem.
- A conversa com o cliente fica no mesmo lugar, com a fonte de cada número e a marcação de onde houve IA e onde foi código.
- Contestação vira pendência com referência, não e-mail solto.

**Na demo.** Studio, aba Conversas: o mesmo fio da Aurora visto pela operação, com a intenção, o método e a fonte de cada número.

---

## 8. O caminho inteiro

Contrato assinado → configuração versionada (cláusula por parâmetro) → movimentações do RH (com quarentena) → prévia contínua para o cliente → pré-fechamento avisado pelo agente → fechamento congelado com quatro olhos → nota (adaptador simulado no MVP) → cobrança e pagamento conciliado → retroativo vira ajuste aprovado na nota seguinte.

---

## 9. O que deixamos de fora, e por quê

- **NFS-e, cobrança e banco reais:** dependem de prefeitura, contador e banco; estão atrás de adaptadores simulados.
- **IA na classificação como padrão:** não medimos LLM nem Jev; no conjunto sintético, as regras aceitaram poucas mensagens, mas sem erro, e o resto vai para uma pessoa.
- **DSL de contratos, gateway separado, dois motores:** mais peças sem ganho visível no case.
- **WhatsApp:** só como alerta, em produção.

Detalhes em `decisoes-e-tradeoffs.md` e `limitacoes-e-roadmap.md`.

---

## 10. Próximos passos

1. Responder com a Medipreço as hipóteses de contrato (16 parâmetros) e de processo (quem aprova, em qual nota entra o ajuste).
2. Piloto em paralelo com a planilha por 2 a 3 meses, explicando toda diferença.
3. Só então emitir pelo sistema; IA como padrão apenas se um conjunto real mostrar mais cobertura sem mais ações erradas.

---

## Evidências

- 884 testes automatizados; saídas financeiras do D1 e D2 conferidas contra os scripts de investigação a cada execução.
- Roteiro no navegador com 13 passos (Delta, Aurora, Studio, simulador, fechamento, agendador, celular), rodando no GitHub Actions a cada push, com capturas de tela no artefato `evidencias-ci`.
- Diário do processo com todos os prompts e decisões: `documentacao-processo.md`.
