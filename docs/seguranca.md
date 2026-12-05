# Revisão de segurança e de segredos

Revisão feita em 05/12/2026 sobre o `main` do repositório. Cada item diz o que foi verificado, como, e o resultado. O que ficou pendente está no fim.

## 1. Segredos no repositório

**Como.** Busca nos arquivos versionados (fora `input/`) e no histórico inteiro do git por padrões de chave e senha: `sk-ant`, `ghp_`, `AKIA...`, `xoxb-`/`xoxp-`, `BEGIN ... PRIVATE`, `api_key=`, `secret=`, `password`, `senha=`, tokens longos entre aspas.

**Resultado.** Nenhum segredo encontrado, nem no histórico. A única ocorrência é `billing/operacao/llm.py`, que lê `ANTHROPIC_API_KEY` do ambiente. `.gitignore` exclui o estado da API (`app/dados/workspace/`), `node_modules`, builds e as capturas locais do roteiro.

## 2. Segredos da aplicação

`billing/config.py` lê três segredos do ambiente: `MEDIPRECO_SAL_OPACO` (HMAC das referências opacas), `MEDIPRECO_SEGREDO_TOKENS` (assinatura dos tokens) e `MEDIPRECO_SEGREDO_SELO` (selo dos resultados do Billing Core).

| Ambiente | Comportamento |
|---|---|
| `teste` | valores fixos e conhecidos, só para a suíte e para `rodar_d2.py` gerar o mesmo relatório a cada execução |
| `dev` (padrão) | sem variável, cada processo sorteia o seu; tokens e referências não sobrevivem a um restart |
| `producao` | ausente ou com menos de 32 bytes é erro na subida, não um padrão silencioso |

Em produção a rota de login de demonstração (`/api/sessao`) e a lista de usuários de demonstração não existem.

## 3. CI (GitHub Actions)

- `permissions: contents: read`; nenhum `secrets.*` usado; gatilhos `push`, `pull_request` e `workflow_dispatch` (sem `pull_request_target`, que daria segredos a código de fork).
- A API do CI roda em `dev`, numa pasta temporária limpa, só em `127.0.0.1`; dados só do kit fictício; nenhuma chave de LLM.
- O artefato `evidencias-ci` guarda capturas, logs, `resultado.json` e saídas de teste por 30 dias. O CSV de demonstração é removido antes do upload. O log do uvicorn registra caminhos e códigos de resposta, não cabeçalhos (o token não aparece).
- As ações usam tag de versão principal (`@v4`, `@v5`), não o hash do commit. Recomendação para produção: fixar por hash.

## 4. Dependências

| Conjunto | Ferramenta | Resultado |
|---|---|---|
| Python (`app/requirements.txt`, versões fixas) | `pip-audit` | nenhuma vulnerabilidade conhecida |
| Portal (`app/portal`, dependências de produção) | `npm audit --omit=dev` | 3 alertas antes; `sharp` atualizado no lockfile (0.34.5 para 0.35.6, dentro da faixa aceita pelo Next); restam 2 |
| Roteiro E2E (`app/portal/e2e`) | `npm audit` | nenhuma |

Os 2 alertas que restam são do PostCSS embutido no Next 15 (XSS ao gerar CSS e leitura de arquivo `.map` por `sourceMappingURL`). O PostCSS só roda no build, sobre o nosso próprio CSS; o portal é exportado como site estático e o PostCSS não vai para o navegador. A correção exige o Next 16 (troca de versão principal), que fica para a fase de produção.

## 5. Dados pessoais (LGPD)

- Os dados do kit são fictícios (`input/LEIA-ME.md`) e o repositório é privado. Mesmo assim tratamos `pessoa_id` como dado pessoal: ids pseudonimizados continuam sendo dado pessoal.
- O agente nunca recebe id de pessoa ou evento, só referência opaca (HMAC por escopo) que o servidor resolve; a saída para o agente passa por lista de campos permitidos.
- Colunas a mais numa planilha (nome, CPF, o que vier) são descartadas na leitura e a resposta diz quais foram.
- Mensagem com indício de dado de saúde não vai para modelo externo e vai para uma pessoa.
- Para o texto que for a um LLM (só com chave), vão fatos agregados, sem id de pessoa (teste `test_aurora_718_contra_737...`).

## 6. Controles da aplicação (com teste)

- **Isolamento por empresa:** toda leitura passa pelo escopo; objeto de outra empresa responde 404, igual a inexistente.
- **Identidade:** quem propõe e quem aprova vêm do token, nunca do corpo; a mesma pessoa não pode propor e aprovar.
- **Dinheiro:** nenhum corpo de requisição aceita valor; valores só saem do Billing Core, selados por HMAC antes de virar ajuste.
- **Imutabilidade:** triggers no banco impedem alterar fechamento aprovado, inserir depois da aprovação e apagar o registro de aprovação.
- **Idempotência:** toda escrita exige `Idempotency-Key`; mesma chave com outro corpo dá 409; o agendador grava uma chave única por efeito.
- **Agente:** só lê por ferramentas tipadas; prepara propostas que a operação pede e outra pessoa aprova; texto com números só por marcador, conferido pelo verificador; tentativa de injeção nas mensagens é marcada e vai para uma pessoa.
- **Portal:** sem `dangerouslySetInnerHTML` nem `eval`; mesma origem que a API (sem CORS aberto).

## 7. Pendências (para antes de produção)

1. Login pelo provedor de identidade; revogação de sessão no servidor (hoje o token vale 8 horas mesmo depois de sair).
2. Limite de requisições e bloqueio por tentativas.
3. Limite de tamanho de upload antes de ler o arquivo (hoje os 5 MB são conferidos depois de ler na memória).
4. Isolamento por empresa também no banco (Postgres com política por linha).
5. Segredos num cofre, com rotação.
6. Next 16 para eliminar os alertas do PostCSS; ações do CI fixadas por hash.
7. Política de retenção e exclusão de dados e contrato com qualquer provedor de modelo.
