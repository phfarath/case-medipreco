"""Contêiner do Amazon Bedrock AgentCore Runtime (D6): o turno do agente fora da FastAPI.

Roda `api.turno.executar_turno` atrás do contrato do Runtime (porta 8080, GET /ping, POST /invocations) e chama as
ferramentas de leitura pelo AgentCore Gateway (MCP). Não importa o Billing Core nem o banco: não tem acesso a dado
nenhum além do que as ferramentas agregadas devolvem para o bilhete do turno.
"""
