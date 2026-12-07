# case-medipreco

[![CI](https://github.com/phfarath/case-medipreco/actions/workflows/ci.yml/badge.svg)](https://github.com/phfarath/case-medipreco/actions/workflows/ci.yml)

Case do processo seletivo da Medipreço: como cobrar os clientes de um benefício de medicamentos (por vidas ou por titular, seis contratos diferentes) de um jeito simples, escalável e auditável.

> A inteligência artificial não determina quanto o cliente paga. Ela reduz a complexidade operacional necessária para chegar a uma cobrança correta, explicável e verificável.

Demo publicada com FastAPI e Next.js no Railway e infraestrutura agêntica na AWS. O portão exige a senha da demonstração. [Aplicação](https://case-medipreco-production.up.railway.app) · [Deploy, persistência e teardown](infra/README.md)

## Por onde começar

| Quero... | Abra |
|---|---|
| A proposta, para os quatro públicos (financeiro, RH do cliente, comercial, CS) | [`docs/apresentacao.md`](docs/apresentacao.md) |
| O roteiro da demonstração | [`docs/roteiro-demo.md`](docs/roteiro-demo.md) |
| Rodar o projeto | a seção abaixo |
| As decisões e o que deixamos de fora | [`docs/decisoes-e-tradeoffs.md`](docs/decisoes-e-tradeoffs.md) |
| Limitações do MVP e o caminho até produção | [`docs/limitacoes-e-roadmap.md`](docs/limitacoes-e-roadmap.md) |
| Como a IA foi usada no processo, e onde ela está (e não está) na solução | [`docs/processo-com-ia.md`](docs/processo-com-ia.md) |
| Revisão de segurança e segredos | [`docs/seguranca.md`](docs/seguranca.md) |
| D6: o agente no Amazon Bedrock AgentCore e o deploy híbrido Railway/AWS (passo a passo, custos, teardown) | [`infra/README.md`](infra/README.md) e [`docs/proposta-d6-agentcore.md`](docs/proposta-d6-agentcore.md) |
| O diário completo, com os prompts na íntegra | [`documentacao-processo.md`](documentacao-processo.md) |

## Rodar

Precisa de Python 3.12+ e Node 22. Nenhuma chave de API é necessária.

```bash
cd app
pip install -r requirements.txt
python -m pytest -q                         # suíte financeira, API e contrato do agente
(cd portal && npm ci && npm run build)       # portal estático em portal/out
uvicorn api.app:app                          # http://127.0.0.1:8000
```

Abra http://127.0.0.1:8000 e escolha um usuário de demonstração (`rh.delta`, `rh.aurora`, `op.ana`, `aprov.bia`...). O estado fica em `app/dados/workspace/`; apague a pasta para começar do zero.

Outros comandos, de dentro de `app/`:

```bash
python rodar_d1.py && python rodar_d2.py    # refaz as saídas do motor e da conciliação (o D2 sai com erro se divergir dos scripts)
python -m bench.rodar_bench                 # benchmark de intenção: regras e Naive Bayes (LLM e Jev não medidos)
python -m api.agendador --uma-vez           # roda o relógio do agente uma vez (para cron)
```

| Variável | Para quê | Padrão |
|---|---|---|
| `MEDIPRECO_DADOS` | pasta do estado da API | `app/dados/workspace` |
| `MEDIPRECO_AGENDADOR_SEGUNDOS` | intervalo do relógio do agente dentro da API (0 desliga) | 60 |
| `MEDIPRECO_AMBIENTE` | `dev`, `teste` ou `producao` (em produção os segredos são obrigatórios e o login de demonstração não existe) | `dev` |
| `MEDIPRECO_RELOGIO` | "hoje" do negócio, em ISO | 13/11/2026 (data da extração do kit) |
| `ANTHROPIC_API_KEY` | liga o LLM real (opcional, ver abaixo) | sem chave: regras e templates |
| `MEDIPRECO_MODO_AGENTE` | `local` ou `aws_agentcore` (turno no AgentCore Runtime, com volta automática para o local; ver [`infra/README.md`](infra/README.md)) | `local` |

LLM real, para avaliar a qualidade das respostas: `pip install -r requirements-llm.txt` e `export ANTHROPIC_API_KEY=...`. Sem a chave, as jornadas da Delta e da Aurora funcionam igual, com intenção por regras e texto por template. Com a chave, o modelo só entra quando as regras não têm confiança e para reescrever o tom; o verificador recusa qualquer texto que mude número ou sentido, e aí vale o template.

## CI

O workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) roda em push, pull request e manualmente. Instala as dependências, roda os testes, confere as saídas financeiras do D1 e do D2 contra as versionadas, roda o benchmark, faz o build do portal, sobe a API numa pasta temporária limpa, instala o Chromium e percorre o roteiro E2E (14 passos, cada um conferindo texto na tela, com capturas). Capturas, logs e resultados ficam no artefato `evidencias-ci` de cada execução, inclusive quando algo falha. Não usa segredo nem dado de produção. Dois jobs do D6 rodam junto, também sem credencial da AWS: `contrato-agentcore` constrói as imagens do Runtime e da API e testa a cadeia com um Gateway falso; `infra-lint` passa `cfn-lint` e `shellcheck` na infra.

## Estrutura

| Caminho | Conteúdo |
|---|---|
| `app/` | O código: base bitemporal, contratos versionados, motor, memória de cálculo, conciliação, fechamentos e ajustes; API FastAPI; portal Next.js; agente operacional; benchmark. Detalhes em [`app/README.md`](app/README.md) |
| `infra/` | D6: CloudFormation (AgentCore, Lightsail, orçamento) e scripts de deploy e teardown |
| `docs/` | Proposta, roteiro da demo, decisões, limitações e roadmap, processo com IA, segurança |
| `analise.md`, `refinamento-v2.md` | A análise antes de codar: leitura dos contratos e da base, divergências, decisões DA-1 a DA-17 |
| `documentacao-processo.md` | Diário do processo: prompts do PH na íntegra, passos, fatos, hipóteses e decisões |
| `scripts/`, `saidas/` | Scripts de investigação e os resultados gerados |
| `input/` | Kit do case (dados fictícios) |

Commits atômicos no padrão [Conventional Commits](https://www.conventionalcommits.org/pt-br/v1.0.0/).
