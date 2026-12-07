# Roteiro da demonstração (cerca de 15 minutos)

Uma história para os quatro públicos. Cada bloco diz quem entra, o que clicar, o que dizer e para quem aquilo responde. O mesmo caminho roda sozinho no CI (`app/portal/e2e/roteiro.mjs`, 16 passos); as capturas de cada execução ficam no artefato `evidencias-ci` do GitHub Actions e servem de plano B se a demo ao vivo falhar.

## Preparação (5 minutos antes)

Em uma máquina nova, conclua o [passo 1 do guia local](execucao-local.md#1-preparar-a-máquina) e mantenha a venv ativa. Execute o bloco abaixo a partir da raiz do repositório.

```bash
cd app
export MEDIPRECO_DADOS="$(mktemp -d)"                    # sessão local nova, preserva as anteriores
python -c "print('pessoa_id,tipo_pessoa,titular_id,cnpj,tipo_evento,plano,data_informada'); [print(f'PD-{i:04d},titular,,60.184.533/0001-10,entrada,Padrão,2025-03-10') for i in range(600)]" > /tmp/carga-delta-600.csv
MEDIPRECO_AGENDADOR_SEGUNDOS=10 uvicorn api.app:app      # http://127.0.0.1:8000
```

Abra o portal em http://127.0.0.1:8000 e clique em **Entrar**. A primeira sessão é a de **RH Delta Benefícios**. Para acompanhar a mesma operação com três pessoas, abra o portal em outras duas abas e, em cada uma, use o botão de perfil no canto superior direito para trocar para **Ana (operação)** ou **Bia (aprovação)**. Cada aba guarda a própria sessão. O roteiro local funciona sem chave de API.

| Visão | Onde começar | Ações do perfil |
|---|---|---|
| RH do cliente | **Visão geral** mostra o apurado, a base de cobrança e arquivos que exigem atenção. | Enviar planilha em **Movimentações**, corrigir linhas rejeitadas, falar com o **Assistente** e contestar cobranças da empresa. |
| Financeiro do cliente | **Visão geral** compara uma nota histórica com o valor no corte. | Consultar faturas e divergências, abrir a memória da nota, registrar e consultar contestações. |
| Studio interno | **Visão operacional** mostra a carteira atendida. O filtro **Empresa** leva ao detalhe. | **Atendimento** reúne conversas e fila; **Aprovações** reúne operações e ajustes; **Financeiro** reúne conciliação, fechamentos e faturas. **Comercial** abre o simulador. |
| Operação e aprovação | Ana e Bia usam o mesmo Studio com papéis diferentes. A carteira de Caio inclui apenas Aurora e Bravo. | Ana solicita aprovação da anulação do lote. Bia pode aprovar ou rejeitar, registrando o motivo. |

## 0. Abertura (1 min)

"Hoje a cobrança é a foto do dia de corte numa planilha. A base já tem o vídeo do mês inteiro. A proposta cobra a partir do vídeo, com cada número explicável e a IA longe do dinheiro."

## 1. Arquivo errado, pego na chegada (3 min) · RH e financeiro

1. **RH Delta**, tela **Visão geral**: mostre o apurado até hoje. Abra **Detalhamento da prévia e memória por linha** para ver a legenda de apurado, projeção e fechado.
2. Aba **Movimentações**: suba `/tmp/carga-delta-600.csv` (600 entradas com data de 2025). A tela diz que o arquivo **ficou em análise**.
3. Volte à **Visão geral**: o apurado não mudou; a **projeção com arquivos em análise** aparece separada.

Diga: "O código viu sinais de erro (volume, data retroativa) e pôs em quarentena. Nada foi anulado sozinho; o valor confirmado não mexeu."

## 2. O agente fala primeiro (2 min) · RH e CS

4. Aba **Assistente**: o agente já escreveu ao RH sobre o arquivo, com os números da prévia, sem ninguém perguntar.
5. Responda: "Oi! Mandei o arquivo errado, era a base antiga de teste. Pode desconsiderar." O agente diz que a anulação vai ser decidida por duas pessoas.

Diga: "O agente entendeu a intenção por regras, sem IA, e preparou a operação. Ele não executa nada."

## 3. Quatro olhos (2 min) · financeiro

6. **Ana**, empresa Delta Benefícios, em **Aprovações → Operações do agente**: a operação "anular lote" está preparada. Clique **Solicitar aprovação**.
7. **Bia**, mesma empresa e aba: **Aprovar**, escreva o motivo no modal ("RH confirmou na conversa que o arquivo era de teste") e **Aprovar e executar**. A prévia é recalculada e o rastro aparece.
8. Volte ao **RH Delta** e recarregue: a projeção sumiu, ficou só o apurado; a conversa foi encerrada com a explicação.

Diga: "Quem pede não aprova. Tudo tem autor, motivo e rastro do arquivo ao valor."

## 4. "Baixei 718, vocês cobraram 737" (3 min) · RH e CS

9. Na janela do RH, troque de conta pelo perfil e entre como **RH Aurora**. Aba **Assistente**, **Nova**: "aqui deu 718 e na nota de outubro veio 737, por quê?"
10. A resposta explica as 19 vidas: 14 saíram antes do dia 26 mas foram avisadas depois da contagem, 2 saíram no dia, 3 depois; e quanto isso dá em reais. O que é hipótese aparece como hipótese, e o agente sugere abrir contestação.
11. **Ana**, empresa Aurora Logística, em **Atendimento → Conversas**: clique **de onde vem cada número**. Cada número aponta para a nota NF-01306 ou para o cálculo; a mensagem mostra "intenção por regras (código, sem IA)" e "texto de template com números do código (sem IA)".

Diga ao CS: "É isso que hoje você não consegue mostrar: de onde veio cada número."

### Variação para mostrar a conciliação histórica

Como RH Bravo, pergunte “Por que a NF-01187 incluiu 499 titulares?”. Confira setembro de 2026, 332 titulares no corte, preço de R$ 15,00, R$ 7.485,00 cobrados e R$ 4.980,00 no corte. O erro de execução é R$ 2.505,00 a mais. O saldo na emissão é R$ 2.490,00 e o saldo com os dados da extração é R$ 2.475,00. São comparações em momentos distintos. No perfil **Financeiro Bravo Tecnologia**, confira a mesma NF na visão geral e abra a memória de cálculo. Como Ana, escolha **Bravo Tecnologia** e abra **Financeiro → Conciliação → NF-01187**, leia as quantidades e expanda os detalhes para auditar. Na conversa, abra a origem dos valores.

Em uma nova conversa peça a prévia, consulte o andamento do último arquivo ou pergunte o que impede o fechamento. Num W2 aberto, consulte o status antes de confirmar o envio errado. No Studio, compare a origem da intenção com o motivo da redação. Na demo publicada, a resposta da Aurora pode usar texto verificado do modelo ou template.

## 5. Vender sabendo que dá para cobrar (2 min) · comercial

12. **Ana**, empresa Delta, em **Comercial**: faixa por volume contra progressiva. Aponte o degrau: por volume, 5.001 vidas custam R$ 4.991 menos que 5.000.

Diga: "Os seis modelos do kit são configuração do mesmo motor. Este degrau é uma pergunta para o jurídico antes do próximo contrato, não uma surpresa na nota."

## 6. Fechamento e o relógio do agente (1 min) · financeiro

13. Em **Financeiro → Fechamentos**: novembro ainda não abriu; outubro abre e pede quatro olhos.
14. Em **Atendimento → Fila de trabalho**: "Agendador ligado", com o número de execuções e a última. Ninguém clicou em nada: o relógio roda sozinho, e cada aviso tem chave única para não sair duas vezes.
15. Em **Monitoramento do agente**: confira o modelo, tokens, latência e custo estimado das chamadas registradas nesta execução. Sem tarifa confirmada no Bedrock, o custo aparece como indisponível.

## 7. Fechamento (1 min)

"Tudo o que vocês viram funciona sem chave de API. A IA é opcional, em dois pontos de texto, conferida por um verificador. Próximos passos: responder as hipóteses de contrato, piloto em paralelo com a planilha por dois a três meses e só então emitir pelo sistema."

## Se perguntarem

- **E se o LLM inventar um número?** O texto só carrega números por marcador preenchido pelo código; o verificador recusa número, unidade, rótulo, competência, empresa ou relação errada, e aí vai o template.
- **E o Jev? E qual LLM é melhor?** Não medimos nenhum dos dois. No conjunto sintético, as regras aceitaram poucas mensagens e não erraram nenhuma; o Naive Bayes aceitou mais e errou uma ação. Não afirmamos que um modelo é melhor que outro.
- **Isso escala?** O desenho, sim (motor puro, idempotência por chave); o MVP usa SQLite e um agendador simples, e o caminho até produção está em `limitacoes-e-roadmap.md`.
- **E a nota fiscal?** Emissão, cobrança e banco estão atrás de adaptadores simulados; a NFS-e real depende de prefeitura e contador.
