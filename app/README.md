# Billing Medipreço: D1 (base, contratos e motor)

Protótipo do dia 1 do plano do `refinamento-v2.md` (seção 10). Python 3.12+, Pydantic 2, pytest. Sem rede, sem IA.

```bash
cd app
python3 -m pytest -q        # 632 testes, cerca de 7 s
python3 rodar_d1.py         # gera ../saidas/d1_motor.txt
```

## O que tem aqui

| Pasta | Conteúdo |
|---|---|
| `billing/base/` | Eventos tipados, `lote_id` derivado, anulação explícita com dupla aprovação (e reversão), vigências bitemporais, detector de lote suspeito |
| `billing/core/` | Contrato como configuração versionada com status por parâmetro, motor determinístico, compensação Bravo 4.4, modelo do processo atual, regras de dinheiro |
| `contratos/` | Os 6 contratos em YAML; cada parâmetro cita a cláusula e diz se é `confirmado` ou `hipotese` |
| `dados/anulacoes.yaml` | Seed da anulação da carga Delta de 07/10 (conhecida em 09/10 16:05) |
| `tests/` | Cláusulas (9.1), propriedades (9.2), regressão 27/28 e valores de ouro, diferencial contra `scripts/regras_v2.py` |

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
