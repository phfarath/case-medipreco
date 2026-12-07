# Billing Medipreço: base, motor, memória de cálculo, conciliação, fechamentos, ajustes, API, portal e agente operacional

Protótipo do plano do `refinamento-v2.md` (seção 10). Para rodar, veja o `README.md` da raiz; aqui está o mapa do código. Python 3.12+, Pydantic 2, pytest, FastAPI; portal em Next.js/TypeScript. Regras e valores são código; o agente (D4) só lê por ferramentas e prepara propostas que pessoas aprovam. Funciona sem chave de LLM.

```bash
cd app
pip install -r requirements.txt
python3 -m pytest -q        # suíte financeira, API e contrato do agente
python3 rodar_d1.py         # gera ../saidas/d1_motor.txt
python3 rodar_d2.py         # gera ../saidas/d2_*.txt e confere com os scripts 06 e 07 (sai com erro se divergir)
python3 -m bench.rodar_bench  # D4: benchmark de intenção, gera bench/resultado.md e .json
```

## O que tem aqui

| Pasta | Conteúdo |
|---|---|
| `billing/base/` | Eventos tipados, `lote_id` derivado, anulação explícita com dupla aprovação (e reversão), vigências bitemporais, detector de lote suspeito |
| `billing/core/` | Contrato como configuração versionada com status por parâmetro, motor determinístico, compensação Bravo 4.4, modelo do processo atual, regras de dinheiro |
| `billing/core/memoria.py` | D2: memória de cálculo estruturada (passos, parâmetros usados, vidas e eventos) e referências `tipo:id` |
| `billing/rastreio.py` | D2: resolve qualquer referência e monta o caminho cobrança → cláusula → parâmetro → vida → evento → lote; versão opaca para o agente |
| `billing/conciliacao/` | D2: execução, método, janela e retroativo por linha de nota, faixas por hipótese, agregados líquido e bruto |
| `billing/fechamento/` | D2: fechamentos congelados, versionados e reproduzíveis em SQLite com triggers de imutabilidade |
| `billing/acesso.py`, `billing/config.py`, `billing/saida_agente.py` | Revisão do D2: escopo por organização em toda leitura, segredos por ambiente, saída do agente por lista de campos permitidos |
| `api/` | D3: login de demonstração e token, armazém do workspace (SQLite), ingestão de planilha, serviços e rotas FastAPI |
| `portal/` | D3: portal Next.js (workspace do cliente e Studio), exportado como site estático e servido pelo FastAPI |
| `billing/core/simulador.py` | Revisão do D3: simulador comercial (faixa por volume x progressiva) sobre o motor |
| `billing/base/detector_chegada.py` | Revisão do D3: detector de lote suspeito no momento do upload, só com o histórico anterior |
| `billing/faturamento/` | Revisão do D3: emissor, cobrador e banco simulados (desligados em produção), faturas e conciliação de recebimento |
| `billing/operacao/` | D4: estado operacional por organização, classificador em cadeia (regras, Jev, LLM sob demanda), fatos e verificador de resposta |
| `api/agente.py` | D4: workflows W2, W4, W9 e W10, conversas iniciadas pelo agente, operações com quatro olhos e trilha |
| `bench/` | D4: benchmark de intenção regras x Naive Bayes x LLM x Jev (conjunto sintético) |
| `billing/ajustes/` | D2: ajustes com aprovação humana e idempotência; Bravo em duas parcelas, sem dupla devolução |
| `contratos/` | Os 6 contratos em YAML; cada parâmetro cita a cláusula e diz se é `confirmado` ou `hipotese`. `clausulas/` tem o texto literal extraído dos PDFs |
| `dados/anulacoes.yaml` | Seed da anulação da carga Delta de 07/10 (conhecida em 09/10 16:05) |
| `tests/` | D1: cláusulas (9.1), propriedades (9.2), regressão 27/28, valores de ouro, diferencial contra `scripts/regras_v2.py`. D2: memória, conciliação contra o script 06, fechamento, ajustes. Revisão do D2: `test_revisao_d2.py`. D3: `test_api.py` |

## Uso

```python
from billing.base import carregar_base, EXTRACAO
from billing.core import carregar_contratos, calcular

base, contratos = carregar_base(), carregar_contratos()
r = calcular(contratos["Delta Benefícios"], "2026-10", EXTRACAO, base)
r.total, r.memoria, r.hipoteses_usadas, r.hash_resultado
calcular(contratos["Delta Benefícios"], "2026-10", EXTRACAO, base, {"faixa": "progressiva"})   # troca hipótese
```

Trocar um parâmetro `confirmado` dá erro de propósito. Um cálculo que usou qualquer hipótese sai com `definitivo = False`.

## Navegar da cobrança até os eventos (D2)

```python
from billing.base import carregar_base, carregar_notas
from billing.conciliacao import conciliar, registrar_no_rastreador
from billing.core import carregar_contratos
from billing.core.contratos import carregar_clausulas
from billing.rastreio import Rastreador

base, contratos, notas = carregar_base(), carregar_contratos(), carregar_notas()
from billing.acesso import Escopo

rast = Rastreador(contratos, base, notas, carregar_clausulas())
conc = conciliar(notas, contratos, base, registrar=rast.registrar)
registrar_no_rastreador(rast, conc, base, contratos)
v = rast.visao(Escopo("op.ana", frozenset({"ORG-DELTA"}), sessao="s1"))   # toda leitura passa pelo escopo
linha = next(l for l in conc.linhas if l.nota.cliente == "Delta Benefícios")
comp = v.resolver(linha.ref_componente("D_retro"))         # componente -> cálculo de origem e de destino
v.caminho(comp["para"], max_vidas=3)                        # linha -> passos, cláusulas, parâmetros, vidas, eventos
v.para_agente(v.caminho(comp["para"]))                      # allowlist, sem CNPJ, pessoas e eventos opacos
```

Uma referência de outra organização dá `RefDesconhecida`, igual a uma que não existe.

## API e portal (D3)

```bash
cd app/portal && npm ci && npm run build && cd ..   # opcional: gera portal/out, servido em /
uvicorn api.app:app                                 # http://127.0.0.1:8000 (MEDIPRECO_AMBIENTE=dev por padrão)
```

Sem o build, a API funciona sozinha (documentação em `/docs`). O estado do workspace fica em `dados/workspace/` (fora do git).

Usuários de demonstração (login só fora de produção): `rh.aurora`, `fin.aurora` e o mesmo para `bravo`, `cedro`, `delta`, `estrela`, `faro`; `op.ana` (operação, todas as empresas), `op.caio` (operação, só Aurora e Bravo), `aprov.bia` (aprovação).

Jornada do RH: entrar como `rh.aurora`, enviar uma planilha em Movimentações (colunas `pessoa_id;tipo_pessoa;titular_id;cnpj;tipo_evento;plano;data_informada`), ver o resumo e as rejeições, corrigir uma linha pela pendência e ver a prévia do mês mudar em Início. Em seguida, como `op.ana` e `aprov.bia`, propor e aprovar o fechamento e o retroativo no Studio.

| Rota | O que faz |
|---|---|
| `POST /api/orgs/{org}/lotes` | Upload (RH). Devolve "Recebi N linhas, X aceitas, Y rejeitadas" e as rejeições |
| `POST /api/pendencias/{id}/corrigir` | Corrige uma linha rejeitada pelo formulário |
| `GET /api/orgs/{org}/previa` | Apurado até hoje, prazo e o que pode mudar, por contrato |
| `GET /api/orgs/{org}/notas`, `/divergencias` | Notas emitidas, ajustes e divergências decompostas |
| `POST /api/contestacoes` | Contesta uma cobrança pela referência |
| `GET /api/ref/{ref}`, `/api/caminho/{ref}`, `/api/agente/ref/{ref}` | Memória de cálculo (humana, caminho, versão do agente) |
| `/api/studio/...` | Conciliação, fechamentos e ajustes (operação propõe, outra pessoa aprova) |

Toda escrita exige o cabeçalho `Idempotency-Key` (reservada antes da operação; pedido igual em andamento dá 409). Nenhum corpo aceita valor em dinheiro nem nome de quem propõe ou aprova.

## Revisão do D3 e agente operacional (D4)

| Rota | O que faz |
|---|---|
| `GET /api/studio/simulador/{contrato}` | Varre quantidades de vidas e compara faixa por volume com progressiva |
| `GET /api/studio/fechamentos/janela/{contrato}/{competencia}` | Quando a competência pode fechar e o que bloqueia |
| `POST /api/studio/lotes/{id}/liberar` | Libera um lote da quarentena (operação, com motivo) |
| `GET/POST /api/studio/faturas`, `POST .../simular-pagamento`, `GET /api/orgs/{org}/faturas` | Faturas do fechamento aprovado e pagamento simulado |
| `GET/POST /api/conversas`, `POST /api/conversas/{id}/mensagens` | Conversas do cliente com o agente |
| `POST /api/studio/conversas/{id}/responder` | A operação responde ou encerra |
| `GET /api/atividades`, `GET /api/trilha/{cadeia}` | Fila de trabalho e rastro do arquivo ao valor |
| `GET /api/studio/operacoes`, `POST .../solicitar`, `.../aprovar`, `.../rejeitar` | Operações preparadas pelo agente: a operação pede, outra pessoa aprova |
| `GET /api/studio/agente/metricas`, `/chamadas` | Uso do agente (ferramentas, tokens, custo, latência) |
| `POST /api/studio/agente/tick`, `GET /api/studio/agente/agendador` | Roda o relógio do agente à mão e mostra o estado do agendador |

Sem `ANTHROPIC_API_KEY` o LLM não é chamado e custo e tokens ficam em 0. Com a chave e `pip install -r requirements-llm.txt`, o modelo pequeno entra só quando as regras ficam abaixo de 0,6 de confiança e para reescrever o tom; o verificador (`billing/operacao/fatos.py`) recusa texto que mude número, unidade, rótulo, competência, empresa ou relação entre valores, e aí vale o template. O Studio mostra, mensagem a mensagem, se houve IA ou só código.

Quem chama o relógio do agente (`api/agendador.py`): uma tarefa dentro da API a cada `MEDIPRECO_AGENDADOR_SEGUNDOS` (padrão 60; 0 desliga) ou `python -m api.agendador --uma-vez` num cron. Cada efeito tem chave única em `workflow_execucao` e um arrendamento no SQLite deixa um processo por vez, então nenhum aviso sai duplicado.

Demonstração da Delta: `rh.delta` envia um arquivo de 600 entradas novas com datas antigas; o lote vai para quarentena e a prévia mostra o apurado e a projeção separados; o agente escreve em Conversas; o RH responde que mandou errado; `op.ana` pede a aprovação em Operações; `aprov.bia` aprova; a prévia é recalculada e "Ver o que aconteceu" mostra o rastro. Demonstração da Aurora: `rh.aurora` abre uma conversa perguntando por que a nota de outubro veio com 737 vidas se tem 718.

### Teste no navegador

`portal/e2e/roteiro.mjs` percorre os fluxos da Delta e da Aurora, o Studio, o simulador, o fechamento, o agendador e o celular (14 passos), conferindo texto na tela e tirando capturas. Roda no GitHub Actions a cada push (artefato `evidencias-ci`). Numa máquina com acesso:

```bash
cd app/portal && npm ci && npm run build && cd ..
MEDIPRECO_DADOS=$(mktemp -d) MEDIPRECO_AMBIENTE=dev uvicorn api.app:app --port 8000 &
cd portal/e2e && npm ci && npx playwright install chromium && node roteiro.mjs   # capturas em portal/e2e/screenshots/
```

## AgentCore (D6)

A publicação usa o portal e a API no Railway e o Runtime, Gateway, Identity e Bedrock na AWS. O passo a passo atual está no [guia híbrido](../infra/README.md).

| Arquivo | O que faz |
|---|---|
| `api/turno.py` | Turno sem estado (classificar, escolher ferramentas pela intenção, redigir com marcadores), importado pelo contêiner do Runtime sem levar o Billing Core |
| `api/ferramentas_http.py` | `POST /api/ferramentas/*` (4 leituras) e o OpenAPI do alvo do Gateway; só existem com `MEDIPRECO_CHAVE_FERRAMENTAS`; exigem chave e bilhete HMAC do turno |
| `api/executor_agente.py` | Modo `aws_agentcore`: manda o turno ao Runtime, confere a volta e cai para o local em falha (disjuntor) |
| `api/portao.py` | Portão com senha da demo publicada (`MEDIPRECO_PORTAO_SENHA`) |
| `agentcore/` | Contêiner do Runtime (`servidor.py`, `Dockerfile`), cliente MCP do Gateway, Gateway falso, teste de contrato e verificação pós-deploy (`integracao.py`) |
| `api.Dockerfile` | Imagem da API publicada (portal + FastAPI + SQLite) |

Deploy, custos e teardown: [`../infra/README.md`](../infra/README.md).
