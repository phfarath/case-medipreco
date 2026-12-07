"use client";
import { useEffect, useState } from "react";
import { api, brl, conceito, ApiErro, caminhoPath, PREFIXOS_REF, refPath, textoDoErro } from "@/lib/api";
import type { Json } from "@/lib/tipos";

/** Navegador da memória de cálculo: cada referência no objeto vira link, com trilha de volta. */
export function Memoria({ inicial, aoFechar }: { inicial: string; aoFechar?: () => void }) {
  const [trilha, setTrilha] = useState<string[]>([inicial]);
  const [obj, setObj] = useState<Json | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [modo, setModo] = useState<"ref" | "caminho">("ref");
  const atual = trilha[trilha.length - 1];

  useEffect(() => setTrilha([inicial]), [inicial]);
  useEffect(() => {
    setObj(null);
    setErro(null);
    let ativa = true;
    api<Json>(modo === "caminho" ? caminhoPath(atual) : refPath(atual))
      .then(dados => { if (ativa) setObj(dados); })
      .catch((e) => ativa && setErro(e instanceof ApiErro && e.status === 404 ? "Referência não encontrada para a sua empresa." : textoDoErro(e)));
    return () => { ativa = false; };
  }, [atual, modo]);

  const ir = (ref: string) => {
    setModo("ref");
    setTrilha((t) => [...t, ref]);
  };

  const linha = obj && typeof obj === "object" && !Array.isArray(obj) && "R_corte" in obj ? obj : null;
  const q = linha?.quantidades;
  const componentes = linha?.componentes;
  return (
    <div className="painel memoria">
      <div className="linha-acoes">
        <div className="trilha">
          {trilha.map((r, i) => (
            <button key={i} className="link" onClick={() => { setModo("ref"); setTrilha(trilha.slice(0, i + 1)); }}>
              {r}
            </button>
          ))}
        </div>
        {atual.startsWith("linha:") && (
          <button onClick={() => setModo(modo === "ref" ? "caminho" : "ref")}>
            {modo === "ref" ? "Ver caminho até os eventos" : "Ver a linha"}
          </button>
        )}
        {aoFechar && <button onClick={aoFechar}>Fechar</button>}
      </div>
      {erro && <p className="erro">{erro}</p>}
      {obj === null && !erro && <p className="mudo" role="status">Carregando…</p>}
      {linha ? <>
        <h3>{String(linha.nota).replace("nota:", "")} · {String(linha.competencia).split("-").reverse().join("/")}</h3>
        <dl className="valores">
          {q && typeof q === "object" && !Array.isArray(q) && <>
            <div className="valor"><dt>Quantidade cobrada</dt><dd>{String(q.cobradas)} {String(q.unidade)}</dd></div>
            <div className="valor"><dt>Quantidade no corte</dt><dd>{String(q.no_corte)} {String(q.unidade)}</dd></div>
            {q.unitario != null && <div className="valor"><dt>Preço por unidade</dt><dd>{brl(String(q.unitario))}</dd></div>}
          </>}
          <div className="valor"><dt>Valor cobrado</dt><dd>{brl(String(linha.cobrado))}</dd></div>
          <div className="valor"><dt>Valor no corte</dt><dd>{brl(String(linha.R_corte))}</dd></div>
        </dl>
        {componentes && typeof componentes === "object" && !Array.isArray(componentes) &&
          Object.entries({...componentes, na_emissao: linha.total_emissao, na_extracao: linha.total_hoje}).map(([k, v]) =>
            <p key={k}>{conceito(k)} · {brl(Math.abs(Number(v)))} {Number(v) < 0 ? "a mais na nota" : Number(v) > 0 ? "a menos na nota" : ""}</p>)}
        <details><summary>Detalhes técnicos e referências</summary><Arvore v={linha} ir={ir} /></details>
      </> : obj !== null && <Arvore v={obj} ir={ir} />}
    </div>
  );
}

function Arvore({ v, ir, nivel = 0 }: { v: Json | undefined; ir: (r: string) => void; nivel?: number }) {
  if (v === null || v === undefined) return <span className="mudo">—</span>;
  if (typeof v === "string") {
    return PREFIXOS_REF.test(v) ? <button className="link" onClick={() => ir(v)}>{v}</button> : <span>{v}</span>;
  }
  if (typeof v !== "object") return <span>{String(v)}</span>;
  if (Array.isArray(v)) {
    if (v.length === 0) return <span className="mudo">(vazio)</span>;
    return (
      <ol className="arvore">
        {v.map((x, i) => (
          <li key={i}><Arvore v={x} ir={ir} nivel={nivel + 1} /></li>
        ))}
      </ol>
    );
  }
  return (
    <dl className="arvore">
      {Object.entries(v).map(([k, x]) => (
        <div key={k} className="par">
          <dt>{k}</dt>
          <dd>
            {nivel > 3 && typeof x === "object" && x !== null ? (
              <details><summary>abrir</summary><Arvore v={x} ir={ir} nivel={nivel + 1} /></details>
            ) : (
              <Arvore v={x} ir={ir} nivel={nivel + 1} />
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}
