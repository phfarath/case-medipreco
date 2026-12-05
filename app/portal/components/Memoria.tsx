"use client";
import { useEffect, useState } from "react";
import { api, caminhoPath, PREFIXOS_REF, refPath } from "@/lib/api";

/** Navegador da memória de cálculo: cada referência no objeto vira link, com trilha de volta. */
export function Memoria({ inicial, aoFechar }: { inicial: string; aoFechar?: () => void }) {
  const [trilha, setTrilha] = useState<string[]>([inicial]);
  const [obj, setObj] = useState<any>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [modo, setModo] = useState<"ref" | "caminho">("ref");
  const atual = trilha[trilha.length - 1];

  useEffect(() => setTrilha([inicial]), [inicial]);
  useEffect(() => {
    setObj(null);
    setErro(null);
    api(modo === "caminho" ? caminhoPath(atual) : refPath(atual))
      .then(setObj)
      .catch((e) => setErro(e.status === 404 ? "Referência não encontrada para a sua empresa." : e.message));
  }, [atual, modo]);

  const ir = (ref: string) => {
    setModo("ref");
    setTrilha((t) => [...t, ref]);
  };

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
      {!obj && !erro && <p className="mudo">Carregando…</p>}
      {obj && <Arvore v={obj} ir={ir} />}
    </div>
  );
}

function Arvore({ v, ir, nivel = 0 }: { v: any; ir: (r: string) => void; nivel?: number }) {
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
