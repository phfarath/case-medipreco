# Rodar e testar o case localmente

O FastAPI serve a API e o portal Next.js na mesma porta. O kit fictício em `input/` já contém a base de referência. Para uma avaliação interna, basta uma cópia do repositório e uma pasta local para o estado da demo. O agente funciona com as regras, as ferramentas e os templates do projeto, sem credenciais de nuvem.

## 1. Preparar a máquina

Use uma conta com acesso ao repositório privado. Você vai precisar de Git, curl, Python 3.12 com `venv` e Node.js 22 com npm, as versões principais do CI. Os comandos usam Bash em Linux, macOS ou WSL. A instalação inicial baixa dependências do Python e do Node. O teste de navegador também baixa o Chromium.

```bash
git clone --branch feat/d6-agentcore https://github.com/phfarath/case-medipreco.git
cd case-medipreco
git rev-parse --short HEAD
python3.12 --version
node --version
npm --version

python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r app/requirements.txt
unset NEXT_PUBLIC_API
(cd app/portal && npm ci && npm run build)
```

Se já tiver um checkout, use a branch `feat/d6-agentcore` e comece pela criação da `.venv`. O build gera `app/portal/out/index.html`. A API serve essa exportação diretamente. Os blocos seguintes começam **na raiz do repositório**. Em cada novo terminal usado para Python, ative `.venv`.

## 2. Subir a demo e conferir uma cobrança

No primeiro terminal, inicie uma sessão local com os dados e o relógio da demonstração. O comando imprime a pasta de estado para que você possa retomar a sessão depois.

```bash
source .venv/bin/activate
unset ANTHROPIC_API_KEY MEDIPRECO_LLM_PROVEDOR MEDIPRECO_PORTAO_SENHA MEDIPRECO_RELOGIO
export MEDIPRECO_AMBIENTE=dev MEDIPRECO_MODO_AGENTE=local
export MEDIPRECO_DADOS="$(mktemp -d)"
echo "$MEDIPRECO_DADOS"
(cd app && python -m uvicorn api.app:app --host 127.0.0.1 --port 8000)
```

Deixe o servidor aberto. Em outro terminal, confira a API e o portal.

```bash
curl -fsS http://127.0.0.1:8000/api/saude
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/
```

O primeiro comando deve devolver `{"ok":true}`. O segundo deve imprimir `200`. Abra o [portal local](http://127.0.0.1:8000/), clique em **Entrar** e, pelo menu de perfil no canto superior direito, troque de RH Delta para **RH Bravo Tecnologia**. Abra **Assistente → Nova** e pergunte “Por que a NF-01187 cobrou 499 titulares?”. A resposta esperada identifica setembro de 2026, 499 titulares cobrados, 332 no corte e R$ 2.505,00 de erro de execução. Para conferir a origem, entre como **Ana**, escolha **Bravo Tecnologia** no Studio e abra **Financeiro → Conciliação → NF-01187**. As rotas também estão na [documentação local da API](http://127.0.0.1:8000/docs).

Para encerrar, use `Ctrl+C` no terminal do servidor. Para retomar, aponte `MEDIPRECO_DADOS` para a pasta impressa e repita só o comando do Uvicorn. Ela contém `workspace.sqlite` e `fechamentos.sqlite`. Para começar outra sessão, gere uma nova pasta com `mktemp -d`. O [roteiro de demonstração](roteiro-demo.md) detalha o upload da Delta e as aprovações por Ana e Bia.

## 3. Verificar os testes e os valores financeiros

A suíte Python pode rodar com o servidor desligado. Em um terminal local sem credenciais de LLM, execute:

```bash
source .venv/bin/activate
unset ANTHROPIC_API_KEY MEDIPRECO_LLM_PROVEDOR MEDIPRECO_PORTAO_SENHA MEDIPRECO_RELOGIO
export MEDIPRECO_MODO_AGENTE=local
(cd app && python -m pytest -q)
(cd app && python rodar_d1.py && python rodar_d2.py)
git diff --exit-code HEAD -- saidas/
```

Na revisão dos painéis por perfil, a referência é **936 testes aprovados**. O D1 e o D2 regeneram as saídas financeiras versionadas. O D2 termina com “Conferência: OK” e, em um checkout limpo, o último comando termina com código zero e sem diferenças.

Para investigar apenas o agente, rode `(cd app && python -m pytest -q tests/test_agente.py tests/test_d6_agentcore.py tests/test_llm_bedrock.py)`. Esse recorte cobre conversas locais, a cadeia API → Runtime → Gateway simulado → ferramentas e a resposta simulada do Bedrock. Para reproduzir também o contrato com imagens Docker, siga o job `contrato-agentcore` do [workflow de CI](../.github/workflows/ci.yml).

O benchmark de intenção é opcional. Na raiz, `(cd app && python -m bench.rodar_bench)` regenera `app/bench/resultado.md` e `resultado.json` com métricas do conjunto sintético. [Como interpretar o benchmark](../app/bench/README.md)

## 4. Reproduzir os fluxos no Chromium

O roteiro automatizado envia um arquivo, registra conversas e aprova uma operação. Use uma base nova a cada execução. A porta 8010 permite manter a demo manual na 8000.

**Terminal A**, na raiz, com o build do passo 1 pronto:

```bash
source .venv/bin/activate
unset ANTHROPIC_API_KEY MEDIPRECO_LLM_PROVEDOR MEDIPRECO_PORTAO_SENHA MEDIPRECO_RELOGIO
export MEDIPRECO_AMBIENTE=dev MEDIPRECO_MODO_AGENTE=local
export MEDIPRECO_DADOS="$(mktemp -d)" MEDIPRECO_AGENDADOR_SEGUNDOS=5
(cd app && python -m uvicorn api.app:app --host 127.0.0.1 --port 8010)
```

**Terminal B**, na raiz, depois que o servidor indicar que está pronto:

```bash
curl -fsS http://127.0.0.1:8010/api/saude
cd app/portal/e2e
npm ci
npx playwright install chromium
BASE=http://127.0.0.1:8010 node roteiro.mjs
```

Em Linux, se o Playwright indicar bibliotecas de sistema ausentes, use `npx playwright install --with-deps chromium` conforme o CI. Ao final, confira `app/portal/e2e/screenshots/resultado.json` com `"ok": true`, 16 passos e nenhuma entrada em `erros_console`. A execução gera 21 capturas e o arquivo `console.log`. O roteiro cobre a quarentena e a dupla aprovação da Delta, a explicação da Aurora, o simulador, o agendador, a memória da Bravo em tela de celular, a contestação pelo Financeiro e a carteira parcial da operação. Use `Ctrl+C` no terminal A quando terminar.

## Se o resultado for diferente

| Sintoma | O que conferir |
|---|---|
| A saúde responde, mas o portal não abre | Verifique se existe `app/portal/out/index.html`. Conclua o build e reinicie a API. |
| A API pede senha ou o portal tenta acessar outro endereço | Use as variáveis locais do passo 2. Se havia `NEXT_PUBLIC_API` no ambiente, remova a variável e refaça o build do portal. |
| O E2E encontra um lote já processado ou falha ao aguardar o relógio | Reinicie o servidor do terminal A com outra pasta temporária e intervalo de 5 segundos. Confira se `BASE` aponta para esse servidor. |
| A porta está ocupada | Escolha outra porta em `--port` e use o mesmo endereço no navegador, no `curl` e em `BASE`. |
