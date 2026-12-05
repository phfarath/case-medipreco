"use client";
// Peças comuns do portal (revisão do D3, pontos 8 e 10): carregamento e erro explícitos, modal no lugar de
// window.prompt e um selo único para dizer de que natureza é cada valor (apurado, projeção, fechado).
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { textoDoErro } from "@/lib/api";

// ------------------------------------------------------------------ carregar dados com estado
export type Carga<T> = { dados: T | null; erro: string | null; carregando: boolean; recarregar: () => void };

/** Busca ao montar e sempre que `deps` mudar; guarda o erro em vez de engolir. */
export function useCarga<T>(buscar: () => Promise<T>, deps: unknown[]): Carga<T> {
  const [dados, setDados] = useState<T | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [carregando, setCarregando] = useState(true);
  const [n, setN] = useState(0);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const f = useCallback(buscar, deps);
  useEffect(() => {
    let vivo = true;
    setCarregando(true);
    setErro(null);
    f().then((d) => { if (vivo) setDados(d); })
      .catch((e) => { if (vivo) setErro(textoDoErro(e)); })
      .finally(() => { if (vivo) setCarregando(false); });
    return () => { vivo = false; };
  }, [f, n]);
  return { dados, erro, carregando, recarregar: () => setN((x) => x + 1) };
}

/** Mostra carregando / erro / conteúdo. O conteúdo só roda com dados presentes. */
export function Estado<T>({ c, children, vazio }: { c: Carga<T>; children: (d: T) => ReactNode; vazio?: (d: T) => boolean }) {
  if (c.erro) return <Erro texto={c.erro} tentar={c.recarregar} />;
  if (c.dados === null) return <p className="mudo" role="status">Carregando…</p>;
  if (vazio?.(c.dados)) return null;
  return <>{children(c.dados)}</>;
}

export function Erro({ texto, tentar }: { texto: string; tentar?: () => void }) {
  return (
    <div className="aviso-erro" role="alert">
      <span>{texto}</span>
      {tentar && <button onClick={tentar}>Tentar de novo</button>}
    </div>
  );
}

// ------------------------------------------------------------------ ação com loading e erro
/** Executa uma escrita: desabilita o botão enquanto roda e devolve o erro para a tela. */
export function useAcao() {
  const [rodando, setRodando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const rodar = useCallback(async <T,>(f: () => Promise<T>): Promise<T | undefined> => {
    setRodando(true);
    setErro(null);
    try {
      return await f();
    } catch (e) {
      setErro(textoDoErro(e));
      return undefined;
    } finally {
      setRodando(false);
    }
  }, []);
  return { rodando, erro, rodar, limpar: () => setErro(null) };
}

export function Botao({ onClick, children, primario, perigo, rodando, desabilitado, titulo }: {
  onClick: () => void; children: ReactNode; primario?: boolean; perigo?: boolean; rodando?: boolean;
  desabilitado?: boolean; titulo?: string;
}) {
  const cls = [primario ? "primario" : "", perigo ? "perigo" : ""].filter(Boolean).join(" ");
  return (
    <button className={cls} onClick={onClick} disabled={rodando || desabilitado} aria-busy={rodando} title={titulo}>
      {rodando ? "Aguarde…" : children}
    </button>
  );
}

// ------------------------------------------------------------------ modal
/** Diálogo nativo (<dialog>): foco preso, Esc fecha, fundo escurecido. Substitui window.prompt. */
export function Modal({ aberto, titulo, aoFechar, children }: {
  aberto: boolean; titulo: string; aoFechar: () => void; children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (aberto && !d.open) d.showModal();
    if (!aberto && d.open) d.close();
  }, [aberto]);
  return (
    <dialog ref={ref} className="modal" onClose={aoFechar} aria-labelledby="modal-titulo">
      {aberto && (
        <>
          <div className="topo">
            <h2 id="modal-titulo">{titulo}</h2>
            <button className="link" onClick={aoFechar} aria-label="Fechar">✕</button>
          </div>
          {children}
        </>
      )}
    </dialog>
  );
}

/** Modal com um campo de texto obrigatório e confirmação. A validação (mínimo de caracteres) espelha a da API. */
export function ModalTexto({ aberto, titulo, rotulo, ajuda, confirmar, minimo = 3, multilinha = true, aoFechar, enviar }: {
  aberto: boolean; titulo: string; rotulo: string; ajuda?: ReactNode; confirmar: string; minimo?: number;
  multilinha?: boolean; aoFechar: () => void; enviar: (texto: string) => Promise<unknown>;
}) {
  const [texto, setTexto] = useState("");
  const a = useAcao();
  useEffect(() => { if (aberto) { setTexto(""); a.limpar(); } }, [aberto]); // eslint-disable-line react-hooks/exhaustive-deps
  const curto = texto.trim().length < minimo;
  async function ok() {
    const r = await a.rodar(() => enviar(texto.trim()));
    if (r !== undefined) aoFechar();
  }
  return (
    <Modal aberto={aberto} titulo={titulo} aoFechar={aoFechar}>
      <label className="campo">
        {rotulo}
        {multilinha
          ? <textarea value={texto} onChange={(e) => setTexto(e.target.value)} rows={4} autoFocus />
          : <input value={texto} onChange={(e) => setTexto(e.target.value)} autoFocus />}
      </label>
      {ajuda && <p className="mudo">{ajuda}</p>}
      {a.erro && <Erro texto={a.erro} />}
      <div className="linha-acoes direita">
        <button onClick={aoFechar} disabled={a.rodando}>Cancelar</button>
        <Botao primario onClick={ok} rodando={a.rodando} desabilitado={curto}>{confirmar}</Botao>
      </div>
    </Modal>
  );
}

// ------------------------------------------------------------------ natureza do valor
export type Natureza = "apurado" | "projecao" | "fechado" | "simulado" | "hipotese";

const NATUREZA: Record<Natureza, { rotulo: string; dica: string }> = {
  apurado: { rotulo: "Apurado", dica: "Calculado com o que já foi confirmado até agora. Ainda pode mudar até o corte." },
  projecao: { rotulo: "Projeção", dica: "Inclui lotes em quarentena, ainda não validados. Não entra em fechamento." },
  fechado: { rotulo: "Fechado", dica: "Congelado e aprovado por duas pessoas. Não muda; correção vira ajuste." },
  simulado: { rotulo: "Simulado", dica: "Gerado por adaptador simulado (nota, pagamento). Não é dado real." },
  hipotese: { rotulo: "Hipótese", dica: "Regra que o contrato não define com clareza; a Medipreço ainda vai confirmar." },
};

export function Selo({ n, texto }: { n: Natureza; texto?: string }) {
  return <span className={`selo nat-${n}`} title={NATUREZA[n].dica}>{texto ?? NATUREZA[n].rotulo}</span>;
}

export function LegendaNaturezas({ so }: { so?: Natureza[] }) {
  const ns = so ?? (["apurado", "projecao", "fechado"] as Natureza[]);
  return (
    <ul className="legenda">
      {ns.map((n) => <li key={n}><Selo n={n} /> <span className="mudo">{NATUREZA[n].dica}</span></li>)}
    </ul>
  );
}

export function SeloStatus({ s }: { s: string }) {
  return <span className={`selo ${s}`}>{s.replaceAll("_", " ")}</span>;
}
