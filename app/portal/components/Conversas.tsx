"use client";
// Conversas com o agente (D4). O mesmo componente serve ao RH (workspace) e à operação (Studio): o que muda é o
// que a API devolve para cada um. O RH não vê confiança, método nem as afirmações; a operação vê de onde veio
// cada número e pode responder ou encerrar. Ninguém aprova nada por aqui: aprovação é na tela de Operações.
import { useEffect, useState } from "react";
import { Botao, Erro, Estado, Selo, SeloStatus, useAcao, useCarga } from "@/components/ui";
import { api, conceito, dataHora, valorDoFato } from "@/lib/api";
import {
  ehDaOperacao, type MensagemOperacao, type Conversa, type ConversaResumo, type EventoTrilha, type Mensagem, type RespostaMensagem, type Usuario,
} from "@/lib/tipos";

export function Conversas({ org, usuario, versao, mudou, abrirRef }: {
  org: string; usuario: Usuario; versao: number; mudou: () => void; abrirRef?: (r: string) => void;
}) {
  const lista = useCarga(() => api<ConversaResumo[]>(`/api/conversas?org_id=${encodeURIComponent(org)}`), [org, versao]);
  const [aberta, setAberta] = useState<string | null>(null);
  const [nova, setNova] = useState(false);
  const clienteEscreve = usuario.papeis.includes("rh") || usuario.papeis.includes("financeiro");

  useEffect(() => {
    if (lista.dados && !aberta && lista.dados.length > 0) setAberta(lista.dados[0].id);
  }, [lista.dados, aberta]);
  useEffect(() => { setAberta(null); }, [org]);

  return (
    <section className="duas-colunas">
      <div className="painel lista-conversas">
        <div className="topo"><h2>Conversas</h2>
          {clienteEscreve && !usuario.interno && <button onClick={() => { setNova(true); setAberta(null); }}>Nova</button>}</div>
        <Estado c={lista}>{(cs) => cs.length === 0
          ? <p className="mudo">Nenhuma conversa. {usuario.interno ? "" : "Quando algo precisar de você, a Medipreço escreve aqui."}</p>
          : <>{cs.map((c) => (
            <button key={c.id} className={c.id === aberta ? "ativa" : ""} onClick={() => { setAberta(c.id); setNova(false); }}>
              <strong>{c.assunto}</strong>
              <div className="mudo">{c.iniciada_por === "agente" ? "iniciada pela Medipreço" : "iniciada por você"} · {dataHora(c.atualizada_em)}</div>
              <SeloStatus s={c.status} />
            </button>))}</>}
        </Estado>
      </div>
      <div>
        {nova && <NovaConversa aoCriar={(c) => { setNova(false); setAberta(c.id); mudou(); lista.recarregar(); }} />}
        {!nova && aberta && <Fio cid={aberta} usuario={usuario} versao={versao} mudou={() => { mudou(); lista.recarregar(); }} abrirRef={abrirRef} />}
        {!nova && !aberta && <p className="mudo painel">Escolha uma conversa.</p>}
      </div>
    </section>
  );
}

function NovaConversa({ aoCriar }: { aoCriar: (c: Conversa) => void }) {
  const [texto, setTexto] = useState("");
  const a = useAcao();
  async function enviar() {
    const r = await a.rodar(() => api<RespostaMensagem>("/api/conversas", { body: { texto: texto.trim() } }));
    if (r) aoCriar(r.conversa);
  }
  return (
    <div className="painel">
      <h2>Nova conversa</h2>
      <p className="mudo">Pergunte sobre a fatura, a prévia ou um arquivo enviado. Valores na resposta vêm sempre do cálculo,
        com a fonte; pedidos de mudança passam por pessoas da Medipreço.</p>
      <textarea value={texto} onChange={(e) => setTexto(e.target.value)} rows={3} aria-label="Mensagem"
                placeholder="Ex.: por que a nota de outubro veio com 737 vidas se temos 718?" />
      {a.rodando && <p role="status">Consultando os dados da sua empresa…</p>}
      {a.erro && <Erro texto={a.erro} />}
      <div className="linha-acoes direita"><Botao primario onClick={enviar} rodando={a.rodando} desabilitado={!texto.trim()}>Enviar</Botao></div>
    </div>
  );
}

function Fio({ cid, usuario, versao, mudou, abrirRef }: {
  cid: string; usuario: Usuario; versao: number; mudou: () => void; abrirRef?: (r: string) => void;
}) {
  const conv = useCarga(() => api<Conversa>(`/api/conversas/${cid}`), [cid, versao]);
  const [texto, setTexto] = useState("");
  const [encerrar, setEncerrar] = useState(false);
  const [verTrilha, setVerTrilha] = useState(false);
  const a = useAcao();
  const operacao = usuario.papeis.includes("operacao");
  const cliente = !usuario.interno && (usuario.papeis.includes("rh") || usuario.papeis.includes("financeiro"));

  async function enviar() {
    const r = cliente
      ? await a.rodar(() => api<RespostaMensagem>(`/api/conversas/${cid}/mensagens`, { body: { texto: texto.trim() } }))
      : await a.rodar(() => api<Conversa>(`/api/studio/conversas/${cid}/responder`, { body: { texto: texto.trim(), encerrar } }));
    if (r) { setTexto(""); setEncerrar(false); conv.recarregar(); mudou(); }
  }

  return (
    <Estado c={conv}>{(c) => (
      <div className="painel">
        <div className="topo">
          <div><h2>{c.assunto}</h2>
            <span className="mudo">{c.id} · <SeloStatus s={c.status} />{c.workflow ? ` · fluxo ${c.workflow}` : ""}</span></div>
          <div className="linha-acoes">
            {c.ref && abrirRef && <button className="link" onClick={() => abrirRef(c.ref!)}>abrir {c.ref}</button>}
            {c.cadeia && <button onClick={() => setVerTrilha(!verTrilha)}>{verTrilha ? "Esconder" : "Ver"} o que aconteceu</button>}
          </div>
        </div>
        {verTrilha && c.cadeia && <Trilha cadeia={c.cadeia} />}
        <div className="chat" aria-live="polite">
          {c.mensagens.map((m) => <Balao key={m.id} m={m} />)}
        </div>
        {(cliente || operacao) && c.status !== "encerrada" && (
          <div style={{ marginTop: 12 }}>
            <textarea value={texto} onChange={(e) => setTexto(e.target.value)} rows={3} aria-label="Resposta"
                      placeholder={cliente ? "Escreva para a Medipreço" : "Resposta da operação (vai para o cliente como está)"} />
            {cliente && a.rodando && <p role="status">Consultando os dados da sua empresa…</p>}
            {a.erro && <Erro texto={a.erro} />}
            <div className="linha-acoes direita">
              {operacao && !cliente && (
                <label className="linha-acoes"><input type="checkbox" checked={encerrar} onChange={(e) => setEncerrar(e.target.checked)} /> encerrar a conversa</label>
              )}
              <Botao primario onClick={enviar} rodando={a.rodando} desabilitado={!texto.trim()}>Enviar</Botao>
            </div>
          </div>
        )}
      </div>
    )}</Estado>
  );
}

// Revisão do D4, ponto 4: em cada mensagem, a operação vê se houve IA ou só código.
function origem(m: MensagemOperacao): { texto: string; ia: boolean } | null {
  const d = m.dados ?? {};
  if (m.autor_tipo === "cliente" && d.metodo) {
    if (d.metodo.replace("aws_agentcore:", "") === "regras") return { texto: "intenção por regras (código, sem IA)", ia: false };
    if (d.metodo === "jev") return { texto: "intenção pelo Jev", ia: true };
    return { texto: `intenção por IA (${d.metodo.replace("llm:", "")})`, ia: true };
  }
  if (d.redacao === "template") {
    const motivos: Record<string, string> = { consulta_deterministica: "resposta direta da ferramenta",
      falha_llm: "falha na chamada ao modelo", sem_cliente: "modelo indisponível neste fluxo",
      reprovado: "o verificador recusou a redação do modelo", personalizacao_desligada: "personalização desligada" };
    const motivo = motivos[d.motivo_redacao ?? ""];
    return { texto: "texto de template com números do código (sem IA)" + (motivo ? " · " + motivo : ""), ia: false };
  }
  if (d.redacao) return { texto: `tom reescrito por IA (${d.redacao.replace("llm:", "")}), números e sentido conferidos pelo verificador`, ia: true };
  return null;
}

const QUEM: Record<string, string> = { agente: "Medipreço (assistente)", operacao: "Medipreço (equipe)", cliente: "Você", sistema: "Sistema" };

function Balao({ m }: { m: Mensagem }) {
  const [detalhe, setDetalhe] = useState(false);
  return (
    <div className={`balao ${m.autor_tipo}`}>
      {m.texto}
      <div className="meta">
        {ehDaOperacao(m) && m.autor_tipo === "cliente" ? m.autor : QUEM[m.autor_tipo] ?? m.autor_tipo} · {dataHora(m.criada_em)}
        {ehDaOperacao(m) && m.intencao && <> · intenção <strong>{m.intencao}</strong>{m.confianca !== null ? ` (${m.confianca.toFixed(2)})` : ""}</>}
        {ehDaOperacao(m) && m.flags.injecao && <> · <span className="erro">tentativa de instrução</span></>}
        {ehDaOperacao(m) && m.flags.dado_saude && <> · <span className="erro">dado de saúde (não guardado, não vai para LLM)</span></>}
        {ehDaOperacao(m) && origem(m) && <> · <span className={origem(m)!.ia ? "selo-ia" : "selo-codigo"}>{origem(m)!.texto}</span></>}
        {ehDaOperacao(m) && (m.dados?.afirmacoes?.length ?? 0) > 0 && (
          <> · <button className="link" onClick={() => setDetalhe(!detalhe)}>{detalhe ? "esconder" : "de onde vem cada número"}</button></>
        )}
      </div>
      {detalhe && ehDaOperacao(m) && m.dados?.afirmacoes && (
        <div className="fontes"><table>
          <thead><tr><th>Conceito</th><th>Valor</th><th>Origem</th></tr></thead>
          <tbody>{m.dados.afirmacoes.map((f) => (
            <tr key={f.id}><td>{conceito(["execucao", "na_emissao", "na_extracao", "contestacao", "lote_suspeito"].includes(f.id) ? f.id : f.conceito)}</td>
              <td>{valorDoFato(f.valor, f.unidade)}</td>
              <td><details><summary>{f.fonte.length < 36 ? f.fonte : conceito(f.fonte.split(":")[0])}</summary>
                <code>{f.fonte}</code><br />Marcador <code>{f.id}</code></details></td></tr>
          ))}</tbody>
        </table></div>
      )}
      {ehDaOperacao(m) && m.dados?.ferramentas && m.dados.ferramentas.length > 0 && (
        <div className="meta">ferramentas: {m.dados.ferramentas.join(", ")}</div>
      )}
    </div>
  );
}

export function Trilha({ cadeia }: { cadeia: string }) {
  const t = useCarga(() => api<EventoTrilha[]>(`/api/trilha/${cadeia}`), [cadeia]);
  return (
    <div className="painel">
      <h3>Rastro de {cadeia}</h3>
      <Estado c={t}>{(es) => es.length === 0 ? <p className="mudo">Nada registrado.</p> : (
        <ol className="trilha-tempo">
          {es.map((e) => (
            <li key={e.id}>
              <strong>{e.tipo.replaceAll("_", " ")}</strong> <span className="mudo">· {dataHora(e.criada_em)}{e.autor ? ` · ${e.autor}` : ""}</span>
              <div>{e.descricao}</div>
              {e.tipo === "previa_recalculada" && <Selo n="apurado" texto="prévia recalculada" />}
            </li>
          ))}
        </ol>
      )}</Estado>
    </div>
  );
}
