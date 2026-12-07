"use client";
import { useEffect, useState } from "react";
import { Conversas, Trilha } from "@/components/Conversas";
import { conceito } from "@/lib/api";
import { Memoria } from "@/components/Memoria";
import {
  Botao, Erro, Estado, LegendaNaturezas, Modal, ModalTexto, Selo, SeloStatus, useAcao, useCarga,
} from "@/components/ui";
import { api, brl, data, dataHora } from "@/lib/api";
import { PortalShell } from "@/components/PortalShell";
import { VisaoOperacional, type AbaStudio } from "./VisaoOperacional";
import "./studio.css";
import { useUsuario } from "@/lib/sessao";
import {
  CENARIOS_PAGAMENTO, type Ajuste, type Atividade, type CenarioPagamento, type ChamadaAgente, type Divergencia, type Fatura,
  type Fechamento, type Janela, type Metricas, type Operacao, type Pendencia, type RespostaRetroativo,
  type ExecucaoTick, type ResultadoTick, type Simulacao, type StatusAgendador, type Usuario,
} from "@/lib/tipos";

// Studio da Medipreço. Tudo é proposto por identificadores; nenhum campo de valor em dinheiro existe aqui.
const SECOES = [
  { id: "visao", label: "Visão operacional", icone: "inicio", abas: [["visao", "Visão operacional"]] },
  { id: "atendimento", label: "Atendimento", icone: "conversa", abas: [["conversas", "Conversas"], ["fila", "Fila de trabalho"]] },
  { id: "aprovacoes", label: "Aprovações", icone: "escudo", abas: [["operacoes", "Operações do agente"], ["ajustes", "Ajustes"]] },
  { id: "financeiro", label: "Financeiro", icone: "financeiro", abas: [["fechamentos", "Fechamentos"], ["faturas", "Faturas e pagamentos"], ["conciliacao", "Conciliação"]] },
  { id: "comercial", label: "Comercial", icone: "comercial", abas: [["simulador", "Simulador comercial"]] },
  { id: "agente", label: "Monitoramento do agente", icone: "monitor", abas: [["agente", "Agente: uso e custo"]] },
] satisfies { id: string; label: string; icone: string; abas: [AbaStudio, string][] }[];

type Ctx = { u: Usuario; org: string; contratos: string[]; versao: number; mudou: () => void; abrir: (r: string) => void;
  papel: (p: string) => boolean };

export default function Studio() {
  const u = useUsuario();
  const [filtroOrg, setOrg] = useState("");
  const [aba, setAba] = useState<AbaStudio>("visao");
  const [versao, setVersao] = useState(0);
  const [ref, setRef] = useState<string | null>(null);

  if (!u) return <main><p className="mudo" role="status">Carregando…</p></main>;
  if (!u.interno) return <main><p>Esta área é da Medipreço. <a href="/workspace/">Ir para o seu workspace</a></p></main>;

  const org = filtroOrg || u.orgs[0]?.org_id || "";
  const secao = SECOES.find((s) => s.abas.some(([id]) => id === aba))!;
  function ir(proxima: AbaStudio, empresa?: string) {
    if (empresa) setOrg(empresa);
    setRef(null);
    setAba(proxima);
  }

  const ctx: Ctx = {
    u, org, versao, contratos: u.orgs.find((o) => o.org_id === org)?.contratos ?? [],
    mudou: () => setVersao((v) => v + 1), abrir: setRef, papel: (p) => (u.papeis as string[]).includes(p),
  };
  return (
    <PortalShell usuario={u} titulo="Medipreço Studio" subtitulo="Operação, faturamento e atendimento com IA"
      itens={SECOES} ativo={secao.id} onSelecionar={(id) => ir(SECOES.find((s) => s.id === id)!.abas[0][0])}
      acoes={<div className="studio-contexto">
        <select value={aba === "visao" ? filtroOrg : org} onChange={(e) => { setOrg(e.target.value); setRef(null); }} aria-label="Empresa">
          {aba === "visao" && <option value="">Todas as empresas</option>}
          {u.orgs.map((o) => <option key={o.org_id} value={o.org_id}>{o.nome}</option>)}
        </select>
        <a href="/workspace/">Ver como o cliente</a>
      </div>}>
      {secao.abas.length > 1 && <nav className="studio-subnav" aria-label={secao.label}>
        {secao.abas.map(([id, titulo]) => <button key={id} aria-current={id === aba ? "page" : undefined}
          onClick={() => ir(id)}>{titulo}</button>)}
      </nav>}
      {aba === "visao" && <VisaoOperacional usuario={u} filtro={filtroOrg} ir={ir} abrir={setRef} />}
      <Modal aberto={ref !== null} titulo="Memória de cálculo" aoFechar={() => setRef(null)}>
        {ref && <Memoria inicial={ref} />}
      </Modal>
      {org && <div key={org}>
        {aba === "fila" && <Fila {...ctx} />}
        {aba === "operacoes" && <Operacoes {...ctx} />}
        {aba === "conversas" && <Conversas org={org} usuario={u} versao={versao} mudou={ctx.mudou} abrirRef={setRef} />}
        {aba === "fechamentos" && <Fechamentos {...ctx} />}
        {aba === "faturas" && <Faturas {...ctx} />}
        {aba === "ajustes" && <Ajustes {...ctx} />}
        {aba === "conciliacao" && <Conciliacao {...ctx} />}
        {aba === "simulador" && <Simulador {...ctx} />}
        {aba === "agente" && <Agente {...ctx} />}
      </div>}
    </PortalShell>
  );
}

// ---------------------------------------------------------------- fila: atividades, pendências e o relógio do agente
function Fila({ org, versao, mudou, abrir, papel }: Ctx) {
  const atv = useCarga(() => api<Atividade[]>("/api/atividades").then((xs) => xs.filter((a) => a.org_id === org)), [org, versao]);
  const pend = useCarga(() => api<Pendencia[]>("/api/pendencias").then((xs) => xs.filter((p) => p.org_id === org)), [org, versao]);
  const tick = useAcao();
  const [resTick, setResTick] = useState<ResultadoTick | null>(null);
  const relogio = useCarga(() => api<StatusAgendador>("/api/studio/agente/agendador"), [versao]);
  const [liberar, setLiberar] = useState<string | null>(null);

  return (
    <section>
      {papel("operacao") && (
        <div className="painel">
          <div className="topo">
            <div><h2>Relógio do agente</h2>
              <p className="mudo">Roda sozinho, sem ninguém pedir: lembrete ao RH depois de 24 h sem resposta, escalonamento
                2 dias antes da janela e aviso de pré-fechamento. Cada aviso tem chave única, então rodar de novo não duplica.</p></div>
            <Botao onClick={async () => {
                     const r = await tick.rodar(() => api<ExecucaoTick>("/api/studio/agente/tick", { body: {} }));
                     if (r?.resultado) { setResTick(r.resultado); mudou(); }
                   }}
                   rodando={tick.rodando}>Rodar agora</Botao>
          </div>
          <Estado c={relogio}>{(st) => (
            <p className="mudo" role="status">
              {st.ativo ? `Agendador ligado: a cada ${st.intervalo_segundos} s.` : "Agendador desligado neste ambiente (só à mão)."}
              {" "}Execuções: {st.execucoes}{st.ultima_fim ? ` · última em ${dataHora(st.ultima_fim)} (${st.ultima_origem === "manual" ? "à mão" : "agendador"})` : ""}
              {st.ultimo_erro ? ` · último erro: ${st.ultimo_erro}` : ""}
            </p>
          )}</Estado>
          {tick.erro && <Erro texto={tick.erro} />}
          {resTick && <p className="mudo" role="status">Lembretes: {resTick.lembretes.length} · escalonados: {resTick.escalonados.length} · avisos de pré-fechamento: {resTick.previas.length}</p>}
        </div>
      )}
      <div className="painel">
        <h2>Atividades abertas</h2>
        <Estado c={atv}>{(xs) => xs.length === 0 ? <p className="mudo">Nada aberto para esta empresa.</p> : (
          <table>
            <thead><tr><th>Quando</th><th>Para</th><th>O quê</th><th>Prazo</th><th>Assunto</th></tr></thead>
            <tbody>{xs.map((a) => (
              <tr key={a.id}>
                <td>{data(a.criada_em)}</td><td>{a.para}</td>
                <td><strong>{a.titulo}</strong><div className="mudo">{a.detalhe}</div></td>
                <td>{a.prazo ? data(a.prazo) : "—"}</td>
                <td>{a.ref ? <button className="link" onClick={() => abrir(a.ref!)}>{a.ref}</button> : "—"}</td>
              </tr>))}
            </tbody>
          </table>
        )}</Estado>
      </div>
      <div className="painel">
        <h2>Pendências da empresa</h2>
        <Estado c={pend}>{(xs) => xs.length === 0 ? <p className="mudo">Nenhuma pendência aberta.</p> : (
          <table>
            <thead><tr><th>Quando</th><th>Tipo</th><th>Assunto</th><th>Detalhe</th><th /></tr></thead>
            <tbody>{xs.map((p) => (
              <tr key={p.id}>
                <td>{data(p.criada_em)}</td><td>{p.tipo.replaceAll("_", " ")}</td>
                <td>{p.ref ? <button className="link" onClick={() => abrir(p.ref!)}>{p.titulo}</button> : p.titulo}</td>
                <td>{p.detalhe}</td>
                <td>{p.tipo === "lote_suspeito" && p.ref && papel("operacao") && (
                  <button onClick={() => setLiberar(p.ref!.replace("lote:", ""))}
                          title="Use só depois de o cliente confirmar que o arquivo está certo">Liberar quarentena</button>
                )}</td>
              </tr>))}
            </tbody>
          </table>
        )}</Estado>
      </div>
      <ModalTexto aberto={liberar !== null} titulo={`Liberar o lote ${liberar ?? ""}`} rotulo="Por que liberar?"
                  ajuda="O lote passa a contar no valor apurado. Anular nunca é automático: só por operação aprovada por duas pessoas."
                  confirmar="Liberar" aoFechar={() => setLiberar(null)}
                  enviar={async (motivo) => { const r = await api<unknown>(`/api/studio/lotes/${liberar}/liberar`, { body: { motivo } }); mudou(); return r ?? true; }} />
    </section>
  );
}

// ---------------------------------------------------------------- operações preparadas pelo agente (quatro olhos)
function Operacoes({ org, versao, mudou, abrir, papel, u }: Ctx) {
  const ops = useCarga(() => api<Operacao[]>("/api/studio/operacoes").then((xs) => xs.filter((o) => o.org_id === org)), [org, versao]);
  const sol = useAcao();
  const [decidir, setDecidir] = useState<{ op: Operacao; aprovar: boolean } | null>(null);
  const [trilha, setTrilha] = useState<string | null>(null);
  const [resultado, setResultado] = useState<Operacao | null>(null);

  return (
    <section>
      <div className="painel">
        <h2>Operações preparadas pelo agente</h2>
        <p className="mudo">O agente só prepara. Uma pessoa da operação solicita e outra, com papel de aprovador, aprova ou
          rejeita; quem solicitou não pode aprovar (o banco também barra).</p>
        {sol.erro && <Erro texto={sol.erro} />}
        <Estado c={ops}>{(xs) => xs.length === 0 ? <p className="mudo">Nenhuma operação para esta empresa.</p> : (
          <table>
            <thead><tr><th>Operação</th><th>Motivo e evidência</th><th>Impacto na competência</th><th>Situação</th><th /></tr></thead>
            <tbody>{xs.map((o) => (
              <tr key={o.id}>
                <td><strong>{o.tipo.replaceAll("_", " ")}</strong><div><button className="link" onClick={() => abrir(o.ref)}>{o.ref}</button></div>
                  <div className="mudo">{o.id}</div></td>
                <td>{o.motivo}<div className="mudo">intenção {o.evidencia.intencao} por {o.evidencia.metodo}
                  {o.evidencia.resposta_de ? `, resposta de ${o.evidencia.resposta_de}` : ""}</div></td>
                <td>{o.impacto.competencia && <>
                  <div>{o.impacto.quantidade_com_o_lote} → {o.impacto.quantidade_sem_o_lote} vidas</div>
                  <div><Selo n="projecao" texto={brl(o.impacto.total_com_o_lote)} /> → <Selo n="apurado" texto={brl(o.impacto.total_sem_o_lote)} /></div>
                  {o.impacto.atravessa && <div className="mudo">atravessa a {o.impacto.atravessa}</div>}
                </>}</td>
                <td><SeloStatus s={o.status} />
                  <div className="mudo">proposta por {o.proposta_por}{o.solicitada_por ? `; solicitada por ${o.solicitada_por}` : ""}
                    {o.decidida_por ? `; decidida por ${o.decidida_por}` : ""}</div>
                  {o.decisao_motivo && <div className="mudo">“{o.decisao_motivo}”</div>}</td>
                <td className="linha-acoes">
                  {o.status === "proposta" && papel("operacao") && (
                    <Botao rodando={sol.rodando} onClick={async () => { const r = await sol.rodar(() => api<Operacao>(`/api/studio/operacoes/${o.id}/solicitar`, { body: {} })); if (r) mudou(); }}>Solicitar aprovação</Botao>
                  )}
                  {o.status === "solicitada" && papel("aprovador") && <>
                    <Botao primario desabilitado={o.solicitada_por === u.usuario_id} titulo={o.solicitada_por === u.usuario_id ? "Quem solicitou não pode aprovar" : undefined}
                           onClick={() => setDecidir({ op: o, aprovar: true })}>Aprovar</Botao>
                    <Botao perigo desabilitado={o.solicitada_por === u.usuario_id} onClick={() => setDecidir({ op: o, aprovar: false })}>Rejeitar</Botao>
                  </>}
                  <button onClick={() => setTrilha(trilha === o.cadeia ? null : o.cadeia)}>Rastro</button>
                </td>
              </tr>))}
            </tbody>
          </table>
        )}</Estado>
      </div>
      {resultado?.previa && (
        <div className="painel" role="status">
          <h2>Operação {resultado.id} executada: prévia recalculada</h2>
          <table>
            <thead><tr><th>Contrato</th><th>Competência</th><th>Apurado antes</th><th>Apurado depois</th><th>Projeção antes</th><th>Projeção depois</th></tr></thead>
            <tbody>{resultado.previa.map((p) => (
              <tr key={p.contrato_id + p.competencia}>
                <td>{p.contrato_id}</td><td>{p.competencia}</td><td>{brl(p.confirmado_antes)}</td><td>{brl(p.confirmado_depois)}</td>
                <td>{brl(p.projecao_antes)}</td><td>{p.projecao_depois === null ? "sem projeção (nada em quarentena)" : brl(p.projecao_depois)}</td>
              </tr>))}
            </tbody>
          </table>
        </div>
      )}
      {trilha && <Trilha cadeia={trilha} />}
      <ModalTexto aberto={decidir !== null}
                  titulo={decidir ? `${decidir.aprovar ? "Aprovar" : "Rejeitar"} ${decidir.op.tipo.replaceAll("_", " ")} (${decidir.op.ref})` : ""}
                  rotulo={decidir?.aprovar ? "Motivo da aprovação (fica no rastro)" : "Motivo da rejeição (o cliente recebe uma resposta)"}
                  ajuda={decidir?.aprovar ? "Ao aprovar, o lote é anulado, a pendência é resolvida e a prévia é recalculada. Não há como desfazer pela tela." : undefined}
                  confirmar={decidir?.aprovar ? "Aprovar e executar" : "Rejeitar"} aoFechar={() => setDecidir(null)}
                  enviar={async (motivo) => {
                    const d = decidir!;
                    const r = await api<Operacao>(`/api/studio/operacoes/${d.op.id}/${d.aprovar ? "aprovar" : "rejeitar"}`, { body: { motivo } });
                    if (d.aprovar) { setResultado(r); setTrilha(r.cadeia); }
                    mudou();
                    return r;
                  }} />
    </section>
  );
}

// ---------------------------------------------------------------- fechamentos: janela, bloqueios e quatro olhos
function Fechamentos({ contratos, versao, mudou, abrir, papel, u }: Ctx) {
  const [comp, setComp] = useState(u.hoje?.slice(0, 7) ?? "");
  const fs = useCarga(() => api<Fechamento[]>("/api/studio/fechamentos").then((xs) => xs.filter((f) => contratos.includes(f.contrato_id))), [contratos, versao]);
  const a = useAcao();
  const [aviso, setAviso] = useState<string | null>(null);

  return (
    <section>
      <div className="painel">
        <h2>Janela de fechamento</h2>
        <LegendaNaturezas />
        <div className="linha-acoes"><label className="linha-acoes">Competência
          <input value={comp} onChange={(e) => setComp(e.target.value)} placeholder="AAAA-MM" pattern="\d{4}-\d{2}" /></label></div>
        {/^\d{4}-\d{2}$/.test(comp) && contratos.map((c) => <LinhaJanela key={c + comp + versao} contrato={c} comp={comp} papel={papel}
                                                                          aoPropor={() => { setAviso(null); mudou(); }} />)}
      </div>
      {aviso && <p className="painel" role="status">{aviso}</p>}
      {a.erro && <Erro texto={a.erro} />}
      <div className="painel">
        <h2>Fechamentos</h2>
        <Estado c={fs}>{(xs) => xs.length === 0 ? <p className="mudo">Nenhum fechamento proposto para esta empresa.</p> : (
          <table>
            <thead><tr><th>Fechamento</th><th>Competência</th><th>Total</th><th>Situação</th><th>Hipóteses assinadas</th><th /></tr></thead>
            <tbody>{xs.map((f) => (
              <tr key={f.id}>
                <td><button className="link" onClick={() => abrir(f.ref)}>{f.id}</button></td>
                <td>{f.competencia}</td>
                <td>{brl(f.total)} {f.status === "aprovado" ? <Selo n="fechado" /> : <Selo n="apurado" texto="aguardando aprovação" />}</td>
                <td><SeloStatus s={f.status} /> <span className="mudo">por {f.proposto_por}{f.aprovado_por ? `, aprovado por ${f.aprovado_por}` : ""}</span></td>
                <td className="mudo">{Object.entries(f.params_hipotese_assinados).map(([k, v]) => `${k}=${String(v)}`).join(", ") || "nenhuma"}</td>
                <td className="linha-acoes">
                  {f.status === "proposto" && papel("aprovador") && (
                    <Botao primario rodando={a.rodando} onClick={async () => { const r = await a.rodar(() => api<Fechamento>(`/api/studio/fechamentos/${f.id}/aprovar`,
                      { body: { hipoteses_assinadas: f.params_hipotese_assinados } })); if (r) mudou(); }}>Aprovar e congelar</Botao>
                  )}
                  {f.status === "aprovado" && papel("operacao") && <>
                    <Botao rodando={a.rodando} onClick={async () => { const r = await a.rodar(() => api<Fatura[]>("/api/studio/faturas", { body: { fechamento_id: f.id } }));
                      if (r) { setAviso(`${r.length} fatura(s) emitida(s) pelo emissor simulado: ${r.map((x) => x.nota_numero).join(", ")}.`); mudou(); } }}>Emitir fatura</Botao>
                    <Botao rodando={a.rodando} onClick={async () => { const r = await a.rodar(() => api<RespostaRetroativo>("/api/studio/ajustes/retroativo", { body: { fechamento_id: f.id } }));
                      if (r) { setAviso(r.ajuste ? `Ajuste ${r.ajuste.id} proposto: ${brl(r.ajuste.valor)}.` : r.mensagem ?? "Nada a ajustar."); mudou(); } }}>Propor retroativo</Botao>
                  </>}
                </td>
              </tr>))}
            </tbody>
          </table>
        )}</Estado>
      </div>
    </section>
  );
}

function LinhaJanela({ contrato, comp, papel, aoPropor }: { contrato: string; comp: string; papel: (p: string) => boolean; aoPropor: () => void }) {
  const j = useCarga(() => api<Janela>(`/api/studio/fechamentos/janela/${contrato}/${comp}`), [contrato, comp]);
  const a = useAcao();
  return (
    <div className="pendencia">
      <Estado c={j}>{(x) => (
        <div className="topo">
          <div>
            <strong>{contrato} · {comp}</strong> {x.aberta ? <SeloStatus s="aberta" /> : <span className="mudo">abre em {dataHora(x.abre_em)}</span>}
            {x.status === "hipotese" && <> <Selo n="hipotese" /></>}
            <div className="mudo">{x.regra} ({x.fonte})</div>
            {x.bloqueios.length > 0 && <ul className="erro">{x.bloqueios.map((b) => <li key={b}>{b}</li>)}</ul>}
          </div>
          {papel("operacao") && (
            <Botao rodando={a.rodando} desabilitado={!x.aberta || x.bloqueios.length > 0}
                   titulo={!x.aberta ? "A janela ainda não abriu" : x.bloqueios.length ? "Resolva os bloqueios antes" : undefined}
                   onClick={async () => { const r = await a.rodar(() => api<Fechamento>("/api/studio/fechamentos", { body: { contrato_id: contrato, competencia: comp } })); if (r) aoPropor(); }}>
              Propor fechamento</Botao>
          )}
        </div>
      )}</Estado>
      {a.erro && <Erro texto={a.erro} />}
    </div>
  );
}

// ---------------------------------------------------------------- faturas e pagamentos simulados
function Faturas({ org, versao, mudou, abrir, papel }: Ctx) {
  const fs = useCarga(() => api<Fatura[]>(`/api/orgs/${org}/faturas`), [org, versao]);
  const [pagar, setPagar] = useState<Fatura | null>(null);
  return (
    <section className="painel">
      <h2>Faturas e recebimentos</h2>
      <p className="mudo">Emissão, cobrança e banco são adaptadores simulados: o fluxo é real (fechamento aprovado → nota → recebimento
        → conciliação), os números de nota e pagamentos não são. O kit não traz pagamentos, então nada aqui é histórico.</p>
      <Estado c={fs}>{(xs) => xs.length === 0 ? <p className="mudo">Nenhuma fatura. Emita a partir de um fechamento aprovado.</p> : (
        <table>
          <thead><tr><th>Nota</th><th>Competência</th><th>Tomador</th><th>Valor</th><th>Recebido</th><th>Saldo</th><th>Situação</th><th /></tr></thead>
          <tbody>{xs.map((f) => (
            <tr key={f.id}>
              <td>{f.nota_numero} <Selo n="simulado" /></td>
              <td><button className="link" onClick={() => abrir(f.fechamento_ref)}>{f.competencia}</button></td>
              <td>{f.tomador_cnpj}</td><td>{brl(f.valor)} <Selo n="fechado" /></td><td>{brl(f.recebido)}</td><td>{brl(f.saldo)}</td>
              <td><SeloStatus s={f.situacao} /></td>
              <td>{papel("operacao") && <button onClick={() => setPagar(f)}>Simular recebimento</button>}</td>
            </tr>))}
          </tbody>
        </table>
      )}</Estado>
      <ModalPagamento f={pagar} aoFechar={() => setPagar(null)} feito={mudou} />
    </section>
  );
}

const CENARIO: Record<CenarioPagamento, string> = {
  integral: "pagou o valor exato", parcial_metade: "pagou metade", duplicado: "pagou duas vezes", nao_pago: "não pagou",
};

function ModalPagamento({ f, aoFechar, feito }: { f: Fatura | null; aoFechar: () => void; feito: () => void }) {
  const [c, setC] = useState<CenarioPagamento>("integral");
  const a = useAcao();
  useEffect(() => { a.limpar(); setC("integral"); }, [f]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Modal aberto={f !== null} titulo={`Simular recebimento de ${f?.nota_numero ?? ""}`} aoFechar={aoFechar}>
      <fieldset className="campo">
        <legend>O que o banco simulado deve devolver</legend>
        {CENARIOS_PAGAMENTO.map((x) => (
          <label key={x} className="linha-acoes"><input type="radio" name="cenario" checked={c === x} onChange={() => setC(x)} /> {CENARIO[x]}</label>
        ))}
      </fieldset>
      <p className="mudo">Recebimento diferente do cobrado vira pendência e atividade para a operação; nada é cobrado ou devolvido sozinho.</p>
      {a.erro && <Erro texto={a.erro} />}
      <div className="linha-acoes direita">
        <button onClick={aoFechar} disabled={a.rodando}>Cancelar</button>
        <Botao primario rodando={a.rodando} onClick={async () => {
          const r = await a.rodar(() => api<Fatura>(`/api/studio/faturas/${f!.id}/simular-pagamento`, { body: { cenario: c } }));
          if (r) { feito(); aoFechar(); }
        }}>Simular</Botao>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- ajustes
function Ajustes({ contratos, versao, mudou, abrir, papel }: Ctx) {
  const as = useCarga(() => api<Ajuste[]>("/api/studio/ajustes").then((xs) => xs.filter((a) => contratos.includes(a.contrato_id))), [contratos, versao]);
  const a = useAcao();
  const [rejeitar, setRejeitar] = useState<Ajuste | null>(null);
  const [aplicar, setAplicar] = useState<Ajuste | null>(null);
  return (
    <section className="painel">
      <h2>Ajustes</h2>
      {a.erro && <Erro texto={a.erro} />}
      <Estado c={as}>{(xs) => xs.length === 0 ? <p className="mudo">Nenhum ajuste proposto.</p> : (
        <table>
          <thead><tr><th>Ajuste</th><th>Origem</th><th>Componente</th><th>Valor</th><th>Situação</th><th /></tr></thead>
          <tbody>{xs.map((x) => (
            <tr key={x.id}>
              <td><button className="link" onClick={() => abrir(x.ref)}>{x.id}</button></td>
              <td>{x.competencia_origem}</td><td>{x.componente}</td><td>{brl(x.valor)}</td>
              <td><SeloStatus s={x.status} />{x.nota_destino ? ` em ${x.nota_destino}` : ""}<div className="mudo">{x.motivo}</div></td>
              <td className="linha-acoes">
                {x.status === "proposto" && papel("aprovador") && <>
                  <Botao primario rodando={a.rodando} onClick={async () => { const r = await a.rodar(() => api<Ajuste>(`/api/studio/ajustes/${x.id}/aprovar`,
                    { body: { hipoteses_assinadas: x.hipoteses } })); if (r) mudou(); }}>Aprovar</Botao>
                  <button onClick={() => setRejeitar(x)}>Rejeitar</button>
                </>}
                {x.status === "aprovado" && papel("operacao") && <button onClick={() => setAplicar(x)}>Registrar nota de destino</button>}
              </td>
            </tr>))}
          </tbody>
        </table>
      )}</Estado>
      <ModalTexto aberto={rejeitar !== null} titulo={`Rejeitar ${rejeitar?.id ?? ""}`} rotulo="Motivo da rejeição" confirmar="Rejeitar"
                  aoFechar={() => setRejeitar(null)}
                  enviar={async (motivo) => { const r = await api<Ajuste>(`/api/studio/ajustes/${rejeitar!.id}/rejeitar`, { body: { motivo } }); mudou(); return r; }} />
      <ModalTexto aberto={aplicar !== null} titulo={`Em qual nota ${aplicar?.id ?? ""} entrou?`} rotulo="Identificador da nota" multilinha={false} minimo={2}
                  ajuda="A nota precisa ser do mesmo contrato e de competência posterior à origem; a API confere."
                  confirmar="Registrar" aoFechar={() => setAplicar(null)}
                  enviar={async (nota) => { const r = await api<Ajuste>(`/api/studio/ajustes/${aplicar!.id}/aplicar`, { body: { nota_id: nota } }); mudou(); return r; }} />
    </section>
  );
}

// ---------------------------------------------------------------- conciliação das notas do kit
function Conciliacao({ org, versao, mudou, abrir, papel }: Ctx) {
  const div = useCarga(() => api<Record<string, Divergencia[]>>(`/api/studio/conciliacao?org_id=${org}`).then((x) => x[org] ?? []), [org, versao]);
  const a = useAcao();
  return (
    <section className="painel">
      <h2>Conciliação das notas emitidas</h2>
      {a.erro && <Erro texto={a.erro} />}
      <Estado c={div}>{(ds) => (
        <table>
          <thead><tr><th>Nota</th><th>Linha</th><th>Cobrado</th><th>Regra hoje</th><th>Componentes</th></tr></thead>
          <tbody>{ds.map((d) => (
            <tr key={d.ref}>
              <td><button className="link" onClick={() => abrir(d.ref)}>{d.nota_id}</button></td>
              <td>{d.linha}</td><td>{brl(d.cobrado)}</td><td>{brl(d.valor_pela_regra_hoje)}</td>
              <td>{d.componentes.filter((c) => Number(c.valor) !== 0).map((c) => (
                <div key={c.ref} className="linha-acoes">
                  <button className="link" onClick={() => abrir(c.ref)}>{conceito(c.nome)}</button> {brl(c.valor)}
                  {papel("operacao") && (
                    <Botao rodando={a.rodando} onClick={async () => { const r = await a.rodar(() => api<Ajuste>("/api/studio/ajustes/conciliacao",
                      { body: { nota_id: d.nota_id, chave: d.linha, componente: c.nome } })); if (r) mudou(); }}>Propor ajuste</Botao>
                  )}
                </div>
              ))}</td>
            </tr>))}
          </tbody>
        </table>
      )}</Estado>
    </section>
  );
}

// ---------------------------------------------------------------- simulador comercial (só quantidades)
function Simulador({ contratos, org }: Ctx) {
  const [contrato, setContrato] = useState(contratos[0] ?? "");
  const [de, setDe] = useState(4900);
  const [ate, setAte] = useState(6000);
  const [passo, setPasso] = useState(50);
  const [pedido, setPedido] = useState({ contrato: contratos[0] ?? "", de: 4900, ate: 6000, passo: 50 });
  useEffect(() => { setContrato(contratos[0] ?? ""); setPedido((p) => ({ ...p, contrato: contratos[0] ?? "" })); }, [org]); // eslint-disable-line react-hooks/exhaustive-deps
  const s = useCarga(() => pedido.contrato
    ? api<Simulacao>(`/api/studio/simulador/${pedido.contrato}?de=${pedido.de}&ate=${pedido.ate}&passo=${pedido.passo}`)
    : Promise.reject(new Error("Esta empresa não tem contrato.")), [pedido]);
  return (
    <section>
      <div className="painel">
        <h2>Simulador comercial</h2>
        <p className="mudo">Só se escolhem quantidades de vidas. Preços, faixas e as leituras possíveis vêm do contrato versionado;
          o mesmo motor do faturamento faz a conta. Não é prévia nem cobrança.</p>
        <div className="linha-acoes">
          <select value={contrato} onChange={(e) => setContrato(e.target.value)} aria-label="Contrato">
            {contratos.map((c) => <option key={c}>{c}</option>)}
          </select>
          <label className="linha-acoes">de <input type="number" value={de} onChange={(e) => setDe(Number(e.target.value))} style={{ width: 90 }} /></label>
          <label className="linha-acoes">até <input type="number" value={ate} onChange={(e) => setAte(Number(e.target.value))} style={{ width: 90 }} /></label>
          <label className="linha-acoes">passo <input type="number" value={passo} onChange={(e) => setPasso(Number(e.target.value))} style={{ width: 70 }} /></label>
          <button className="primario" onClick={() => setPedido({ contrato, de, ate, passo })}>Simular</button>
        </div>
      </div>
      <Estado c={s}>{(x) => <ResultadoSimulacao s={x} />}</Estado>
    </section>
  );
}

function ResultadoSimulacao({ s }: { s: Simulacao }) {
  const alts = s.alternativas;
  const max = Math.max(...s.pontos.flatMap((p) => alts.map((a) => Number(p.totais[a] ?? 0))));
  return (
    <div className="painel">
      <div className="topo"><h2>{s.cliente} · {s.parametro}</h2>
        <span>usado hoje: <strong>{s.valor_usado}</strong> {s.status === "hipotese" && <Selo n="hipotese" />}</span></div>
      <p className="mudo">{s.fonte}. {s.aviso}</p>
      <p>Faixas: {s.faixas.map((f) => `${f.ate === null ? "acima" : `até ${f.ate.toLocaleString("pt-BR")}`}: ${brl(f.preco)}`).join(" · ")}</p>
      {alts.map((a) => (s.degraus[a] ?? []).filter((d) => d.vidas_mais_baratas).map((d) => (
        <p key={a + d.limite} className="erro">Leitura “{a}”: com {d.limite.toLocaleString("pt-BR")} vidas paga {brl(d.total_no_limite)} e com uma a mais
          paga {brl(d.total_logo_depois)}; só volta a passar em {d.volta_a_passar_em?.toLocaleString("pt-BR")} vidas
          ({d.vidas_mais_baratas} vidas mais baratas que no limite).</p>
      )))}
      <table>
        <thead><tr><th>Vidas</th>{alts.map((a) => <th key={a}>{a}</th>)}<th>Diferença</th><th style={{ width: "30%" }} /></tr></thead>
        <tbody>{s.pontos.map((p) => (
          <tr key={p.quantidade}>
            <td>{p.quantidade.toLocaleString("pt-BR")}</td>
            {alts.map((a) => <td key={a}>{brl(p.totais[a])}</td>)}
            <td>{brl(p.diferenca)}</td>
            <td>{alts.map((a, i) => (
              <div key={a} className={`barra${i ? " alt" : ""}`} style={{ width: `${(Number(p.totais[a] ?? 0) / max) * 100}%`, marginBottom: 2 }} title={`${a}: ${brl(p.totais[a])}`} />
            ))}</td>
          </tr>))}
        </tbody>
      </table>
    </div>
  );
}

// ---------------------------------------------------------------- agente: uso, tokens, custo e latência
// Revisão do D4, ponto 4: o que é IA e o que é código, do jeito que está implementado (api/agente.py).
const ONDE_HA_IA: [string, string, "não" | "opcional"][] = [
  ["Achar arquivo suspeito na chegada e pôr em quarentena", "regras em código (tamanho, retroatividade, composição)", "não"],
  ["Calcular prévia, projeção, notas e memória de cálculo", "Billing Core (código)", "não"],
  ["Decidir quando o agente fala: arquivo em análise, lembrete, escalonamento, pré-fechamento", "workflows em código, disparados por evento ou pelo agendador", "não"],
  ["Entender a mensagem do RH (intenção)", "regras primeiro; IA só com chave configurada e quando as regras ficam abaixo de 0,6 de confiança; dado de saúde nunca vai para IA", "opcional"],
  ["Decidir o que fazer com a intenção", "código: prepara a operação, abre contestação ou passa para uma pessoa", "não"],
  ["Escrever a resposta", "template em código, com cada número vindo de um fato de ferramenta", "não"],
  ["Reescrever o tom da resposta", "IA só com chave e só no arquivo em análise e na explicação de cobrança; o verificador confere, senão vai o template", "opcional"],
  ["Anular arquivo, liberar arquivo, ajustar valor, fechar", "pessoas, com quatro olhos", "não"],
];

function Agente({ versao, org }: Ctx) {
  const m = useCarga(() => api<Metricas>("/api/studio/agente/metricas"), [versao]);
  const ch = useCarga(() => api<ChamadaAgente[]>("/api/studio/agente/chamadas?limite=200").then((xs) => xs.filter((c) => c.org_id === org).slice(0, 40)), [versao, org]);
  return (
    <section>
      <div className="painel">
        <h2>Onde há IA e onde é código</h2>
        <table>
          <thead><tr><th>Interação</th><th>Quem faz</th><th>Usa IA?</th></tr></thead>
          <tbody>{ONDE_HA_IA.map(([o, quem, ia]) => (
            <tr key={o}><td>{o}</td><td>{quem}</td><td className={ia === "não" ? "selo-codigo" : "selo-ia"}>{ia}</td></tr>
          ))}</tbody>
        </table>
        <p className="mudo">Em cada mensagem da aba Conversas aparece se a intenção veio de regras ou de IA e se o texto é template ou
          foi reescrito por IA. A tabela abaixo conta as chamadas de verdade.</p>
      </div>
      <div className="painel">
        <h2>Uso do agente (todas as empresas que você atende)</h2>
        <Estado c={m}>{(x) => <>
          <div className="valores">
            <div className="valor"><span className="mudo">Chamadas registradas</span><strong>{x.chamadas}</strong></div>
            <div className="valor"><span className="mudo">Chamadas a LLM</span><strong>{x.llm_chamadas}</strong></div>
            <div className="valor"><span className="mudo">Custo estimado</span><strong>{x.custo_total_usd == null ? "Indisponível" : "US$ " + x.custo_total_usd}</strong>
              {x.llm_chamadas === 0 && <span className="mudo">nenhuma chamada registrada</span>}</div>
          </div>
          <table>
            <thead><tr><th>Tipo</th><th>Método</th><th>Modelo</th><th>Chamadas</th><th>Falhas</th><th>Tokens (ent./saída)</th><th>Custo US$</th><th>Latência p50 / p95</th></tr></thead>
            <tbody>{x.por_tipo.map((t) => (
              <tr key={t.tipo + t.metodo + (t.modelo ?? "")}>
                <td>{t.tipo}</td><td>{t.metodo}</td><td>{t.modelo ?? "—"}</td><td>{t.chamadas}</td><td>{t.falhas}</td>
                <td>{t.tokens_entrada ?? "—"} / {t.tokens_saida ?? "—"}</td><td>{t.custo_usd ?? "—"}</td>
                <td>{t.latencia_p50_ms.toFixed(1)} / {t.latencia_p95_ms.toFixed(1)} ms</td>
              </tr>))}
            </tbody>
          </table>
        </>}</Estado>
      </div>
      <div className="painel">
        <h2>Últimas chamadas desta empresa</h2>
        <Estado c={ch}>{(xs) => xs.length === 0 ? <p className="mudo">Nenhuma chamada.</p> : (
          <table>
            <thead><tr><th>Quando</th><th>Fluxo</th><th>Tipo</th><th>Nome</th><th>Método</th><th>OK</th><th>Latência</th></tr></thead>
            <tbody>{xs.map((c) => (
              <tr key={c.id}>
                <td>{dataHora(c.criada_em)}</td><td>{c.workflow ?? "—"}</td><td>{c.tipo}</td><td>{c.nome}</td><td>{c.metodo}{c.modelo ? ` (${c.modelo})` : ""}</td>
                <td>{c.ok ? "sim" : <span className="erro">não{c.erro ? `: ${c.erro}` : ""}</span>}</td><td>{c.latencia_ms.toFixed(1)} ms</td>
              </tr>))}
            </tbody>
          </table>
        )}</Estado>
      </div>
    </section>
  );
}

