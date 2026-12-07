"use client";
import { useEffect, useState } from "react";
import { PortalShell } from "@/components/PortalShell";
import { PainelRH, PainelFinanceiro } from "@/components/PaineisCliente";
import "./cliente.css";
import { Memoria } from "@/components/Memoria";
import { Conversas } from "@/components/Conversas";
import {
  Botao, Erro, Estado, LegendaNaturezas, Modal, ModalTexto, Selo, SeloStatus, useAcao, useCarga,
} from "@/components/ui";
import { api, ApiErro, brl, data, dataHora } from "@/lib/api";
import { useUsuario } from "@/lib/sessao";
import {
  CAMPOS_LINHA, type Contestacao, type Divergencia, type Fatura, type LinhaArquivo, type Lote, type LoteResumo,
  type Notas as NotasT, type Pendencia, type Previa,
} from "@/lib/tipos";

type Aba = "inicio" | "conversas" | "lotes" | "faturas" | "notas" | "contestacoes" | "memoria";
const ABAS: {id: Aba; label: string; icone: string}[] = [
  {id: "inicio", label: "Visão geral", icone: "inicio"}, {id: "lotes", label: "Movimentações", icone: "pessoas"},
  {id: "conversas", label: "Assistente", icone: "conversa"}, {id: "faturas", label: "Faturas", icone: "fatura"},
  {id: "contestacoes", label: "Contestações", icone: "escudo"}, {id: "notas", label: "Notas e divergências", icone: "balanca"},
  {id: "memoria", label: "Memória de cálculo", icone: "calculadora"},
];

export default function Workspace() {
  const u = useUsuario();
  const [org, setOrg] = useState<string>("");
  const [aba, setAba] = useState<Aba>("inicio");
  const [ref, setRef] = useState<string>("");
  const [versao, setVersao] = useState(0);            // sobe a cada escrita: as abas recarregam

  useEffect(() => { if (u && !org) setOrg(u.orgs[0]?.org_id ?? ""); }, [u, org]);
  const abrir = (r: string) => { setRef(r); setAba("memoria"); };
  const mudou = () => setVersao((v) => v + 1);
  if (!u || !org) return <main><p className="mudo" role="status">Carregando…</p></main>;

  const financeiro = u.papeis.includes("financeiro");
  const empresa = u.orgs.find((o) => o.org_id === org)?.nome;
  const acoes = u.interno && <div className="linha-acoes">
    {u.orgs.length > 1 && <select value={org} aria-label="Empresa" onChange={(e) => {
      setOrg(e.target.value); setRef(""); setAba("inicio");
    }}>{u.orgs.map((o) => <option key={o.org_id} value={o.org_id}>{o.nome}</option>)}</select>}
    <a href="/studio/">Voltar ao Studio</a>
  </div>;
  const nomePortal = u.interno ? "Visão do cliente" : financeiro ? "Portal Financeiro" : "Portal RH";
  return (
    <PortalShell usuario={u} titulo={<>{nomePortal} — <em>{empresa}</em></>}
      subtitulo={financeiro ? "Acompanhe sua cobrança, analise as notas e resolva divergências."
        : "Gestão de beneficiários e movimentações do benefício de medicamentos."}
      itens={ABAS} ativo={aba} onSelecionar={(id) => setAba(id as Aba)} acoes={acoes}>
      <div key={org}>
      {aba === "inicio" && <Inicio org={org} versao={versao} abrir={abrir} financeiro={financeiro} podeContestar={!u.interno}
                                   podeCorrigir={u.papeis.includes("rh")} mudou={mudou} navegar={setAba} />}
      {aba === "conversas" && <Conversas org={org} usuario={u} versao={versao} mudou={mudou} abrirRef={abrir} />}
      {aba === "lotes" && <Lotes org={org} versao={versao} podeEnviar={u.papeis.includes("rh") && u.org_id === org}
                                 mudou={mudou} />}
      {aba === "faturas" && <Faturas org={org} versao={versao} abrir={abrir} />}
      {aba === "notas" && <Notas org={org} abrir={abrir} />}
      {aba === "contestacoes" && <Contestacoes org={org} versao={versao} abrir={abrir} />}
      {aba === "memoria" && <MemoriaAba refInicial={ref} />}
      </div>
    </PortalShell>
  );
}

// ---------------------------------------------------------------- Início: o que é apurado, projeção e fechado
function Inicio({ org, versao, abrir, financeiro, podeContestar, podeCorrigir, mudou, navegar }: {
  org: string; versao: number; abrir: (r: string) => void; podeContestar: boolean; podeCorrigir: boolean;
  financeiro: boolean; mudou: () => void; navegar: (aba: Aba) => void;
}) {
  const previa = useCarga(() => api<Previa[]>(`/api/orgs/${org}/previa`), [org, versao]);
  const pend = useCarga(() => api<Pendencia[]>("/api/pendencias").then((ps) => ps.filter((p) => p.org_id === org)), [org, versao]);
  const [contestando, setContestando] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);

  return (
    <section>
      {aviso && <p className="painel" role="status">{aviso}</p>}
      {financeiro ? <PainelFinanceiro org={org} abrir={abrir} contestar={setContestando} />
        : <Estado c={previa}>{(cs) => <PainelRH org={org} versao={versao} previas={cs}
            irLotes={() => navegar("lotes")} irConversas={() => navegar("conversas")} />}</Estado>}
      <Estado c={pend} vazio={(ps) => ps.length === 0}>{(ps) => (
        <div className="painel alerta">
          <h2>{ps.length} {ps.length === 1 ? "pendência sua" : "pendências suas"}</h2>
          {ps.map((p) => <PendenciaItem key={p.id} p={p} podeCorrigir={podeCorrigir} mudou={mudou} irConversas={() => navegar("conversas")} />)}
        </div>
      )}</Estado>
      <Estado c={previa}>{(cs) => <>
        <details className="painel cliente-detalhes"><summary>Detalhamento da prévia e memória por linha</summary>
        <LegendaNaturezas />
        {cs.map((c) => <CartaoCompetencia key={c.contrato_id} c={c} abrir={abrir}
                                           contestar={podeContestar ? setContestando : undefined} />)}
        </details>
      </>}</Estado>
      <ModalTexto aberto={contestando !== null} titulo="Contestar esta linha" rotulo="O que você não reconhece nesta linha?"
                  ajuda="A Medipreço recebe a contestação e responde por aqui. Abrir uma contestação não muda o valor sozinho."
                  confirmar="Registrar contestação" aoFechar={() => setContestando(null)}
                  enviar={async (motivo) => {
                    const r = await api<Contestacao>("/api/contestacoes", { body: { ref: contestando, motivo } });
                    setAviso("Contestação registrada. A Medipreço vai responder por aqui.");
                    mudou();
                    return r;
                  }} />
    </section>
  );
}

function CartaoCompetencia({ c, abrir, contestar }: { c: Previa; abrir: (r: string) => void; contestar?: (ref: string) => void }) {
  const fechada = c.fechamento !== null;
  const q = c.projecao_com_quarentena;
  return (
    <div className="painel">
      <div className="topo">
        <h2>Competência {c.competencia}{c.cliente ? ` · ${c.contrato_id}` : ""}</h2>
        {fechada ? <Selo n="fechado" /> : <span className="mudo">em aberto · corte {data(c.prazo.corte)}</span>}
      </div>
      <div className="valores">
        {fechada && c.fechamento ? (
          <div className="valor fechado">
            <span><Selo n="fechado" texto="Valor fechado" /></span>
            <strong>{brl(c.fechamento.total)}</strong>
            <span className="mudo">Fechamento aprovado</span>
            <button className="link" onClick={() => abrir(`fechamento:${c.fechamento!.id}`)}>ver o fechamento</button>
          </div>
        ) : (
          <div className="valor">
            <span><Selo n="apurado" texto="Apurado até hoje" /></span>
            <strong>{brl(c.apurado_ate_hoje.total)}</strong>
            <span className="mudo">com dados confirmados até {dataHora(c.apurado_ate_hoje.conhecimento_ate)}</span>
          </div>
        )}
        {q && (
          <div className="valor projecao">
            <span><Selo n="projecao" texto="Projeção com arquivos em análise" /></span>
            <strong>{brl(q.total)}</strong>
            <span className="mudo">{Number(q.diferenca) > 0 ? "+" : ""}{brl(q.diferenca)} se {q.lotes.length === 1 ? "o arquivo em análise estiver certo" : "os arquivos em análise estiverem certos"}</span>
          </div>
        )}
        <div className="valor">
          <span className="mudo">Corte</span>
          <strong>{data(c.prazo.corte)}</strong>
          <span className="mudo">{c.prazo.dias_restantes >= 0 ? `faltam ${c.prazo.dias_restantes} dias` : "passou"}
            {c.prazo.status === "hipotese" && <> · <Selo n="hipotese" /></>}</span>
        </div>
      </div>
      <p className="mudo">{c.prazo.descricao}</p>
      <table>
        <thead><tr><th>Item</th><th>Quantidade</th><th>Valor</th><th>Natureza</th><th /></tr></thead>
        <tbody>
          {c.apurado_ate_hoje.linhas.map((l) => (
            <tr key={l.ref}>
              <td>{l.item}</td><td>{Number(l.quantidade).toLocaleString("pt-BR")} {l.base_calculo}</td><td>{brl(l.valor)}</td>
              <td>{l.definitiva || fechada ? <Selo n="fechado" /> : <Selo n="apurado" />}</td>
              <td className="linha-acoes">
                <button className="link" onClick={() => abrir(l.ref)}>como chegamos aqui</button>
                {contestar && <button className="link" onClick={() => contestar(l.ref)}>contestar</button>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3>O que ainda pode mudar este valor</h3>
      <ul>
        <li>{c.o_que_pode_mudar.movimentos}.</li>
        {c.o_que_pode_mudar.lotes_suspeitos.map((s) => (
          <li key={s.lote}>O arquivo {s.id} ({s.eventos} eventos) está em análise e fora do valor apurado: {s.motivos.join("; ")}.</li>
        ))}
        {c.o_que_pode_mudar.hipoteses.map((h) => (
          <li key={h.parametro + String(h.alternativa)}>
            <Selo n="hipotese" /> <button className="link" onClick={() => abrir(h.ref)}>{h.parametro}</button>:
            usamos “{String(h.valor_usado)}”; com “{String(h.alternativa)}” o valor seria {brl(h.total_com_alternativa)}
            {" "}({Number(h.impacto) === 0 ? "sem impacto hoje" : `${Number(h.impacto) > 0 ? "+" : ""}${brl(h.impacto)}`}).
          </li>
        ))}
      </ul>
    </div>
  );
}

function PendenciaItem({ p, podeCorrigir, mudou, irConversas }: {
  p: Pendencia; podeCorrigir: boolean; mudou: () => void; irConversas: () => void;
}) {
  const [aberta, setAberta] = useState(false);
  return (
    <div className="pendencia">
      <div className="topo">
        <div><strong>{p.titulo}</strong><div className="erro">{p.detalhe}</div></div>
        {podeCorrigir && p.tipo === "linha_rejeitada" && <button onClick={() => setAberta(true)}>Corrigir</button>}
        {p.tipo === "lote_suspeito" && <button onClick={irConversas}>Responder na conversa</button>}
      </div>
      {p.tipo === "linha_rejeitada" && (
        <Modal aberto={aberta} titulo={`Corrigir linha ${p.campos.numero ?? ""}`} aoFechar={() => setAberta(false)}>
          <Correcao p={p} feito={() => { setAberta(false); mudou(); }} cancelar={() => setAberta(false)} />
        </Modal>
      )}
    </div>
  );
}

/** Formulário estruturado: os mesmos campos do modelo de planilha, já preenchidos com a linha recusada. */
function Correcao({ p, feito, cancelar }: { p: Pendencia; feito: () => void; cancelar: () => void }) {
  const lote = useCarga(() => api<Lote>(`/api/lotes/${p.campos.lote_id}`), [p.id]);
  const [v, setV] = useState<LinhaArquivo | null>(null);
  const [campoErrado, setCampoErrado] = useState<string | undefined>();
  const a = useAcao();
  useEffect(() => {
    if (!lote.dados) return;
    const r = lote.dados.rejeicoes.find((x) => x.numero === p.campos.numero);
    setV(r ? r.linha : (Object.fromEntries(CAMPOS_LINHA.map((c) => [c, ""])) as LinhaArquivo));
  }, [lote.dados, p.campos.numero]);
  if (lote.erro) return <Erro texto={lote.erro} tentar={lote.recarregar} />;
  if (!v) return <p className="mudo" role="status">Carregando…</p>;
  async function enviar() {
    setCampoErrado(undefined);
    const r = await a.rodar(async () => {
      try {
        return await api<Pendencia>(`/api/pendencias/${p.id}/corrigir`, { body: v });
      } catch (e) {
        if (e instanceof ApiErro && e.dados && typeof e.dados === "object" && "campo" in e.dados) {
          setCampoErrado(String((e.dados as { campo: unknown }).campo));
        }
        throw e;
      }
    });
    if (r) feito();
  }
  return (
    <>
      <div className="form">
        {CAMPOS_LINHA.map((c) => (
          <label key={c} className={campoErrado === c ? "com-erro" : ""}>
            {c}
            <input value={v[c] ?? ""} onChange={(e) => setV({ ...v, [c]: e.target.value })} />
          </label>
        ))}
      </div>
      {a.erro && <Erro texto={a.erro} />}
      <div className="linha-acoes direita">
        <button onClick={cancelar} disabled={a.rodando}>Cancelar</button>
        <Botao primario onClick={enviar} rodando={a.rodando}>Reenviar esta linha</Botao>
      </div>
    </>
  );
}

// ---------------------------------------------------------------- Movimentações: upload e rejeições
function Lotes({ org, versao, podeEnviar, mudou }: { org: string; versao: number; podeEnviar: boolean; mudou: () => void }) {
  const lotes = useCarga(() => api<LoteResumo[]>(`/api/orgs/${org}/lotes`), [org, versao]);
  const [resumo, setResumo] = useState<Lote | null>(null);
  const envio = useAcao();
  const ver = useAcao();

  async function enviar(f: File) {
    const form = new FormData();
    form.append("arquivo", f);
    const r = await envio.rodar(() => api<Lote>(`/api/orgs/${org}/lotes`, { form }));
    if (r) { setResumo(r); mudou(); }
  }

  return (
    <section>
      {podeEnviar && (
        <div className="painel">
          <h2>Enviar movimentação</h2>
          <p className="mudo">CSV com as colunas pessoa_id, tipo_pessoa, titular_id, cnpj, tipo_evento (entrada, saida,
            troca_plano), plano e data_informada (AAAA-MM-DD). Outras colunas são descartadas ao receber.</p>
          <input type="file" accept=".csv,text/csv" disabled={envio.rodando} aria-label="Arquivo CSV"
                 onChange={(e) => { const f = e.target.files?.[0]; if (f) enviar(f); e.target.value = ""; }} />
          {envio.rodando && <p className="mudo" role="status">Enviando e validando…</p>}
          {envio.erro && <Erro texto={envio.erro} />}
        </div>
      )}
      {resumo && <ResumoLote l={resumo} />}
      {ver.erro && <Erro texto={ver.erro} />}
      <div className="painel">
        <h2>Lotes recebidos</h2>
        <Estado c={lotes}>{(ls) => ls.length === 0 ? <p className="mudo">Nenhum lote enviado por aqui ainda.</p> : (
          <table>
            <thead><tr><th>Lote</th><th>Arquivo</th><th>Recebido</th><th>Situação</th><th>Linhas</th><th /></tr></thead>
            <tbody>
              {ls.map((l) => (
                <tr key={l.id}>
                  <td>{l.id}</td><td>{l.arquivo_nome}</td><td>{data(l.recebido_em)}</td>
                  <td><SeloStatus s={l.status} />{l.status === "suspeito" && <span className="mudo"> fora do valor apurado</span>}</td>
                  <td>{l.aceitas} aceitas · {l.rejeitadas} rejeitadas{l.corrigidas ? ` · ${l.corrigidas} corrigidas` : ""}</td>
                  <td><button className="link" disabled={ver.rodando}
                              onClick={async () => { const r = await ver.rodar(() => api<Lote>(`/api/lotes/${l.id}`)); if (r) setResumo(r); }}>ver</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}</Estado>
      </div>
    </section>
  );
}

function ResumoLote({ l }: { l: Lote }) {
  return (
    <div className={`painel${l.status === "suspeito" ? " alerta" : ""}`}>
      <h2>{l.mensagem}{l.repetido ? " (este arquivo já tinha sido recebido)" : ""}</h2>
      <p className="mudo">Lote {l.id} · <SeloStatus s={l.status} />
        {l.colunas_ignoradas?.length ? ` · colunas descartadas: ${l.colunas_ignoradas.join(", ")}` : ""}</p>
      {l.status === "suspeito" && (
        <p>Este arquivo ficou em análise: ele aparece como projeção, não entra no valor apurado nem em fechamento
          até ser confirmado. A Medipreço vai falar com você pelo Assistente.
          {l.motivos_suspeita.length > 0 && <> Motivos: {l.motivos_suspeita.join("; ")}.</>}</p>
      )}
      {l.rejeicoes.length > 0 && (
        <table>
          <thead><tr><th>Linha</th><th>Pessoa</th><th>Evento</th><th>Motivo</th><th>Pendência</th></tr></thead>
          <tbody>
            {l.rejeicoes.map((r) => (
              <tr key={r.numero}>
                <td>{r.numero}</td><td>{r.linha.pessoa_id}</td><td>{r.linha.tipo_evento}</td>
                <td className="erro">{r.motivo}</td>
                <td>{r.pendencia ? `${r.pendencia.id} (${r.pendencia.status})` : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {l.rejeicoes.length > 0 && <p className="mudo">As linhas recusadas viraram pendências: corrija pela Visão geral.</p>}
    </div>
  );
}

// ---------------------------------------------------------------- Faturas emitidas (adaptadores simulados)
function Faturas({ org, versao, abrir }: { org: string; versao: number; abrir: (r: string) => void }) {
  const fs = useCarga(() => api<Fatura[]>(`/api/orgs/${org}/faturas`), [org, versao]);
  return (
    <section className="painel">
      <h2>Faturas de competências fechadas</h2>
      <LegendaNaturezas so={["fechado", "simulado"]} />
      <Estado c={fs}>{(xs) => xs.length === 0 ? <p className="mudo">Nenhuma fatura emitida ainda. A fatura só existe depois do fechamento aprovado.</p> : (
        <table>
          <thead><tr><th>Nota</th><th>Competência</th><th>Valor</th><th>Recebido</th><th>Saldo</th><th>Situação</th></tr></thead>
          <tbody>{xs.map((f) => (
            <tr key={f.id}>
              <td>{f.nota_numero} {f.simulado && <Selo n="simulado" />}</td>
              <td><button className="link" onClick={() => abrir(f.fechamento_ref)}>{f.competencia}</button> <Selo n="fechado" /></td>
              <td>{brl(f.valor)}</td><td>{brl(f.recebido)}</td><td>{brl(f.saldo)}</td><td><SeloStatus s={f.situacao} /></td>
            </tr>))}
          </tbody>
        </table>
      )}</Estado>
    </section>
  );
}

// ---------------------------------------------------------------- Notas e divergências
function Notas({ org, abrir }: { org: string; abrir: (r: string) => void }) {
  const n = useCarga(() => api<NotasT>(`/api/orgs/${org}/notas`), [org]);
  const div = useCarga(() => api<Divergencia[]>(`/api/orgs/${org}/divergencias`), [org]);
  return (
    <section>
      <div className="painel">
        <h2>Notas emitidas (histórico do kit) <Selo n="fechado" /></h2>
        <Estado c={n}>{(x) => <>
          <table>
            <thead><tr><th>Nota</th><th>Competência</th><th>Item</th><th>Qtd.</th><th>Valor</th><th>Ajustes</th></tr></thead>
            <tbody>
              {x.notas.map((l, i) => (
                <tr key={l.nota_id + i}>
                  <td><button className="link" onClick={() => abrir(l.ref)}>{l.nota_id}</button></td>
                  <td>{l.competencia}</td><td>{l.item}</td><td>{l.quantidade}</td><td>{brl(l.valor_item)}</td>
                  <td>{l.ajustes_aplicados.map((a) => (
                    <div key={a.ref}><button className="link" onClick={() => abrir(a.ref)}>{brl(a.valor)}</button> ({a.motivo})</div>
                  ))}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mudo">Pagamentos: {x.pagamentos_observacao}.</p>
        </>}</Estado>
      </div>
      <div className="painel">
        <h2>Divergências entre o cobrado e a regra do contrato</h2>
        <Estado c={div}>{(ds) => (
          <table>
            <thead><tr><th>Nota</th><th>Linha</th><th>Cobrado</th><th>Pela regra hoje</th><th>Diferença</th><th>De onde vem</th></tr></thead>
            <tbody>
              {ds.map((d) => (
                <tr key={d.ref}>
                  <td><button className="link" onClick={() => abrir(d.nota)}>{d.nota_id}</button></td>
                  <td>{d.linha}</td><td>{brl(d.cobrado)}</td><td>{brl(d.valor_pela_regra_hoje)}</td>
                  <td>{brl(d.diferenca_hoje)}</td>
                  <td>{d.componentes.filter((c) => Number(c.valor) !== 0).map((c) => (
                    <div key={c.ref}><button className="link" onClick={() => abrir(c.ref)}>{c.nome}</button> {brl(c.valor)}
                      <span className="mudo"> · {c.quem_resolve}</span></div>
                  ))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}</Estado>
      </div>
    </section>
  );
}

function Contestacoes({ org, versao, abrir }: { org: string; versao: number; abrir: (r: string) => void }) {
  const cs = useCarga(() => api<Contestacao[]>(`/api/orgs/${org}/contestacoes`), [org, versao]);
  return (
    <section className="painel">
      <h2>Contestações</h2>
      <Estado c={cs}>{(xs) => xs.length === 0 ? <p className="mudo">Nenhuma contestação. Para contestar, use o link ao lado de cada linha na Visão geral.</p> : (
        <table>
          <thead><tr><th>Quando</th><th>O quê</th><th>Motivo</th><th>Situação</th></tr></thead>
          <tbody>
            {xs.map((c) => (
              <tr key={c.id}>
                <td>{data(c.criada_em)}</td>
                <td><button className="link" onClick={() => abrir(c.ref)}>{c.ref}</button></td>
                <td>{c.motivo}</td><td><SeloStatus s={c.situacao} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}</Estado>
    </section>
  );
}

function MemoriaAba({ refInicial }: { refInicial: string }) {
  const [ref, setRef] = useState(refInicial);
  const [campo, setCampo] = useState(refInicial);
  return (
    <section>
      <div className="painel linha-acoes">
        <input className="largo" value={campo} placeholder="uma referência, ex.: linha:…/L1" aria-label="Referência"
               onChange={(e) => setCampo(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") setRef(campo.trim()); }} />
        <button onClick={() => setRef(campo.trim())}>Abrir</button>
      </div>
      {ref ? <Memoria inicial={ref} /> : <p className="mudo">Abra uma linha da prévia ou de uma nota para ver de onde vem cada número.</p>}
    </section>
  );
}
