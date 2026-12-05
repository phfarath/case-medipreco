# Billing Medipreço: D1 e D2 (base, motor, memória de cálculo, conciliação, fechamentos e ajustes)

Protótipo dos dias 1 e 2 do plano do `refinamento-v2.md` (seção 10). Python 3.12+, Pydantic 2, pytest. Sem rede, sem IA.

```bash
cd app
python3 -m pytest -q        # 710 testes, cerca de 50 s
python3 rodar_d1.py         # gera ../saidas/d1_motor.txt
python3 rodar_d2.py         # gera ../saidas/d2_*.txt e confere com os scripts 06 e 07 (sai com erro se divergir)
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
| `billing/ajustes/` | D2: ajustes com aprovação humana e idempotência; Bravo em duas parcelas, sem dupla devolução |
| `contratos/` | Os 6 contratos em YAML; cada parâmetro cita a cláusula e diz se é `confirmado` ou `hipotese`. `clausulas/` tem o texto literal extraído dos PDFs |
| `dados/anulacoes.yaml` | Seed da anulação da carga Delta de 07/10 (conhecida em 09/10 16:05) |
| `tests/` | D1: cláusulas (9.1), propriedades (9.2), regressão 27/28, valores de ouro, diferencial contra `scripts/regras_v2.py`. D2: memória, conciliação contra o script 06, fechamento, ajustes |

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
rast = Rastreador(contratos, base, notas, carregar_clausulas())
conc = conciliar(notas, contratos, base, registrar=rast.registrar)
registrar_no_rastreador(rast, conc, base, contratos)
linha = conc.linhas[0]
comp = rast.resolver(linha.ref_componente("D_retro"))      # componente -> cálculo de origem e de destino
rast.caminho(comp["para"], max_vidas=3)                     # linha -> passos, cláusulas, parâmetros, vidas, eventos
rast.para_agente(rast.caminho(comp["para"]))                # mesma árvore com pessoas e eventos opacos
```
