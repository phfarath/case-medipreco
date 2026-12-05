# Case Medipreço: análise antes de implementar

Análise feita em 03/12/2026 sobre o kit do case (6 contratos, `base.sqlite`, `LEIA-ME.md`, enunciado). Tudo é reproduzível com os scripts em `scripts/` (ver "Como reproduzir" no fim).

**Legenda usada em todo o documento**

- **FATO**: está num documento ou sai de uma consulta. Sempre com a fonte (arquivo e cláusula, script ou URL).
- **HIPÓTESE**: interpretação nossa onde o documento não decide. Tem um código (`H-...`) e vira pergunta para a Medipreço.
- **DECISÃO (DA-n)**: escolha de arquitetura ou de implementação, com o motivo. Pode ser revista.

---

> **Atualização 04/12/2026:** esta análise foi revisada em `refinamento-v2.md`. Duas correções importam: (1) a visão "A" da reconciliação misturava estimativa (regras mensais contadas no dia 26) com diferença de método; a decomposição nova está na seção 1 do refinamento; (2) a afirmação de que clientes do portal atrasam menos não se sustenta, porque canal e cliente estão confundidos (seção 1.6). A decisão DA-12 (Opus como padrão) foi substituída.

## Resumo executivo

1. **A "foto do dia 26" é aplicada a contratos que não são de foto.** 27 dos 28 itens de nota batem exatamente com a contagem de ativos no momento da contagem (`scripts/02_reproduz_notas.py`). Mas só 3 dos 6 contratos (Aurora, Bravo, Estrela) cobram pela posição num dia. Grupo Cedro pede o **máximo do mês** (cl. 6.2), Delta pede **toda vida ativa ao menos 1 dia** (cl. 7.2) e Faro pede **pró-rata dia** (cl. 4.2). O problema do financeiro não é só a planilha: a regra aplicada não é a do contrato.
2. **Um erro real de R$ 2.505,00.** A NF-01187 (Bravo, competência set/26) cobrou 499 "titulares", que é o total de vidas; titulares ativos na contagem eram 332 (cl. 4.1 cobra só titular, 4.2 isenta dependentes). E a compensação da cl. 4.4 nunca aparece em nenhuma nota da Bravo.
3. **O "718 x 737" do RH tem resposta exata.** É a Aurora em out/26: 737 na contagem de 26/10 às 09h, 718 no dia 31. Das 19 vidas de diferença, 14 saíram antes do dia 26 mas foram comunicadas depois da contagem (cobrança indevida de R$ 145,50 com o que se sabe hoje), 2 saíram no próprio dia 26 (depende da convenção) e 3 saíram depois do dia 26 (cobrança correta pelo contrato).
4. **A base já é um log de eventos bitemporal.** Cada evento tem `data_informada` (quando aconteceu) e `data_processamento` (quando o sistema soube). Reaplicar os 13.085 eventos na ordem de processamento reproduz `vinculos` sem nenhuma divergência. O "pulo do gato" da proposta é viável e barato: não precisa de um event store novo, precisa de consultas "como se sabia em K" e de um tipo de evento para **anulação**, que hoje falta (a Delta subiu 600 titulares errados e o suporte desfez com 600 saídas).
5. **O total cobrado no trimestre muda pouco, mas por motivos que se cancelam.** Cobrado R$ 233.561,50; regra do contrato com o que se sabia na época R$ 231.837,24; regra do contrato com o que se sabe hoje R$ 226.546,56. A maior parte da diferença vem da faixa da Delta, que tem uma ambiguidade de R$ 5.000 por mês (faixa por volume ou progressiva).

**Veredito sobre o JEV**: vale como classificador estreito (contestações, triagem de mensagens do RH, decisão de escalar para humano), sempre sobre dados que o código já calculou. Não vale para detectar inconsistência de base, que é regra determinística, nem para nada que envolva contagem, data ou valor (a própria documentação lista essas fraquezas). Português não é documentado, o acesso direto ainda é por lista de espera e não há termos de LGPD publicados: precisa de um conjunto de avaliação e de um classificador reserva.

**Recomendação de escopo**: uma única camada determinística bem feita (reconstrução bitemporal + contratos como configuração versionada + memória de cálculo), um portal que mostra prévia, memória e divergência, e um agente só de leitura que explica a cobrança citando a memória. JEV numa aplicação real e medida. DSL, gateway separado, dois motores e permissões progressivas ficam fora dos 5 dias.

---

## (a) Os 6 contratos, um a um

Fonte de todos os FATOS desta seção: o PDF de cada contrato em `input/` (texto extraído com `pdftotext -layout`). Os contratos são iguais nas cláusulas de objeto, base, obrigações, vigência (12 meses com renovação automática), confidencialidade/LGPD e foro (São Paulo). Eles se diferenciam na cláusula de remuneração.

### Aurora Logística (MP-2024-018) · 1 CNPJ · pós-pago

| | |
|---|---|
| Preço | cl. 5.1: por vida elegível, conforme o plano: **Base R$ 7,50**, **Plus R$ 12,00** |
| Quem conta | cl. 5.2: colaborador ativo e seus dependentes; **os dependentes seguem o plano do titular** |
| Apuração | cl. 5.3: **posição da base no dia 26** do mês de referência |
| Nota | cl. 5.4: 1º dia útil do mês seguinte, vencimento em 15 dias |

- FATO: é o único contrato com dois preços no mesmo CNPJ e o único com vencimento escrito.
- FATO (dados): 44 trocas de plano para Plus em out/26 (30 titulares e 14 dependentes, informadas em 01/10, processadas em 06/10); nenhum dependente com plano diferente do titular nos dias de apuração (`04_investigacoes.py`, bloco 7).
- HIPÓTESE `H-saida`: "posição no dia 26" inclui quem saiu no dia 26 (a data de desligamento é o último dia ativo).

### Bravo Tecnologia (MP-2024-041) · 1 CNPJ · pré-pago com acerto

| | |
|---|---|
| Preço | cl. 4.1: **R$ 15,00 por titular ativo**; cl. 4.2: dependentes sem custo |
| Apuração | cl. 4.3: pagamento antecipado; nota da competência M emitida **no dia 27 de M-1**, com os titulares ativos **no dia 26 de M-1** |
| Acerto | cl. 4.4: a diferença entre os titulares cobrados antecipadamente e os **"efetivamente ativos no mês de referência"** é compensada **na nota seguinte**, a crédito ou a débito |

- FATO: é o único pré-pago e o único que cobra por titular.
- HIPÓTESE `H-bravo-efetivo`: "efetivamente ativos no mês" não tem critério escrito. Pode ser o dia 26 de M, ter estado ativo em algum dia de M, ou pró-rata. Os três dão números diferentes (seção b).
- HIPÓTESE: "nota seguinte" é a nota emitida no dia 27 de M (competência M+1), mas nessa data o mês M ainda não terminou. Então o acerto de M só cabe, na prática, na nota de M+2.

### Grupo Cedro (MP-2024-057) · 3 CNPJs · pós-pago com rateio

| | |
|---|---|
| Contratantes | Cedro Varejo S.A. (33.718.402/0001-95), Cedro Lojas Sul Ltda. (33.722.817/0001-32), Cedro Distribuição Ltda. (33.727.529/0001-70); cl. 2.1 adesão conjunta, cl. 2.2 cada empresa responde pela sua base |
| Preço | cl. 6.1: **R$ 8,00 por vida elegível** |
| Apuração | cl. 6.2: **número máximo de vidas elegíveis alcançado no mês** |
| Nota | cl. 6.3: valor **rateado na proporção das vidas de cada uma**; **uma nota por empresa**, 1º dia útil do mês seguinte |

- HIPÓTESE `H-cedro-rateio`: a cl. 6.3 não diz em que momento se medem "as vidas de cada uma". Usamos as vidas de cada CNPJ **no dia do máximo**. Alternativa: o máximo de cada CNPJ no mês (dá outro total).
- HIPÓTESE `H-transferencia`: quem muda de empresa dentro do grupo no mesmo dia conta uma vez (vida = pessoa, não vínculo). Ver o caso de out/26 na seção b.

### Delta Benefícios (MP-2025-006) · parceiro revendedor · pós-pago

| | |
|---|---|
| Natureza | cl. 1.1–1.2: revenda; a parceira contrata em nome próprio, a Medipreço não tem relação com os clientes dela |
| Base | cl. 2.1: **base única** com os beneficiários de todos os clientes da parceira |
| Preço | cl. 7.1: tabela por quantidade de vidas: **até 5.000 R$ 10,00; de 5.001 a 10.000 R$ 9,00; acima de 10.000 R$ 8,00** |
| Apuração | cl. 7.2: **mensalidade integral de toda vida ativa ao menos 1 dia no mês**, independentemente da data de inclusão ou exclusão |
| Responsabilidade | cl. 7.3: a parceira é a única responsável pela exatidão das bases |
| Nota | cl. 7.4: 1º dia útil do mês seguinte |
| Atendimento | cl. 4.2: atendimento comercial e de cobrança aos clientes da parceira é da parceira |

- HIPÓTESE `H-faixa`: a tabela pode ser **por volume** (todas as vidas pagam o preço da faixa atingida) ou **progressiva** (as primeiras 5.000 a R$ 10, as seguintes a R$ 9). As notas emitidas usam por volume (5.051 × R$ 9,00 em ago). Por volume existe um penhasco: 5.000 vidas = R$ 50.000 e 5.001 vidas = R$ 45.009.
- FATO: a cl. 4.2 importa para o produto: o portal e o agente não devem atender os clientes da Delta sobre cobrança.

### Estrela Indústria Metalúrgica (MP-2025-033) · matriz + filial · pós-pago com mínimo

| | |
|---|---|
| Contratantes | cl. 2.1 matriz (27.645.190/0001-60) e filial (27.645.190/0002-41); cl. 2.2 a matriz representa a filial |
| Preço e apuração | cl. 5.1: **R$ 9,50 por vida elegível da matriz e da filial**, posição **no dia 26** |
| Mínimo | cl. 5.2: **faturamento mínimo de 500 vidas por mês** |
| Prazo do RH | cl. 5.3: admissões e desligamentos informados **em até 5 dias úteis** |
| Nota | cl. 5.4: **nota única contra a matriz**, 1º dia útil do mês seguinte |

- FATO: é o único contrato que dá prazo ao RH, mas não diz o que acontece quando o prazo é descumprido.

### Faro Serviços (MP-2026-002) · 1 CNPJ · pós-pago pró-rata

| | |
|---|---|
| Preço | cl. 4.1: **R$ 11,00 por vida por mês** |
| Apuração | cl. 4.2: inclusões e exclusões cobradas **proporcionalmente aos dias de vigência no mês (pró-rata dia)** |
| Nota | cl. 4.3: 1º dia útil do mês seguinte |

- HIPÓTESE `H-prorata`: o divisor é o número de dias do mês (28 a 31). A alternativa comercial comum é 30. O contrato não diz.

### Os eixos que os contratos variam

| Eixo | Valores encontrados |
|---|---|
| Unidade | vida (5 contratos), titular (Bravo) |
| Preço | único (4), por plano (Aurora), faixas por quantidade (Delta) |
| Apuração da quantidade | foto no dia 26 (Aurora, Estrela; Bravo no dia 26 de M-1), máximo diário do mês (Cedro), ativo ≥ 1 dia (Delta), pró-rata dia (Faro) |
| Mínimo | 500 vidas (Estrela) |
| Escopo e notas | 1 CNPJ, 1 nota; vários CNPJs com rateio e 1 nota por CNPJ (Cedro); vários CNPJs e 1 nota na matriz (Estrela) |
| Momento | pós-pago (5), pré-pago com compensação (Bravo) |
| Emissão | 1º dia útil do mês seguinte (5), dia 27 do mês anterior (Bravo) |

Esta tabela é a base da decisão DA-3 (contrato como configuração, não DSL).

---

## (b) A base: esquema, padrões, inconsistências e reconciliação

### Esquema (FATO, `LEIA-ME.md` e `scripts/01_integridade.py`)

| Tabela | Linhas | Observação |
|---|---|---|
| empresas | 9 | cnpj, razão social, cliente (6 clientes) |
| pessoas | 10.276 | 8.658 titulares, 1.618 dependentes, `titular_id` |
| vinculos | 10.402 | estado em 13/11/2026; 7.793 ativos |
| eventos | 13.085 | entrada, saída, troca_plano; `data_informada` (quando aconteceu) e `data_processamento` (quando o sistema registrou); origem carga_rh, portal_rh, suporte_medipreco |
| notas_emitidas | 28 itens, 19 notas | competências ago–out/26 (Bravo até nov/26); `contagem_em` diz quando a base foi contada; `observacao` vazia em todas |

FATOS de integridade:

- Reaplicar os eventos na ordem de `data_processamento` reproduz `vinculos`: 7.793 ativos nos dois lados, **0 divergências**.
- Nenhuma sequência impossível (saída sem entrada, entrada duplicada sem saída no meio), nenhum par de eventos da mesma pessoa e CNPJ com `data_informada` fora de ordem, nenhuma `data_informada` no futuro.
- Antes de junho só há entradas (8.134), que formam a base inicial.
- 126 pessoas têm vínculo em dois CNPJs, todas do Grupo Cedro; nenhuma está ativa em dois CNPJs hoje.

### Como reconstruímos a base (DECISÃO DA-1)

Duas perguntas diferentes, duas consultas:

- **Foto do sistema em K**: aplica só os eventos com `data_processamento <= K`. Responde "o que o financeiro via quando contou".
- **Posição real no dia D, com o conhecimento até K**: usa as vigências pelas `data_informada`, considerando só eventos processados até K. Responde "quem estava de fato ativo no dia D, sabendo o que se sabia em K".

Com isso calculamos três visões para cada nota:

- **A** = regra do contrato com o conhecimento do momento da contagem (`contagem_em`). Mede o erro de processo.
- **B** = regra do contrato com todo o conhecimento até a extração (13/11/2026), excluindo cargas anuladas. Mede o efeito dos retroativos.
- **B0** = como B, mas sem excluir a carga anulada da Delta. Mostra o estrago de uma reconstrução ingênua.

Convenções usadas (HIPÓTESES, todas viram pergunta): `H-saida` saída inclusiva; `H-anulacao` uma entrada desfeita pelo suporte em até 3 dias, com a saída datada no dia da entrada, nunca existiu; `D-pessoa` vida = pessoa distinta; `D-centavos` dinheiro em `Decimal`, arredondamento meio para cima nos totais, rateio por maior resto para fechar os centavos.

### Reprodução das notas emitidas (FATO, `scripts/02_reproduz_notas.py`)

27 dos 28 itens batem exatamente com a foto do sistema no instante `contagem_em`. A Estrela bate quando se somam matriz e filial (como manda a cl. 5.1). O item que não bate:

- **NF-01187, Bravo, competência set/26**: cobrou **499** com unidade "titulares" a R$ 15. A foto de 26/08 às 09h tinha **332 titulares**; 499 é o total de vidas (titulares + dependentes). Cobrança a mais de 167 × R$ 15 = **R$ 2.505,00**.

Conclusão (FATO): o processo atual é "contar os ativos às 09h da data de corte e multiplicar pelo preço", para todos os contratos.

### Recalculado x cobrado (FATO, `scripts/03_recalculo.py`, saída em `saidas/recalculo.txt` e `saidas/recalculo.json`)

| Cliente | Comp. | Cobrado | A (na contagem) | B (hoje) | B − cobrado |
|---|---|---:|---:|---:|---:|
| Aurora | ago | 7.359,00 | 7.359,00 | 7.359,00 | 0,00 |
| Aurora | set | 7.381,50 | 7.381,50 | 7.396,50 (880) | +15,00 |
| Aurora | out | 6.378,00 (737) | 6.378,00 | 6.232,50 (723) | −145,50 |
| Bravo | ago | 4.815,00 | 4.815,00 | 4.815,00 | 0,00 |
| Bravo | set | 7.485,00 (499) | 4.980,00 (332) | 5.010,00 (334) | −2.475,00 |
| Bravo | out | 5.055,00 | 5.055,00 | 5.040,00 | −15,00 |
| Bravo | nov | 5.205,00 | 5.205,00 | 5.220,00 | +15,00 |
| Delta | ago | 45.459,00 (5.051 × 9) | 45.459,00 | 47.520,00 (5.280 × 9) | +2.061,00 |
| Delta | set | 49.410,00 (4.941 × 10) | 49.590,00 | 46.035,00 (5.115 × 9) | −3.375,00 |
| Delta | out | 48.920,00 (4.892 × 10) | 49.130,00 | 45.495,00 (5.055 × 9) | −3.425,00 |
| Estrela | ago | 4.778,50 | 4.778,50 | 4.769,00 | −9,50 |
| Estrela | set | 4.835,50 | 4.835,50 | 4.873,50 | +38,00 |
| Estrela | out | 4.845,00 (510) | 4.845,00 | 4.750,00 (479 → mínimo 500) | −95,00 |
| Faro | ago | 2.926,00 | 2.921,39 | 2.920,32 | −5,68 |
| Faro | set | 2.838,00 | 2.842,77 | 2.842,77 | +4,77 |
| Faro | out | 2.871,00 | 2.869,58 | 2.875,97 | +4,97 |
| Cedro | ago | 7.744,00 (968) | 7.976,00 (997) | 7.976,00 | +232,00 |
| Cedro | set | 7.688,00 (961) | 7.720,00 (965) | 7.720,00 | +32,00 |
| Cedro | out | 7.568,00 (946) | 7.696,00 (962) | 7.696,00 | +128,00 |
| **Total** | | **233.561,50** | **231.837,24** | **226.546,56** | **−7.014,94** |

Leitura:

- **A − cobrado = −R$ 1.724,26** é erro de processo (regra errada ou erro de digitação), com o que já se sabia na época: Bravo set −2.505; Cedro +392 no trimestre (cobrou a foto, não o máximo); Delta +390 (foto em vez de ≥ 1 dia, com o que se sabia); Faro −1,26 (foto em vez de pró-rata).
- **B − A = −R$ 5.290,68** é o efeito de retroativos que chegaram depois da contagem. Quase tudo é Delta, onde a contagem ≥ 1 dia cruza 5.000 vidas e a faixa cai para R$ 9 (`H-faixa`). Com faixa progressiva o total B sobe R$ 15.000 no trimestre.
- **B0 = R$ 242.746,56**: sem tratar a anulação, a reconstrução ingênua inventa 600 vidas na Delta em ago, set e out (+R$ 5.400 a +R$ 5.900 por mês sobre B).

### Os casos que explicam o problema, com exemplos

**1. Aurora, out/26: o "718 x 737" do RH** (`04_investigacoes.py`, bloco 1)

- Foto de 26/10 às 09h: 737. Foto de 31/10 no fim do dia: 718. Entre as duas, 19 saídas e nenhuma entrada, todas processadas em 27/10.
- `data_informada` das 19 saídas: 21/10 (4), 22/10 (4), 23/10 (6), 26/10 (2), 27/10 (3).
- Posição real no dia 26 com o que se sabe hoje: **723** (saída inclusiva) ou 721 (exclusiva).
- Logo: 14 vidas foram cobradas embora já tivessem saído (o RH comunicou com atraso), 2 dependem de `H-saida` e 3 foram cobradas corretamente pela cl. 5.3. Com o conhecimento de hoje, a nota correta seria R$ 6.232,50 (−R$ 145,50).
- Exemplos de pessoa_id cobradas depois de sair: P214492, P235668, P235985, P259695, P264468.
- FATO adicional: o RH comparou a base do dia 31 com uma cobrança do dia 26. Parte da reclamação some quando o portal mostra a data de corte e a lista nominal da contagem.

**2. Bravo: unidade errada e compensação que nunca aconteceu** (bloco 3)

| Comp. | Cobrado antecipado | Devido antecipado | Efetivo no dia 26 de M | Ativo em algum dia de M | Pró-rata |
|---|---:|---:|---:|---:|---:|
| ago | 321 | 321 | 334 | 343 | 329,26 |
| set | 499 | 334 | 336 | 342 | 334,47 |
| out | 337 | 336 | 348 | 358 | 343,10 |

Com o critério "dia 26 de M", o acerto seria +R$ 195 (ago), −R$ 2.445 (set) e +R$ 165 (out). Nenhuma nota da Bravo tem linha de compensação (todas dizem só "Mensalidade").

**3. Delta: carga errada desfeita e arquivo que chega depois da nota** (bloco 4)

- Em 07/10, 10h31–10h33, uma `carga_rh` incluiu **600 titulares nunca vistos antes**, com `data_informada` entre 01/01/2024 e 19/06/2026. Em 09/10, 16h05–16h07, o `suporte_medipreco` lançou 600 saídas com data 07/10. É o "alguém sobe um arquivo errado e pede para desfazer" do enunciado. O modelo não tem evento de anulação; o desfazer aparece como saída.
- A Delta envia o movimento do mês num lote processado nos dias 3 a 5 do mês seguinte (03/07, 03/08, 03/09, 05/10, 03/11), com atraso médio de ~15 dias. A nota sai no 1º dia útil (cl. 7.4), **antes de o arquivo chegar**. Com a regra ≥ 1 dia, a nota da Delta nunca pode estar certa na emissão.
- Vidas ativas ≥ 1 dia: 5.280 (ago), 5.115 (set), 5.055 (out). A foto cobrada: 5.051, 4.941 e 4.892.

**4. Grupo Cedro: transferência entre empresas** (bloco 5)

- 126 pessoas saíram da Lojas Sul e entraram na Distribuição com `data_informada` 13/10 (entrada processada em 14/10, saída em 19/10).
- Em 13/10 há 1.077 vínculos ativos, mas 951 pessoas. Contando vínculos, o "máximo de out" seria 1.077 (R$ 8.616); contando pessoas é 962 em 02/10 (R$ 7.696).
- Máximo do mês e rateio no dia do máximo (B): ago 997 em 01/08 (446/373/178) R$ 7.976; set 965 em 11/09 (429/361/175) R$ 7.720; out 962 em 02/10 (422/358/182) R$ 7.696.
- Alternativa "máximo de cada CNPJ": ago R$ 8.008, set R$ 7.776, out R$ 8.664 (a transferência conta duas vezes).

**5. Estrela: prazo de 5 dias úteis descumprido** (bloco 6)

- 135 de 176 eventos desde junho foram informados com mais de 7 dias corridos de atraso (aproximação de 5 dias úteis); atraso médio ~16 dias.
- Out/26: 510 na contagem, 479 no dia 26 com o que se sabe hoje. Pelo mínimo da cl. 5.2, cobra 500 (−R$ 95). A filial tinha 139 vidas e foi corretamente somada à matriz.

**6. Datas de corte em fim de semana** (bloco 9)

- Contagens antes do dia 26: NF-01180 (Bravo ago, contada em 24/07, sexta) e todas as competências de set/26 (contadas em 25/09, sexta), incluindo NF-01243 (Bravo out). O contrato fala em "dia 26", sem hora e sem regra de dia útil.
- As datas de emissão estão corretas (03/11 porque 02/11 é Finados).

### Padrões e oportunidades (FATOS, consultas em `scripts/q.py`)

| Cliente | Origem | Atraso típico entre acontecer e registrar |
|---|---|---|
| Bravo, Faro | portal_rh | menos de 1 dia |
| Aurora | carga_rh | ~2,5 a 3,3 dias |
| Cedro | carga_rh | ~2,4 a 4,6 dias |
| Delta | carga_rh mensal | ~15 dias |
| Estrela | carga_rh | ~16 dias |

- Quem usa o portal informa no mesmo dia. Quem manda arquivo atrasa. **Oportunidade**: o portal com envio simples de arquivo e alerta de prazo reduz retroativo na origem, antes de qualquer IA.
- Movimentos de 14 reativações na Faro (P145994, P169146, P651888...): a reconstrução precisa aceitar sair e voltar.
- Nenhum dependente órfão ou com plano diferente do titular nos dias de apuração.
- As notas não guardam a memória (observação vazia, item genérico "Mensalidade"). **Oportunidade**: a memória de cálculo é o que o CS e o RH pedem.

---

## (c) Mapa de regras e combinações

### Pipeline de cálculo (DECISÃO DA-3)

Todo contrato observado cabe na mesma sequência de passos puros, cada um parametrizado:

```text
escopo (CNPJs) ─► universo (vida | titular) ─► apuração da quantidade ─► preço ─► mínimo ─► notas (1 | rateio por CNPJ | única na matriz) ─► calendário (pós | pré + acerto)
```

| Passo | Parâmetro | Valores com base documental |
|---|---|---|
| Escopo | lista de CNPJs | 1 ou vários |
| Universo | `unidade` | `vida`, `titular` |
| Apuração | `apuracao` | `foto(dia=26, mes=M ou M-1)`, `maximo_diario`, `ativo_1_dia`, `pro_rata_dia(divisor)` |
| Preço | `preco` | `unico(valor)`, `por_plano({plano: valor})`, `faixas(limites, modo)` |
| Mínimo | `minimo_unidades` | opcional |
| Notas | `emissao` | `uma`, `rateio_por_cnpj(base_do_rateio)`, `unica_no_tomador(cnpj)` |
| Calendário | `momento` | `pos(dia_emissao=1º útil de M+1)`, `pre(dia_emissao=27 de M-1, acerto=nota seguinte, criterio)` |

### Os 6 contratos nesse mapa

| Contrato | Unidade | Apuração | Preço | Mínimo | Notas | Momento |
|---|---|---|---|---|---|---|
| Aurora | vida | foto dia 26 | por plano | — | uma | pós |
| Bravo | titular | foto dia 26 de M-1 | único 15 | — | uma | pré + acerto (`H-bravo-efetivo`) |
| Cedro | vida | máximo diário | único 8 | — | rateio por CNPJ (`H-cedro-rateio`) | pós |
| Delta | vida | ativo ≥ 1 dia | faixas (`H-faixa`) | — | uma | pós |
| Estrela | vida | foto dia 26 | único 9,50 | 500 | única na matriz | pós |
| Faro | vida | pró-rata (`H-prorata`) | único 11 | — | uma | pós |

### Combinações que o case cita e os contratos não exercitam

O enunciado lista o que o comercial quer vender ("por titular", "dois planos", "faixa", "uma nota por empresa"). Algumas combinações são possíveis no mapa, mas **não há regra escrita** para elas e não devemos inventar:

- Faixa com rateio entre CNPJs: a faixa é medida no grupo ou em cada CNPJ?
- Mínimo com rateio: o mínimo é do grupo ou de cada empresa?
- Pré-pago com faixa: a faixa do acerto é recalculada?
- Pró-rata com planos diferentes e troca de plano no meio do mês: pró-rata por plano?
- Por titular com pró-rata.

DECISÃO DA-4: o motor **recusa** combinações sem semântica definida (erro de validação ao salvar o contrato), em vez de escolher uma silenciosamente. A simulação do comercial mostra "combinação sem regra definida, precisa de decisão" e isso responde diretamente à dor do comercial ("fico na dúvida se vamos conseguir cobrar antes de prometer").

### "Se o funcionário usa só meio mês, paga o mês cheio?" (FATO por contrato)

| Contrato | Resposta pelo texto |
|---|---|
| Delta | Sim, explicitamente (cl. 7.2) |
| Faro | Não, pró-rata dia (cl. 4.2) |
| Aurora, Estrela | Paga o mês cheio se estiver ativo no dia 26, e nada se não estiver (cl. 5.3 / 5.1) |
| Bravo | Paga se for titular ativo no dia 26 do mês anterior; o acerto depende de `H-bravo-efetivo` |
| Cedro | Conta se estiver ativo no dia em que o grupo atinge o máximo (cl. 6.2) |

A única dúvida que sobra em todos é a borda: quem sai no dia 26 está ativo no dia 26 (`H-saida`)?

---

## (d) Ambiguidades e perguntas para a Medipreço

Ordenadas por impacto em dinheiro observado nos dados.

| # | Pergunta | Por que importa (FATO) |
|---|---|---|
| 1 | Delta: a tabela da cl. 7.1 é por volume (todas as vidas no preço da faixa) ou progressiva? | R$ 5.000 por mês de diferença; por volume, 5.001 vidas custam menos que 5.000 |
| 2 | Delta: como faturar ≥ 1 dia se o arquivo do mês chega depois da emissão (cl. 7.4)? Emitir depois do arquivo, emitir com o que se tem e acertar no mês seguinte, ou mudar a data de envio? | A nota da Delta nunca pode estar certa na emissão |
| 3 | Retroativos que mudam uma nota já emitida: nota complementar, crédito na próxima nota, ou nada (contrato de foto vale a foto do momento)? Para Aurora/Estrela, "posição da base no dia 26" é a posição real ou a registrada? | Aurora out −R$ 145,50; Estrela out −R$ 95 |
| 4 | Bravo: qual o critério de "efetivamente ativos no mês" (cl. 4.4) e em qual nota entra o acerto? | Acertos de +195, −2.445 e +165 nunca feitos |
| 5 | Bravo: a NF-01187 cobrou 499 vidas como titulares. Já foi acertada? | R$ 2.505 cobrados a mais |
| 6 | Cedro: as "vidas de cada uma" do rateio são medidas no dia do máximo, no máximo de cada empresa ou na média? | Total muda (out: R$ 7.696 x R$ 8.664) |
| 7 | Cedro: transferência dentro do grupo conta uma vez (pessoa) ou duas (vínculo) no dia da troca? | Out: 962 x 1.077 vidas |
| 8 | Data de corte: o "dia 26" vale para dia não útil? Qual a hora de corte? | Set/26 inteiro foi contado em 25/09 |
| 9 | Data de saída: quem é desligado no dia 26 está ativo no dia 26? | Aurora out: 723 x 721 |
| 10 | Estrela: o que acontece quando o RH descumpre os 5 dias úteis (cl. 5.3)? Retroativo fora do prazo é refaturado ou fica como estava? | 135 de 176 eventos fora do prazo |
| 11 | Faro: pró-rata divide pelos dias do mês ou por 30? | Centavos por vida; vira reais na escala |
| 12 | Anulação: quando o suporte desfaz uma carga, a correção deve ser um evento "anulação" (nunca existiu) ou "saída"? Quem pode anular? | 600 vidas fantasmas numa reconstrução ingênua |
| 13 | Arredondamento: por linha ou no total? Centavos do rateio vão para qual empresa? | Pró-rata e rateio geram frações |
| 14 | Emissão de NFS-e: em qual município a Medipreço emite e há regime especial? (ver seção h) | Define se o pré-pago e a "prévia contínua" têm risco fiscal |

---

## (e) Pesquisa: JEV, arquiteturas agênticas e MCP

### JEV (TypeSafe AI)

FATOS das fontes primárias, lidas em 03/12/2026: `docs.typesafe.ai/models`, `docs.typesafe.ai/model-jaggedness/jev-1.13`, `docs.typesafe.ai/legal.md`, `docs.typesafe.ai/introduction/quickstart` e o post de lançamento `typesafe.ai/blog/introducing-system-one-models-and-jev` (15/09/2026).

- **O que é**: um modelo de decisão ("System One") que **não gera texto**. Recebe texto e imagens (PNG/JPEG) e devolve respostas tipadas:
  - `Choice`: um rótulo entre critérios definidos por você (até 255), com confiança/probabilidades;
  - `Score`: nível ordenado de 2 a 10 níveis;
  - `Noul`: sim/não como número de 0 a 1;
  - `Box`: só na versão 1.14.
- **Versões**: `jev-1.13.0` e `jev-1.14.0` (disponível desde 14/10/2026); `jev-latest` e `jev-preview` apontam para 1.14.0.
- **Limites**: 64 mil tokens por requisição e 32 mil por pergunta. Um cabeçalho (`TypeSafe-Danger-Zone-Long-Context`) sobe para 262 mil, mais lento e menos preciso.
- **Preço**: US$ 0,042 por milhão de tokens de entrada; saída gratuita; sem plano gratuito.
- **Latência** informada pelo fornecedor: 70 a 500 ms.
- **Dados**: não treina com dados de clientes; ZDR sob pedido no plano enterprise; sem fine-tuning. Serviço sediado na costa oeste dos EUA. **Sem regiões, sem termos de LGPD, sem prazos de retenção publicados.**
- **Disponibilidade**: lançado em "early access" com lista de espera na API direta (`api.typesafe.ai`); também via Cloudflare Workers AI / AI Gateway, Vercel AI Gateway, OpenRouter (Decisions API) e LangChain.
- **Idiomas**: a documentação não lista idiomas. Fonte de terceiros diz "inglês primeiro, outros idiomas não tão bem". **Português não é documentado.**
- **Fraquezas que a própria documentação assume** ("jaggedness"): não é calculadora; contagem não confiável; números e **datas lidos como texto** (ordem e duração não confiáveis); magnitude de score mal calibrada; raciocínio em várias etapas; perda de qualidade com contexto grande e ruidoso; conteúdo adversarial pode mudar a resposta; viés pela primeira opção em `Choice`.
- Fontes de terceiros divergem sobre contexto (32k/64k/262k) e limites de taxa; ficamos com a documentação primária. Um relato citado pela InfoQ lembra que ele "pode devolver um valor válido e errado": o tipo garante o formato, não a correção.

### Adequação do JEV a cada uso proposto

| Uso proposto | Veredito | Motivo |
|---|---|---|
| Classificar contestações e mensagens do RH/CS (ex.: "quantidade divergente", "plano errado", "retroativo", "dúvida de contrato", "outro") | **Sim, é o melhor caso** | Texto livre, rótulos fechados, decisão reversível, alto volume barato |
| Decidir se escala para humano (handoff) | **Sim** | `Noul` com limiar; o erro custa pouco (humano revisa) |
| Triagem de exceções | **Sim, em cima de sinais calculados pelo código** | O código detecta "600 entradas com datas de 2024 num lote"; o JEV só roteia a exceção com o texto do e-mail do RH |
| Classificar o tipo de arquivo enviado | **Parcial** | Cabeçalho e nome resolvem a maioria de forma determinística; JEV só para o anexo ambíguo |
| Detectar inconsistências na movimentação | **Não** | São regras sobre datas, contagens e sequências, exatamente o que a documentação diz que ele faz mal, e o código faz com certeza (seção b) |
| Classificar a modalidade contratual a partir da cláusula | **Só como sugestão ao comercial, com revisão** | Ajuda a pré-preencher o contrato (ex.: cláusula → `ativo_1_dia`); a configuração aprovada por humano é a fonte da verdade. Só temos 6 exemplos reais, avaliação fraca |
| Ajudar em cláusulas ambíguas | **Marginal** | Pode marcar "ambígua? sim/não" e abrir uma pergunta; nunca resolve a ambiguidade |
| Calcular valor, contar vidas, inventar regra | **Nunca** | Concordamos com a proposta |

DECISÃO DA-8: a "aplicação real do JEV" no protótipo é **classificar contestações e mensagens e decidir handoff**, medida num conjunto de 40 a 60 mensagens em português rotuladas à mão, comparada com um classificador reserva (Claude Haiku 5.5) e com a regra "sempre humano". Se o JEV não estiver acessível no dia 4, o adaptador usa o reserva e o relatório diz isso.

DECISÃO DA-9 (LGPD): para o JEV vai só texto sem dado pessoal direto (sem nome, CPF ou e-mail; pessoa_id pseudonimizado), porque não há termos de LGPD nem região publicados.

### Arquiteturas agênticas para este problema

FATO (do próprio case): o volume é pequeno (6 clientes, ~7,8 mil vidas, ~920 eventos por mês desde junho) e o trabalho é previsível. Na prática, isso é um **workflow com um ponto de linguagem natural**, não um agente autônomo:

- Eventos (arquivo chegou, mês fechou, divergência detectada) disparam **jobs determinísticos**. Notificação pró-ativa é template, sem LLM.
- O LLM entra só onde há linguagem: explicar uma cobrança, responder uma contestação, resumir divergências para o financeiro.
- O agente usa **ferramentas tipadas de leitura** sobre a API de faturamento (nunca SQL livre). Escrita (abrir contestação, pedir correção ao RH) sai como **rascunho** que um humano confirma.
- A resposta do agente cita ids da memória de cálculo e de eventos. Um verificador determinístico confere que todo número citado existe na memória.

### MCP 2026-07-28 ("MCP stateless")

FATOS do post oficial do release candidate da especificação 2026-07-28 (travada em 21/05/2026, final prevista para 28/07/2026; fonte secundária da WorkOS diz que entrou e que os SDKs Tier 1 suportam):

- Sem estado na camada do protocolo: acabou o `initialize` (SEP-2575; versão e capacidades vão em `_meta` em cada requisição, com `server/discover`), acabou o `Mcp-Session-Id` (SEP-2567). Estado da aplicação passa por **handles explícitos** nos argumentos das ferramentas.
- O servidor só faz requisições ao cliente durante uma requisição do cliente (SEP-2260). Entra o "Multi Round-Trip Request" com `resultType: "input_required"` e `requestState` (SEP-2322), útil para confirmação humana.
- Cabeçalhos `Mcp-Method`/`Mcp-Name` (SEP-2243), cache com `ttlMs`/`cacheScope` (SEP-2549), W3C Trace Context em `_meta` (SEP-414), JSON Schema 2020-12 nas ferramentas (SEP-2106).
- Tasks e MCP Apps viram extensões (SEP-2133). Sampling, Roots e Logging ficam deprecados. Mudanças de autenticação (RFC 9207 `iss` e outras).
- A WorkOS recomenda chaves de idempotência em ferramentas com efeito colateral (recomendação dela, não da especificação).
- **Nenhuma fonte fala de "skills via MCP".** Não é recurso da especificação. O que existe são ferramentas, prompts e recursos.

Avaliação:

- O modelo stateless casa bem com o nosso caso: cada ferramenta recebe `org_id`/`contrato_id`/`fechamento_id` como handle explícito e é idempotente, o que também é o desenho certo para a API REST.
- DECISÃO DA-10: as ferramentas do agente são funções da camada de aplicação com schema Pydantic. Expor essas mesmas funções num servidor MCP é um adaptador fino, para quando um cliente quiser plugar o próprio assistente. **Fica fora dos 5 dias**, ou entra só se sobrar tempo no dia 4. "Padrões de SKILL" viram, no máximo, prompts documentados no repositório.

---

## (f) Crítica da proposta inicial

A proposta acerta o princípio central ("a IA avalia, o código decide") e acerta o "pulo do gato" bitemporal. Os riscos estão no tamanho.

| Ponto da proposta | Risco ou excesso | Alternativa |
|---|---|---|
| "Gateway de pagamentos" como camada central | O nome confunde (não é gateway de pagamento) e uma camada de orquestração separada num monólito vira indireção sem ganho | Uma API FastAPI única com uma **camada de política** (organização, papel, auditoria) aplicada a toda rota, inclusive às ferramentas do agente |
| Dois motores (faturamento + inteligência) | "Motor de inteligência" sugere algo no caminho do cálculo | Um motor determinístico; o JEV é um **adaptador de classificação** fora do caminho do dinheiro |
| DSL para regras | Uma DSL é uma linguagem para manter, documentar, versionar e testar; com 6 contratos e 7 eixos (seção a) é complexidade antecipada | **Contrato como configuração declarativa** (Pydantic/JSON), versionada, validada, com funções puras por modo de apuração e testes dourados. Se aparecer um contrato que não cabe, cria-se um modo novo em código, com teste |
| Event sourcing + bitemporal | Construir um event store novo seria retrabalho: o log já existe, é append-only e reproduz `vinculos` | Consultas "como se sabia em K" sobre a tabela existente + evento de **anulação** + **fechamento congelado** (quais eventos entraram, hash dos insumos) |
| Agente com contexto persistente e permissões progressivas | Permissão progressiva é difícil de provar segura e não tem demanda nos dados; contexto persistente cria problema de LGPD | Agente **sem estado**, só leitura, com ferramentas restritas; escrita como rascunho com confirmação humana. Permissão progressiva fica para depois de medir uso |
| "Fechamento contínuo" com emissão fiscal contínua | A NFS-e acompanha a prestação do serviço (seção h); emitir antes, ou várias vezes, cria risco fiscal e retrabalho de cancelamento | **Prévia contínua** (não é documento fiscal) + **fechamento determinístico** na data do contrato + emissão no fechamento |
| Prévia "em tempo real" | Não há ganho em tempo real: a base muda por arquivo | Recalcular a prévia a cada evento ou lote recebido; com ~8 mil vidas é instantâneo |
| MCP e SKILL via MCP | Não é necessário para o protótipo; "skill via MCP" não existe na especificação | Ferramentas com schema; MCP como adaptador posterior (DA-10) |
| Fallback de provedores, OpenTelemetry completo, custos por volume | Bom para produção; no protótipo compete com o que demonstra valor | No protótipo: adaptador com reserva para o classificador, logs estruturados com trace id, e estimativa de custo em documento (seção i) |
| Lista de funcionalidades do protótipo (8 itens) | É muito para 5 dias e o próprio case diz "vale mais uma coisa pequena que você sabe explicar" | Priorizar: reconstrução + cálculo + comparação + memória + explicação. Simulação do comercial sai quase de graça do mesmo motor. JEV medido. Portal enxuto |

O que a proposta **não cobre** e os dados mostram que importa:

- **Anulação de carga** (Delta): sem ela, a reconstrução erra por 600 vidas.
- **Calendário**: data de corte em fim de semana, hora de corte, arquivo da Delta chegando depois da nota.
- **Prazo do RH** (Estrela): é contratual e pode virar alerta pró-ativo de alto valor.
- **Quem atende quem** (Delta cl. 4.2): o portal e o agente não podem atender os clientes da parceira.
- **Combinações sem regra** (seção c): o motor precisa dizer "não sei" ao comercial.

---

## (g) Arquitetura refinada

### Visão geral

```text
                    Next.js (portal financeiro · RH · comercial · CS)
                                   │ HTTPS (token com org e papel)
┌──────────────────────────────────▼───────────────────────────────────────────┐
│ FastAPI (monólito)                                                            │
│  Política: isolamento por organização, RBAC, auditoria, idempotência          │
│                                                                               │
│  ingestao ──► eventos (log append-only + anulações) ──► reconstrucao (as-of)  │
│                                                          │                    │
│  contratos (config versionada) ─────────────────────────►│                    │
│                                                          ▼                    │
│                                      motor de faturamento (funções puras)     │
│                                      └─► fatura + memória de cálculo          │
│                                                          │                    │
│  fechamentos (congelados, hash) ◄────────────────────────┤                    │
│  conciliacao (cobrado x recalculado, ajustes propostos) ◄┘                    │
│                                                                               │
│  agente (Claude, ferramentas só leitura + rascunhos) ──► mesma API/política   │
│  classificador (adaptador: JEV | reserva) ──► só rótulos, nunca valores       │
└───────────────────────────────────────────────────────────────────────────────┘
   SQLite (dev) / Postgres (prod)      Emissão NFS-e e pagamentos: integração futura (fora)
```

### Decisões

- **DA-1 Bitemporal por consulta.** Duas funções: `foto_sistema(K)` e `posicao(D, conhecimento=K)`. Toda fatura grava o K usado. "Reconstruir como na época" = K do fechamento; "reconstruir depois dos retroativos" = K de hoje.
- **DA-2 Anulação é evento.** Tipo `anulacao` que aponta para os eventos anulados, com autor e motivo. A reconstrução ignora o par. Para os dados históricos, um detector marca as 1.200 linhas da Delta como candidatas e um humano confirma (o detector não decide sozinho).
- **DA-3 Contrato como configuração.** Um modelo Pydantic com os eixos da seção c, versionado (`contrato_id`, `versao`, `vigencia_inicio`), imutável depois de aprovado. Cada hipótese em aberto vira **parâmetro explícito** (ex.: `faixas.modo = volume | progressiva`, `saida_inclusiva`, `prorata.divisor`), com valor padrão marcado como "pendente de confirmação". Assim nenhuma regra é inventada: a escolha fica visível e auditável.
- **DA-4 Combinações sem semântica são recusadas** na validação do contrato.
- **DA-5 Memória de cálculo estruturada.** Cada linha da fatura guarda: cláusula aplicada, parâmetros, data e K da apuração, quantidade, preço, subtotal e a **lista de pessoa_id** que compõem a quantidade (com o evento que fez cada uma entrar ou sair). O portal e o agente leem a mesma memória.
- **DA-6 Fechamento congelado.** Ao fechar, grava-se o K, a versão do contrato, os ids de eventos considerados e um hash dos insumos. Recalcular o fechamento com os mesmos insumos dá o mesmo resultado (teste). Retroativo depois do fechamento gera **ajuste proposto** (complementar ou crédito), que só vira nota com aprovação humana e regra confirmada (pergunta 3).
- **DA-7 Dinheiro em Decimal**, arredondamento meio para cima no total da linha, rateio por maior resto (a soma das notas fecha exatamente com o total).
- **DA-8 JEV** só para classificar mensagens e decidir handoff, com avaliação e reserva (seção e).
- **DA-9 Minimização**: nada de nome/CPF para provedores de IA; pessoa_id pseudonimizado; o agente vê só a organização de quem pergunta.
- **DA-10 MCP depois.** Ferramentas com schema agora; adaptador MCP stateless quando houver cliente.
- **DA-11 Agente de leitura.** Ferramentas: `buscar_fatura`, `memoria_calculo`, `linha_do_tempo_pessoa`, `comparar_cobrado_recalculado`, `simular_contrato`, `rascunho_contestacao`. O agente não tem SQL, não tem escrita direta e passa pela mesma política da API. Toda resposta lista os ids citados; um verificador rejeita número que não esteja na memória.
- **DA-12 Modelo de linguagem.** Claude Opus 5.5 (`claude-opus-5-5`) como padrão do agente no protótipo, com Sonnet 5.5 e Haiku 5.5 avaliados por custo (seção i). Notificação pró-ativa sem LLM.

### Como cada stakeholder é atendido

| Stakeholder | Dor (FATO, enunciado) | O que resolve |
|---|---|---|
| Financeiro | 2 dias de planilha; erro de linha ninguém vê | Fechamento em um clique a partir da prévia; divergência entre prévia e foto destacada; NF-01187 seria barrada por validação de unidade |
| RH do cliente | "718 x 737" | Lista nominal da contagem, data de corte visível, linha do tempo de cada pessoa, alerta de prazo de envio |
| Comercial | Dúvida se dá para cobrar antes de prometer | Simulador: configura o contrato, roda sobre a base histórica, vê a nota que teria saído e as combinações sem regra |
| CS | Não consegue mostrar de onde veio o número | Memória de cálculo navegável e agente que explica com os mesmos dados |

### Dados novos que o modelo precisa (DECISÃO)

- `evento_anulacao(evento_id, anulado_por, motivo, em)`
- `contrato_versao(contrato_id, versao, config_json, aprovado_por, vigencia_inicio)`
- `fechamento(id, contrato_versao, competencia, conhecimento_ate, eventos_hash, status)`
- `fatura_linha(fechamento_id, cnpj, descricao, unidade, qtd, preco, total, memoria_json)`
- `ajuste(fechamento_origem, motivo, delta, status)`
- `auditoria(quem, papel, org, acao, alvo, entrada_hash, saida_hash, ator = humano | agente | classificador)`

---

## (h) Legalidade da emissão fiscal no "fechamento contínuo"

FATOS (fontes lidas): Prefeitura de São Paulo, Solução de Consulta SF/DEJUG nº 11/2020 e nº 1/2025; Decreto municipal 53.151/2012, art. 163 (regime especial); FAQ da NFS-e Nacional v1.2 de 27/10/2026 (lido em parte).

- **SC SF/DEJUG 11/2020** (mensalidade escolar antecipada): a NFS-e "deverá ser emitida por ocasião da prestação de serviço"; o fato gerador ocorre durante a prestação; pagamentos antecipados constam da NFS-e no início da prestação; é possível emitir notas mensais proporcionais.
- **SC SF/DEJUG 1/2025**: "O ISS tem como fato gerador a prestação de serviços"; "a NFS-e deve ser emitida ao tempo de cada prestação"; é possível emitir no prazo e depois cancelar ou substituir; um regime especial (art. 163 do Decreto 53.151/2012; IN SF/SUREM 18/2017, 08/2018 e 02/2023) pode permitir emissão consolidada, a critério da Prefeitura.
- **FAQ NFS-e Nacional v1.2**: tem seções de cancelamento, substituição e competência retroativa; não as lemos por inteiro.
- Nos resultados de busca (não lidos na íntegra): a reforma tributária traz campos de IBS/CBS na NFS-e a partir de 2026.

Conclusões:

- **HIPÓTESE**: o município de emissão da Medipreço não está no kit. Os contratos elegem foro em São Paulo e os clientes têm sede em SP, mas o ISS é do município do prestador. Usamos São Paulo como referência.
- **Prévia contínua é segura**: é informação gerencial, não documento fiscal.
- **Emitir NFS-e antes de o serviço acontecer** (ou emitir várias vezes e cancelar) tem risco: a regra é emitir ao tempo da prestação. O pré-pago da Bravo (nota no dia 27 de M-1) já vive nessa zona; a SC 11/2020 indica um caminho (nota no início da prestação, com o valor antecipado), mas **isso precisa de validação do contador ou jurídico da Medipreço**.
- DECISÃO: "fechamento contínuo" = prévia contínua + fechamento determinístico na data contratual + emissão no fechamento. Ajustes de retroativo vão por nota complementar ou crédito na próxima nota, conforme a resposta à pergunta 3 e a orientação fiscal. O protótipo **não emite nota**; gera o "pacote de emissão" (tomador, valor, competência, descrição com referência à memória).

---

## (i) Custos mensais por volume

FATOS de preço (US$ por milhão de tokens):

- Anthropic, tabela do SDK em cache de 03/11/2026: Opus 5.5 US$ 4 entrada / 20 saída (leitura de cache US$ 0,20); Sonnet 5.5 US$ 2 / 10 (leitura de cache US$ 0,10); Haiku 5.5 US$ 0,10 / 0,50 (até 100 mil tokens de prompt). Lote (Batches API) custa 50%.
- JEV: US$ 0,042 entrada, saída gratuita (`docs.typesafe.ai`).

HIPÓTESES de uso (para dimensionar, não medidas):

- Uma conversa de explicação: ~30 mil tokens de entrada (contexto + resultados de ferramentas) e ~2 mil de saída, **sem cache** (limite superior).
- Uma decisão do JEV: ~2 mil tokens.
- Cenário atual: 6 clientes, ~8 mil vidas, ~920 eventos/mês (FATO: 4.951 eventos de jun a 12/nov), 200 conversas e 500 classificações por mês.
- Médio: 100 clientes, ~130 mil vidas, 3.000 conversas, 10 mil classificações.
- Grande: 1.000 clientes, ~1,3 milhão de vidas, 30.000 conversas, 100 mil classificações.

Custo por conversa (sem cache): Opus 5.5 US$ 0,16; Sonnet 5.5 US$ 0,08; Haiku 5.5 US$ 0,004. Com 2/3 do contexto lido do cache, Opus cai para ~US$ 0,08 e Sonnet para ~US$ 0,04 (sem contar a escrita de cache).

| Cenário | Agente Opus 5.5 | Agente Sonnet 5.5 | Agente Haiku 5.5 | JEV | Infra (HIPÓTESE, sem cotação) |
|---|---:|---:|---:|---:|---:|
| Atual | US$ 32 | US$ 16 | US$ 1 | US$ 0,04 | US$ 50–150 |
| Médio | US$ 480 | US$ 240 | US$ 12 | US$ 0,84 | US$ 300–800 |
| Grande | US$ 4.800 | US$ 2.400 | US$ 120 | US$ 8,40 | US$ 2.000–5.000 |

Leitura:

- O cálculo determinístico custa quase nada. O custo variável é o **agente conversando**; o JEV é irrelevante no custo.
- Alavancas, em ordem: notificação por template (sem LLM); cache do prompt de sistema e das ferramentas; roteamento (Haiku para perguntas simples, Opus para explicação com várias ferramentas); lote com 50% para resumos noturnos.
- O valor de infraestrutura é ordem de grandeza sem cotação; precisa ser validado com o provedor escolhido. Câmbio não aplicado.

---

## (j) Plano de 5 dias

Princípio: cada dia termina com algo que roda e um teste que prova. O que cair fora está marcado como corte.

**Dia 1: domínio e reconstrução**
- Projeto FastAPI + Pydantic + pytest; importação do `base.sqlite`.
- `foto_sistema(K)`, `posicao(D, K)`, evento de anulação e detector de anulação candidata.
- Testes: replay = `vinculos` (0 divergências); reproduzir os 27 itens de nota que batem e flagrar a NF-01187.
- Pronto quando: `pytest` verde com esses testes dourados.

**Dia 2: contratos, motor e memória**
- Modelo de contrato versionado com os 7 eixos; os 6 contratos como configuração, hipóteses como parâmetros "pendentes".
- Funções puras de apuração (foto, máximo diário, ≥ 1 dia, pró-rata), preço (único, plano, faixas), mínimo, rateio por maior resto, pré-pago com acerto.
- Memória de cálculo estruturada com pessoa_id e eventos; fechamento congelado com hash; conciliação A/B; ajuste proposto.
- Testes de borda: penhasco da Delta, mínimo da Estrela, transferência do Cedro, borda do dia 26, combinação recusada.
- Pronto quando: a tabela da seção b sai do motor, igual à dos scripts de análise.

**Dia 3: API e portal**
- Rotas com política (organização, papel, auditoria); papéis financeiro, RH do cliente, comercial e CS.
- Portal Next.js: prévia do mês com gráfico de vidas e valor por dia; memória navegável até a pessoa; tela de divergências cobrado x recalculado (o caso 718 x 737); simulador do comercial (editar parâmetros, rodar sobre ago–out).
- Corte possível: gráfico simples no lugar de interativo.

**Dia 4: agente e JEV**
- Agente com Claude via SDK da Anthropic, ferramentas só de leitura (DA-11) e verificador de números citados.
- Roteiro de perguntas de teste: "por que cobraram 737 se tenho 718?", "por que a nota da Delta caiu em setembro?", "quanto o contrato X teria cobrado?".
- JEV: conjunto de 40–60 mensagens em português rotuladas; comparar JEV x Haiku 5.5 x "sempre humano"; adaptador com reserva.
- Cortes possíveis: adaptador MCP (só se sobrar tempo); JEV vira notebook de avaliação se o acesso não sair.

**Dia 5: acabamento e entrega**
- README "como rodar" em poucos comandos; dados de demonstração.
- Documento de proposta (problema, dados, decisões, perguntas, roadmap) e documentação do uso de IA (`documentacao-processo.md`).
- Ensaio da demo nos quatro pontos de vista; folga para bugs.

Fora do escopo dos 5 dias: emissão real de NFS-e, pagamentos, DSL, permissões progressivas, contexto persistente do agente, multi-provedor completo.

---

## Como reproduzir

Precisa só de Python 3 (biblioteca padrão). Na pasta `scripts/`:

```bash
python3 -I 01_integridade.py       # replay = vinculos, sequências, dependentes
python3 -I 02_reproduz_notas.py    # cada item de nota contra a foto em contagem_em
python3 -I 03_recalculo.py         # visões A, B e B0 com memória (gera ../saidas/recalculo.json)
python3 -I 04_investigacoes.py     # os 9 blocos de investigação citados acima
python3 -I q.py "SELECT ...; SELECT ..."   # consultas ad hoc
```

Saídas já geradas em `saidas/`: `integridade.txt`, `reproducao_notas.txt`, `recalculo.txt`, `recalculo.json`, `investigacoes.txt`. As regras estão em `scripts/regras.py` (uma função por contrato) e a reconstrução em `scripts/base.py`.
