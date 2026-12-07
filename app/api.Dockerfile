# Imagem da API (FastAPI + portal estático) para a demo publicada do D6 (Lightsail, linux/amd64).
# Construir na RAIZ do repositório (a base do case fica em input/):
#   docker buildx build --platform linux/amd64 -f app/api.Dockerfile -t medipreco-api .
# O arquivo app/api.Dockerfile.dockerignore limita o que entra no contexto.

# ---- portal (Next.js, export estático em portal/out)
FROM node:22-slim AS portal
WORKDIR /portal
COPY app/portal/package.json app/portal/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY app/portal/ ./
RUN npm run build

# ---- API
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    MEDIPRECO_DADOS=/tmp/medipreco
WORKDIR /srv/app
COPY app/requirements.txt app/requirements-agentcore.txt ./
# boto3 vem do requirements-agentcore (o modo aws_agentcore chama InvokeAgentRuntime)
RUN pip install --no-cache-dir -r requirements.txt -r requirements-agentcore.txt
COPY input/ /srv/input/
COPY app/billing/ billing/
COPY app/api/ api/
COPY app/contratos/ contratos/
COPY app/dados/anulacoes.yaml dados/anulacoes.yaml
COPY --from=portal /portal/out portal/out

RUN chmod -R a+rX /srv && useradd --uid 10001 --no-create-home api && mkdir -p /tmp/medipreco && chown api /tmp/medipreco
USER api
EXPOSE 8000
CMD ["uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
