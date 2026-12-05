# case-medipreco

Case do processo seletivo da Medipreço (vaga AI Builder): fechamento mensal de faturamento de um benefício de medicamentos cobrado por vidas ou titulares, com 6 contratos diferentes.

> A inteligência artificial não determina quanto o cliente paga. Ela reduz a complexidade operacional necessária para chegar a uma cobrança correta, explicável e verificável.

## Estrutura

| Caminho | Conteúdo |
|---|---|
| `analise.md` | Análise v1: leitura dos contratos e da base, divergências, perguntas para a Medipreço, arquitetura |
| `refinamento-v2.md` | Revisão v2: temporalidade, anulação da Delta, Bravo, conciliação bruta e líquida, decisões DA-1 a DA-17, plano de 5 dias |
| `documentacao-processo.md` | Diário do processo: prompts do PH na íntegra, passos, fatos, hipóteses e decisões |
| `app/` | D1: base bitemporal, contratos versionados e motor determinístico. D2: memória de cálculo rastreável, conciliação, fechamentos e ajustes. D3: API FastAPI e portal Next.js (workspace do cliente e Studio). D4: agente operacional (workflows por evento e prazo, conversas iniciadas pelo agente, operações com quatro olhos, rastro) e benchmark do Jev. 845 testes (ver `app/README.md`) |
| `scripts/` | Scripts de análise das etapas v1 e v2 |
| `saidas/` | Resultados gerados pelos scripts e pelo motor |
| `input/` | Kit do case: enunciado, 6 contratos em PDF, base SQLite e CSVs |

## Rodar

```bash
pip install pydantic pyyaml pytest fastapi uvicorn python-multipart httpx
cd app && python3 -m pytest -q && python3 rodar_d1.py && python3 rodar_d2.py
python3 -m bench.rodar_bench    # benchmark de intenção (D4)
uvicorn api.app:app --reload     # API e portal em http://127.0.0.1:8000 (build do portal: ver app/README.md)
```

## Commits

Commits atômicos no padrão [Conventional Commits](https://www.conventionalcommits.org/pt-br/v1.0.0/): `tipo(escopo): descrição`.
