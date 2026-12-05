# Benchmark de intenção (D4)

`python3 -m bench.rodar_bench` (da pasta `app/`) roda os métodos sobre `dados_intencao.py` e escreve
`resultado.md` e `resultado.json`.

- **Regras** (`billing/operacao/classificador.py`): o que o agente usa primeiro.
- **Naive Bayes** em Python puro: o concorrente barato "aprendido", treinado só no conjunto de desenvolvimento.
- **LLM (Haiku 5.5)**: roda só com `ANTHROPIC_API_KEY`. Sem a chave, a tabela diz "não medido".
- **Jev**: adaptador sem acesso (lista de espera). A tabela diz "não medido" e a regra de adoção do
  refinamento v2 (8.3) decide.

O conjunto é sintético e tem o mesmo autor das regras. Leia a metade **reserva**: são frases escritas depois das
regras, sem as palavras-chave delas. Leitura dos resultados no diário (Etapa D3.1/D4).
