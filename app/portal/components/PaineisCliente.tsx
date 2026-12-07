"use client";
import { useState } from "react";
import { Icone } from "./Marca";
import { Estado, useCarga } from "./ui";
import { api, brl, data, refPath } from "@/lib/api";
import type { Divergencia, LoteResumo, NotaLinha, Notas, Previa } from "@/lib/tipos";

const numero = (valor: string | number) => Number(valor).toLocaleString("pt-BR");
const competencia = (valor: string) => valor.split("-").reverse().join("/");
const maiuscula = (texto: string) => texto.charAt(0).toUpperCase() + texto.slice(1);

function Indicador({ icone, titulo, valor, detalhe, tom = "neutro" }: {
  icone: string; titulo: string; valor: string; detalhe?: string; tom?: string;
}) {
  return <div className={`cliente-indicador ${tom}`}>
    <span className="cliente-icone"><Icone nome={icone} tamanho={28} /></span>
    <div><span>{titulo}</span><strong>{valor}</strong>{detalhe && <small>{detalhe}</small>}</div>
  </div>;
}

export function PainelRH({ org, versao, previas, irLotes, irConversas }: {
  org: string; versao: number; previas: Previa[]; irLotes: () => void; irConversas: () => void;
}) {
  const notas = useCarga(() => api<Notas>(`/api/orgs/${org}/notas`), [org]);
  const lotes = useCarga(() => api<LoteResumo[]>(`/api/orgs/${org}/lotes`), [org, versao]);
  if (!previas.length) return <p className="painel">Nenhuma prévia disponível para esta empresa.</p>;
  return <div className="cliente-dash">
    {previas.map(c => {
      const linhas = c.apurado_ate_hoje.linhas;
      const unidade = linhas[0]?.base_calculo;
      const mesmaUnidade = unidade && linhas.every(l => l.base_calculo === unidade);
      const q = c.projecao_com_quarentena;
      const suspeitos = c.o_que_pode_mudar.lotes_suspeitos;
      return <div key={c.contrato_id} className="cliente-bloco">
        {previas.length > 1 && <h2>{c.contrato_id} · {competencia(c.competencia)}</h2>}
        <div className="cliente-kpis">
          {mesmaUnidade && <Indicador icone="pessoas" titulo={`${maiuscula(unidade)} na prévia`}
            valor={numero(linhas.reduce((s, l) => s + Number(l.quantidade), 0))}
            detalhe={`Base de cobrança · ${competencia(c.competencia)}`} />}
          <Indicador icone="financeiro" titulo={c.fechamento ? "Valor fechado" : "Apurado até hoje"}
            valor={brl(c.fechamento?.total ?? c.apurado_ate_hoje.total)}
            detalhe={c.fechamento ? "Fechamento aprovado" : `Dados confirmados até ${data(c.apurado_ate_hoje.conhecimento_ate)}`} />
        </div>
        {q && <aside className="cliente-alerta">
          <span className="cliente-icone"><Icone nome="alerta" tamanho={34} /></span>
          <div><h2>{suspeitos.length === 1 ? "Arquivo em análise" : "Arquivos em análise"}</h2>
            <p>{numero(suspeitos.reduce((s, l) => s + l.eventos, 0))} movimentações em quarentena.</p>
            <p><strong>Projeção com arquivos em análise</strong> · {brl(q.total)}</p>
            <small>Impacto potencial na cobrança · {Number(q.diferenca) > 0 ? "+" : ""}{brl(q.diferenca)}</small>
          </div>
          <button onClick={irConversas}>Revisar com o assistente <Icone nome="seta" tamanho={18}/></button>
        </aside>}
      </div>;
    })}
    <div className="cliente-grade">
      <section className="cliente-cartao"><h2>Histórico das mensalidades</h2>
        <Estado c={notas}>{n => <Historico notas={n.notas} />}</Estado>
      </section>
      <section className="cliente-cartao"><h2>Movimentações recebidas</h2>
        <Estado c={lotes}>{ls => {
          const situacoes = [
            {rotulo: "Aceitos ou confirmados", icone: "check", classe: "verde", qtd: ls.filter(l => ["aceito", "confirmado"].includes(l.status)).length},
            {rotulo: "Em quarentena", icone: "relogio", classe: "ambar", qtd: ls.filter(l => l.status === "suspeito").length},
            {rotulo: "Com rejeições", icone: "alerta", classe: "coral", qtd: ls.filter(l => ["parcialmente_aceito", "rejeitado"].includes(l.status)).length},
            {rotulo: "Anulados", icone: "menos", classe: "cinza", qtd: ls.filter(l => l.status === "anulado").length},
          ];
          return <><p className="cliente-legenda">Arquivos enviados pelo portal</p>
            <dl className="cliente-lista">{situacoes.map(s => <div key={s.rotulo}>
              <dt><span className={s.classe}><Icone nome={s.icone} tamanho={16}/></span>{s.rotulo}</dt>
              <dd>{numero(s.qtd)}</dd></div>)}</dl>
            <button className="cliente-link" onClick={irLotes}>Ver movimentações <Icone nome="seta" tamanho={16}/></button></>;
        }}</Estado>
      </section>
    </div>
    <section className="cliente-etapas"><h2><Icone nome="calendario"/> Próximos passos</h2>
      {previas.map(c => <div key={c.contrato_id}><strong>Corte da competência</strong>
        <small>{data(c.prazo.corte)} · {competencia(c.competencia)}{c.prazo.status === "hipotese" && " · hipótese"}</small></div>)}
      <button className="cliente-link" onClick={irConversas}>Consultar o assistente <Icone nome="seta" tamanho={16}/></button>
    </section>
  </div>;
}

// Cada série representa o mesmo tomador, item e unidade. Notas rateadas nunca são somadas.
function Historico({ notas }: { notas: NotaLinha[] }) {
  const [escolha, selecionar] = useState("");
  const series = new Map<string, NotaLinha[]>();
  for (const n of notas) {
    if (!n.item.startsWith("Mensalidade")) continue;
    const chave = [n.tomador, n.item, n.base_calculo].join(" · ");
    if (!series.has(chave)) series.set(chave, []);
    series.get(chave)!.push(n);
  }
  const chave = series.has(escolha) ? escolha : Array.from(series.keys())[0];
  const linhas = (series.get(chave) ?? []).sort((a, b) => a.competencia.localeCompare(b.competencia) || a.nota_id.localeCompare(b.nota_id)).slice(-6);
  if (!linhas.length) return <p className="cliente-legenda">Nenhuma mensalidade emitida no histórico.</p>;
  const unidade = linhas[0].base_calculo;
  const valores = linhas.map(l => Number(l.quantidade));
  const min = Math.min(...valores), max = Math.max(...valores);
  const margem = Math.max((max - min) * 0.28, 1);
  const y = (n: number) => 120 - 88 * (n - min + margem) / (max - min + 2 * margem);
  const x = (i: number) => linhas.length === 1 ? 240 : 38 + 404 * i / (linhas.length - 1);
  const pontos = valores.map((v, i) => x(i) + "," + y(v)).join(" ");
  return <>{series.size > 1 && <select className="cliente-serie" value={chave} aria-label="Mensalidade do histórico"
    onChange={e => selecionar(e.target.value)}>{Array.from(series.keys()).map(k => <option key={k}>{k}</option>)}</select>}
    <p className="cliente-legenda">{maiuscula(unidade)} nas notas emitidas por competência</p>
    <svg className="cliente-grafico" viewBox="0 0 480 145" role="img" aria-label={linhas.map(l => `${competencia(l.competencia)}: ${numero(l.quantidade)} ${unidade}`).join(", ")}>
      {[45, 74, 103, 130].map(v => <line key={v} x1="17" x2="463" y1={v} y2={v} stroke="#e2eaee" />)}
      <polygon points={`${x(0)},130 ${pontos} ${x(linhas.length - 1)},130`} fill="#d9f4ed"/>
      <polyline points={pontos} fill="none" stroke="#098876" strokeWidth="3"/>
      {valores.map((v, i) => <g key={i}><circle cx={x(i)} cy={y(v)} r="5" fill="#098876" stroke="white" strokeWidth="2"/>
        <text x={x(i)} y={y(v)-12} textAnchor="middle">{numero(v)}</text></g>)}
    </svg>
    <div className="cliente-eixo" aria-hidden="true">{linhas.map(l => <span key={l.nota_id}>{competencia(l.competencia)}</span>)}</div>
  </>;
}

type MemoriaLinha = {
  cobrado: string; R_corte: string; componentes: { E_exec: string };
  quantidades: { cobradas: number; no_corte: number; unidade: string; unitario: string | number | null } | null;
};

export function PainelFinanceiro({ org, abrir, contestar }: {
  org: string; abrir: (ref: string) => void; contestar: (ref: string) => void;
}) {
  const carga = useCarga(async () => {
    const [div, notas] = await Promise.all([api<Divergencia[]>(`/api/orgs/${org}/divergencias`), api<Notas>(`/api/orgs/${org}/notas`)]);
    const impacto = (d: Divergencia) => Math.abs(Number(d.componentes.find(c => c.nome === "E_exec")?.valor ?? 0));
    div.sort((a, b) => impacto(b) - impacto(a) || b.competencia.localeCompare(a.competencia) || a.nota_id.localeCompare(b.nota_id));
    return {div, notas: notas.notas};
  }, [org]);
  const [ref, escolher] = useState("");
  return <Estado c={carga}>{({div, notas}) => {
    const d = div.find(x => x.ref === ref) ?? div[0];
    if (!d) return <p className="painel">Nenhuma nota conciliada para esta empresa.</p>;
    const nota = notas.find(n => n.nota_id === d.nota_id);
    const contexto = d.linha === "nota" ? "" : " · " + d.linha;
    return <div className="cliente-dash">
      {div.length > 1 && <label className="cliente-escolha">Nota e linha
        <select value={d.ref} onChange={e => escolher(e.target.value)}>{div.map(l =>
          <option key={l.ref} value={l.ref}>{l.nota_id} · {competencia(l.competencia)}{l.linha !== "nota" && " · " + l.linha}</option>)}</select>
      </label>}
      <NotaFinanceira key={d.ref} d={d} contexto={contexto} emissao={nota?.data_emissao}
        abrir={abrir} contestar={contestar} />
    </div>;
  }}</Estado>;
}

function NotaFinanceira({ d, contexto, emissao, abrir, contestar }: {
  d: Divergencia; contexto: string; emissao?: string; abrir: (ref: string) => void; contestar: (ref: string) => void;
}) {
  const carga = useCarga(() => api<MemoriaLinha>(refPath(d.ref)), [d.ref]);
  return <Estado c={carga}>{m => {
    const q = m.quantidades;
    const execucao = Number(m.componentes.E_exec);
    const direcao = execucao < 0 ? "a mais na cobrança" : execucao > 0 ? "a menos na cobrança" : "sem erro de execução";
    const valores = [{rotulo: "Cobrado", valor: m.cobrado}, {rotulo: "No corte", valor: m.R_corte}];
    const escala = Math.max(1, ...valores.map(v => Math.abs(Number(v.valor))));
    return <>
      <div className="cliente-kpis financeiro">
        <Indicador icone="fatura" tom="azul" titulo={`Valor cobrado · ${d.nota_id}`} valor={brl(m.cobrado)}/>
        <Indicador icone="check" tom="verde" titulo="Valor no corte" valor={brl(m.R_corte)}/>
        <Indicador icone={execucao ? "alerta" : "escudo"} tom={execucao ? "coral" : "verde"} titulo="Diferença de execução"
          valor={brl(Math.abs(execucao))} detalhe={direcao}/>
      </div>
      <div className="cliente-grade financeiro">
        <section className="cliente-cartao"><h2>Nota fiscal {d.nota_id}</h2>
          <p className="cliente-legenda">Competência {competencia(d.competencia)}{contexto}</p>
          <dl className="cliente-lista ficha">
            <div><dt><Icone nome="calendario" /> Emissão</dt><dd>{data(emissao)}</dd></div>
            {q && <>
              <div><dt><Icone nome="pessoas"/> Quantidade cobrada</dt><dd>{numero(q.cobradas)} {q.unidade}</dd></div>
              <div><dt><Icone nome="pessoas"/> Quantidade no corte</dt><dd>{numero(q.no_corte)} {q.unidade}</dd></div>
              {q.unitario != null && <div><dt><Icone nome="financeiro"/> Preço por unidade</dt><dd>{brl(q.unitario)}</dd></div>}
            </>}
          </dl>
          <div className={'cliente-nota-info' + (execucao ? ' diferenca' : '')}><Icone nome="info" tamanho={19}/><div><strong>O que aconteceu?</strong>
            <p>{q && q.cobradas !== q.no_corte
              ? `A mensalidade foi emitida com ${numero(q.cobradas)} ${q.unidade}. A regra do contrato considerava ${numero(q.no_corte)} ${q.unidade} no corte.`
              : execucao ? `O processo de emissão resultou em ${brl(Math.abs(execucao))} ${direcao}.`
              : "A conciliação não identificou erro de execução nesta linha. Consulte a memória para ver os efeitos de método, janela e informações posteriores."}</p>
          </div></div>
        </section>
        <section className="cliente-cartao"><h2>Composição da cobrança</h2>
          <p className="cliente-legenda">{d.nota_id}{contexto} · Comparação da linha conciliada</p>
          <div className={q ? "cliente-composicao" : undefined}><div className="cliente-barras">{valores.map(v => <div key={v.rotulo}>
            <div className="cliente-barra" style={{height: Math.max(2, Math.abs(Number(v.valor)) / escala * 118)}}><strong>{brl(v.valor)}</strong></div>
            <span>{v.rotulo}</span>
          </div>)}</div>
          {q && <dl className="cliente-resumo-barras">
            <dt>Diferença de quantidade</dt><dd>{numero(Math.abs(q.cobradas - q.no_corte))} {q.unidade}</dd>
            {q.unitario != null && <><dt>Preço por unidade</dt><dd>{brl(q.unitario)}</dd></>}
          </dl>}</div>
        </section>
      </div>
      <div className="cliente-acoes"><button className="primario" onClick={() => abrir(d.ref)}><Icone nome="calculadora"/> Consultar memória de cálculo</button>
        <button onClick={() => contestar(d.ref)}><Icone nome="balanca"/> Contestar cobrança</button></div>
    </>;
  }}</Estado>;
}
