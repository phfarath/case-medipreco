# Contêiner do turno do agente no Amazon Bedrock AgentCore Runtime (D6).
# O Runtime roda ARM64 por padrão: construir com
#   docker buildx build --platform linux/arm64 -f agentcore/Dockerfile -t medipreco-turno .   (dentro de app/)
# Contrato do Runtime: escutar 0.0.0.0:8080, GET /ping e POST /invocations.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MEDIPRECO_AMBIENTE=producao
WORKDIR /srv

COPY requirements-agentcore.txt .
RUN pip install --no-cache-dir -r requirements-agentcore.txt

# Só o que o turno usa: vocabulário de fatos, classificador e cliente de LLM. Sem base, sem contratos, sem banco.
COPY billing/__init__.py billing/__init__.py
COPY billing/operacao/__init__.py billing/operacao/classificador.py billing/operacao/fatos.py billing/operacao/llm.py billing/operacao/
COPY api/__init__.py api/turno.py api/
COPY agentcore/__init__.py agentcore/servidor.py agentcore/gateway.py agentcore/

RUN chmod -R a+rX /srv && useradd --uid 10001 --no-create-home turno
USER turno
EXPOSE 8080
CMD ["uvicorn", "agentcore.servidor:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
