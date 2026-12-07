// Cliente da API do D3. O token fica só na sessão do navegador; a identidade de quem propõe ou aprova
// é sempre a do token (o corpo das escritas nunca leva nome de pessoa).
export class ApiErro extends Error {
  constructor(public status: number, mensagem: string, public dados?: unknown) {
    super(mensagem);
  }
}

import type { Usuario } from "./tipos";
export type { Usuario } from "./tipos";

const BASE = process.env.NEXT_PUBLIC_API ?? "";

export function token(): string | null {
  if (typeof window === "undefined") return null;
  return sessionStorage.getItem("token");
}

export function sair() {
  sessionStorage.clear();
  window.location.href = "/";
}

type Opcoes = { method?: string; body?: unknown; form?: FormData };

export async function api<T>(caminho: string, op: Opcoes = {}): Promise<T> {
  const method = op.method ?? (op.body || op.form ? "POST" : "GET");
  const headers: Record<string, string> = {};
  const t = token();
  if (t) headers["Authorization"] = `Bearer ${t}`;
  if (method !== "GET") headers["Idempotency-Key"] = crypto.randomUUID();
  if (op.body !== undefined) headers["Content-Type"] = "application/json";
  const r = await fetch(BASE + caminho, {
    method,
    headers,
    body: op.form ?? (op.body !== undefined ? JSON.stringify(op.body) : undefined),
  });
  if (r.status === 401 && caminho !== "/api/sessao") {
    sair();
    throw new ApiErro(401, "sessão expirada");
  }
  const dados: unknown = await r.json().catch(() => null);
  if (!r.ok) throw new ApiErro(r.status, mensagemDeErro(dados, r.statusText), dados);
  return dados as T;
}

/** O FastAPI responde {detail: string | lista de erros de validação}; as rotas de negócio, {motivo, campo}. */
export function mensagemDeErro(dados: unknown, padrao: string): string {
  if (!dados || typeof dados !== "object") return padrao;
  const d = dados as { motivo?: unknown; detail?: unknown };
  const m = d.motivo ?? d.detail;
  if (typeof m === "string") return m;
  if (Array.isArray(m)) {
    return m.map((x) => (x && typeof x === "object" && "msg" in x ? String((x as { msg: unknown }).msg) : String(x))).join("; ");
  }
  return padrao;
}

export const textoDoErro = (e: unknown) => (e instanceof Error ? e.message : String(e));

export const refPath = (ref: string) => `/api/ref/${encodeURIComponent(ref)}`;
export const caminhoPath = (ref: string) => `/api/caminho/${encodeURIComponent(ref)}`;

export const PREFIXOS_REF =
  /^(calculo|linha|contrato|clausula|parametro|pessoa|evento|lote|nota|componente|ajuste|fechamento|processo|opaca):\S+$/;

export const brl = (v: string | number | null | undefined) =>
  v === null || v === undefined
    ? "—"
    : Number(v).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

export const dataHora = (s?: string | null) =>
  s ? new Date(s).toLocaleString("pt-BR", { timeZone: "UTC", dateStyle: "short", timeStyle: "short" }) : "—";

export const data = (s?: string | null) => (s ? new Date(s).toLocaleDateString("pt-BR", { timeZone: "UTC" }) : "—");

const conceitos: Record<string, string> = {
  comp: "Competência", competencia: "Competência", vidas_cobradas: "Vidas cobradas",
  vidas_pela_regra_hoje: "Vidas pela regra com os dados atuais", contagem_informada_cliente: "Contagem do RH",
  diferenca_vidas: "Diferença de vidas", saidas_antes_do_corte_informadas_depois: "Saídas anteriores comunicadas após o corte",
  saidas_no_dia_do_corte: "Saídas no dia do corte", saidas_depois_do_corte: "Saídas após o corte",
  vidas_confirmadas: "Vidas confirmadas", vidas_na_projecao: "Vidas na projeção", eventos_no_lote: "Movimentações no arquivo",
  fracao_retroativa: "Movimentações retroativas", janela_fechamento: "Abertura do fechamento", contagem_em: "Data da contagem",
  valor_pela_regra_hoje: "Valor com os dados da extração", diferenca_valor: "Diferença de valor", total_projecao: "Valor projetado",
  pendencias_bloqueantes: "Pendências que impedem o fechamento", corte: "Data do corte", clausula: "Cláusula do contrato",
  titulares_confirmados: "Titulares confirmados", vidas_dia_confirmadas: "Vidas-dia confirmadas",
  titulares_cobrados: "Titulares cobrados", titulares_no_corte: "Titulares no corte", vidas_no_corte: "Vidas no corte",
  valor_corte: "Mensalidade no corte", preco_unitario: "Preço por unidade", lote: "Arquivo",
  E_exec: "Erro de execução", D_metodo: "Diferença de método", D_janela: "Mudança entre corte e emissão",
  D_retro: "Informação posterior à emissão", faixa_atravessada: "Mudança de faixa", total_confirmado: "Valor confirmado",
  valor_cobrado: "Valor cobrado", na_emissao: "Saldo na emissão", na_extracao: "Saldo na extração", execucao: "Erro de execução",
  lote_suspeito: "Lotes em quarentena", contestacao: "Contestações abertas",
};
export const conceito = (nome: string) => conceitos[nome] ?? nome.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());

export function valorDoFato(valor: string, unidade: string) {
  if (unidade === "reais") return brl(valor);
  if (unidade === "data") return data(valor);
  if (unidade === "datahora") return dataHora(valor);
  if (unidade === "competencia") return valor.split("-").reverse().join("/");
  if (unidade === "percentual") return Number(valor).toLocaleString("pt-BR", { style: "percent" });
  if (["quantidade", "vidas", "eventos", "titulares", "vidas-dia"].includes(unidade)) {
    const n = Number(valor).toLocaleString("pt-BR");
    return unidade === "quantidade" ? n : n + " " + (Number(valor) === 1 ? { "vidas-dia": "vida-dia", titulares: "titular", vidas: "vida", eventos: "evento" }[unidade] : unidade);
  }
  return valor;
}
