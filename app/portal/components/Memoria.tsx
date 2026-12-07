"use client";
import { useEffect, useState } from "react";
import { api, brl, conceito, ApiErro, caminhoPath, PREFIXOS_REF, refPath, textoDoErro, valorDoFato } from "@/lib/api";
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
  const referenciaLinha = atual.startsWith("linha:");
  return (
    <div className={referenciaLinha ? "painel memoria memoria-linha" : "painel memoria"}>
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
      </> : referenciaLinha && obj && typeof obj === "object" && !Array.isArray(obj)
        ? <ReferenciaLinha key={atual + modo} dados={obj} ir={ir} />
        : obj !== null && <Arvore v={obj} ir={ir} />}
    </div>
  );
}

function ReferenciaLinha({ dados, ir }: { dados: Record<string, Json>; ir: (ref: string) => void }) {
  const caminho = dados.tipo === "caminho";
  const linha = caminho ? dados.linha : dados;
  if (!linha || typeof linha !== "object" || Array.isArray(linha)) return <Arvore v={dados} ir={ir} />;

  const secoes: Record<string, string> = {
    passos: "Passos do cálculo", clausulas: "Cláusulas do contrato", parametros: "Parâmetros",
    fundamentos: "Fundamentos da contagem", vidas: "Vidas e eventos",
  };
  const tecnicos = Object.fromEntries(Object.entries(linha).filter(([k]) => !(k in secoes)));
  return <>
    <h3 className="linha-item">{String(linha.item)}</h3>
    <p className="linha-contexto">{String(linha.cliente)} · {valorDoFato(String(linha.competencia), "competencia")}</p>
    <dl className="linha-totais">
      <div><dt>Quantidade</dt><dd>{Number(linha.quantidade).toLocaleString("pt-BR")}{typeof linha.base_calculo === "string" && " " + linha.base_calculo}</dd></div>
      <div><dt>Valor da linha</dt><dd>{brl(String(linha.valor))}</dd></div>
    </dl>
    {Object.entries(secoes).map(([k, titulo]) => dados[k] != null && (
      <details key={k} className="linha-secao"><summary>{titulo}</summary><Arvore v={dados[k]} ir={ir} /></details>
    ))}
    <details className="linha-secao"><summary>Dados técnicos da linha</summary><Arvore v={tecnicos} ir={ir} /></details>
  </>;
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
