"use client";
import { useEffect, useState } from "react";
import { Memoria } from "@/components/Memoria";
import { api, brl, data, sair } from "@/lib/api";
import { useUsuario } from "@/lib/sessao";

// Studio mínimo da Medipreço. Tudo é proposto por identificadores; nenhum campo de valor existe aqui.
export default function Studio() {
  const u = useUsuario();
  const [org, setOrg] = useState("");
  const [versao, setVersao] = useState(0);
  const [ref, setRef] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  useEffect(() => { if (u && !org) setOrg(u.orgs[0]?.org_id ?? ""); }, [u, org]);
  if (!u) return <main><p className="mudo">Carregando…</p></main>;
  if (!u.interno) return <main><p>Esta área é da Medipreço. <a href="/workspace/">Ir para o seu workspace</a></p></main>;

  const papel = (p: string) => u.papeis.includes(p);
  const contratos = u.orgs.find((o) => o.org_id === org)?.contratos ?? [];
  const faz = async (f: () => Promise<unknown>) => {
    setErro(null);
    try { await f(); setVersao((v) => v + 1); } catch (e) { setErro((e as Error).message); }
  };

  return (
    <main>
      <header className="topo">
        <div><h1>Studio</h1><span className="mudo">{u.nome} · {u.papeis.join(", ")}</span></div>
        <div className="linha-acoes">
          <select value={org} onChange={(e) => setOrg(e.target.value)}>
            {u.orgs.map((o) => <option key={o.org_id} value={o.org_id}>{o.nome}</option>)}
          </select>
          <a href="/workspace/">Ver como o cliente</a>
          <button onClick={sair}>Sair</button>
        </div>
      </header>
      {erro && <p className="erro painel">{erro}</p>}
      {ref && <Memoria inicial={ref} aoFechar={() => setRef(null)} />}
      <Pendencias org={org} versao={versao} abrir={setRef} />
      <Fechamentos contratos={contratos} versao={versao} papel={papel} faz={faz} abrir={setRef} />
      <Ajustes contratos={contratos} versao={versao} papel={papel} faz={faz} abrir={setRef} />
      <Conciliacao org={org} papel={papel} faz={faz} abrir={setRef} />
    </main>
  );
}

type Props = { versao: number; papel: (p: string) => boolean; faz: (f: () => Promise<unknown>) => void; abrir: (r: string) => void };

function Pendencias({ org, versao, abrir }: { org: string; versao: number; abrir: (r: string) => void }) {
  const [ps, setPs] = useState<any[]>([]);
  useEffect(() => { api("/api/pendencias").then((x: any[]) => setPs(x.filter((p) => p.org_id === org))); }, [org, versao]);
  return (
    <section className="painel">
      <h2>Pendências da operação</h2>
      {ps.length === 0 ? <p className="mudo">Nada aberto para esta empresa.</p> : (
        <table>
          <thead><tr><th>Quando</th><th>Tipo</th><th>Assunto</th><th>Detalhe</th></tr></thead>
          <tbody>{ps.map((p) => (
            <tr key={p.id}>
              <td>{data(p.criada_em)}</td><td>{p.tipo.replace("_", " ")}</td>
              <td>{p.ref ? <button className="link" onClick={() => abrir(p.ref)}>{p.titulo}</button> : p.titulo}</td>
              <td>{p.detalhe}</td>
            </tr>))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function Fechamentos({ contratos, versao, papel, faz, abrir }: Props & { contratos: string[] }) {
  const [fs, setFs] = useState<any[]>([]);
  const [comp, setComp] = useState("2026-11");
  useEffect(() => { api("/api/studio/fechamentos").then((x: any[]) => setFs(x.filter((f) => contratos.includes(f.contrato_id)))); },
            [contratos, versao]);
  return (
    <section className="painel">
      <h2>Fechamentos</h2>
      {papel("operacao") && (
        <div className="linha-acoes">
          <input value={comp} onChange={(e) => setComp(e.target.value)} placeholder="AAAA-MM" />
          {contratos.map((c) => (
            <button key={c} onClick={() => faz(() => api("/api/studio/fechamentos", { body: { contrato_id: c, competencia: comp } }))}>
              Propor fechamento de {c} {comp}
            </button>
          ))}
        </div>
      )}
      <table>
        <thead><tr><th>Fechamento</th><th>Competência</th><th>Total</th><th>Situação</th><th>Hipóteses assinadas</th><th /></tr></thead>
        <tbody>{fs.map((f) => (
          <tr key={f.id}>
            <td><button className="link" onClick={() => abrir(f.ref)}>{f.id}</button></td>
            <td>{f.competencia}</td><td>{brl(f.total)}</td>
            <td><span className={`selo ${f.status}`}>{f.status}</span> <span className="mudo">por {f.proposto_por}{f.aprovado_por ? `, aprovado por ${f.aprovado_por}` : ""}</span></td>
            <td className="mudo">{Object.entries(f.params_hipotese_assinados).map(([k, v]) => `${k}=${v}`).join(", ") || "nenhuma"}</td>
            <td className="linha-acoes">
              {f.status === "proposto" && papel("aprovador") && (
                <button className="primario" onClick={() => faz(() => api(`/api/studio/fechamentos/${f.id}/aprovar`,
                  { body: { hipoteses_assinadas: f.params_hipotese_assinados } }))}>Aprovar e congelar</button>
              )}
              {f.status === "aprovado" && papel("operacao") && (
                <button onClick={() => faz(() => api("/api/studio/ajustes/retroativo", { body: { fechamento_id: f.id } })
                  .then((r: any) => { if (!r.ajuste) alert(r.mensagem); }))}>Propor retroativo</button>
              )}
            </td>
          </tr>))}
        </tbody>
      </table>
    </section>
  );
}

function Ajustes({ contratos, versao, papel, faz, abrir }: Props & { contratos: string[] }) {
  const [as, setAs] = useState<any[]>([]);
  useEffect(() => { api("/api/studio/ajustes").then((x: any[]) => setAs(x.filter((a) => contratos.includes(a.contrato_id)))); },
            [contratos, versao]);
  return (
    <section className="painel">
      <h2>Ajustes</h2>
      {as.length === 0 ? <p className="mudo">Nenhum ajuste proposto.</p> : (
        <table>
          <thead><tr><th>Ajuste</th><th>Origem</th><th>Componente</th><th>Valor</th><th>Situação</th><th /></tr></thead>
          <tbody>{as.map((a) => (
            <tr key={a.id}>
              <td><button className="link" onClick={() => abrir(a.ref)}>{a.id}</button></td>
              <td>{a.competencia_origem}</td><td>{a.componente}</td><td>{brl(a.valor)}</td>
              <td><span className={`selo ${a.status}`}>{a.status}</span>{a.nota_destino ? ` em ${a.nota_destino}` : ""}
                <div className="mudo">{a.motivo}</div></td>
              <td className="linha-acoes">
                {a.status === "proposto" && papel("aprovador") && <>
                  <button className="primario" onClick={() => faz(() => api(`/api/studio/ajustes/${a.id}/aprovar`,
                    { body: { hipoteses_assinadas: a.hipoteses } }))}>Aprovar</button>
                  <button onClick={() => { const m = prompt("Motivo da rejeição"); if (m) faz(() => api(`/api/studio/ajustes/${a.id}/rejeitar`, { body: { motivo: m } })); }}>Rejeitar</button>
                </>}
                {a.status === "aprovado" && papel("operacao") && (
                  <button onClick={() => { const n = prompt("Em qual nota este ajuste entrou? (id da nota)"); if (n) faz(() => api(`/api/studio/ajustes/${a.id}/aplicar`, { body: { nota_id: n.trim() } })); }}>
                    Registrar nota de destino</button>
                )}
              </td>
            </tr>))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function Conciliacao({ org, papel, faz, abrir }: Omit<Props, "versao"> & { org: string }) {
  const [div, setDiv] = useState<any[]>([]);
  useEffect(() => { if (org) api(`/api/studio/conciliacao?org_id=${org}`).then((x) => setDiv(x[org] ?? [])); }, [org]);
  return (
    <section className="painel">
      <h2>Conciliação das notas emitidas</h2>
      <table>
        <thead><tr><th>Nota</th><th>Linha</th><th>Cobrado</th><th>Regra hoje</th><th>Componentes</th></tr></thead>
        <tbody>{div.map((d) => (
          <tr key={d.ref}>
            <td><button className="link" onClick={() => abrir(d.ref)}>{d.nota_id}</button></td>
            <td>{d.linha}</td><td>{brl(d.cobrado)}</td><td>{brl(d.valor_pela_regra_hoje)}</td>
            <td>{d.componentes.filter((c: any) => Number(c.valor) !== 0).map((c: any) => (
              <div key={c.ref} className="linha-acoes">
                <button className="link" onClick={() => abrir(c.ref)}>{c.nome}</button> {brl(c.valor)}
                {papel("operacao") && (
                  <button onClick={() => faz(() => api("/api/studio/ajustes/conciliacao",
                    { body: { nota_id: d.nota_id, chave: d.linha, componente: c.nome } }))}>Propor ajuste</button>
                )}
              </div>
            ))}</td>
          </tr>))}
        </tbody>
      </table>
    </section>
  );
}
