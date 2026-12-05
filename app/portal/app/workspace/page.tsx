"use client";
import { useCallback, useEffect, useState } from "react";
import { Memoria } from "@/components/Memoria";
import { api, ApiErro, brl, data, sair } from "@/lib/api";
import { useUsuario } from "@/lib/sessao";

type Aba = "inicio" | "lotes" | "notas" | "contestacoes" | "memoria";
const CAMPOS = ["pessoa_id", "tipo_pessoa", "titular_id", "cnpj", "tipo_evento", "plano", "data_informada"] as const;

export default function Workspace() {
  const u = useUsuario();
  const [org, setOrg] = useState<string>("");
  const [aba, setAba] = useState<Aba>("inicio");
  const [ref, setRef] = useState<string>("");
  const [versao, setVersao] = useState(0);            // sobe a cada escrita: as abas recarregam

  useEffect(() => { if (u && !org) setOrg(u.orgs[0]?.org_id ?? ""); }, [u, org]);
  const abrir = (r: string) => { setRef(r); setAba("memoria"); };
  const mudou = () => setVersao((v) => v + 1);
  if (!u || !org) return <main><p className="mudo">Carregando…</p></main>;

  return (
    <main>
      <header className="topo">
        <div>
          <h1>{u.orgs.find((o) => o.org_id === org)?.nome}</h1>
          <span className="mudo">{u.nome} · hoje nos dados: {data(u.hoje)}</span>
        </div>
        <div className="linha-acoes">
          {u.orgs.length > 1 && (
            <select value={org} onChange={(e) => setOrg(e.target.value)}>
              {u.orgs.map((o) => <option key={o.org_id} value={o.org_id}>{o.nome}</option>)}
            </select>
          )}
          {u.interno && <a href="/studio/">Studio</a>}
          <button onClick={sair}>Sair</button>
        </div>
      </header>
      <nav className="abas">
        {([["inicio", "Início"], ["lotes", "Movimentações"], ["notas", "Notas e divergências"],
           ["contestacoes", "Contestações"], ["memoria", "Memória de cálculo"]] as [Aba, string][]).map(([k, t]) => (
          <button key={k} className={aba === k ? "ativa" : ""} onClick={() => setAba(k)}>{t}</button>
        ))}
      </nav>
      {aba === "inicio" && <Inicio org={org} versao={versao} abrir={abrir} podeContestar={!u.interno}
                                   podeCorrigir={u.papeis.includes("rh")} mudou={mudou} />}
      {aba === "lotes" && <Lotes org={org} versao={versao} podeEnviar={u.papeis.includes("rh") && u.org_id === org}
                                 mudou={mudou} />}
      {aba === "notas" && <Notas org={org} abrir={abrir} />}
      {aba === "contestacoes" && <Contestacoes org={org} versao={versao} abrir={abrir} />}
      {aba === "memoria" && <MemoriaAba refInicial={ref} />}
    </main>
  );
}

// ---------------------------------------------------------------- Início: prazos, prévia e pendências
function Inicio({ org, versao, abrir, podeContestar, podeCorrigir, mudou }: {
  org: string; versao: number; abrir: (r: string) => void; podeContestar: boolean; podeCorrigir: boolean; mudou: () => void;
}) {
  const [previa, setPrevia] = useState<any[] | null>(null);
  const [pend, setPend] = useState<any[]>([]);
  useEffect(() => {
    api(`/api/orgs/${org}/previa`).then(setPrevia);
    api("/api/pendencias").then((ps: any[]) => setPend(ps.filter((p) => p.org_id === org)));
  }, [org, versao]);

  async function contestar(ref: string) {
    const motivo = window.prompt("O que você não reconhece nesta linha?");
    if (!motivo) return;
    await api("/api/contestacoes", { body: { ref, motivo } });
    alert("Contestação registrada. A Medipreço vai responder por aqui.");
    mudou();
  }
  if (!previa) return <p className="mudo">Carregando…</p>;

  return (
    <section>
      {pend.length > 0 && (
        <div className="painel alerta">
          <h2>{pend.length} {pend.length === 1 ? "pendência sua" : "pendências suas"}</h2>
          {pend.map((p) => <Pendencia key={p.id} p={p} podeCorrigir={podeCorrigir} mudou={mudou} />)}
        </div>
      )}
      {previa.map((c) => (
        <div key={c.contrato_id} className="painel">
          <div className="topo">
            <h2>Competência {c.competencia}</h2>
            <span className={`selo ${c.situacao}`}>{c.situacao === "fechada" ? "fechada" : "projeção"}</span>
          </div>
          <div className="numeros">
            <div><span className="mudo">Apurado até hoje</span><strong>{brl(c.apurado_ate_hoje.total)}</strong></div>
            <div><span className="mudo">Corte</span><strong>{data(c.prazo.corte)}</strong>
              <span className="mudo">{c.prazo.dias_restantes >= 0 ? `faltam ${c.prazo.dias_restantes} dias` : "passou"}</span></div>
            <div><span className="mudo">Pendências abertas</span><strong>{c.o_que_pode_mudar.pendencias_abertas}</strong></div>
          </div>
          <p className="mudo">
            {c.prazo.descricao}
            {c.prazo.status === "hipotese" && <span className="selo hipotese">hipótese</span>}
          </p>
          <table>
            <thead><tr><th>Item</th><th>Vidas</th><th>Valor</th><th /></tr></thead>
            <tbody>
              {c.apurado_ate_hoje.linhas.map((l: any) => (
                <tr key={l.ref}>
                  <td>{l.item}</td><td>{l.quantidade}</td><td>{brl(l.valor)}</td>
                  <td className="linha-acoes">
                    <button className="link" onClick={() => abrir(l.ref)}>como chegamos aqui</button>
                    {podeContestar && <button className="link" onClick={() => contestar(l.ref)}>contestar</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <h3>O que ainda pode mudar este valor</h3>
          <ul>
            <li>{c.o_que_pode_mudar.movimentos}.</li>
            {c.o_que_pode_mudar.lotes_suspeitos.map((s: any) => (
              <li key={s.lote}>O lote {s.lote.replace("lote:", "")} está em análise pela Medipreço: {s.motivos.join("; ")}.</li>
            ))}
            {c.o_que_pode_mudar.hipoteses.map((h: any) => (
              <li key={h.parametro + h.alternativa}>
                Regra ainda em aberto, <button className="link" onClick={() => abrir(h.ref)}>{h.parametro}</button>:
                usamos “{String(h.valor_usado)}”; com “{String(h.alternativa)}” o valor seria {brl(h.total_com_alternativa)}
                {" "}({Number(h.impacto) === 0 ? "sem impacto hoje" : `${Number(h.impacto) > 0 ? "+" : ""}${brl(h.impacto)}`}).
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

function Pendencia({ p, podeCorrigir, mudou }: { p: any; podeCorrigir: boolean; mudou: () => void }) {
  const [aberta, setAberta] = useState(false);
  return (
    <div className="pendencia">
      <div className="topo">
        <div><strong>{p.titulo}</strong><div className="erro">{p.detalhe}</div></div>
        {podeCorrigir && p.tipo === "linha_rejeitada" && (
          <button onClick={() => setAberta(!aberta)}>{aberta ? "Cancelar" : "Corrigir"}</button>
        )}
      </div>
      {aberta && <Correcao p={p} feito={() => { setAberta(false); mudou(); }} />}
    </div>
  );
}

/** Formulário estruturado: os mesmos campos do modelo de planilha, já preenchidos com a linha recusada. */
function Correcao({ p, feito }: { p: any; feito: () => void }) {
  const [v, setV] = useState<Record<string, string> | null>(null);
  const [erro, setErro] = useState<{ motivo: string; campo?: string } | null>(null);
  useEffect(() => {
    api(`/api/lotes/${p.campos.lote_id}`).then((l) => {
      const r = l.rejeicoes.find((x: any) => x.numero === p.campos.numero);
      setV(r ? r.linha : Object.fromEntries(CAMPOS.map((c) => [c, ""])));
    });
  }, [p]);
  if (!v) return null;
  async function enviar() {
    try {
      await api(`/api/pendencias/${p.id}/corrigir`, { body: v });
      feito();
    } catch (e) {
      const d = (e as ApiErro).dados as any;
      setErro({ motivo: d?.motivo ?? (e as Error).message, campo: d?.campo });
    }
  }
  return (
    <div className="form">
      {CAMPOS.map((c) => (
        <label key={c} className={erro?.campo === c ? "com-erro" : ""}>
          {c}
          <input value={v[c] ?? ""} onChange={(e) => setV({ ...v, [c]: e.target.value })} />
        </label>
      ))}
      {erro && <p className="erro">{erro.motivo}</p>}
      <button className="primario" onClick={enviar}>Reenviar esta linha</button>
    </div>
  );
}

// ---------------------------------------------------------------- Movimentações: upload e rejeições
function Lotes({ org, versao, podeEnviar, mudou }: { org: string; versao: number; podeEnviar: boolean; mudou: () => void }) {
  const [lotes, setLotes] = useState<any[]>([]);
  const [resumo, setResumo] = useState<any>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const carregar = useCallback(() => { api(`/api/orgs/${org}/lotes`).then(setLotes); }, [org]);
  useEffect(carregar, [carregar, versao]);

  async function enviar(f: File) {
    setErro(null); setEnviando(true);
    const form = new FormData();
    form.append("arquivo", f);
    try {
      setResumo(await api(`/api/orgs/${org}/lotes`, { form }));
      mudou();
    } catch (e) {
      setErro((e as Error).message);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <section>
      {podeEnviar && (
        <div className="painel">
          <h2>Enviar movimentação</h2>
          <p className="mudo">CSV com as colunas pessoa_id, tipo_pessoa, titular_id, cnpj, tipo_evento (entrada, saida,
            troca_plano), plano e data_informada (AAAA-MM-DD). Outras colunas são descartadas ao receber.</p>
          <input type="file" accept=".csv,text/csv" disabled={enviando}
                 onChange={(e) => e.target.files?.[0] && enviar(e.target.files[0])} />
          {erro && <p className="erro">{erro}</p>}
        </div>
      )}
      {resumo && <ResumoLote l={resumo} />}
      <div className="painel">
        <h2>Lotes recebidos</h2>
        {lotes.length === 0 ? <p className="mudo">Nenhum lote enviado por aqui ainda.</p> : (
          <table>
            <thead><tr><th>Lote</th><th>Arquivo</th><th>Recebido</th><th>Situação</th><th>Linhas</th><th /></tr></thead>
            <tbody>
              {lotes.map((l) => (
                <tr key={l.id}>
                  <td>{l.id}</td><td>{l.arquivo_nome}</td><td>{data(l.recebido_em)}</td>
                  <td><span className={`selo ${l.status}`}>{l.status.replace("_", " ")}</span></td>
                  <td>{l.aceitas} aceitas · {l.rejeitadas} rejeitadas{l.corrigidas ? ` · ${l.corrigidas} corrigidas` : ""}</td>
                  <td><button className="link" onClick={() => api(`/api/lotes/${l.id}`).then(setResumo)}>ver</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}

function ResumoLote({ l }: { l: any }) {
  return (
    <div className="painel">
      <h2>{l.mensagem}{l.repetido ? " (este arquivo já tinha sido recebido)" : ""}</h2>
      <p className="mudo">Lote {l.id} · {l.status.replace("_", " ")}
        {l.colunas_ignoradas?.length ? ` · colunas descartadas: ${l.colunas_ignoradas.join(", ")}` : ""}</p>
      {l.rejeicoes.length > 0 && (
        <table>
          <thead><tr><th>Linha</th><th>Pessoa</th><th>Evento</th><th>Motivo</th><th>Pendência</th></tr></thead>
          <tbody>
            {l.rejeicoes.map((r: any) => (
              <tr key={r.numero}>
                <td>{r.numero}</td><td>{r.linha.pessoa_id}</td><td>{r.linha.tipo_evento}</td>
                <td className="erro">{r.motivo}</td>
                <td>{r.pendencia ? `${r.pendencia.id} (${r.pendencia.status})` : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {l.rejeicoes.length > 0 && <p className="mudo">As linhas recusadas viraram pendências: corrija pelo Início.</p>}
    </div>
  );
}

// ---------------------------------------------------------------- Notas e divergências
function Notas({ org, abrir }: { org: string; abrir: (r: string) => void }) {
  const [n, setN] = useState<any>(null);
  const [div, setDiv] = useState<any[]>([]);
  useEffect(() => {
    api(`/api/orgs/${org}/notas`).then(setN);
    api(`/api/orgs/${org}/divergencias`).then(setDiv);
  }, [org]);
  if (!n) return <p className="mudo">Carregando…</p>;
  return (
    <section>
      <div className="painel">
        <h2>Notas emitidas</h2>
        <table>
          <thead><tr><th>Nota</th><th>Competência</th><th>Item</th><th>Qtd.</th><th>Valor</th><th>Ajustes</th></tr></thead>
          <tbody>
            {n.notas.map((x: any, i: number) => (
              <tr key={x.nota_id + i}>
                <td><button className="link" onClick={() => abrir(x.ref)}>{x.nota_id}</button></td>
                <td>{x.competencia}</td><td>{x.item}</td><td>{x.quantidade}</td><td>{brl(x.valor_item)}</td>
                <td>{x.ajustes_aplicados.map((a: any) => (
                  <div key={a.ref}><button className="link" onClick={() => abrir(a.ref)}>{brl(a.valor)}</button> ({a.motivo})</div>
                ))}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mudo">Pagamentos: {n.pagamentos_observacao}.</p>
      </div>
      <div className="painel">
        <h2>Divergências entre o cobrado e a regra do contrato</h2>
        <table>
          <thead><tr><th>Nota</th><th>Linha</th><th>Cobrado</th><th>Pela regra hoje</th><th>Diferença</th><th>De onde vem</th></tr></thead>
          <tbody>
            {div.map((d) => (
              <tr key={d.ref}>
                <td><button className="link" onClick={() => abrir(d.nota)}>{d.nota_id}</button></td>
                <td>{d.linha}</td><td>{brl(d.cobrado)}</td><td>{brl(d.valor_pela_regra_hoje)}</td>
                <td>{brl(d.diferenca_hoje)}</td>
                <td>{d.componentes.filter((c: any) => Number(c.valor) !== 0).map((c: any) => (
                  <div key={c.ref}><button className="link" onClick={() => abrir(c.ref)}>{c.nome}</button> {brl(c.valor)}
                    <span className="mudo"> · {c.quem_resolve}</span></div>
                ))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Contestacoes({ org, versao, abrir }: { org: string; versao: number; abrir: (r: string) => void }) {
  const [cs, setCs] = useState<any[]>([]);
  useEffect(() => { api(`/api/orgs/${org}/contestacoes`).then(setCs); }, [org, versao]);
  return (
    <section className="painel">
      <h2>Contestações</h2>
      {cs.length === 0 ? <p className="mudo">Nenhuma contestação. Para contestar, use o link ao lado de cada linha no Início.</p> : (
        <table>
          <thead><tr><th>Quando</th><th>O quê</th><th>Motivo</th><th>Situação</th></tr></thead>
          <tbody>
            {cs.map((c) => (
              <tr key={c.id}>
                <td>{data(c.criada_em)}</td>
                <td><button className="link" onClick={() => abrir(c.ref)}>{c.ref}</button></td>
                <td>{c.motivo}</td><td>{c.situacao}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function MemoriaAba({ refInicial }: { refInicial: string }) {
  const [ref, setRef] = useState(refInicial);
  const [campo, setCampo] = useState(refInicial);
  return (
    <section>
      <div className="painel linha-acoes">
        <input className="largo" value={campo} placeholder="uma referência, ex.: linha:…/L1" onChange={(e) => setCampo(e.target.value)} />
        <button onClick={() => setRef(campo.trim())}>Abrir</button>
      </div>
      {ref ? <Memoria inicial={ref} /> : <p className="mudo">Abra uma linha da prévia ou de uma nota para ver de onde vem cada número.</p>}
    </section>
  );
}
