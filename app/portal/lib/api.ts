// Cliente da API do D3. O token fica só na sessão do navegador; a identidade de quem propõe ou aprova
// é sempre a do token (o corpo das escritas nunca leva nome de pessoa).
export class ApiErro extends Error {
  constructor(public status: number, mensagem: string, public dados?: unknown) {
    super(mensagem);
  }
}

export type Usuario = {
  usuario_id: string;
  nome: string;
  org_id: string;
  papeis: string[];
  interno: boolean;
  orgs: { org_id: string; nome: string; contratos: string[] }[];
  hoje?: string;
};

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

export async function api<T = any>(caminho: string, op: Opcoes = {}): Promise<T> {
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
  const dados = await r.json().catch(() => null);
  if (!r.ok) {
    const msg = (dados && (dados.motivo || dados.detail)) || r.statusText;
    throw new ApiErro(r.status, typeof msg === "string" ? msg : JSON.stringify(msg), dados);
  }
  return dados as T;
}

export const refPath = (ref: string) => `/api/ref/${encodeURIComponent(ref)}`;
export const caminhoPath = (ref: string) => `/api/caminho/${encodeURIComponent(ref)}`;

export const PREFIXOS_REF =
  /^(calculo|linha|contrato|clausula|parametro|pessoa|evento|lote|nota|componente|ajuste|fechamento|processo|opaca):\S+$/;

export const brl = (v: string | number | null | undefined) =>
  v === null || v === undefined
    ? "—"
    : Number(v).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

export const data = (s?: string | null) => (s ? new Date(s).toLocaleDateString("pt-BR", { timeZone: "UTC" }) : "—");
